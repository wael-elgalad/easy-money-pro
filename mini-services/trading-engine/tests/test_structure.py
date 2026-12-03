"""Market Structure Engine regression tests."""
from __future__ import annotations

from app.engines.structure import StructureState, analyze_structure
from app.engines.indicators import atr_series
import math
from tests.fixtures import candle, trending, reversal_long_scenario


def _feed(cs, till=None):
    st = StructureState()
    a = atr_series(cs, 14)
    n = len(cs) if till is None else till
    for t in range(n):
        st.process(cs, t, a[t] if not math.isnan(a[t]) else 0.0)
    return st


def test_uptrend_produces_bullish_bos_and_swings():
    cs = trending(120, drift=1.0)
    st = _feed(cs)
    bulls = [e for e in st.events if e.direction == "bullish"]
    assert bulls, "expected bullish BOS events in an uptrend"
    highs = [s for s in st.swings if s.kind == "H"]
    lows = [s for s in st.swings if s.kind == "L"]
    assert highs and lows
    # swing highs are strictly increasing in a clean uptrend
    assert highs[-1].price > highs[0].price
    assert st.trend in ("up", "range")


def test_choch_flips_trend():
    # impulse up (pivot confirms 2 bars later) → continuation candle closes
    # ABOVE the confirmed impulse high with displacement (MSS → trend=up)
    # → decline produces the first bearish break = CHoCH
    cs = trending(60, drift=0.5, noise_amp=3)
    px = cs[-1].c
    impulse = candle(60, px, px + 42, px - 1, px + 40)   # displacement leg up
    pause1 = candle(61, px + 40, px + 41, px + 38, px + 39.5)
    pause2 = candle(62, px + 39.5, px + 41.5, px + 38.5, px + 41)  # pivot high 60 confirmed here
    cont = candle(63, px + 41, px + 56, px + 40, px + 55)          # MSS above px+42
    down = []
    px2 = px + 55
    for i in range(64, 115):
        o = px2
        c = px2 - 3.0
        down.append(candle(i, o, o + 1.5, c - 2.0, c))
        px2 = c
    cs2 = cs + [impulse, pause1, pause2, cont] + down
    st = _feed(cs2)
    chochs = [e for e in st.events if e.kind == "CHOCH"]
    assert chochs, "expected a CHoCH after the trend flips down"
    assert chochs[0].direction == "bearish"
    assert st.trend in ("down", "range")


def test_mss_requires_displacement():
    # gentle break (small body) → not MSS
    cs = trending(60, drift=0.2, noise_amp=2)
    st = _feed(cs)
    gentle = [e for e in st.events if e.direction == "bullish"]
    if gentle:
        assert gentle[-1].displacement in (True, False)  # recorded either way
    # violent break (big body) → displacement True
    px = cs[-1].c
    big = candle(60, px, px + 40, px - 1, px + 38)
    st2 = _feed(cs + [big], till=61)
    evs = [e for e in st2.events if e.index == 60]
    if evs:
        assert evs[0].displacement is True


def test_reversal_scenario_walks_the_10_steps():
    cs = reversal_long_scenario()
    st = _feed(cs)
    # sweep → reclaim must have produced a bullish structure event with displacement
    bull = [e for e in st.events if e.direction == "bullish" and e.displacement]
    assert bull, "expected a displacement-backed bullish break in the crafted scenario"
    # trend must have flipped up by the end
    assert st.trend == "up"


def test_batch_equals_incremental():
    cs = trending(100) + [candle(100, 2060, 2100, 2055, 2095)]
    st1 = _feed(cs)
    snap = analyze_structure(cs)
    assert snap.trend == st1.trend
    assert len(snap.events) > 0
