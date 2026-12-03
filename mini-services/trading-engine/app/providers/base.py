"""Market data provider abstraction.

Every provider answers three questions with REAL verified data:
  1. What are the actual instrument specs?   -> fetch_instrument()
  2. What were the historical candles?       -> fetch_klines()
  3. What is the live quote / how to stream? -> fetch_ticker() / ws endpoints

Nothing is ever assumed: specs come from the exchange API response.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import httpx

from app.schemas import Candle, InstrumentSpec

# Supported timeframes -> provider-native codes are mapped in each provider.
SUPPORTED_TIMEFRAMES: Dict[str, int] = {
    "1m": 60_000,
    "5m": 300_000,
    "15m": 900_000,
    "1h": 3_600_000,
    "4h": 14_400_000,
    "1d": 86_400_000,
}

# Working timeframe -> higher-timeframe used for trend alignment
HTF_MAP: Dict[str, str] = {
    "1m": "15m",
    "5m": "1h",
    "15m": "4h",
    "1h": "1d",
    "4h": "1d",
    "1d": "1d",
}


class ProviderError(Exception):
    pass


@dataclass
class Ticker:
    symbol: str
    price: float
    bid: Optional[float] = None
    ask: Optional[float] = None
    change_pct_24h: Optional[float] = None
    ts: int = field(default_factory=lambda: int(time.time() * 1000))


class MarketDataProvider:
    """Base class / interface for market data sources."""

    name: str = "base"
    fee_note: str = "public tier-1 default"

    def __init__(self, timeout: float = 8.0):
        self._client = httpx.AsyncClient(timeout=timeout, headers={"User-Agent": "EasyMoneyPro/1.0"})

    async def close(self) -> None:
        await self._client.aclose()

    async def _get(self, url: str, params: Optional[dict] = None) -> dict:
        resp = await self._client.get(url, params=params)
        resp.raise_for_status()
        return resp.json()

    # --- interface ---
    async def ping(self) -> bool:
        raise NotImplementedError

    async def fetch_instrument(self, symbol: str) -> InstrumentSpec:
        raise NotImplementedError

    async def fetch_klines(self, symbol: str, timeframe: str, limit: int) -> List[Candle]:
        raise NotImplementedError

    async def fetch_ticker(self, symbol: str) -> Ticker:
        raise NotImplementedError

    # --- websocket wiring (provider specific) ---
    async def ws_ok(self, timeout: float = 5.0) -> bool:
        """True when the upstream WS handshake actually succeeds from this
        host. REST-only reachability is NOT enough for a 'live' price: some
        networks geo-block the streaming handshake while REST keeps working,
        which leaves the price crawling on the REST fallback cadence."""
        try:
            import websockets

            async with websockets.connect(self.ws_url(), ping_interval=None, close_timeout=2) as ws:
                await ws.close()
            return True
        except Exception:
            return False

    def ws_url(self) -> str:
        raise NotImplementedError

    def ws_subscriptions(self, symbol: str, timeframe: str) -> dict:
        """Payload to send over the WS to subscribe to kline + trade streams."""
        raise NotImplementedError

    def ws_ping_frames(self) -> Tuple[dict, float]:
        """(ping payload, interval seconds)."""
        return {"op": "ping"}, 20.0

    def parse_ws_message(self, raw: str) -> List[dict]:
        """Normalise a raw upstream WS frame into events:
        [{'type':'candle','tf':..., 'candle': Candle}, {'type':'ticker', ...}]
        Only CLOSED candles are marked closed=True.
        """
        raise NotImplementedError

    def interval_code(self, timeframe: str) -> str:
        raise NotImplementedError

    @staticmethod
    def _ms(tf: str) -> int:
        if tf not in SUPPORTED_TIMEFRAMES:
            raise ProviderError(f"unsupported timeframe {tf}")
        return SUPPORTED_TIMEFRAMES[tf]
