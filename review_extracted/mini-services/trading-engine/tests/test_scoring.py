"""Signal Scoring tests — weights sum, gates, acceptance rules."""
from __future__ import annotations

import math
from datetime import datetime, timezone, timedelta

from app.engines.indicators import atr_series
from app.engines.liquidity import LiquidityState
from app.engines.regime import analyze_regime
from app.engines.reversal import ReversalEngine
from app.engines.scoring import score_candidate
from app.engines.structure import StructureState
from app.schemas import SetupCandidate
from tests.fixtures import trending, reversal_long_scenario

T = 1_700_000_000_000


def _mk_candidate(status="ENTRY_READY", sweep=2050.0, mss=2065.0, direction="LONG",
                  setup_type="REVERSAL", entry=(2048.0, 2052.0), sl=2036.0,
                  tp1=2076.0, tp2=2088.0):
    rr = ((tp1 - entry[1]) / (entry[1] - sl)) if direction == "LONG" else ((entry[0] - tp1) / (sl - entry[0]))
    return SetupCandidate(
        direction=direction, setup_type=setup_type, entry_low=entry[0], entry_high=entry[1],
        stop_loss=sl, tp1=tp1, tp2=tp2, risk_reward=round(rr, 2), invalidation_level=sl,
        sweep_level=sweep if setup_type == "REVERSAL" else None, mss_level=mss,
        reasons=["test"], scenario_key="TEST|1", created_at_ms=T, expires_at_ms=T + 3_600_000,
        status=status,
    )


def _context():
    ltf = trending(150, drift=0.5)
    htf = trending(60, drift=1.0)
    regime = analyze_regime(ltf)
    st = StructureState()
    a = atr_series(ltf, 14)
    for t in range(len(ltf)):
        st.process(ltf, t, a[t] if t < len(a) and not math.isnan(a[t]) else 0.0)
    snap = type("Snap", (), {})  # not needed; scoring takes real snapshots
    from app.schemas import StructureSnapshot, LiquiditySnapshot
    snap = StructureSnapshot(trend=st.trend, swings=st.swings[-10:], events=st.events[-12:],
                             last_swing_high=st.last_swing_high, last_swing_low=st.last_swing_low)
    liq = LiquidityState(tick_size=0.01)
    liq.rebuild_static_levels(ltf, 0)
    lsnap = LiquiditySnapshot(levels=liq.levels, sweeps=liq.sweeps[-8:])
    return ltf, htf, regime, snap, lsnap


def test_weights_sum_to_100():
    from app.config import settings
    assert sum(settings.score_weights.values()) == 100


def test_accepted_candidate_scores_and_gates():
    ltf, htf, regime, snap, lsnap = _context()
    cand = _mk_candidate()
    score = score_candidate(cand, ltf, htf, "up", regime, snap, lsnap, 0.01, 5.0)
    assert score.total > 0
    assert len(score.components) == 10
    assert abs(sum(c.weight for c in score.components) - 100) < 0.01
    if all(g.passed for g in score.gates):
        assert score.accepted == (score.total >= 60)
    assert score.accept_reasons or score.reject_reasons


def test_mandatory_gate_blocks_even_with_high_score():
    ltf, htf, regime, snap, lsnap = _context()
    # RR below minimum → G4 must fail → not accepted regardless of score
    cand = _mk_candidate(tp1=2055.0, tp2=2058.0)
    assert cand.risk_reward < 1.5
    score = score_candidate(cand, ltf, htf, "up", regime, snap, lsnap, 0.01, 5.0)
    g4 = next(g for g in score.gates if g.name.startswith("G4"))
    assert not g4.passed
    assert not score.accepted
    assert any("G4" in r for r in score.reject_reasons)


def test_reversal_requires_sweep_and_mss():
    ltf, htf, regime, snap, lsnap = _context()
    cand = _mk_candidate(sweep=None, mss=None)
    score = score_candidate(cand, ltf, htf, "up", regime, snap, lsnap, 0.01, 5.0)
    g5 = next(g for g in score.gates if g.name.startswith("G5"))
    assert not g5.passed
    assert not score.accepted


def test_stale_data_fails_freshness_gate():
    ltf, htf, regime, snap, lsnap = _context()
    cand = _mk_candidate()
    score = score_candidate(cand, ltf, htf, "up", regime, snap, lsnap, 0.01, 10_000.0)
    g2 = next(g for g in score.gates if g.name.startswith("G2"))
    assert not g2.passed
    assert not score.accepted
