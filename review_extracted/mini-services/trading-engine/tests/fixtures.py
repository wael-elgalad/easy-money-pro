"""Deterministic synthetic candle builders for tests (tests only — the live
app never uses synthetic data)."""
from __future__ import annotations

import math
from typing import List

from app.schemas import Candle

T0 = 1_700_000_000_000  # fixed epoch base (ms)
TF_MS = 900_000  # 15m


def candle(i: int, o: float, h: float, l: float, c: float, v: float = 100.0) -> Candle:
    assert h >= max(o, c) - 1e-9, f"high < body at {i}"
    assert l <= min(o, c) + 1e-9, f"low > body at {i}"
    return Candle(t=T0 + i * TF_MS, o=o, h=h, l=l, c=c, v=v, closed=True)


def trending(n: int = 300, start: float = 2000.0, drift: float = 0.6,
             noise_amp: float = 4.0) -> List[Candle]:
    """Smooth uptrend with sinus noise — produces BOS events and HH/HL swings."""
    out: List[Candle] = []
    px = start
    for i in range(n):
        noise = noise_amp * math.sin(i / 7.0) + noise_amp * 0.4 * math.sin(i / 2.5)
        o = px
        c = px + drift + noise * 0.3
        h = max(o, c) + abs(noise) * 0.5 + 1.0
        l = min(o, c) - abs(noise) * 0.5 - 1.0
        out.append(candle(i, o, h, l, c))
        px = c
    return out


def ranging(n: int = 200, mid: float = 2000.0, amp: float = 25.0) -> List[Candle]:
    """Choppy oscillating range — creates EQH/EQL structure with low ADX."""
    out: List[Candle] = []
    for i in range(n):
        c = (mid
             + amp * 0.6 * math.sin(i / 9.0)
             + amp * 0.4 * math.sin(i / 2.7)
             + amp * 0.15 * math.sin(i * 1.7))
        o = (mid
             + amp * 0.6 * math.sin((i - 1) / 9.0)
             + amp * 0.4 * math.sin((i - 1) / 2.7)
             + amp * 0.15 * math.sin((i - 1) * 1.7))
        h = max(o, c) + 3.0
        l = min(o, c) - 3.0
        out.append(candle(i, o, h, l, c))
    return out


def reversal_long_scenario() -> List[Candle]:
    """Hand-crafted 15m series with EXPLICIT absolute prices walking the full
    10-step reversal sequence:
      rise → EQH tops (~2105/2104.5) → descent → swing low 2049.5 (sell-side)
      → SWEEP candle (low 2040, close 2056 = reclaim) → displacement MSS above
      the 2074 minor swing high → deep retest into the 2049.5 zone with a
      bullish rejection candle.
    """
    cs: List[Candle] = []
    i = 0

    def add(o, h, l, c):
        nonlocal i
        cs.append(candle(i, o, h, l, c))
        i += 1

    # 0-24: calm base rising 2000 → 2025
    for k in range(25):
        o = 2000.0 + k * 1.0
        add(o, o + 4.0, o - 3.0, o + 1.2)
    # 25-38: rise to ~2102
    px = 2025.0
    while px < 2098:
        add(px, px + 7.0, px - 2.5, px + 5.5)
        px += 5.5
    # 39-45: EQH double top ~2105 / 2104.5 then rejection
    add(2102.0, 2105.0, 2100.0, 2104.0)     # 39 local top
    add(2104.0, 2105.2, 2099.0, 2100.5)     # 40
    add(2100.5, 2101.5, 2094.0, 2095.0)     # 41
    add(2095.0, 2099.0, 2092.0, 2097.5)     # 42 bounce
    add(2097.5, 2104.5, 2096.0, 2102.5)     # 43 second top (equal high)
    add(2102.5, 2103.0, 2097.0, 2098.5)     # 44
    add(2098.5, 2099.0, 2092.0, 2093.0)     # 45
    # 46-52: descent to ~2067 with a minor swing high at 51 (2074)
    add(2093.0, 2094.0, 2085.0, 2086.0)     # 46
    add(2086.0, 2087.0, 2077.0, 2078.0)     # 47
    add(2078.0, 2080.0, 2070.0, 2071.0)     # 48
    add(2071.0, 2073.0, 2066.0, 2067.0)     # 49
    add(2067.0, 2071.0, 2064.0, 2070.0)     # 50 bounce
    add(2070.0, 2074.0, 2068.0, 2073.0)     # 51 minor swing high 2074
    add(2073.0, 2073.5, 2066.0, 2067.0)     # 52 down
    # 53-58: approach the 2050 area, pivot low at 55 (2049.5)
    add(2067.0, 2068.0, 2060.0, 2061.0)     # 53
    add(2061.0, 2062.0, 2053.0, 2054.5)     # 54
    add(2054.5, 2056.0, 2049.5, 2051.0)     # 55 first low touch 2049.5
    add(2051.0, 2054.0, 2049.8, 2052.5)     # 56
    add(2052.5, 2055.5, 2051.0, 2054.0)     # 57 pivot low 55 confirmed here
    add(2054.0, 2056.0, 2050.5, 2053.0)     # 58
    # 59: THE SWEEP — wick 2040 below the 2049.5 level, close 2056 (reclaim)
    add(2053.0, 2057.0, 2040.0, 2056.0)
    # 60-61: pause
    add(2056.0, 2058.0, 2053.0, 2057.0)     # 60
    add(2057.0, 2059.0, 2055.0, 2058.5)     # 61 (pivot low 59 confirmed here)
    # 62: DISPLACEMENT MSS — body 26.5, closes above the 2074 minor swing high
    add(2058.5, 2086.0, 2057.0, 2085.0)
    # 63-65: continuation then stall
    add(2085.0, 2088.0, 2082.0, 2086.0)     # 63
    add(2086.0, 2087.0, 2080.0, 2081.0)     # 64
    add(2081.0, 2083.0, 2077.0, 2078.0)     # 65
    # 66: RETEST — deep pullback into the 2049.5 zone, bullish rejection close
    add(2078.0, 2079.0, 2050.0, 2062.0)
    # 67: follow-through
    add(2062.0, 2066.0, 2059.0, 2065.0)
    return cs
