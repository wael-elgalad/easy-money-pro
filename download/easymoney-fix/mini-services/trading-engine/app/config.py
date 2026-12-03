"""Easy Money Pro — Trading Signal Platform backend configuration.

All values are read from environment variables (see .env.example).
Secrets never live in the frontend and never appear in logs.
"""
from __future__ import annotations

import json
from functools import lru_cache
from typing import List, Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- App ---
    app_name: str = "Easy Money Pro"
    version: str = "1.0.0"
    api_key: Optional[str] = None  # when set, mutating endpoints require X-API-Key
    cors_origins: str = "*"  # comma separated list

    # --- Database ---
    # Named EMP_DATABASE_URL to avoid colliding with the Next.js template's
    # DATABASE_URL in shared environments.
    # Production: postgresql+psycopg://emp:pass@localhost:5432/easymoney
    # Sandbox/dev default: sqlite file (swap via EMP_DATABASE_URL)
    database_url: Optional[str] = Field(default=None, validation_alias="EMP_DATABASE_URL")

    # --- Market data provider ---
    # bybit = the ONLY source (product spec: XAUUSDT via Bybit v5). The engine
    # must analyse the same market the user trades — no cross-exchange fallback
    # (the OKX spot-gold option carried a ~0.6% basis vs the Bybit perp and was
    # removed on purpose; on restricted networks the UI shows a stale status
    # instead of silently switching instruments).
    market_data_provider: str = "bybit"
    symbol: str = "XAUUSDT"
    ws_upstream_enabled: bool = True
    backfill_limit: int = 300  # candles per timeframe fetched on startup / reconnect

    # --- Trading defaults (conservative) ---
    default_timeframe: str = "15m"
    risk_percent: float = 0.5  # % of equity risked per trade
    account_equity: float = 10000.0
    min_rr: float = 1.5  # mandatory gate
    max_chase_atr: float = 1.5  # max ATRs price may run away while still waiting for retest
    expiry_bars: int = 24  # scenario TTL in bars of the working timeframe

    # --- Fees (public tier-1 defaults; verified from provider docs, configurable) ---
    taker_fee_rate: float = 0.00055  # 0.055% bybit linear default
    maker_fee_rate: float = 0.0002
    slippage_ticks: int = 1

    # --- Signal scoring weights (must sum to 100) ---
    score_weights_json: str = (
        '{"trend_alignment":12,"market_structure":13,"liquidity":8,"sweep":13,'
        '"mss":13,"displacement":9,"retest_quality":9,"risk_reward":12,'
        '"market_regime":5,"data_quality":6}'
    )
    min_score: float = 60.0

    # --- Notifications ---
    web_push_public_key: Optional[str] = None  # VAPID keys for real push (set on your server)
    web_push_private_key: Optional[str] = None
    webhook_url: Optional[str] = None  # generic webhook (e.g. ntfy/Telegram bridge)

    @property
    def db_url(self) -> str:
        return self.database_url or "sqlite:///./data/easymoney.db"

    @property
    def score_weights(self) -> dict:
        w = json.loads(self.score_weights_json)
        total = sum(w.values())
        if abs(total - 100) > 0.01:
            raise ValueError(f"score weights must sum to 100, got {total}")
        return w

    @property
    def cors_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
