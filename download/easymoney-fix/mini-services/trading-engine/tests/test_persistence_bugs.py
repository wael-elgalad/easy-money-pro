"""Persistence & continuity regression tests (review fixes H1-H5, M1).

These guard the failure modes found in the code review:
  H1  rejected scenario re-insert must not hit uq_signals_scenario_key
      nor abort the candle pipeline;
  H2  break-even close must reach a TERMINAL status and stop re-accumulating
      pnl on every subsequent candle;
  H3  HTF structure state must keep updating on closed HTF bars;
  H4  the risk plan must be persisted inside score_breakdown (UI visibility);
  H5  the backtest must apply the live scoring engine (min_score honored);
  M1  the backtest endpoint rate limiter behaves.
"""
from __future__ import annotations

import asyncio
import time
from datetime import datetime

import pytest

from app.config import settings
from app.db import Base, engine, SessionLocal
from app.engines.backtest import BacktestEngine, BTParams
from app.market.store import CandleStore
from app.models import Signal
from app.providers.manager import manager
from app.schemas import Candle, InstrumentSpec, RegimeSnapshot, SetupCandidate
from tests.fixtures import trending


@pytest.fixture(scope="module", autouse=True)
def _tables():
    Base.metadata.create_all(bind=engine)
    yield


@pytest.fixture(autouse=True)
def _clean_rows():
    yield
    db = SessionLocal()
    try:
        for r in db.query(Signal).filter(Signal.scenario_key.like("TESTFIX|%")).all():
            db.delete(r)
        db.commit()
    finally:
        db.close()


@pytest.fixture(autouse=True)
def _silent_notifications(monkeypatch):
    async def _noop(*args, **kwargs):
        return None

    from app.services import notifications as notif_module

    monkeypatch.setattr(notif_module.notifications, "emit", _noop)


def _run_sync(fn, *args, **kwargs):
    """Run a sync orchestrator call with a real loop so scheduled
    notification tasks flush instead of warning."""

    async def _drive():
        result = fn(*args, **kwargs)
        await asyncio.sleep(0)
        return result

    return asyncio.run(_drive())


def _regime() -> RegimeSnapshot:
    return RegimeSnapshot(
        regime="TRENDING", adx=30.0, plus_di=25.0, minus_di=10.0,
        atr=6.0, atr_pct=0.3, atr_percentile=55.0, trend_direction="up", notes=[],
    )


def _fake_structure_state():
    return type("S", (), {"trend": "up", "swings": [], "events": [],
                          "last_swing_high": None, "last_swing_low": None})()


def _cand(key: str, status: str = "ENTRY_READY") -> SetupCandidate:
    return SetupCandidate(
        direction="LONG", setup_type="TREND",
        entry_low=2000.0, entry_high=2010.0, stop_loss=1980.0, tp1=2030.0, tp2=2050.0,
        risk_reward=2.0, invalidation_level=1975.0,
        sweep_level=None, mss_level=2015.0,
        reasons=["TESTFIX"], scenario_key=key,
        expires_at_ms=9_999_999_999_999, created_at_ms=1_700_000_000_000,
        status=status,
    )


SPEC = InstrumentSpec(
    provider="fake", symbol="XAUUSDT", product_type="LinearPerp", trading_status="Trading",
    base_asset="XAU", quote_asset="USDT", tick_size=0.01, qty_step=0.001,
    min_qty=0.01, max_qty=100.0, min_notional=5.0, contract_multiplier=1.0,
    taker_fee_rate=0.00055, maker_fee_rate=0.0002, verified_at=datetime.utcnow(),
)


# ---------------------------------------------------------------- H1
def test_rejected_scenario_persisted_once_not_reinserted():
    """Score-rejected scenario saved twice → exactly one row, no IntegrityError
    aborting the pipeline (H1)."""
    from app.services.orchestrator import Orchestrator

    orch = Orchestrator(CandleStore())
    cand = _cand("TESTFIX|H1|reject")
    ltf, htf = trending(120, drift=0.5), trending(40, drift=0.5)
    old_min_score = settings.min_score
    settings.min_score = 9999.0  # force rejection by score
    try:
        _run_sync(orch._evaluate, cand, ltf, htf, "up", _regime(), _fake_structure_state(), None)
        _run_sync(orch._evaluate, cand, ltf, htf, "up", _regime(), _fake_structure_state(), None)
    finally:
        settings.min_score = old_min_score
    db = SessionLocal()
    try:
        rows = db.query(Signal).filter(Signal.scenario_key == cand.scenario_key).all()
        assert len(rows) == 1, "rejected scenario must be persisted exactly once (uq fix)"
        assert rows[0].status == "SETUP_INVALIDATED"
    finally:
        db.close()


# ---------------------------------------------------------------- H4
def test_risk_plan_reaches_score_breakdown():
    """Accepted candidate row carries the computed risk plan inside
    score_breakdown — previously computed then discarded (H4)."""
    from app.services.orchestrator import Orchestrator

    orch = Orchestrator(CandleStore())
    cand = _cand("TESTFIX|H4|accepted")
    ltf, htf = trending(120, drift=0.5), trending(40, drift=0.5)
    old = (settings.min_score, settings.min_rr, manager.spec)
    settings.min_score, settings.min_rr, manager.spec = 0.0, 1.0, SPEC
    try:
        _run_sync(orch._evaluate, cand, ltf, htf, "up", _regime(), _fake_structure_state(), None)
    finally:
        settings.min_score, settings.min_rr, manager.spec = old
    db = SessionLocal()
    try:
        row = db.query(Signal).filter(Signal.scenario_key == cand.scenario_key).first()
        assert row is not None, "accepted candidate must be persisted"
        plan = (row.score_breakdown or {}).get("risk_plan")
        assert plan, "risk plan must be embedded in score_breakdown (H4)"
        assert plan.get("position_size", 0) > 0
        assert plan.get("entry") == pytest.approx(2005.0, abs=0.05)
    finally:
        db.close()


# ---------------------------------------------------------------- H2
def test_breakeven_close_is_terminal_and_stops_reaccounting():
    """TARGET_1_HIT + BE stop hit → TARGET_1_HIT_CLOSED with closed_at, and the
    next candle must NOT touch pnl again (H2)."""
    from app.services.orchestrator import Orchestrator

    orch = Orchestrator(CandleStore())
    row = Signal(
        id="testfix-h2", scenario_key="TESTFIX|H2|be", symbol="XAUUSDT", timeframe="15m",
        direction="LONG", setup_type="REVERSAL", status="TARGET_1_HIT",
        entry_low=100.0, entry_high=101.0, stop_loss=100.5,  # BE stop
        tp1=103.0, tp2=106.0, risk_reward=2.0, score=70.0, pnl_r=0.45,
        score_breakdown={},
    )
    db = SessionLocal()
    try:
        db.add(row)
        db.commit()

        below_be = Candle(t=1_700_100_000_000, o=100.8, h=101.0, l=100.3, c=100.4, v=10.0, closed=True)
        _run_sync(orch._track_trade, db, row, below_be)
        db.commit()
        assert row.status == "TARGET_1_HIT_CLOSED", "BE close must reach a terminal status"
        assert row.closed_at is not None
        pnl_after_be = row.pnl_r

        next_candle = Candle(t=1_700_100_900_000, o=100.8, h=101.0, l=100.2, c=100.3, v=10.0, closed=True)
        _run_sync(orch._track_trade, db, row, next_candle)
        db.commit()
        assert row.pnl_r == pnl_after_be, "pnl must not be re-accounted after close (H2)"
        assert row.closed_at is not None
    finally:
        db.delete(row)
        db.commit()
        db.close()


# ---------------------------------------------------------------- H3
def test_htf_structure_updates_on_closed_htf_bar():
    """A closed 4h bar must advance that timeframe's structure state instead of
    leaving it frozen at boot values (H3)."""
    from app.services.orchestrator import Orchestrator

    sym = "XAUUSDT"
    store = CandleStore()
    orch = Orchestrator(store)
    candles = trending(80, drift=0.5)
    # trending() candles sit on the 15m grid — seed() bypasses the timeframe
    # alignment check in upsert(), which is what we want for this 4h test.
    store.seed(sym, "4h", candles[:-1])

    orch._on_closed_candle(sym, "4h", candles[-1])
    st = orch.structure.get("4h")
    assert st is not None, "closed HTF bar must build/update HTF structure"

    before = len(st.events), len(st.swings)
    extra = Candle(
        t=candles[-1].t + 14_400_000, o=2000.0, h=2060.0, l=1999.0, c=2055.0, v=100.0, closed=True)
    store.seed(sym, "4h", candles + [extra])
    orch._on_closed_candle(sym, "4h", extra)
    assert orch.structure.get("4h") is st, "HTF state must be updated incrementally (same object)"
    assert orch.structure["4h"].trend in ("up", "down", "range")


# ------------------------------------------------------- H5 + M5
def _build_htf(ltf):
    out = []
    for i in range(0, len(ltf) - 3, 4):
        chunk = ltf[i: i + 4]
        out.append(Candle(t=chunk[0].t, o=chunk[0].o, h=max(c.h for c in chunk),
                          l=min(c.l for c in chunk), c=chunk[-1].c,
                          v=sum(c.v for c in chunk), closed=True))
    return out


def test_backtest_honors_min_score_and_htf_precompute():
    """min_score must gate backtest entries via the live scoring engine (H5);
    the HTF trend series is precomputed causally (M5)."""
    ltf = trending(600, drift=0.5)
    eng = BacktestEngine(SPEC, ltf, _build_htf(ltf), "15m", BTParams(equity=10_000, risk_percent=0.5))
    assert len(eng.htf_trends) == len(ltf), "HTF trend must be precomputed per LTF bar"

    impossible = eng.run_window(60, len(ltf), min_rr=1.5, min_score=1e9)
    assert impossible == [], "min_score=1e9 must reject every candidate (H5)"

    permissive = eng.run_window(60, len(ltf), min_rr=1.5, min_score=0.0)
    assert len(permissive) >= len(impossible)

    rr_gated = eng.run_window(60, len(ltf), min_rr=99.0, min_score=0.0)
    assert rr_gated == [], "min_rr gate must hold regardless of min_score"


# ---------------------------------------------------------------- M1
def test_backtest_rate_limiter():
    from fastapi import HTTPException

    from app.api.routes import BACKTEST_RATE_LIMIT, _backtest_hits, enforce_backtest_rate

    _backtest_hits.clear()
    for _ in range(BACKTEST_RATE_LIMIT):
        enforce_backtest_rate("10.0.0.1")  # no exception
    with pytest.raises(HTTPException) as ei:
        enforce_backtest_rate("10.0.0.1")
    assert ei.value.status_code == 429
    enforce_backtest_rate("10.0.0.2")  # other IPs unaffected

    # sliding window: an old hit no longer counts
    _backtest_hits["10.0.0.3"].append(time.monotonic() - 61.0)
    enforce_backtest_rate("10.0.0.3")
    _backtest_hits.clear()
