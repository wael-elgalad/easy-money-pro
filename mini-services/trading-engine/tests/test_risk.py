"""Risk Engine tests — sizing, step rounding, fees, validations."""
from __future__ import annotations

import pytest

from app.engines.risk import compute_plan, _round_to_step, _round_tick
from app.schemas import InstrumentSpec
from datetime import datetime

SPEC = InstrumentSpec(
    provider="bybit", symbol="XAUUSDT", product_type="LinearPerp", trading_status="Trading",
    base_asset="XAU", quote_asset="USDT", tick_size=0.01, qty_step=0.001,
    min_qty=0.01, max_qty=100.0, min_notional=5.0, contract_multiplier=1.0,
    taker_fee_rate=0.00055, maker_fee_rate=0.0002, verified_at=datetime.utcnow(),
)


def test_round_to_step_down():
    assert _round_to_step(1.2349, 0.001) == pytest.approx(1.234)
    assert _round_to_step(0.0009, 0.001) == pytest.approx(0.0)


def test_round_tick():
    assert _round_tick(2065.1287, 0.01) == pytest.approx(2065.12)
    assert _round_tick(2065.1287, 0.01, direction=-1) == pytest.approx(2065.13)


def test_long_plan_basic_math():
    plan = compute_plan("LONG", 2050, 2054, 2040, 2066, 2078, equity=10_000,
                        risk_percent=0.5, spec=SPEC, atr=8.0)
    assert plan.valid, plan.problems
    # risk amount = 10000 * 0.5% = 50
    assert plan.risk_amount == pytest.approx(50.0)
    # entry = 2052, SL = 2040 → dist 12 → qty = 50/12 = 4.1666 → step 0.001 → 4.166
    assert plan.position_size == pytest.approx(4.166, abs=1e-6)
    # fees on entry + half exits
    assert plan.estimated_fees > 0
    assert plan.net_r_tp1 > 1.0
    assert plan.net_r_sl < -0.9
    assert "50% exit at TP1" in plan.partial_plan[0]


def test_qty_below_min_is_invalid():
    plan = compute_plan("LONG", 2050, 2054, 2000, 2100, 2200, equity=100,
                        risk_percent=0.1, spec=SPEC, atr=8.0)
    # risk = 0.1 → dist 54 → qty 0.0018 → rounds to 0.001 < min 0.01
    assert not plan.valid
    assert any("minimum qty" in p for p in plan.problems)


def test_short_geometry_validations():
    plan = compute_plan("SHORT", 2050, 2054, 2040, 2030, 2020, equity=10_000,
                        risk_percent=0.5, spec=SPEC, atr=8.0)
    assert not plan.valid
    assert any("SHORT stop must be above entry" in p for p in plan.problems)


def test_stop_too_tight_rejected():
    plan = compute_plan("LONG", 2050, 2054, 2053.95, 2060, 2070, equity=10_000,
                        risk_percent=0.5, spec=SPEC, atr=8.0)
    assert not plan.valid
    assert any("stop must be below entry" in p for p in plan.problems)


def test_notional_gate():
    # force a huge min notional → plan must be rejected
    spec = SPEC.model_copy(update={"min_notional": 1_000_000.0})
    plan2 = compute_plan("LONG", 2050, 2054, 2040, 2066, 2078, equity=10_000,
                         risk_percent=0.5, spec=spec, atr=8.0)
    assert any("notional" in p for p in plan2.problems)
    assert not plan2.valid
