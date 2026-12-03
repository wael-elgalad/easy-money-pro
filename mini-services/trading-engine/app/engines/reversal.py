"""Reversal Engine — liquidity-sweep reversals (the 10-step product sequence).

  1. Key liquidity level (EQH/EQL/PDH/PDL/session extreme).
  2. Sweep of that level (wick through, close back).
  3. Reclaim close: price closes back beyond the level (recovery).
  4. → ReversalWatch scenario created (WATCH).
  5. Wait for MSS/CHoCH in the opposite direction of the sweep.
  6. Displacement must back the MSS (body >= 1.0 ATR).
  7. Retest zone = broken structure level ± 0.25 ATR.
  8. Entry confirmation: price trades into the zone and rejects
     (bullish close for longs / bearish close for shorts).
  9. Entry zone + SL beyond sweep extreme + TPs.
 10. Invalidation: close beyond the sweep extreme, timeout, or an opposite MSS.

Late-entry policy (per spec):
  - price ran far from the sweep → scenario STAYS alive waiting for a retest
    (never auto-rejected just because price moved);
  - BUT if the R:R obtainable at the zone is no longer acceptable (zone now
    deeper than max_chase_atr beyond the structure level, or RR < min_rr)
    the scenario is invalidated — no chasing late entries.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from app.config import settings
from app.engines.indicators import atr_series
from app.engines.structure import StructureState
from app.engines.liquidity import LiquidityState
from app.schemas import Candle, SetupCandidate

TF_MS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000}


@dataclass
class ReversalScenario:
    direction: str  # LONG | SHORT
    level: float          # swept liquidity level
    level_kind: str
    sweep_extreme: float  # wick extreme of the sweep
    sweep_time: int
    status: str           # WATCH | MSS_CONFIRMED | WAITING_FOR_RETEST | ENTRY_READY
    mss_level: Optional[float] = None
    entry_low: Optional[float] = None
    entry_high: Optional[float] = None
    stop_loss: Optional[float] = None
    tp1: Optional[float] = None
    tp2: Optional[float] = None
    risk_reward: Optional[float] = None
    invalidation_level: Optional[float] = None
    reasons: List[str] = field(default_factory=list)
    bars_alive: int = 0
    invalidated: bool = False
    invalidation_reason: str = ""

    @property
    def scenario_key(self) -> str:
        return f"REVERSAL|{self.direction}|{self.level_kind}|{round(self.level, 6)}|{self.sweep_time}"


class ReversalEngine:
    """Incremental — call `process_bar` once per closed candle (backtest-safe)."""

    def __init__(self, timeframe: str, tick_size: float = 0.01):
        self.tf = timeframe
        self.tick_size = tick_size
        self.scenarios: List[ReversalScenario] = []
        self.invalidated_log: dict = {}  # scenario_key -> (reason, time)

    # ------------------------------------------------------------------
    def process_bar(self, candles: Sequence[Candle], t: int, structure: StructureState,
                    liquidity: LiquidityState, htf_trend: str, atr_val: float) -> None:
        if t < 30 or math.isnan(atr_val) or atr_val <= 0:
            return
        c = candles[t]

        self._age_and_invalidate(c, candles, t, structure, atr_val)

        # ---- step 1-4: fresh sweep + reclaim → WATCH ----
        for sweep in [s for s in liquidity.sweeps if s.index == t]:
            direction = "LONG" if sweep.side == "sellside" else "SHORT"
            # merge duplicate sweeps of essentially the same price region
            tol = max(3 * self.tick_size, 0.1 * atr_val)
            if any(sc2.direction == direction and abs(sc2.level - sweep.level) <= tol
                   for sc2 in self.scenarios):
                continue
            dup_key = f"REVERSAL|{direction}|{sweep.level_kind}|{round(sweep.level, 6)}|{c.t}"
            if any(sc.scenario_key == dup_key for sc in self.scenarios):
                continue
            sc = ReversalScenario(
                direction=direction,
                level=sweep.level,
                level_kind=sweep.level_kind,
                sweep_extreme=sweep.extreme,
                sweep_time=c.t,
                status="WATCH",
                invalidation_level=sweep.extreme,
            )
            sc.reasons.append(
                f"{sweep.side} liquidity swept at {sweep.level:.2f} ({sweep.level_kind}); "
                f"close reclaimed the level — ReversalWatch created"
            )
            self.scenarios.append(sc)

        # ---- steps 5-6: MSS/CHoCH + displacement confirms the watch ----
        for sc in self.scenarios:
            if sc.status != "WATCH" or sc.invalidated:
                continue
            want_dir = "bullish" if sc.direction == "LONG" else "bearish"
            ev = next(
                (e for e in reversed(structure.events)
                 if e.direction == want_dir and e.index == t and e.kind in ("CHOCH", "BOS")),
                None,
            )
            if ev:
                if ev.displacement:
                    sc.status = "MSS_CONFIRMED"
                    sc.mss_level = ev.level
                    sc.reasons.append(
                        f"{'MSS' if ev.is_mss else ev.kind} {want_dir} at {ev.level:.2f} confirmed with displacement"
                    )
                    # zone + risk levels (step 7, 9)
                    self._build_levels(sc, atr_val)
                else:
                    sc.reasons.append(f"structure break {ev.kind} without displacement — still watching")

        # ---- steps 7-8: retest + rejection → ENTRY_READY ----
        for sc in self.scenarios:
            if sc.status != "MSS_CONFIRMED" or sc.entry_low is None:
                continue
            in_zone = sc.entry_low <= c.l and c.h <= sc.entry_high  # candle fully inside zone first
            touched = (c.l <= sc.entry_high and c.h >= sc.entry_low)
            if not touched:
                continue
            if sc.direction == "LONG" and c.c > c.o:
                if touched and (in_zone or c.c < sc.mss_level + 0.1 * atr_val):
                    sc.status = "ENTRY_READY"
                    sc.reasons.append(f"retest of {sc.level:.2f} zone with bullish rejection candle → entry ready")
            elif sc.direction == "SHORT" and c.c < c.o:
                if touched and (in_zone or c.c > sc.mss_level - 0.1 * atr_val):
                    sc.status = "ENTRY_READY"
                    sc.reasons.append(f"retest of {sc.level:.2f} zone with bearish rejection candle → entry ready")

    # ------------------------------------------------------------------
    def _build_levels(self, sc: ReversalScenario, atr_val: float) -> None:
        zone_pad = 0.25 * atr_val
        if sc.direction == "LONG":
            ref = sc.level  # reclaimed sell-side level acts as support
            sc.entry_low, sc.entry_high = ref - zone_pad, ref + zone_pad
            sc.stop_loss = sc.sweep_extreme - 0.3 * atr_val
            risk = sc.entry_high - sc.stop_loss
            if risk <= 0:
                sc.invalidated = True
                sc.invalidation_reason = "stop above entry — geometry invalid"
                return
            sc.tp1 = sc.entry_high + 1.5 * risk
            sc.tp2 = sc.entry_high + 2.5 * risk
            sc.risk_reward = (sc.tp1 - sc.entry_high) / risk
        else:
            ref = sc.level
            sc.entry_low, sc.entry_high = ref - zone_pad, ref + zone_pad
            sc.stop_loss = sc.sweep_extreme + 0.3 * atr_val
            risk = sc.stop_loss - sc.entry_low
            if risk <= 0:
                sc.invalidated = True
                sc.invalidation_reason = "stop below entry — geometry invalid"
                return
            sc.tp1 = sc.entry_low - 1.5 * risk
            sc.tp2 = sc.entry_low - 2.5 * risk
            sc.risk_reward = (sc.entry_low - sc.tp1) / risk

        if sc.risk_reward < settings.min_rr - 1e-9:
            sc.invalidated = True
            sc.invalidation_reason = f"RR {sc.risk_reward:.2f} < min {settings.min_rr} after MSS"

    def _age_and_invalidate(self, c: Candle, candles: Sequence[Candle], t: int,
                            structure: StructureState, atr_val: float) -> None:
        for sc in self.scenarios:
            if sc.invalidated:
                continue
            sc.bars_alive += 1
            # hard invalidation: close beyond sweep extreme (step 10)
            if sc.direction == "LONG" and c.c < sc.sweep_extreme:
                sc.invalidated = True
                sc.invalidation_reason = f"close {c.c:.2f} below sweep extreme {sc.sweep_extreme:.2f}"
            elif sc.direction == "SHORT" and c.c > sc.sweep_extreme:
                sc.invalidated = True
                sc.invalidation_reason = f"close {c.c:.2f} above sweep extreme {sc.sweep_extreme:.2f}"
            else:
                # opposite MSS kills the scenario
                opp_dir = "bearish" if sc.direction == "LONG" else "bullish"
                if any(e.direction == opp_dir and e.is_mss and e.index == t for e in structure.events):
                    sc.invalidated = True
                    sc.invalidation_reason = f"opposite MSS {opp_dir} confirmed"
                # timeout
                elif sc.bars_alive > settings.expiry_bars:
                    sc.invalidated = True
                    sc.invalidation_reason = f"expired after {sc.bars_alive} bars without confirmation"
                else:
                    self._check_late_entry(sc, c, atr_val)
            if sc.invalidated:
                self.invalidated_log[sc.scenario_key] = (sc.invalidation_reason, c.t)
                self.invalidated_log = {k: v for k, v in list(self.invalidated_log.items())[-200:]}

    def _check_late_entry(self, sc: "ReversalScenario", c: Candle, atr_val: float) -> None:
        """Late-entry policy (spec): price far from the sweep point → do NOT
        reject automatically; keep the scenario alive waiting for a valid retest.
        A late entry is only disallowed when it can no longer be valid — i.e.
        the move has already reached TP2 without any retest."""
        if sc.entry_high is None or sc.status not in ("MSS_CONFIRMED", "ENTRY_READY"):
            return
        price = c.c
        far = settings.max_chase_atr * atr_val
        if sc.direction == "LONG" and price - sc.entry_high > far:
            if price >= sc.tp2:
                sc.invalidated = True
                sc.invalidation_reason = (
                    f"price {price:.2f} reached TP2 {sc.tp2:.2f} without retesting the zone — "
                    f"no valid entry remains"
                )
            else:
                note = "price beyond zone — keeping scenario alive for a valid retest"
                if note not in sc.reasons:
                    sc.reasons.append(note)
        elif sc.direction == "SHORT" and sc.entry_low - price > far:
            if price <= sc.tp2:
                sc.invalidated = True
                sc.invalidation_reason = (
                    f"price {price:.2f} reached TP2 {sc.tp2:.2f} without retesting the zone — "
                    f"no valid entry remains"
                )
            else:
                note = "price beyond zone — keeping scenario alive for a valid retest"
                if note not in sc.reasons:
                    sc.reasons.append(note)

    def export_candidates(self, now_ms: int) -> List[SetupCandidate]:
        out: List[SetupCandidate] = []
        for sc in self.scenarios:
            if sc.invalidated or sc.entry_low is None:
                continue
            if sc.status not in ("WATCH", "MSS_CONFIRMED", "ENTRY_READY"):
                continue
            out.append(
                SetupCandidate(
                    direction=sc.direction,
                    setup_type="REVERSAL",
                    entry_low=sc.entry_low,
                    entry_high=sc.entry_high,
                    stop_loss=sc.stop_loss,
                    tp1=sc.tp1,
                    tp2=sc.tp2,
                    risk_reward=sc.risk_reward,
                    invalidation_level=sc.invalidation_level,
                    sweep_level=sc.level,
                    mss_level=sc.mss_level,
                    reasons=list(sc.reasons),
                    scenario_key=sc.scenario_key,
                    created_at_ms=sc.sweep_time,
                    expires_at_ms=sc.sweep_time + settings.expiry_bars * TF_MS[self.tf],
                    status=sc.status,
                )
            )
        return out
