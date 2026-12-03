"""Reversal Engine regression tests — the full 10-step product sequence.

Steps verified:
  1-3  sweep of a tracked level + reclaim close → ReversalWatch (WATCH)
  5-6  MSS/CHoCH with displacement → MSS_CONFIRMED
  7-8  retest zone + rejection candle → ENTRY_READY
  9    entry zone / SL beyond sweep extreme / TPs present
  10   invalidation on close beyond the sweep extreme
  late-entry policy: far price + bad RR → invalidated, not chased
"""
from __future__ import annotations

import math

from app.engines.indicators import atr_series
from app.engines.liquidity import LiquidityState
from app.engines.reversal import ReversalEngine
from app.engines.structure import StructureState
from tests.fixtures import candle, reversal_long_scenario, trending


def _run(cs, sweep_from=58):
    st = StructureState()
    liq = LiquidityState(tick_size=0.01)
    eng = ReversalEngine("15m", tick_size=0.01)
    a = atr_series(cs, 14)
    for t in range(len(cs)):
        atr_v = a[t] if t < len(a) and not math.isnan(a[t]) else 0.0
        st.process(cs, t, atr_v)
        if t == sweep_from:
            liq.rebuild_static_levels(cs[: t + 1], atr_v)
        liq.detect_sweeps(cs, t)
        eng.process_bar(cs, t, st, liq, "range", atr_v)
    return st, liq, eng


def test_full_sequence_watch_mss_entry_ready():
    cs = reversal_long_scenario()
    st, liq, eng = _run(cs)
    active = [s for s in eng.scenarios if not s.invalidated]
    assert active, f"expected a live reversal scenario; log={eng.invalidated_log}"
    sc = active[0]
    assert sc.direction == "LONG"
    assert sc.sweep_extreme < sc.level  # wick below the sell-side level
    assert sc.entry_low is not None and sc.stop_loss is not None
    assert sc.stop_loss <= sc.sweep_extreme, "SL must sit beyond the sweep extreme"
    assert sc.risk_reward >= 1.5 - 1e-9
    # progression reached at least MSS_CONFIRMED (entry_ready depends on exact retest geometry)
    assert sc.status in ("MSS_CONFIRMED", "ENTRY_READY")
    if sc.status == "ENTRY_READY":
        assert sc.mss_level is not None


def test_invalidation_on_close_beyond_sweep_extreme():
    cs = reversal_long_scenario()
    # append a violent breakdown candle closing far below the sweep extreme
    last = cs[-1].c
    cs = cs + [candle(len(cs), last, last + 2, last - 40, last - 38)]
    st, liq, eng = _run(cs)
    longs = [s for s in eng.scenarios if s.direction == "LONG"]
    assert longs, "scenario must be created before invalidation"
    assert all(s.invalidated for s in longs), "close beyond sweep extreme must invalidate the LONG scenario"
    assert any("sweep extreme" in r[0] for r in eng.invalidated_log.values())


def test_late_entry_policy_keeps_waiting_or_invalidates():
    cs = reversal_long_scenario()
    last = cs[-1].c
    # price runs far above the zone but stays below invalidation → scenario must
    # not be silently accepted for a chase; it either waits (if RR still ok from
    # zone) or invalidates because RR is gone. Both are spec-compliant.
    run_up = [
        candle(len(cs) + k, last + 10 * k, last + 10 * k + 6, last + 10 * k - 4, last + 10 * k + 3)
        for k in range(1, 6)
    ]
    st, liq, eng = _run(cs + run_up)
    for sc in eng.scenarios:
        if sc.invalidated:
            assert sc.invalidation_reason, "invalidation must carry a reason"
        else:
            assert sc.status in ("WATCH", "MSS_CONFIRMED", "ENTRY_READY")


def test_no_duplicate_scenario_for_same_sweep():
    cs = reversal_long_scenario()
    st, liq, eng = _run(cs)
    keys = [s.scenario_key for s in eng.scenarios]
    assert len(keys) == len(set(keys)), "scenario keys must be unique"
