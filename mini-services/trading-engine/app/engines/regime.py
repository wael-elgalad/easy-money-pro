"""Market Regime Engine.

Multi-measure regime detection (never a single indicator):
  - ADX (trend strength) + DI dominance (trend direction)
  - ATR% (volatility) ranked against its own last-100-bar distribution
Labels: TRENDING | RANGING | HIGH_VOLATILITY | LOW_VOLATILITY | TRANSITION.
"""
from __future__ import annotations

import math
from typing import List, Sequence

from app.engines.indicators import adx_series, atr_series, percentile, percentile_rank
from app.schemas import Candle, RegimeSnapshot

ATR_LOOKBACK = 100


def analyze_regime(candles: Sequence[Candle], atr_period: int = 14, adx_period: int = 14) -> RegimeSnapshot:
    notes: List[str] = []
    if len(candles) < adx_period * 2 + 5:
        a = atr_series(candles, atr_period)
        last_atr = a[-1] if a and not math.isnan(a[-1]) else 0.0
        return RegimeSnapshot(
            regime="TRANSITION", adx=0.0, plus_di=0.0, minus_di=0.0, atr=last_atr,
            atr_pct=(last_atr / candles[-1].c * 100) if candles and last_atr else 0.0,
            atr_percentile=50.0, trend_direction="none",
            notes=["insufficient history for full regime — treating as transition"],
        )

    di_p, di_m, adx_s = adx_series(candles, adx_period)
    a_s = atr_series(candles, atr_period)

    adx = adx_s[-1]
    p_di, m_di = di_p[-1], di_m[-1]
    last_atr = a_s[-1] if not math.isnan(a_s[-1]) else 0.0
    price = candles[-1].c
    atr_pct = (last_atr / price * 100) if price else 0.0

    # volatility percentile of ATR values over the lookback
    hist = [v for v in a_s[-ATR_LOOKBACK:] if not math.isnan(v)]
    atr_percentile = percentile_rank(hist, last_atr) if hist else 50.0

    if math.isnan(adx):
        adx = 0.0
    if math.isnan(p_di):
        p_di = 0.0
    if math.isnan(m_di):
        m_di = 0.0

    di_dir = "up" if p_di > m_di else ("down" if m_di > p_di else "none")

    # --- classification (priority ordered) ---
    if atr_percentile >= 90:
        regime = "HIGH_VOLATILITY"
        notes.append(f"ATR percentile {atr_percentile:.0f} >= 90 — volatility spike")
    elif atr_percentile <= 10 and adx < 25:
        regime = "LOW_VOLATILITY"
        notes.append(f"ATR percentile {atr_percentile:.0f} <= 10 with ADX {adx:.1f} < 25 — compression")
    elif adx >= 25:
        regime = "TRENDING"
        notes.append(f"ADX {adx:.1f} >= 25 with {di_dir} DI dominance")
    elif adx < 20:
        regime = "RANGING"
        notes.append(f"ADX {adx:.1f} < 20 — no directional edge")
    else:
        regime = "TRANSITION"
        notes.append(f"ADX {adx:.1f} in 20-25 band — regime possibly turning")

    if regime == "TRENDING":
        notes.append("trend strategies favoured; reversal setups need extra confirmation")
    if regime == "RANGING":
        notes.append("favour liquidity-sweep reversals at range extremes")

    return RegimeSnapshot(
        regime=regime,
        adx=round(adx, 2),
        plus_di=round(p_di, 2),
        minus_di=round(m_di, 2),
        atr=last_atr,
        atr_pct=round(atr_pct, 3),
        atr_percentile=round(atr_percentile, 1),
        trend_direction=di_dir,
        notes=notes,
    )


def percentile_of(values: List[float], p: float) -> float:
    return percentile(values, p)
