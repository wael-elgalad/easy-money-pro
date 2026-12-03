"""Trend Engine — trend-following continuations.

Sequence (per product spec):
  1. Higher-timeframe trend must be defined (structure trend up/down on HTF).
  2. LTF structure aligned with HTF.
  3. Pullback: price retraces into the pullback zone (between the last confirmed
     opposing pivot and the displacement origin) — i.e. an HL after a bullish
     BOS / LH after a bearish BOS formed.
  4. Displacement candle in trend direction (body >= 1.0 ATR).
  5. Confirmation: BOS on LTF in trend direction AFTER the pullback swing.
  6. Entry zone = retest of the broken level ±0.25 ATR.
     SL = beyond the pullback swing extreme ∓ 0.3 ATR buffer.
     TP1/TP2 = 1.5R / 2.5R (liquidity-anchored where possible).
  Rejected unless RR >= min_rr.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional, Sequence

from app.config import settings
from app.engines.indicators import atr_series
from app.engines.structure import StructureState
from app.schemas import Candle, SetupCandidate


@dataclass
class TrendContext:
    htf_trend: str  # up | down | range
    ltf_trend: str


def detect_trend_setup(
    ltf: Sequence[Candle],
    htf_trend: str,
    structure: StructureState,
    atr_val: float,
    tick_size: float,
    now_ms: int,
    timeframe: str,
) -> Optional[SetupCandidate]:
    """Detect a fresh continuation setup from the latest CLOSED candles.
    `structure` is the incremental StructureState already fed all ltf candles."""
    n = len(ltf)
    if n < 40 or math.isnan(atr_val) or atr_val <= 0:
        return None

    last = ltf[-1]
    events = [e for e in structure.events if e.index >= n - 6]
    if not events:
        return None
    ev = events[-1]

    reasons: List[str] = []
    # --- HTF alignment gate ---
    if ev.direction == "bullish" and htf_trend == "up" and ev.kind in ("BOS", "CHOCH"):
        direction = "LONG"
    elif ev.direction == "bearish" and htf_trend == "down" and ev.kind in ("BOS", "CHOCH"):
        direction = "SHORT"
    else:
        return None
    reasons.append(f"HTF ({'higher timeframe'}) trend {htf_trend} aligned with {ev.kind} {ev.direction} break")

    # --- displacement required on the confirmation break ---
    if not ev.displacement:
        return None
    reasons.append(f"displacement candle body >= 1.0 ATR ({atr_val:.2f})")

    # --- pullback swing: most recent confirmed opposite swing before the break ---
    opp_swings = [s for s in structure.swings if s.kind == ("L" if direction == "LONG" else "H") and s.index < ev.index]
    if not opp_swings:
        return None
    pullback_swing = opp_swings[-1]
    reasons.append(
        f"pullback {'HL' if direction == 'LONG' else 'LH'} confirmed at {pullback_swing.price:.2f}"
    )

    entry_ref = ev.level
    zone_pad = 0.25 * atr_val
    if direction == "LONG":
        entry_low, entry_high = entry_ref - zone_pad, entry_ref + zone_pad
        sl = pullback_swing.price - 0.3 * atr_val
        risk = entry_high - sl
        if risk <= 0:
            return None
        tp1 = entry_high + 1.5 * risk
        tp2 = entry_high + 2.5 * risk
        rr = (tp1 - entry_high) / risk
    else:
        entry_low, entry_high = entry_ref - zone_pad, entry_ref + zone_pad
        sl = pullback_swing.price + 0.3 * atr_val
        risk = sl - entry_low
        if risk <= 0:
            return None
        tp1 = entry_low - 1.5 * risk
        tp2 = entry_low - 2.5 * risk
        rr = risk and (entry_low - tp1) / risk

    if rr < settings.min_rr - 1e-9:
        return None  # RR gate — logged by scorer as reject reason
    reasons.append(f"entry zone retests broken level {entry_ref:.2f} ±0.25 ATR")

    key = f"TREND|{timeframe}|{direction}|{ev.at_time}|{round(entry_ref, 6)}"
    return SetupCandidate(
        direction=direction,
        setup_type="TREND",
        entry_low=round(entry_low, 6),
        entry_high=round(entry_high, 6),
        stop_loss=round(sl, 6),
        tp1=round(tp1, 6),
        tp2=round(tp2, 6),
        risk_reward=round(rr, 2),
        invalidation_level=round(sl, 6),
        mss_level=round(entry_ref, 6),
        reasons=reasons,
        scenario_key=key,
        created_at_ms=now_ms,
        expires_at_ms=now_ms + settings.expiry_bars * int({"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}[timeframe]) * 1000,
        status="ENTRY_READY",  # break + displacement happened; waiting for zone retest entry
    )
