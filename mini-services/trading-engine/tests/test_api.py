"""API integration tests — full request cycle with a deterministic test provider.

The fake provider implements the MarketDataProvider interface with synthetic
series. This is a TEST fixture only; the live app uses real exchange feeds.
"""
from __future__ import annotations

import math
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.providers.base import MarketDataProvider, Ticker
from app.schemas import Candle, InstrumentSpec
from tests.fixtures import trending


class FakeProvider(MarketDataProvider):
    name = "fake"

    async def ping(self):
        return True

    async def fetch_instrument(self, symbol: str) -> InstrumentSpec:
        return InstrumentSpec(
            provider=self.name, symbol=symbol, product_type="LinearPerp",
            trading_status="Trading", base_asset="XAU", quote_asset="USDT",
            tick_size=0.01, qty_step=0.001, min_qty=0.01, max_qty=100.0,
            min_notional=5.0, contract_multiplier=1.0, taker_fee_rate=0.00055,
            maker_fee_rate=0.0002, verified_at=datetime.utcnow(),
        )

    async def fetch_klines(self, symbol, timeframe, limit):
        cs = trending(max(limit, 300) + 20, drift=0.4)
        return cs[-limit:] if limit else cs

    async def fetch_ticker(self, symbol):
        return Ticker(symbol=symbol, price=trending(10, drift=0.4)[-1].c)

    def ws_url(self):
        return "ws://fake"

    def ws_subscriptions(self, symbol, timeframe):
        return {}

    def parse_ws_message(self, raw):
        return []


@pytest.fixture(scope="module")
def client():
    import asyncio
    import app.providers.manager as mgr
    from app.config import settings
    from app.market.feed import feed

    fake = FakeProvider()

    async def _fake_resolve():
        mgr.manager.provider = fake
        mgr.manager.symbol = "XAUUSDT"
        mgr.manager.selection_note = "test fixture"
        mgr.manager.bybit_blocked = False
        return fake

    # patch provider resolution BEFORE lifespan runs
    mgr.manager.resolve = _fake_resolve
    settings.ws_upstream_enabled = False  # deterministic REST polling against the fake

    from app.main import app, store

    with TestClient(app) as c:  # lifespan: backfill from the fake provider
        # build orchestrator state immediately (lifespan defers it 6s)
        from app.services.orchestrator import init_orchestrator
        init_orchestrator(store)
        yield c


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert data["provider"] == "fake"
    assert data["symbol"] == "XAUUSDT"


def test_instrument_specs_verified(client):
    r = client.get("/api/instrument")
    assert r.status_code == 200
    spec = r.json()
    assert spec["tick_size"] == 0.01
    assert spec["qty_step"] == 0.001
    assert spec["trading_status"] == "Trading"


def test_market_state_and_klines(client):
    r = client.get("/api/market/state")
    assert r.status_code == 200
    st = r.json()
    assert st["symbol"] == "XAUUSDT"
    assert st["price"] is not None
    r = client.get("/api/market/klines?tf=15m&limit=50")
    data = r.json()
    assert len(data["candles"]) == 50
    ts = [c["t"] for c in data["candles"]]
    assert ts == sorted(ts), "candles must be time-ordered"


def test_analysis_snapshot(client):
    r = client.get("/api/analysis")
    assert r.status_code == 200
    data = r.json()
    assert "regime" in data and "structure" in data
    assert data["regime"]["regime"] in (
        "TRENDING", "RANGING", "HIGH_VOLATILITY", "LOW_VOLATILITY", "TRANSITION",
    )


def test_signals_and_journal_endpoints(client):
    assert client.get("/api/signals").status_code == 200
    assert client.get("/api/signals/latest").status_code == 200
    assert client.get("/api/journal").status_code == 200
    assert client.get("/api/analytics").status_code == 200


def test_settings_roundtrip(client):
    r = client.get("/api/settings")
    assert r.status_code == 200
    cur = r.json()
    assert "risk_percent" in cur
    r = client.put("/api/settings", json={"risk_percent": 0.75})
    assert r.status_code == 200
    assert r.json()["risk_percent"] == 0.75
    # invalid risk rejected
    r = client.put("/api/settings", json={"risk_percent": 50})
    assert r.status_code == 422


def test_backtest_endpoint(client):
    r = client.post("/api/backtest/run", json={"timeframe": "15m", "bars": 300, "allow_walk_forward": False})
    assert r.status_code == 200, r.text
    rep = r.json()["report"]
    assert "trades" in rep and "no_lookahead" in rep
