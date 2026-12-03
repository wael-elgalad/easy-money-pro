"""Risk Management Engine — position sizing on REAL verified contract specs.

Core equations (quote-settled linear instruments; XAUUSDT on Bybit and
XAUT-USDT spot are both 1 unit = 1 troy oz of quote exposure):

  Risk Amount   = Equity × Risk%
  Loss per Unit = |Entry − SL| × ContractMultiplier
  Position Size = Risk Amount ÷ Loss per Unit        (rounded DOWN to qty step)

Every output is rounded to the exchange tick size / quantity step verified from
the provider API, and validated:
  - SL must be valid (correct side, distance >= max(0.2·ATR, 3 ticks));
  - size must be executable (>= min qty, notional >= min notional, <= max qty);
  - fees are estimated on both legs (taker) and net R is reported;
  - partial plan: 50% at TP1 → SL to break-even → 50% at TP2.
Nothing here places orders — v1 is analysis-only.
"""
from __future__ import annotations

import math
from typing import List, Optional, Sequence

from app.config import settings
from app.schemas import Candle, InstrumentSpec, RiskPlan


def _round_to_step(value: float, step: float, mode: str = "down") -> float:
    if step <= 0:
        return value
    n = value / step
    if mode == "down":
        n = math.floor(n + 1e-12)
    elif mode == "up":
        n = math.ceil(n - 1e-12)
    else:
        n = round(n)
    return round(n * step, 10)


def _round_tick(value: float, tick: float, direction: int = 1) -> float:
    if tick <= 0:
        return value
    n = value / tick
    n = math.floor(n + 1e-12) if direction > 0 else math.ceil(n - 1e-12)
    return round(n * tick, 10)


def compute_plan(
    direction: str,
    entry_low: float,
    entry_high: float,
    stop_loss: float,
    tp1: float,
    tp2: float,
    equity: float,
    risk_percent: float,
    spec: InstrumentSpec,
    atr: float,
    taker_fee_rate: Optional[float] = None,
    slippage_ticks: Optional[int] = None,
) -> RiskPlan:
    problems: List[str] = []
    computations: List[str] = []
    entry = (entry_low + entry_high) / 2
    tick = spec.tick_size or 0.01
    taker = taker_fee_rate if taker_fee_rate is not None else spec.taker_fee_rate
    slip_ticks = slippage_ticks if slippage_ticks is not None else settings.slippage_ticks

    computations.append(f"entry = zone mid = {entry:.2f}")

    # round prices to the verified tick
    entry_r = _round_tick(entry, tick)
    sl_r = _round_tick(stop_loss, tick, direction=-1)
    tp1_r = _round_tick(tp1, tick)
    tp2_r = _round_tick(tp2, tick)
    computations.append(f"rounded to tick {tick}: entry={entry_r}, sl={sl_r}, tp1={tp1_r}, tp2={tp2_r}")

    # --- geometry validation ---
    stop_distance = abs(entry_r - sl_r)
    min_stop = max(0.2 * (atr or 0), 3 * tick)
    if stop_distance <= 0:
        problems.append("stop distance is zero")
    if direction == "LONG":
        if sl_r >= entry_r:
            problems.append("LONG stop must be below entry")
        if tp1_r <= entry_r:
            problems.append("LONG TP1 must be above entry")
    else:
        if sl_r <= entry_r:
            problems.append("SHORT stop must be above entry")
        if tp1_r >= entry_r:
            problems.append("SHORT TP1 must be below entry")
    if stop_distance < min_stop:
        problems.append(f"stop distance {stop_distance:.4f} < minimum {min_stop:.4f} (0.2 ATR or 3 ticks)")

    # --- sizing ---
    risk_amount = equity * risk_percent / 100.0
    computations.append(f"risk amount = {equity:.2f} × {risk_percent}% = {risk_amount:.2f}")
    mult = spec.contract_multiplier or 1.0
    loss_per_unit = stop_distance * mult
    computations.append(f"loss per unit = {stop_distance:.2f} × {mult} = {loss_per_unit:.4f}")
    qty_raw = risk_amount / loss_per_unit if loss_per_unit > 0 else 0
    qty = _round_to_step(qty_raw, spec.qty_step or 0.001, "down")
    computations.append(f"position size = {risk_amount:.2f} ÷ {loss_per_unit:.4f} = {qty_raw:.4f} → step {spec.qty_step} → {qty}")

    notional = qty * entry_r
    if qty < spec.min_qty:
        problems.append(f"position {qty} below exchange minimum qty {spec.min_qty}")
    if spec.min_notional and notional < spec.min_notional:
        problems.append(f"notional {notional:.2f} below exchange minimum {spec.min_notional}")
    if spec.max_qty and qty > spec.max_qty:
        qty = spec.max_qty
        problems.append("size capped at exchange max qty")
    # notional cap: spot cannot exceed equity; perps default 3x (conservative)
    leverage_cap = 1.0 if (spec.product_type or "").lower().startswith("spot") else 3.0
    max_notional = equity * leverage_cap
    if qty * entry_r > max_notional > 0:
        qty = _round_to_step(max_notional / entry_r, spec.qty_step or 0.001, "down")
        notional = qty * entry_r
        computations.append(
            f"size capped by notional limit ({leverage_cap}x equity): qty → {qty}, "
            f"effective risk {qty * stop_distance:.2f} < budget {risk_amount:.2f}"
        )

    # --- fees & net R (taker both legs; slippage on entry & stop fills) ---
    slip = slip_ticks * tick
    if qty > 0 and direction in ("LONG", "SHORT"):
        # M7: slippage enters the math, not just the prose — a taker entry
        # fills one slip beyond the zone mid and a stop exit one slip beyond
        # the stop; TP legs are maker limits and see no slippage.
        entry_fill = entry_r + slip if direction == "LONG" else entry_r - slip
        tp1_dist = abs(tp1_r - entry_fill)
        tp2_dist = abs(tp2_r - entry_fill)
        sl_fill = sl_r - slip if direction == "LONG" else sl_r + slip
        sl_dist = abs(entry_fill - sl_fill)
    else:
        tp1_dist = abs(tp1_r - entry_r)
        tp2_dist = abs(tp2_r - entry_r)
        sl_dist = stop_distance
    fees = (qty * entry_r * taker) + (qty * tp1_r * taker * 0.5) + (qty * tp2_r * taker * 0.5)
    gross_tp = qty * tp1_dist * 0.5 + qty * tp2_dist * 0.5
    gross_sl = qty * sl_dist
    # R is normalised by the ACTUAL risked capital including slippage, so a
    # stop-out reads ≈ −1R (fees make it slightly worse), like real execution.
    effective_risk = qty * sl_dist if qty > 0 else risk_amount
    net_r_tp1 = (gross_tp - fees) / effective_risk if effective_risk else 0
    net_r_tp2 = (gross_tp * 2 - fees) / effective_risk if effective_risk else 0  # full move at TP2
    net_r_sl = -(gross_sl + fees) / effective_risk if effective_risk else 0
    computations.append(
        f"fees ≈ {fees:.2f} (taker {taker*100:.3f}% on entry + exits); "
        f"slippage {slip:.2f}/unit applied to entry & stop fill prices; "
        f"effective risk {effective_risk:.2f}"
    )

    partial_plan = [
        "50% exit at TP1, move stop to break-even (entry + fees buffer)",
        "50% exit at TP2 (or ATR-trail: trail = max(trail, high − 2·ATR) for longs)",
    ]

    return RiskPlan(
        valid=len(problems) == 0,
        problems=problems,
        entry=entry_r,
        stop_loss=sl_r,
        tp1=tp1_r,
        tp2=tp2_r,
        risk_amount=round(risk_amount, 2),
        position_size=qty,
        notional=round(notional, 2),
        stop_distance=round(stop_distance, 4),
        estimated_fees=round(fees, 4),
        net_r_tp1=round(net_r_tp1, 3),
        net_r_tp2=round(net_r_tp2, 3),
        net_r_sl=round(net_r_sl, 3),
        partial_plan=partial_plan,
        computations=computations,
    )
