"""Liquidity Engine — where resting stops live and when they get swept.

Definitions:
  Equal Highs (EQH): two or more confirmed swing highs within
      eq_tol = max(3 * tick, 0.05% of price) of each other → cluster level = max.
  Equal Lows (EQL): mirror.
  Buy-side liquidity (BSL): resting stops ABOVE price at EQH, previous day high,
      session highs, prominent swing highs.
  Sell-side liquidity (SSL): mirror below price.
  Sweep of a buy-side level at bar t:  high[t] > level AND close[t] < level
      (the wick ran the stops, the body rejected — bearish implication).
  Sweep of a sell-side level at bar t: low[t] < level AND close[t] > level
      (bullish implication).
Sessions (UTC): Asia 00-07, London 07-12, New York 12-21.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import List, Optional, Sequence

from app.engines.indicators import atr_series, pivot_highs, pivot_lows
from app.schemas import Candle, Level, LiquiditySnapshot, SweepEvent

SESSIONS = {
    "asia": (0, 7),
    "london": (7, 12),
    "newyork": (12, 21),
}


def _session_of(ts_ms: int) -> Optional[str]:
    hour = datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).hour
    for name, (a, b) in SESSIONS.items():
        if a <= hour < b:
            return name
    return None


class LiquidityState:
    """Incremental liquidity tracker (backtest-safe: sweeps only detected on closed bars)."""

    def __init__(self, tick_size: float = 0.01):
        self.tick_size = tick_size
        self.levels: List[Level] = []
        self.sweeps: List[SweepEvent] = []
        self._swept_keys: set = set()
        self._highs: List[float] = []
        self._lows: List[float] = []

    def rebuild_static_levels(self, candles: Sequence[Candle], atr_val: float) -> None:
        """(Re)build the level ladder from confirmed pivots + prior day/session extremes."""
        self.levels = []
        price = candles[-1].c if candles else 0.0
        tol = max(3 * self.tick_size, price * 0.0005) if price else 0.0

        ph = pivot_highs(candles, 2, 2)[-14:]
        pl = pivot_lows(candles, 2, 2)[-14:]

        # equal highs clusters
        eqh: List[float] = []
        for a, b in zip(ph, ph[1:]):
            if abs(a.price - b.price) <= tol:
                lvl = max(a.price, b.price)
                eqh.append(lvl)
                self.levels.append(Level(price=lvl, kind="EQH", side="buy", strength=2.0,
                                         touched_at=candles[b.index].t))
        # equal lows clusters
        eql: List[float] = []
        for a, b in zip(pl, pl[1:]):
            if abs(a.price - b.price) <= tol:
                lvl = min(a.price, b.price)
                eql.append(lvl)
                self.levels.append(Level(price=lvl, kind="EQL", side="sell", strength=2.0,
                                         touched_at=candles[b.index].t))

        # prominent single swing extremes (highest high / lowest low of window)
        if ph:
            top = max(ph, key=lambda p: p.price)
            self.levels.append(Level(price=top.price, kind="SWING_HIGH", side="buy", strength=1.5,
                                     touched_at=candles[top.index].t))
        if pl:
            bot = min(pl, key=lambda p: p.price)
            self.levels.append(Level(price=bot.price, kind="SWING_LOW", side="sell", strength=1.5,
                                     touched_at=candles[bot.index].t))

        # previous day high/low + session extremes from intraday candles
        pdh = self._prev_day(candles, "high")
        pdl = self._prev_day(candles, "low")
        if pdh is not None:
            self.levels.append(Level(price=pdh, kind="PDH", side="buy", strength=2.5))
        if pdl is not None:
            self.levels.append(Level(price=pdl, kind="PDL", side="sell", strength=2.5))

        for sess, (a, b) in SESSIONS.items():
            hi, lo = self._session_extremes(candles, a, b)
            if hi is not None:
                self.levels.append(Level(price=hi, kind=f"SESSION_HIGH:{sess}", side="buy", strength=1.2))
            if lo is not None:
                self.levels.append(Level(price=lo, kind=f"SESSION_LOW:{sess}", side="sell", strength=1.2))

        self._eqh_cache = eqh
        self._eql_cache = eql

    def _prev_day(self, candles: Sequence[Candle], side: str) -> Optional[float]:
        if not candles:
            return None
        last_day = datetime.fromtimestamp(candles[-1].t / 1000, tz=timezone.utc).date()
        prev_vals = [
            (c.h if side == "high" else c.l)
            for c in candles
            if datetime.fromtimestamp(c.t / 1000, tz=timezone.utc).date() < last_day
        ]
        if not prev_vals:
            return None
        last_prev_day = max(
            datetime.fromtimestamp(c.t / 1000, tz=timezone.utc).date()
            for c in candles
            if datetime.fromtimestamp(c.t / 1000, tz=timezone.utc).date() < last_day
        )
        vals = [
            (c.h if side == "high" else c.l)
            for c in candles
            if datetime.fromtimestamp(c.t / 1000, tz=timezone.utc).date() == last_prev_day
        ]
        return max(vals) if vals else None

    def _session_extremes(self, candles: Sequence[Candle], hour_a: int, hour_b: int):
        hi = lo = None
        for c in candles:
            hour = datetime.fromtimestamp(c.t / 1000, tz=timezone.utc).hour
            if hour_a <= hour < hour_b:
                hi = c.h if hi is None else max(hi, c.h)
                lo = c.l if lo is None else min(lo, c.l)
        return hi, lo

    def detect_sweeps(self, candles: Sequence[Candle], t: int) -> None:
        c = candles[t]
        for lvl in self.levels:
            key = (round(lvl.price, 6), lvl.side, c.t)
            if key in self._swept_keys:
                continue
            if lvl.side == "buy" and c.h > lvl.price and c.c < lvl.price:
                self.sweeps.append(
                    SweepEvent(level=lvl.price, side="buyside", level_kind=lvl.kind, index=t,
                               at_time=c.t, extreme=c.h, direction_hint="bearish")
                )
                self._swept_keys.add(key)
            elif lvl.side == "sell" and c.l < lvl.price and c.c > lvl.price:
                self.sweeps.append(
                    SweepEvent(level=lvl.price, side="sellside", level_kind=lvl.kind, index=t,
                               at_time=c.t, extreme=c.l, direction_hint="bullish")
                )
                self._swept_keys.add(key)


def analyze_liquidity(candles: Sequence[Candle], tick_size: float = 0.01) -> LiquiditySnapshot:
    if len(candles) < 20:
        return LiquiditySnapshot()
    state = LiquidityState(tick_size)
    state.rebuild_static_levels(candles, 0)
    start = max(0, len(candles) - 120)  # sweep scan window
    for t in range(start, len(candles)):
        state.detect_sweeps(candles, t)
    return LiquiditySnapshot(
        levels=state.levels,
        sweeps=state.sweeps[-8:],
        equal_highs=getattr(state, "_eqh_cache", []),
        equal_lows=getattr(state, "_eql_cache", []),
        prev_day_high=next((l.price for l in state.levels if l.kind == "PDH"), None),
        prev_day_low=next((l.price for l in state.levels if l.kind == "PDL"), None),
        session_highs={l.kind.split(":")[1]: l.price for l in state.levels if l.kind.startswith("SESSION_HIGH")},
        session_lows={l.kind.split(":")[1]: l.price for l in state.levels if l.kind.startswith("SESSION_LOW")},
    )
