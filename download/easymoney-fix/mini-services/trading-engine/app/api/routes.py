"""REST API — Easy Money Pro.

All endpoints are read-only analyses or explicit user actions (notes, manual
outcome marking). No endpoint can place real orders.
Mutating endpoints require X-API-Key when settings.api_key is configured.
"""
from __future__ import annotations

import logging
import time
import uuid
import asyncio
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Dict, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy.orm import Session

log = logging.getLogger("emp.api")

from app.config import settings
from app.db import get_db
from app.engines.analytics import performance_metrics
from app.engines.backtest import BacktestEngine, BTParams
from app.engines.indicators import atr_series
from app.market.feed import feed
from app.models import AppSetting, BacktestRun, Signal
from app.providers.manager import manager
from app.services.notifications import notifications

router = APIRouter(prefix="/api")


def check_api_key(x_api_key: Optional[str] = Header(default=None)) -> None:
    if settings.api_key and x_api_key != settings.api_key:
        raise HTTPException(status_code=401, detail="invalid or missing X-API-Key")


# ------------------------------------------------------------------ health
@router.get("/health")
async def health():
    spec = manager.spec
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.version,
        "provider": manager.provider.name if manager.provider else None,
        "provider_note": manager.selection_note,
        "bybit_blocked_from_sandbox": manager.bybit_blocked,
        "symbol": manager.symbol,
        "trading_status": spec.trading_status if spec else None,
        "ws_connected": feed.ws_connected,
        "data_age_sec": feed.data_age_sec(),
        "live_price": feed.live_price(),
        "time": int(datetime.now(tz=timezone.utc).timestamp() * 1000),
    }


@router.get("/instrument")
async def instrument():
    if not manager.spec:
        raise HTTPException(503, "instrument not yet verified")
    return manager.spec


# ------------------------------------------------------------------ market
@router.get("/market/state")
async def market_state():
    spec = manager.spec
    price = feed.live_price()
    change = None
    if feed.ticker and feed.ticker.get("symbol") == manager.symbol:
        change = feed.ticker.get("change_pct_24h")
    return {
        "provider": manager.provider.name if manager.provider else None,
        "provider_note": manager.selection_note,
        "symbol": manager.symbol,
        "price": price,
        "change_pct_24h": change,
        "bid": feed.ticker.get("bid") if feed.ticker else None,
        "ask": feed.ticker.get("ask") if feed.ticker else None,
        "ws_connected": feed.ws_connected,
        "data_age_sec": feed.data_age_sec(),
        "stale": (feed.data_age_sec() or 1e9) > 300,
        "tick_size": spec.tick_size if spec else None,
        "trading_status": spec.trading_status if spec else None,
    }


@router.get("/market/klines")
async def klines(tf: str = Query(default="15m"), limit: int = Query(default=200, le=600)):
    candles = feed.store.closed_candles(manager.symbol, tf, limit)
    return {"symbol": manager.symbol, "timeframe": tf, "candles": [c.model_dump() for c in candles]}


# ------------------------------------------------------------------ analysis
@router.get("/analysis")
async def analysis(tf: str = Query(default="15m")):
    from app.services.orchestrator import orchestrator as orch
    if orch is None:
        raise HTTPException(503, "orchestrator not ready")
    snap = orch.build_snapshot()
    snap["rejected_recently"] = orch.rejected_recently[-10:]
    snap["reversal_scenarios"] = [
        {
            "direction": c.direction, "status": c.status, "entry_low": c.entry_low,
            "entry_high": c.entry_high, "stop_loss": c.stop_loss, "tp1": c.tp1,
            "tp2": c.tp2, "rr": c.risk_reward, "reasons": c.reasons,
        }
        for c in (orch.reversal.export_candidates(now_ms=0) if orch.reversal else [])
    ]
    return snap


# ------------------------------------------------------------------ signals
@router.get("/signals")
async def signals(status: Optional[str] = None, limit: int = Query(default=50, le=200),
                  db: Session = Depends(get_db)):
    q = db.query(Signal).filter(Signal.symbol == manager.symbol)
    if status:
        q = q.filter(Signal.status == status)
    rows = q.order_by(Signal.created_at.desc()).limit(limit).all()
    return {"signals": [
        {
            "id": r.id, "scenario_key": r.scenario_key, "symbol": r.symbol,
            "timeframe": r.timeframe, "direction": r.direction, "setup_type": r.setup_type,
            "status": r.status, "entry_low": r.entry_low, "entry_high": r.entry_high,
            "stop_loss": r.stop_loss, "tp1": r.tp1, "tp2": r.tp2,
            "risk_reward": r.risk_reward, "invalidation_level": r.invalidation_level,
            "score": r.score, "score_breakdown": r.score_breakdown or {},
            "gates": r.gates or [], "reasons": r.reasons or [],
            "rejection_reasons": r.rejection_reasons or [],
            "status_history": r.status_history or [],
            "created_at": r.created_at, "updated_at": r.updated_at,
            "expiry_at": r.expiry_at, "last_price": r.last_price,
            "pnl_r": r.pnl_r, "pnl_quote": r.pnl_quote,
            "user_notes": r.user_notes or "", "user_outcome": r.user_outcome,
        } for r in rows
    ]}


@router.get("/signals/latest")
async def latest_signal(db: Session = Depends(get_db)):
    row = (
        db.query(Signal)
        .filter(Signal.symbol == manager.symbol, Signal.status.notin_(["SETUP_INVALIDATED"]))
        .order_by(Signal.created_at.desc())
        .first()
    )
    if not row:
        return {"signal": None}
    return {"signal": {
        "id": row.id, "direction": row.direction, "setup_type": row.setup_type,
        "status": row.status, "entry_low": row.entry_low, "entry_high": row.entry_high,
        "stop_loss": row.stop_loss, "tp1": row.tp1, "tp2": row.tp2,
        "risk_reward": row.risk_reward, "score": row.score,
        "reasons": row.reasons or [], "rejection_reasons": row.rejection_reasons or [],
        "created_at": row.created_at, "expiry_at": row.expiry_at,
        "status_history": row.status_history or [],
    }}


@router.post("/signals/{signal_id}/notes", dependencies=[Depends(check_api_key)])
async def set_notes(signal_id: str, body: dict, db: Session = Depends(get_db)):
    row = db.get(Signal, signal_id)
    if not row:
        raise HTTPException(404, "signal not found")
    row.user_notes = str(body.get("notes", ""))[:4000]
    db.commit()
    return {"ok": True}


@router.post("/signals/{signal_id}/outcome", dependencies=[Depends(check_api_key)])
async def set_outcome(signal_id: str, body: dict, db: Session = Depends(get_db)):
    """Manual user action on a signal: mark it taken/skipped with a note.
    This never trades — it only records the user's decision."""
    row = db.get(Signal, signal_id)
    if not row:
        raise HTTPException(404, "signal not found")
    outcome = body.get("outcome")
    if outcome not in ("taken", "skipped", "closed_manual"):
        raise HTTPException(422, "outcome must be taken | skipped | closed_manual")
    row.user_outcome = outcome
    if body.get("notes"):
        row.user_notes = str(body["notes"])[:4000]
    db.commit()
    return {"ok": True}


@router.get("/journal")
async def journal(limit: int = Query(default=100, le=500), db: Session = Depends(get_db)):
    rows = (
        db.query(Signal)
        .filter(Signal.symbol == manager.symbol)
        .order_by(Signal.created_at.desc())
        .limit(limit).all()
    )
    return {"journal": [
        {
            "id": r.id, "created_at": r.created_at, "direction": r.direction,
            "setup_type": r.setup_type, "timeframe": r.timeframe, "status": r.status,
            "score": r.score, "risk_reward": r.risk_reward,
            "entry_low": r.entry_low, "entry_high": r.entry_high,
            "stop_loss": r.stop_loss, "tp1": r.tp1, "tp2": r.tp2,
            "pnl_r": r.pnl_r, "pnl_quote": r.pnl_quote,
            "user_notes": r.user_notes or "", "user_outcome": r.user_outcome,
            "status_history": r.status_history or [],
        } for r in rows
    ]}


# ------------------------------------------------------------------ analytics
@router.get("/analytics")
async def analytics(timeframe: Optional[str] = None, db: Session = Depends(get_db)):
    q = db.query(Signal).filter(
        Signal.symbol == manager.symbol,
        Signal.pnl_r.isnot(None),
    )
    if timeframe:
        q = q.filter(Signal.timeframe == timeframe)
    rows = q.all()
    trades = [
        {
            "direction": r.direction, "setup_type": r.setup_type,
            "timeframe": r.timeframe, "pnl_r": r.pnl_r or 0.0,
            "pnl_quote": r.pnl_quote or 0.0,
            "entry_time": int(r.created_at.timestamp() * 1000) if r.created_at else 0,
            "exit_time": int(r.closed_at.timestamp() * 1000) if r.closed_at else int(r.updated_at.timestamp() * 1000) if r.updated_at else 0,
            "exit_reason": r.status, "mfe_r": 0.0,
        }
        for r in rows
    ]
    return performance_metrics(trades, settings.account_equity)


# ------------------------------------------------------------------ backtest
# M1: this endpoint writes to the DB and runs a CPU-heavy walk-forward, so it
# is protected by the API key (when configured) plus a simple per-IP rate limit.
_backtest_hits: Dict[str, Deque[float]] = defaultdict(deque)
BACKTEST_RATE_LIMIT = 5
BACKTEST_RATE_WINDOW = 60.0


def enforce_backtest_rate(ip: str) -> None:
    """Simple sliding-window per-IP limiter for the heavy backtest endpoint."""
    now = time.monotonic()
    for k in list(_backtest_hits):
        dq = _backtest_hits[k]
        while dq and now - dq[0] > BACKTEST_RATE_WINDOW:
            dq.popleft()
        if not dq:
            del _backtest_hits[k]
    dq = _backtest_hits[ip]
    if len(dq) >= BACKTEST_RATE_LIMIT:
        raise HTTPException(429, f"backtest rate limit reached ({BACKTEST_RATE_LIMIT}/min) — retry shortly")
    dq.append(now)


@router.post("/backtest/run", dependencies=[Depends(check_api_key)])
async def backtest_run(body: dict, request: Request, db: Session = Depends(get_db)):
    enforce_backtest_rate(request.client.host if request.client else "?")

    tf = body.get("timeframe", settings.default_timeframe)
    bars = int(body.get("bars", 1500))
    bars = max(200, min(bars, 5000))
    from app.schemas import InstrumentSpec
    spec = manager.spec
    if spec is None:
        raise HTTPException(503, "instrument spec not ready")
    ltf = feed.store.closed_candles(manager.symbol, tf, bars + 80)
    htf_tf = {"1m": "15m", "5m": "1h", "15m": "4h", "1h": "1d", "4h": "1d", "1d": "1d"}.get(tf, "4h")
    htf = feed.store.closed_candles(manager.symbol, htf_tf, 400)
    if len(ltf) < bars:  # store too shallow → fetch deep history from the provider
        try:
            ltf = await manager.provider.fetch_klines(manager.symbol, tf, bars + 80)
            for c in ltf:
                feed.store.upsert(manager.symbol, tf, c)
        except Exception as e:
            log.warning("deep fetch failed: %s", e)
    if len(htf) < 200:
        try:
            htf = await manager.provider.fetch_klines(manager.symbol, htf_tf, 400)
            for c in htf:
                feed.store.upsert(manager.symbol, htf_tf, c)
        except Exception as e:
            log.warning("deep htf fetch failed: %s", e)
    if len(ltf) < 200 or len(htf) < 30:
        raise HTTPException(422, f"not enough history: ltf={len(ltf)} htf={len(htf)} — wait for backfill")
    params = BTParams(
        equity=float(body.get("equity", settings.account_equity)),
        risk_percent=float(body.get("risk_percent", settings.risk_percent)),
        min_rr=float(body.get("min_rr", settings.min_rr)),
        min_score=float(body.get("min_score", 55)),
        taker_fee_rate=float(body.get("taker_fee_rate", spec.taker_fee_rate)),
        slippage_ticks=int(body.get("slippage_ticks", settings.slippage_ticks)),
    )
    engine = BacktestEngine(spec, ltf, htf, tf, params)
    report = await asyncio.to_thread(engine.run)  # CPU-bound: keep the loop free
    run = BacktestRun(
        id=uuid.uuid4().hex, symbol=manager.symbol, timeframe=tf,
        params=report.get("params", {}), report=report, bars=len(ltf),
    )
    db.add(run)
    db.commit()
    return {"run_id": run.id, "report": report}


@router.get("/backtest/runs")
async def backtest_runs(limit: int = 20, db: Session = Depends(get_db)):
    rows = db.query(BacktestRun).order_by(BacktestRun.created_at.desc()).limit(limit).all()
    return {"runs": [
        {"id": r.id, "symbol": r.symbol, "timeframe": r.timeframe, "bars": r.bars,
         "params": r.params, "created_at": r.created_at,
         "summary": {
             "trades": (r.report or {}).get("trades"),
             "win_rate": (r.report or {}).get("win_rate"),
             "profit_factor": (r.report or {}).get("profit_factor"),
             "net_r": (r.report or {}).get("net_r"),
             "max_drawdown_r": (r.report or {}).get("max_drawdown_r"),
             "expectancy_r": (r.report or {}).get("expectancy_r"),
         }}
        for r in rows
    ]}


@router.get("/backtest/runs/{run_id}")
async def backtest_run_detail(run_id: str, db: Session = Depends(get_db)):
    row = db.get(BacktestRun, run_id)
    if not row:
        raise HTTPException(404, "run not found")
    return {"id": row.id, "symbol": row.symbol, "timeframe": row.timeframe,
            "bars": row.bars, "params": row.params, "report": row.report,
            "created_at": row.created_at}


# ------------------------------------------------------------------ settings
DEFAULT_SETTINGS = {
    "timeframe": settings.default_timeframe,
    "risk_percent": settings.risk_percent,
    "account_equity": settings.account_equity,
    "min_rr": settings.min_rr,
    "min_score": settings.min_score,
    "alerts": {"reversal_watch": True, "mss_confirmed": True, "retest": True,
               "entry_ready": True, "invalidated": True, "target_hit": True, "stop_hit": True},
    "strategies": {"trend_following": True, "reversal": True},
    "display": {"theme": "dark", "show_liquidity": True, "show_structure": True},
    "demo_mode": True,  # paper-tracking only; no real orders exist in v1 at all
}


def _get_settings_row(db: Session) -> AppSetting:
    row = db.get(AppSetting, "user")
    if not row:
        row = AppSetting(key="user", value=DEFAULT_SETTINGS)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


@router.get("/settings")
async def get_settings_api(db: Session = Depends(get_db)):
    row = _get_settings_row(db)
    return row.value


@router.put("/settings", dependencies=[Depends(check_api_key)])
async def put_settings_api(body: dict, db: Session = Depends(get_db)):
    row = _get_settings_row(db)
    value = dict(row.value or DEFAULT_SETTINGS)
    for k in ("timeframe", "risk_percent", "account_equity", "min_rr", "min_score", "alerts", "strategies", "display", "demo_mode"):
        if k in body and body[k] is not None:
            value[k] = body[k]
    if "risk_percent" in value and not (0 < float(value["risk_percent"]) <= 5):
        raise HTTPException(422, "risk_percent must be within (0, 5]")
    row.value = value
    db.commit()
    return value


# ------------------------------------------------------------------ notifications
@router.get("/notifications")
async def get_notifications(limit: int = 50, db: Session = Depends(get_db)):
    from app.models import Notification
    rows = db.query(Notification).order_by(Notification.created_at.desc()).limit(limit).all()
    return {"notifications": [
        {"id": n.id, "kind": n.kind, "severity": n.severity, "title": n.title,
         "body": n.body, "signal_id": n.signal_id, "symbol": n.symbol,
         "read": n.read, "created_at": n.created_at}
        for n in rows
    ]}


@router.post("/notifications/mark-read", dependencies=[Depends(check_api_key)])
async def mark_read(body: dict, db: Session = Depends(get_db)):
    from app.models import Notification
    ids = body.get("ids", [])
    if ids:
        db.query(Notification).filter(Notification.id.in_(ids)).update({"read": True}, synchronize_session=False)
    else:
        db.query(Notification).update({"read": True}, synchronize_session=False)
    db.commit()
    return {"ok": True}
