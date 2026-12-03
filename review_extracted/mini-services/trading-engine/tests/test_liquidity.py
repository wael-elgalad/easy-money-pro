"""Liquidity Engine regression tests — EQH/EQL clusters and sweep detection."""
from __future__ import annotations

from app.engines.liquidity import LiquidityState, analyze_liquidity
from tests.fixtures import candle, ranging, reversal_long_scenario


def test_equal_highs_cluster():
    cs = [
        candle(0, 100, 101, 99, 100),
        candle(1, 100, 103, 99, 102),
        candle(2, 102, 105, 101, 104),   # pivot high 105
        candle(3, 104, 104.5, 100, 101),
        candle(4, 101, 102, 99, 100),
        candle(5, 100, 103, 99.5, 102),
        candle(6, 102, 105.04, 101, 104),  # pivot high 105.04 → equal high
        candle(7, 104, 104, 100, 101),
        candle(8, 101, 101.5, 99, 100),
        candle(9, 100, 101, 99, 100),
    ]
    st = LiquidityState(tick_size=0.01)
    st.rebuild_static_levels(cs, 0)
    eqh = [l for l in st.levels if l.kind == "EQH"]
    assert eqh, "expected an EQH cluster from the two equal swing highs"
    assert abs(eqh[0].price - 105.04) < 0.001  # cluster level = max of pair


def test_sweep_buyside_and_sellside():
    cs = [
        candle(0, 100, 101, 99, 100),
        candle(1, 100, 103, 99, 102),
        candle(2, 102, 105, 101, 104),   # swing high 105 (buy-side liquidity)
        candle(3, 104, 104.5, 100, 101),
        candle(4, 101, 102, 99, 100),
        candle(5, 100, 101, 96, 97),     # swing low 96 (sell-side liquidity)
        candle(6, 97, 98, 95, 96),
        candle(7, 96, 97, 94.5, 96),
        candle(8, 96, 97, 95, 96),
        candle(9, 96, 96.5, 95, 96),
    ]
    st = LiquidityState(tick_size=0.01)
    st.rebuild_static_levels(cs, 0)
    # sweep the buy-side level at 105: wick 106, close 104 (back below)
    above = candle(10, 102, 106, 101.5, 104)
    st.detect_sweeps(cs + [above], 10)
    buyside = [s for s in st.sweeps if s.side == "buyside"]
    assert buyside and buyside[-1].level == 105 and buyside[-1].extreme == 106
    # sweep the sell-side level at 94.5-ish: wick 94, close 96.5 (back above)
    low_level = min(l.price for l in st.levels if l.side == "sell")
    below = candle(11, 96, 96.5, low_level - 0.5, 96.2)
    st.detect_sweeps(cs + [above, below], 11)
    sellside = [s for s in st.sweeps if s.side == "sellside"]
    assert sellside, "expected a sell-side sweep"
    assert sellside[-1].direction_hint == "bullish"


def test_prev_day_levels_from_intraday():
    cs = ranging(200)
    snap = analyze_liquidity(cs, tick_size=0.01)
    assert snap.prev_day_high is not None or len(snap.levels) > 0
    assert snap.levels, "levels ladder must be built from a long enough window"
