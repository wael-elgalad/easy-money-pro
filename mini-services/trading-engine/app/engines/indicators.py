"""Pure-python technical primitives (no lookahead: every function only uses
values at or before each index it outputs).

Definitions (Wilder's originals):
  TR        = max(h-l, |h-prev_c|, |l-prev_c|)
  ATR       = Wilder RMA of TR (period 14)
  +DM       = max(h[i]-h[i-1], 0)  if > max(l[i-1]-l[i], 0) else 0
  -DM       = max(l[i-1]-l[i], 0)  if > max(h[i]-h[i-1], 0) else 0
  DI+/DI-   = 100 * RMA(DM) / ATR
  DX        = 100 * |DI+ - DI-| / (DI+ + DI-)
  ADX       = Wilder RMA of DX
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional, Sequence

from app.schemas import Candle


def wilder_smooth(values: Sequence[float], period: int) -> List[float]:
    """Wilder's smoothing (RMA): first non-null = SMA(period), then
    rma[i] = (rma[i-1]*(period-1) + x) / period. Output aligned with input,
    None until enough data."""
    out: List[Optional[float]] = [None] * len(values)
    if len(values) < period:
        return [float("nan")] * len(values)
    acc = sum(values[:period])
    out[period - 1] = acc / period
    for i in range(period, len(values)):
        acc = out[i - 1] * (period - 1) + values[i]
        out[i] = acc / period
    return [float("nan") if v is None else v for v in out]


def true_ranges(candles: Sequence[Candle]) -> List[float]:
    trs = []
    prev_c: Optional[float] = None
    for c in candles:
        if prev_c is None:
            trs.append(c.h - c.l)
        else:
            trs.append(max(c.h - c.l, abs(c.h - prev_c), abs(c.l - prev_c)))
        prev_c = c.c
    return trs


def atr_series(candles: Sequence[Candle], period: int = 14) -> List[float]:
    return wilder_smooth(true_ranges(candles), period)


def atr(candles: Sequence[Candle], period: int = 14) -> float:
    s = atr_series(candles, period)
    return s[-1] if s and not math.isnan(s[-1]) else 0.0


def adx_series(candles: Sequence[Candle], period: int = 14) -> tuple:
    """Returns (+DI, -DI, ADX) series aligned with candles (nan where undefined)."""
    n = len(candles)
    plus_dm: List[float] = [0.0] * n
    minus_dm: List[float] = [0.0] * n
    for i in range(1, n):
        up = candles[i].h - candles[i - 1].h
        dn = candles[i - 1].l - candles[i].l
        plus_dm[i] = up if up > dn and up > 0 else 0.0
        minus_dm[i] = dn if dn > up and dn > 0 else 0.0
    trs = true_ranges(candles)
    tr_s = wilder_smooth(trs, period)
    p_s = wilder_smooth(plus_dm, period)
    m_s = wilder_smooth(minus_dm, period)
    di_p = [nan_safe(p / t) * 100 if t else float("nan") for p, t in zip(p_s, tr_s)]
    di_m = [nan_safe(m / t) * 100 if t else float("nan") for m, t in zip(m_s, tr_s)]
    dx = [
        nan_safe(abs(p - m) / (p + m)) * 100 if (p + m) else float("nan")
        for p, m in zip(di_p, di_m)
    ]
    # ADX = Wilder smooth of DX over period, starting from first defined DX
    first_dx = next((i for i, v in enumerate(dx) if not math.isnan(v)), n)
    adx = [float("nan")] * n
    if n >= first_dx + 2 * period - 1:
        window = dx[first_dx : first_dx + period]
        prev = sum(window) / period
        adx[first_dx + period - 1] = prev
        for i in range(first_dx + period, n):
            if math.isnan(dx[i]):
                adx[i] = prev
                continue
            prev = (prev * (period - 1) + dx[i]) / period
            adx[i] = prev
    return di_p, di_m, adx


def nan_safe(x: float) -> float:
    return x if x == x else 0.0  # NaN guard


def ema_series(values: Sequence[float], period: int) -> List[float]:
    out = [float("nan")] * len(values)
    if len(values) < period:
        return out
    k = 2 / (period + 1)
    e = sum(values[:period]) / period
    out[period - 1] = e
    for i in range(period, len(values)):
        e = values[i] * k + e * (1 - k)
        out[i] = e
    return out


def percentile_rank(values: Sequence[float], value: float) -> float:
    vals = [v for v in values if v == v]
    if not vals:
        return 50.0
    below = sum(1 for v in vals if v <= value)
    return below / len(vals) * 100


@dataclass
class Pivot:
    index: int      # index of the extreme candle in the source array
    price: float
    kind: str       # "H" | "L"
    confirmed_at: int  # index where the pivot became KNOWN (index + right bars)


def pivot_highs(candles: Sequence[Candle], left: int = 2, right: int = 2) -> List[Pivot]:
    """A pivot high at i is strictly greater than all highs in [i-left, i-1] and
    [i+1, i+right]. It is only KNOWN at index i+right (no repainting)."""
    out: List[Pivot] = []
    for i in range(left, len(candles) - right):
        h = candles[i].h
        if all(h > candles[j].h for j in range(i - left, i)) and all(
            h > candles[j].h for j in range(i + 1, i + right + 1)
        ):
            out.append(Pivot(index=i, price=h, kind="H", confirmed_at=i + right))
    return out


def pivot_lows(candles: Sequence[Candle], left: int = 2, right: int = 2) -> List[Pivot]:
    out: List[Pivot] = []
    for i in range(left, len(candles) - right):
        l = candles[i].l
        if all(l < candles[j].l for j in range(i - left, i)) and all(
            l < candles[j].l for j in range(i + 1, i + right + 1)
        ):
            out.append(Pivot(index=i, price=l, kind="L", confirmed_at=i + right))
    return out


def percentile(values: Sequence[float], p: float) -> float:
    vals = sorted(v for v in values if v == v)
    if not vals:
        return 0.0
    k = (len(vals) - 1) * p / 100
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return vals[int(k)]
    return vals[f] * (c - k) + vals[c] * (k - f)
