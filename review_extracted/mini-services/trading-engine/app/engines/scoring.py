"""Signal Scoring — 100-point system with hard mandatory gates.

Weights (configurable via settings.score_weights_json):
  trend_alignment 15 | market_structure 15 | liquidity 10 | sweep 15 |
  mss 15 | displacement 10 | retest_quality 10 | risk_reward 10 |
  market_regime 5 | data_quality 5

MANDATORY GATES — a signal can NEVER pass while these fail, regardless of score:
  G1 data sufficiency      (>= 60 closed LTF candles, >= 30 HTF)
  G2 data freshness        (last closed candle younger than 5 × timeframe)
  G3 valid geometry        (stop distance >= max(0.2 ATR, 3 ticks); SL on the
                            correct side; TP beyond entry)
  G4 minimum reward/risk   (RR >= min_rr)
  G5 reversal prerequisites (REVERSAL setups require sweep + MSS)
  G6 HTF alignment         (TREND setups require HTF trend agreement)
"""
from __future__ import annotations

import math
from typing import List, Optional, Sequence

from app.config import settings
from app.schemas import (
    Candle,
    GateCheck,
    LiquiditySnapshot,
    RegimeSnapshot,
    ScoreComponent,
    SetupCandidate,
    SignalScore,
    StructureSnapshot,
)

LABELS = {
    "trend_alignment": "Trend Alignment",
    "market_structure": "Market Structure",
    "liquidity": "Liquidity",
    "sweep": "Liquidity Sweep",
    "mss": "MSS",
    "displacement": "Displacement",
    "retest_quality": "Retest Quality",
    "risk_reward": "Risk/Reward",
    "market_regime": "Market Regime",
    "data_quality": "Data Quality",
}


def score_candidate(
    cand: SetupCandidate,
    ltf: Sequence[Candle],
    htf: Sequence[Candle],
    htf_trend: str,
    regime: RegimeSnapshot,
    structure: StructureSnapshot,
    liquidity: LiquiditySnapshot,
    tick_size: float,
    data_age_sec: Optional[float],
    tf_seconds: float = 900.0,
) -> SignalScore:
    w = settings.score_weights
    components: List[ScoreComponent] = []
    reasons: List[str] = []
    rejects: List[str] = []
    atr = regime.atr or 0.0

    def add(key: str, score: float, note: str):
        components.append(ScoreComponent(key=key, label=LABELS[key], score=round(score, 1), weight=w[key], note=note))

    # 1) trend alignment
    want = "up" if cand.direction == "LONG" else "down"
    if cand.setup_type == "TREND":
        if htf_trend == want:
            add("trend_alignment", w["trend_alignment"], f"HTF trend {htf_trend} aligned")
            reasons.append(f"HTF trend {htf_trend} aligned with {cand.direction}")
        else:
            add("trend_alignment", 0, f"HTF trend {htf_trend} against {cand.direction}")
            rejects.append(f"HTF trend {htf_trend} not aligned")
    else:
        add("trend_alignment", w["trend_alignment"] * 0.5, "reversal setups trade against HTF by design — half weight")
        reasons.append("reversal vs HTF trend — half alignment credit")

    # 2) market structure
    st_events = [e for e in structure.events if e.direction == ("bullish" if cand.direction == "LONG" else "bearish")]
    if st_events and st_events[-1].kind in ("CHOCH", "BOS"):
        add("market_structure", w["market_structure"], f"recent {st_events[-1].kind} {st_events[-1].direction}")
        reasons.append(f"recent {st_events[-1].kind} {st_events[-1].direction} at {st_events[-1].level:.2f}")
    else:
        add("market_structure", w["market_structure"] * 0.4, "no recent supporting structure event")

    # 3) liquidity
    near_level = any(abs(l.price - cand.entry_high) <= 1.0 * atr or abs(l.price - cand.entry_low) <= 1.0 * atr
                     for l in liquidity.levels)
    if near_level:
        add("liquidity", w["liquidity"], "entry near a tracked liquidity level")
        reasons.append("entry zone anchored at tracked liquidity level")
    else:
        add("liquidity", w["liquidity"] * 0.3, "no tracked level adjacent to entry")

    # 4) sweep
    if cand.setup_type == "REVERSAL" and cand.sweep_level:
        add("sweep", w["sweep"], f"sweep of {cand.sweep_level:.2f} recorded")
        reasons.append(f"liquidity sweep at {cand.sweep_level:.2f}")
    elif cand.setup_type == "TREND":
        swept = any(s.side == ("sellside" if cand.direction == "LONG" else "buyside")
                    for s in liquidity.sweeps[-4:])
        add("sweep", w["sweep"] * (1.0 if swept else 0.5), "recent same-direction sweep" if swept else "no sweep — partial credit")
    else:
        add("sweep", 0, "no sweep — mandatory for reversals")
        rejects.append("missing sweep")

    # 5) MSS
    if cand.mss_level:
        ev = next((e for e in st_events if e.is_mss), None)
        pts = w["mss"] if (ev or cand.setup_type == "TREND") else w["mss"] * 0.6
        add("mss", pts, f"MSS anchored at {cand.mss_level:.2f}")
        reasons.append(f"market structure shift at {cand.mss_level:.2f}")
    else:
        add("mss", 0, "no MSS")
        if cand.setup_type == "REVERSAL":
            rejects.append("missing MSS")

    # 6) displacement
    disp = any(e.displacement for e in st_events[-3:])
    add("displacement", w["displacement"] if disp else w["displacement"] * 0.25,
        "displacement candle present" if disp else "weak/no displacement")

    # 7) retest quality
    if cand.status == "ENTRY_READY":
        add("retest_quality", w["retest_quality"], "zone retested and rejected")
        reasons.append("zone retested with rejection candle")
    elif cand.status in ("MSS_CONFIRMED", "WAITING_FOR_RETEST"):
        add("retest_quality", w["retest_quality"] * 0.5, "awaiting retest")
    else:
        add("retest_quality", w["retest_quality"] * 0.3, "no retest yet")

    # 8) risk/reward (linear: RR 1.5→5, 3.0→10)
    rr_pts = min(w["risk_reward"], w["risk_reward"] * (cand.risk_reward / 3.0)) if cand.risk_reward else 0
    add("risk_reward", rr_pts, f"RR {cand.risk_reward:.2f}")
    reasons.append(f"risk/reward {cand.risk_reward:.2f}")

    # 9) market regime
    reg_pts = 0.0
    if cand.setup_type == "TREND" and regime.regime in ("TRENDING", "TRANSITION"):
        reg_pts = w["market_regime"]
    elif cand.setup_type == "REVERSAL" and regime.regime in ("RANGING", "HIGH_VOLATILITY", "TRANSITION"):
        reg_pts = w["market_regime"]
    elif regime.regime == "LOW_VOLATILITY":
        reg_pts = w["market_regime"] * 0.4
    add("market_regime", reg_pts, f"regime {regime.regime} (ADX {regime.adx:.1f}, ATR% {regime.atr_pct:.2f})")
    if reg_pts == 0:
        rejects.append(f"regime {regime.regime} unfavourable for {cand.setup_type.lower()} setups")

    # 10) data quality
    dq_pts = w["data_quality"]
    dq_note = f"{len(ltf)} closed candles"
    if len(ltf) < 120:
        dq_pts *= 0.6
        dq_note += " — limited history"
    if data_age_sec is not None and data_age_sec > 300:
        dq_pts *= 0.5
        dq_note += f" — data age {data_age_sec:.0f}s"
    add("data_quality", dq_pts, dq_note)

    total = sum(c.score for c in components)

    # ---------------- mandatory gates ----------------
    gates: List[GateCheck] = []
    gates.append(GateCheck(name="G1 data sufficiency",
                           passed=len(ltf) >= 60 and len(htf) >= 30,
                           detail=f"ltf={len(ltf)} htf={len(htf)} (need >=60/30)"))
    stale = data_age_sec is not None and data_age_sec > 5 * tf_seconds
    gates.append(GateCheck(name="G2 data freshness", passed=not stale,
                           detail=f"data age {data_age_sec:.0f}s" if data_age_sec is not None else "unknown"))
    stop_dist = abs((cand.entry_high + cand.entry_low) / 2 - cand.stop_loss)
    geo_ok = (
        stop_dist >= max(0.2 * atr, 3 * tick_size) and stop_dist > 0
        and ((cand.direction == "LONG" and cand.stop_loss < cand.entry_low and cand.tp1 > cand.entry_high)
             or (cand.direction == "SHORT" and cand.stop_loss > cand.entry_high and cand.tp1 < cand.entry_low))
    )
    gates.append(GateCheck(name="G3 valid geometry", passed=geo_ok,
                           detail=f"stop distance {stop_dist:.2f}, atr {atr:.2f}"))
    gates.append(GateCheck(name="G4 minimum R:R", passed=cand.risk_reward >= settings.min_rr - 1e-9,
                           detail=f"RR {cand.risk_reward:.2f} vs min {settings.min_rr}"))
    if cand.setup_type == "REVERSAL":
        gates.append(GateCheck(name="G5 reversal prerequisites", passed=bool(cand.sweep_level and cand.mss_level),
                               detail=f"sweep={bool(cand.sweep_level)} mss={bool(cand.mss_level)}"))
    else:
        gates.append(GateCheck(name="G6 HTF alignment", passed=htf_trend == want,
                               detail=f"HTF {htf_trend} vs wanted {want}"))

    mandatory_ok = all(g.passed for g in gates)
    accepted = mandatory_ok and total >= settings.min_score

    if not mandatory_ok:
        rejects.extend(f"GATE FAILED: {g.name} ({g.detail})" for g in gates if not g.passed)
    if accepted:
        reasons.append(f"score {total:.0f} >= min {settings.min_score} and all mandatory gates passed")
    elif mandatory_ok:
        rejects.append(f"score {total:.0f} < min {settings.min_score}")

    return SignalScore(total=round(total, 1), components=components, gates=gates,
                       accepted=accepted, accept_reasons=reasons, reject_reasons=rejects)
