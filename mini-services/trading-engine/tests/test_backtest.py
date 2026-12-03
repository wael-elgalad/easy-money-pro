"""Backtesting Engine tests — determinism, bias guards, metric sanity."""
from __future__ import annotations

import math
from datetime import datetime

from app.engines.backtest import BacktestEngine, BTParams, summarize
from app.schemas import Candle, InstrumentSpec
from tests.fixtures import trending, candle

SPEC = InstrumentSpec(
    provider="bybit", symbol="XAUUSDT", product_type="LinearPerp", trading_status="Trading",
    base_asset="XAU", quote_asset="USDT", tick_size=0.01, qty_step=0.001,
    min_qty=0.01, max_qty=100.0, min_notional=5.0, contract_multiplier=1.0,
    taker_fee_rate=0.00055, maker_fee_rate=0.0002, verified_at=datetime.utcnow(),
)

P = BTParams(equity=10_000, risk_percent=0.5, min_rr=1.5, min_score=50)


def _build_htf(ltf):
    """Coarse 4x-aggregate HTF series from the LTF candles."""
    out = []
    for i in range(0, len(ltf) - 3, 4):
        chunk = ltf[i : i + 4]
        out.append(Candle(
            t=chunk[0].t, o=chunk[0].o, h=max(c.h for c in chunk),
            l=min(c.l for c in chunk), c=chunk[-1].c,
            v=sum(c.v for c in chunk), closed=True,
        ))
    return out


def test_backtest_runs_and_metrics_present():
    ltf = trending(1200, drift=0.5)
    eng = BacktestEngine(SPEC, ltf, _build_htf(ltf), "15m", P)
    report = eng.run()
    for key in ("trades", "win_rate", "profit_factor", "net_r", "max_drawdown_r",
                "expectancy_r", "max_consecutive_losses", "monthly", "long_perf", "short_perf"):
        assert key in report, f"missing metric {key}"
    assert report["no_lookahead"]["candle_state"] == "closed candles only — no repainting"


def test_backtest_deterministic():
    ltf = trending(900, drift=0.4)
    eng1 = BacktestEngine(SPEC, ltf, _build_htf(ltf), "15m", P)
    eng2 = BacktestEngine(SPEC, ltf, _build_htf(ltf), "15m", P)
    r1, r2 = eng1.run(), eng2.run()
    assert r1["trades"] == r2["trades"]
    assert r1["net_r"] == r2["net_r"]


def test_conservative_same_bar_rule():
    """Same-bar SL/TP ordering must be resolved by 1m sub-candles when given.
    The main loop is conservative (stop-first) when no sub-candles exist."""
    ltf = trending(200, drift=0.3)
    eng = BacktestEngine(SPEC, ltf, _build_htf(ltf), "15m", P)
    from app.engines.backtest import Position
    pos = Position(direction="LONG", setup_type="TREND", entry_time=ltf[-1].t,
                   entry=2050, stop=2040, tp1=2066, tp2=2078, qty=4.0, risk_amount=40,
                   remaining=4.0, trail=2030)
    parent = candle(999, 2048, 2080, 2035, 2070)
    # sub-candles carry real 1m timestamps inside the parent bar window
    from app.schemas import Candle as C
    sub_stop_first = [
        C(t=parent.t + 60_000, o=2048, h=2050, l=2035, c=2041, v=10, closed=True),
        C(t=parent.t + 120_000, o=2041, h=2079, l=2040, c=2075, v=10, closed=True),
    ]
    res = eng._resolve_with_sub(pos, sub_stop_first, parent, P)
    assert res is not None and res[1] == "STOP_LOSS"
    # TP occurs first in subs → resolver books TP1 (order correctly resolved)
    sub_tp_first = [
        C(t=parent.t + 60_000, o=2048, h=2079, l=2046, c=2075, v=10, closed=True),
        C(t=parent.t + 120_000, o=2075, h=2081, l=2035, c=2041, v=10, closed=True),
    ]
    res2 = eng._resolve_with_sub(pos, sub_tp_first, parent, P)
    assert res2 is not None and res2[1] == "TP1"
    # no sub candles → conservative stop-first applies in the main loop
    assert eng._resolve_with_sub(pos, [], parent, P) is None
