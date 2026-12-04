"""Bybit v5 market data provider — PRIMARY source (product spec: Bybit XAUUSDT).

REST  : GET /v5/market/instruments-info | /v5/market/kline | /v5/market/tickers
WS    : wss://stream.bybit.com/v5/public/linear  (kline.{tf}.{symbol}, publicTrade.{symbol})

Specs are read from the API response — tick size, qty step, min qty, max qty,
min notional, product type and trading status are never assumed.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import List, Optional

from app.config import settings
from app.providers.base import MarketDataProvider, ProviderError
from app.schemas import Candle, InstrumentSpec

log = logging.getLogger("emp.bybit")

REST_BASE = "https://api.bybit.com"
WS_URL = "wss://stream.bybit.com/v5/public/linear"

# app timeframe -> bybit v5 interval code
INTERVAL_MAP = {"1m": "1", "5m": "5", "15m": "15", "1h": "60", "4h": "240", "1d": "D"}


class BybitProvider(MarketDataProvider):
    name = "bybit"

    def interval_code(self, timeframe: str) -> str:
        if timeframe not in INTERVAL_MAP:
            raise ProviderError(f"unsupported timeframe {timeframe}")
        return INTERVAL_MAP[timeframe]

    async def ping(self) -> bool:
        """Probe the market-DATA endpoint (klines), not just public time — some
        networks allow metadata routes while geo-blocking market data (403 on
        /kline), which made `auto` pick a provider that could not actually
        deliver candles (exact failure seen in this sandbox)."""
        try:
            data = await self._get(
                f"{REST_BASE}/v5/market/kline",
                params={"category": "linear", "symbol": settings.symbol, "interval": "15", "limit": 2},
            )
            rows = (data.get("result") or {}).get("list") or []
            return data.get("retCode") == 0 and len(rows) > 0
        except Exception as e:  # network/DNS/geo-block
            log.info("bybit ping failed: %s", e)
            return False

    async def fetch_instrument(self, symbol: str) -> InstrumentSpec:
        data = await self._get(
            f"{REST_BASE}/v5/market/instruments-info",
            params={"category": "linear", "symbol": symbol},
        )
        if data.get("retCode") != 0 or not data.get("result", {}).get("list"):
            raise ProviderError(f"bybit instrument {symbol} not found: {data.get('retMsg')}")
        it = data["result"]["list"][0]
        lot = it.get("lotSizeFilter", {})
        price = it.get("priceFilter", {})
        return InstrumentSpec(
            provider=self.name,
            symbol=it["symbol"],
            product_type=it.get("contractType", "LinearPerp"),
            trading_status=it.get("status", "Unknown"),
            base_asset=it.get("baseCoin", ""),
            quote_asset=it.get("quoteCoin", "USDT"),
            tick_size=float(price.get("tickSize", 0)),
            qty_step=float(lot.get("qtyStep", 0)),
            min_qty=float(lot.get("minTradingQty", 0)),
            max_qty=float(lot.get("maxTradingQty", 0)),
            min_notional=float(lot.get("minNotionalValue", 0) or 0),
            contract_multiplier=float(it.get("contractEqValue", 1) or 1) if it.get("contractEqValue") else 1.0,
            taker_fee_rate=0.00055,
            maker_fee_rate=0.0002,
            fee_source="bybit public tier-1 default (verify in account)",
            verified_at=datetime.now(timezone.utc),
        )

    async def fetch_klines(self, symbol: str, timeframe: str, limit: int) -> List[Candle]:
        data = await self._get(
            f"{REST_BASE}/v5/market/kline",
            params={
                "category": "linear",
                "symbol": symbol,
                "interval": self.interval_code(timeframe),
                "limit": min(limit, 1000),
            },
        )
        if data.get("retCode") != 0:
            raise ProviderError(f"bybit kline error: {data.get('retMsg')}")
        out: List[Candle] = []
        for row in data["result"]["list"]:  # rows: [start, open, high, low, close, volume, turnover], newest first
            out.append(
                Candle(
                    t=int(row[0]),
                    o=float(row[1]),
                    h=float(row[2]),
                    l=float(row[3]),
                    c=float(row[4]),
                    v=float(row[5]),
                    # closed is recomputed from the bucket boundary below —
                    # the old `... or True` expression here was dead code
                    closed=True,
                )
            )
        # The newest row can be the still-open candle; mark it via bucket boundary:
        now_ms = int(__import__("time").time() * 1000)
        for c in out:
            c.closed = (c.t + self._ms(timeframe)) <= now_ms
        out.sort(key=lambda x: x.t)
        return out

    async def fetch_ticker(self, symbol: str) -> "Ticker":  # noqa: F821
        from app.providers.base import Ticker

        data = await self._get(f"{REST_BASE}/v5/market/tickers", params={"category": "linear", "symbol": symbol})
        if data.get("retCode") != 0 or not data["result"]["list"]:
            raise ProviderError(f"bybit ticker error: {data.get('retMsg')}")
        t = data["result"]["list"][0]
        return Ticker(
            symbol=symbol,
            price=float(t["lastPrice"]),
            bid=float(t["bid1Price"]) if t.get("bid1Price") else None,
            ask=float(t["ask1Price"]) if t.get("ask1Price") else None,
            change_pct_24h=float(t["price24hPcnt"]) * 100 if t.get("price24hPcnt") is not None else None,
        )

    # --- WS wiring ---
    def ws_url(self) -> str:
        return WS_URL

    def ws_subscriptions(self, symbol: str, timeframe: str) -> dict:
        return {
            "op": "subscribe",
            "args": [f"kline.{self.interval_code(timeframe)}.{symbol}", f"publicTrade.{symbol}"],
        }

    def parse_ws_message(self, raw: str) -> List[dict]:
        try:
            msg = json.loads(raw)
        except (ValueError, TypeError):
            return []
        if msg.get("op") == "pong" or msg.get("op") == "ping":
            return []
        events: List[dict] = []
        if msg.get("topic", "").startswith("kline."):
            parts = msg["topic"].split(".")
            tf_code, sym = parts[1], parts[2]
            tf = {v: k for k, v in INTERVAL_MAP.items()}.get(tf_code)
            for row in msg.get("data", []):
                # Bybit v5 WS kline rows are DICTS with named keys:
                # {"start", "open", "high", "low", "close", "volume",
                #  "turnover", "confirm", "timestamp"} — unlike the REST
                # /v5/market/kline rows which are arrays. The old code
                # indexed row[0..6], raising KeyError: 0 on the FIRST
                # kline message and killing the upstream WS on every
                # reconnect (engine silently fell back to REST-only).
                if isinstance(row, dict):
                    candle = Candle(
                        t=int(row["start"]),
                        o=float(row["open"]),
                        h=float(row["high"]),
                        l=float(row["low"]),
                        c=float(row["close"]),
                        v=float(row["volume"]),
                        closed=bool(row.get("confirm", False)),
                    )
                else:  # defensive: array-style rows if ever delivered
                    candle = Candle(
                        t=int(row[0]),
                        o=float(row[1]),
                        h=float(row[2]),
                        l=float(row[3]),
                        c=float(row[4]),
                        v=float(row[5]),
                        closed=bool(row[7]) if len(row) > 7 else False,
                    )
                events.append({"type": "candle", "tf": tf, "symbol": sym, "candle": candle})
        elif msg.get("topic", "").startswith("publicTrade."):
            sym = msg["topic"].split(".", 1)[1]
            for trade in msg.get("data", []):
                events.append({"type": "ticker", "symbol": sym, "price": float(trade["p"]), "ts": int(trade["T"])})
        return events
