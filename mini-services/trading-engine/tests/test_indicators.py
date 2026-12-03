"""Indicator math tests — values checked against hand-computed references."""
from __future__ import annotations

import math

import pytest

from app.engines.indicators import adx_series, atr_series, ema_series, pivot_highs, pivot_lows, percentile_rank, wilder_smooth
from tests.fixtures import candle, ranging, trending


def test_wilder_smooth_sma_seed():
    vals = [1.0] * 5 + [2.0]
    out = wilder_smooth(vals, 5)
    assert out[4] == pytest.approx(1.0)
    assert out[5] == pytest.approx(1.2)  # (1*4 + 2)/5


def test_atr_constant_range():
    cs = [candle(i, 100, 110, 90, 105) for i in range(30)]
    s = atr_series(cs, 14)
    assert s[-1] == pytest.approx(20.0, rel=1e-9)


def test_adx_strong_trend_is_high():
    cs = trending(200, drift=1.2)
    _, _, adx = adx_series(cs, 14)
    assert not math.isnan(adx[-1])
    assert adx[-1] > 25, f"expected trending ADX, got {adx[-1]:.1f}"


def test_adx_range_is_low():
    cs = ranging(200)
    _, _, adx = adx_series(cs, 14)
    assert adx[-1] < 25, f"expected range ADX, got {adx[-1]:.1f}"


def test_ema_seed_and_recursion():
    vals = list(range(1, 21))  # vals[i] = i+1 → vals[10] = 11
    out = ema_series(vals, 10)
    assert out[9] == pytest.approx(5.5)
    assert out[10] == pytest.approx(11 * 2 / 11 + 5.5 * 9 / 11)


def test_pivots_no_lookahead_confirmed():
    """A pivot at index i must only appear once bars up to i+2 are given."""
    cs = [
        candle(0, 100, 101, 99, 100),
        candle(1, 100, 102, 99, 101),
        candle(2, 101, 105, 100, 104),  # pivot high candidate at i=2
        candle(3, 104, 104, 100, 101),
        candle(4, 101, 102, 99, 100),
    ]
    assert pivot_highs(cs[:3]) == []          # right window incomplete
    assert pivot_highs(cs[:4]) == []          # still incomplete (i+2=4 not given)
    ph = pivot_highs(cs[:5])
    assert len(ph) == 1 and ph[0].index == 2 and ph[0].price == 105


def test_percentile_rank_bounds():
    assert percentile_rank([1, 2, 3, 4, 5], 3) == pytest.approx(60.0)
    assert percentile_rank([1, 2, 3], 100) == 100.0
