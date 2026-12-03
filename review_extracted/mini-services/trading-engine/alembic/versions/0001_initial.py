"""initial schema — signals, notifications, app_settings, backtest_runs

Revision ID: 0001
Revises:
Create Date: 2026-12-03
"""
from alembic import op
import sqlalchemy as sa


revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "signals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("scenario_key", sa.String(160), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("timeframe", sa.String(8), nullable=False),
        sa.Column("direction", sa.String(8), nullable=False),
        sa.Column("setup_type", sa.String(16), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="SETUP_DETECTED"),
        sa.Column("entry_low", sa.Float, nullable=True),
        sa.Column("entry_high", sa.Float, nullable=True),
        sa.Column("stop_loss", sa.Float, nullable=True),
        sa.Column("tp1", sa.Float, nullable=True),
        sa.Column("tp2", sa.Float, nullable=True),
        sa.Column("risk_reward", sa.Float, nullable=True),
        sa.Column("invalidation_level", sa.Float, nullable=True),
        sa.Column("score", sa.Float, nullable=False, server_default="0"),
        sa.Column("score_breakdown", sa.JSON, nullable=True),
        sa.Column("gates", sa.JSON, nullable=True),
        sa.Column("reasons", sa.JSON, nullable=True),
        sa.Column("rejection_reasons", sa.JSON, nullable=True),
        sa.Column("status_history", sa.JSON, nullable=True),
        sa.Column("sweep_level", sa.Float, nullable=True),
        sa.Column("mss_level", sa.Float, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expiry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_price", sa.Float, nullable=True),
        sa.Column("tp1_hit_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sl_hit_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pnl_r", sa.Float, nullable=True),
        sa.Column("pnl_quote", sa.Float, nullable=True),
        sa.Column("max_favorable_r", sa.Float, nullable=True),
        sa.Column("user_notes", sa.Text, nullable=True),
        sa.Column("user_outcome", sa.String(24), nullable=True),
        sa.UniqueConstraint("scenario_key", name="uq_signals_scenario_key"),
    )
    op.create_index("ix_signals_status", "signals", ["status"])
    op.create_index("ix_signals_symbol_tf", "signals", ["symbol", "timeframe"])

    op.create_table(
        "notifications",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("severity", sa.String(12), nullable=False, server_default="info"),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("body", sa.Text, nullable=True),
        sa.Column("signal_id", sa.String(36), nullable=True),
        sa.Column("symbol", sa.String(32), nullable=False, server_default=""),
        sa.Column("read", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_notifications_signal_id", "notifications", ["signal_id"])

    op.create_table(
        "app_settings",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value", sa.JSON, nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "backtest_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("timeframe", sa.String(8), nullable=False),
        sa.Column("params", sa.JSON, nullable=True),
        sa.Column("report", sa.JSON, nullable=True),
        sa.Column("bars", sa.Integer, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("backtest_runs")
    op.drop_table("app_settings")
    op.drop_index("ix_notifications_signal_id", table_name="notifications")
    op.drop_table("notifications")
    op.drop_index("ix_signals_symbol_tf", table_name="signals")
    op.drop_index("ix_signals_status", table_name="signals")
    op.drop_table("signals")
