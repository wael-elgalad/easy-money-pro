"""Market Structure Engine — swing detection, HH/HL/LH/LL, BOS, CHoCH, MSS.

Mathematical definitions (all evaluated on CLOSED candles only):

  Pivot high (left=2, right=2): high[i] strictly greater than the 2 highs on
      each side. KNOWN only at index i+2 → swings never repaint.
  HH / HL / LH / LL: consecutive same-kind pivots compared by price.
      tolerance = 0 → strict comparison.
  Break of a level: close[t] beyond the level (wick-only touches do NOT break).
  BOS  : break in the SAME direction as the current internal trend.
  CHoCH: FIRST break AGAINST the current trend (trend flips on CHoCH).
  MSS  : a CHoCH/BOS whose break candle shows displacement —
         body >= DISPLACEMENT_BODY_ATR * ATR  AND  close beyond level by
         >= MSS_CLOSE_ATR * ATR. MSS = structure shift backed by force.
"""
from __future__ import annotations

import math
from typing import List, Optional, Sequence

from app.engines.indicators import atr_series, pivot_highs, pivot_lows
from app.schemas import Candle, StructureEvent, StructureSnapshot, SwingPoint

DISPLACEMENT_BODY_ATR = 1.0   # candle body >= 1.0 ATR counts as displacement
MSS_CLOSE_ATR = 0.10          # close must clear the level by >= 0.1 ATR for MSS


class StructureState:
    """Incremental structure tracker — feed candles one by one (backtest-safe).

    Lookahead guard: a pivot at index i is only registered at bar t = i+right,
    when its right-side window has fully closed. process(candles, t) NEVER
    touches candles[t+1:]."""

    def __init__(self, left: int = 2, right: int = 2):
        self.left = left
        self.right = right
        self.swings: List[SwingPoint] = []
        self.events: List[StructureEvent] = []
        self.trend: str = "range"
        self.last_swing_high: Optional[float] = None
        self.last_swing_low: Optional[float] = None
        self._last_labeled_high: Optional[float] = None
        self._last_labeled_low: Optional[float] = None
        self._pivot_cursor: int = 0  # next index whose pivot window may be complete

    def _confirm_pivots(self, candles: Sequence[Candle], t: int) -> None:
        """Register pivots whose full window [i-left, i+right] ends at t."""
        end = t - self.right + 1  # exclusive bound
        for i in range(max(self.left, self._pivot_cursor), max(self.left, end)):
            h, l = candles[i].h, candles[i].l
            if (
                all(h > candles[j].h for j in range(i - self.left, i))
                and all(h > candles[j].h for j in range(i + 1, i + self.right + 1))
            ):
                label = None
                if self._last_labeled_high is not None:
                    label = "HH" if h > self._last_labeled_high else "LH"
                self._last_labeled_high = h
                self.last_swing_high = h
                self.swings.append(SwingPoint(index=i, price=h, kind="H", label=label, at_time=candles[i].t))
            if (
                all(l < candles[j].l for j in range(i - self.left, i))
                and all(l < candles[j].l for j in range(i + 1, i + self.right + 1))
            ):
                label = None
                if self._last_labeled_low is not None:
                    label = "HL" if l > self._last_labeled_low else "LL"
                self._last_labeled_low = l
                self.last_swing_low = l
                self.swings.append(SwingPoint(index=i, price=l, kind="L", label=label, at_time=candles[i].t))
        self._pivot_cursor = max(self._pivot_cursor, end)

    def process(self, candles: Sequence[Candle], t: int, atr_val: float) -> None:
        """Process candle index t (must be called in order 0..n-1)."""
        c = candles[t]
        self._confirm_pivots(candles, t)

        # --- structure breaks (close-based) ---
        if self.last_swing_high is not None and c.c > self.last_swing_high:
            body = abs(c.c - c.o)
            displacement = atr_val > 0 and body >= DISPLACEMENT_BODY_ATR * atr_val
            strong = displacement and (c.c - self.last_swing_high) >= MSS_CLOSE_ATR * atr_val
            kind = "CHOCH" if self.trend == "down" else "BOS"
            self.events.append(
                StructureEvent(
                    index=t, kind=kind, direction="bullish", level=self.last_swing_high,
                    is_mss=strong, displacement=displacement, at_time=c.t,
                )
            )
            if self.trend == "down":
                self.trend = "up" if strong else "range"
            elif self.trend == "range" and strong:
                self.trend = "up"
            self.last_swing_high = None  # consumed until the next confirmed pivot high
        elif self.last_swing_low is not None and c.c < self.last_swing_low:
            body = abs(c.c - c.o)
            displacement = atr_val > 0 and body >= DISPLACEMENT_BODY_ATR * atr_val
            strong = displacement and (self.last_swing_low - c.c) >= MSS_CLOSE_ATR * atr_val
            kind = "CHOCH" if self.trend == "up" else "BOS"
            self.events.append(
                StructureEvent(
                    index=t, kind=kind, direction="bearish", level=self.last_swing_low,
                    is_mss=strong, displacement=displacement, at_time=c.t,
                )
            )
            if self.trend == "up":
                self.trend = "down" if strong else "range"
            elif self.trend == "range" and strong:
                self.trend = "down"
            self.last_swing_low = None


def analyze_structure(candles: Sequence[Candle], atr_period: int = 14) -> StructureSnapshot:
    """Batch analysis: incremental replay so swings only use confirmed info."""
    state = StructureState()
    a_s = atr_series(candles, atr_period)
    for t in range(len(candles)):
        atr_val = a_s[t] if not math.isnan(a_s[t]) else 0.0
        state.process(candles, t, atr_val)
    events = state.events[-12:]
    recent = state.swings[-10:]
    return StructureSnapshot(
        trend=state.trend,
        swings=recent,
        events=events,
        last_swing_high=state.last_swing_high,
        last_swing_low=state.last_swing_low,
    )
