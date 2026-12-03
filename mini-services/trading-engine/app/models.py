"""ORM models — Easy Money Pro.

The Signal table is the heart of the journal: every scenario the engines detect
becomes a row whose `status` follows the signal state machine (see
docs/ARCHITECTURE.md). Outcome/pnl fields are maintained by the orchestrator
while the scenario is tracked against live candles.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Signal(Base):
    __tablename__ = "signals"
    __table_args__ = (
        UniqueConstraint("scenario_key", name="uq_signals_scenario_key"),
        Index("ix_signals_status", "status"),
        Index("ix_signals_symbol_tf", "symbol", "timeframe"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)  # uuid4 hex
    scenario_key: Mapped[str] = mapped_column(String(160))  # dedup key of the underlying scenario

    symbol: Mapped[str] = mapped_column(String(32))
    timeframe: Mapped[str] = mapped_column(String(8))
    direction: Mapped[str] = mapped_column(String(8))  # LONG | SHORT
    setup_type: Mapped[str] = mapped_column(String(16))  # TREND | REVERSAL

    status: Mapped[str] = mapped_column(String(32), default="SETUP_DETECTED")
    # lifecycle: SETUP_DETECTED, WATCH, MSS_CONFIRMED, WAITING_FOR_RETEST,
    # ENTRY_READY, SIGNAL_ACTIVE, TARGET_1_HIT, TARGET_2_HIT, STOP_LOSS_HIT,
    # SETUP_EXPIRED, SETUP_INVALIDATED, (NO_SETUP is implicit: no row)

    entry_low: Mapped[float] = mapped_column(Float, nullable=True)
    entry_high: Mapped[float] = mapped_column(Float, nullable=True)
    stop_loss: Mapped[float] = mapped_column(Float, nullable=True)
    tp1: Mapped[float] = mapped_column(Float, nullable=True)
    tp2: Mapped[float] = mapped_column(Float, nullable=True)
    risk_reward: Mapped[float] = mapped_column(Float, nullable=True)
    invalidation_level: Mapped[float] = mapped_column(Float, nullable=True)

    score: Mapped[float] = mapped_column(Float, default=0.0)
    score_breakdown: Mapped[dict] = mapped_column(JSON, default=dict)
    gates: Mapped[list] = mapped_column(JSON, default=list)
    reasons: Mapped[list] = mapped_column(JSON, default=list)  # accept reasons
    rejection_reasons: Mapped[list] = mapped_column(JSON, default=list)
    status_history: Mapped[list] = mapped_column(JSON, default=list)

    sweep_level: Mapped[float] = mapped_column(Float, nullable=True)
    mss_level: Mapped[float] = mapped_column(Float, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    expiry_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    last_price: Mapped[float] = mapped_column(Float, nullable=True)

    # tracking (filled while SIGNAL_ACTIVE → terminal states)
    tp1_hit_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    sl_hit_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    pnl_r: Mapped[float] = mapped_column(Float, nullable=True)  # realised R multiple
    pnl_quote: Mapped[float] = mapped_column(Float, nullable=True)  # realised P/L in quote ccy
    max_favorable_r: Mapped[float] = mapped_column(Float, nullable=True)
    user_notes: Mapped[str] = mapped_column(Text, default="")
    user_outcome: Mapped[str] = mapped_column(String(24), nullable=True)  # manual override marker


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    kind: Mapped[str] = mapped_column(String(40))  # e.g. MSS_CONFIRMED, ENTRY_READY, TARGET_HIT...
    severity: Mapped[str] = mapped_column(String(12), default="info")  # info | success | warning | danger
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text, default="")
    signal_id: Mapped[str] = mapped_column(String(36), nullable=True, index=True)
    symbol: Mapped[str] = mapped_column(String(32), default="")
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class BacktestRun(Base):
    __tablename__ = "backtest_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32))
    timeframe: Mapped[str] = mapped_column(String(8))
    params: Mapped[dict] = mapped_column(JSON)
    report: Mapped[dict] = mapped_column(JSON)
    bars: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
