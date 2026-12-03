"""OKX v5 market data provider — FALLBACK gold feed.

The sandbox network blocks all Bybit domains (CloudFront 403), so the manager
falls back to OKX SPOT XAUT-USDT: Tether Gold, 1 token = 1 troy troy ounce of
gold, which tracks XAUUSD closely (verified live: XAUT ~3656 vs XAUUSD ~3658).
This keeps the whole platform running on REAL market data with zero mock data.
On your own server set MARKET_DATA_PROVIDER=bybit to use XAUUSDT per spec.

REST  : GET /api/v5/public/instruments | /api/v5/market/candles | tickers
WS    : wss://ws.okx.com:8443/ws/v5/public  (candle{bar},{inst}, tickers,{inst})
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime, timezone
from typing import List

from app.config import settings
from app.providers.base import MarketDataProvider, ProviderError
from app.schemas import Candle, InstrumentSpec

log = logging.getLogger("emp.okx")

REST_BASE = "https://www.okx.com"
WS_URL = "wss://ws.okx.com:8443/ws/v5/public"

INTERVAL_MAP = {"1m": "1m", "5m": "5m", "15m": "15m", "1h": "1H", "4h": "4H", "1d": "1Dutc"}


class OkxProvider(MarketDataProvider):
    name = "okx"
    fee_note = "okx spot tier-1: maker 0.08% / taker 0.1%"

    def interval_code(self, timeframe: str) -> str:
        if timeframe not in INTERVAL_MAP:
            raise ProviderError(f"unsupported timeframe {timeframe}")
        return INTERVAL_MAP[timeframe]

    async def ping(self) -> bool:
        """Probe the market-DATA endpoint (candles) — same rationale as the
        bybit ping fix: the feed must be able to deliver actual klines."""
        try:
            data = await self._get(
                f"{REST_BASE}/api/v5/market/candles",
                params={"instId": settings.fallback_symbol, "bar": "15m", "limit": 2},
            )
            rows = data.get("data") or []
            return data.get("code") == "0" and len(rows) > 0
        except Exception as e:
            log.info("okx ping failed: %s", e)
            return False

    async def fetch_instrument(self, symbol: str) -> InstrumentSpec:
        data = await self._get(
            f"{REST_BASE}/api/v5/public/instruments",
            params={"instType": "SPOT", "instId": symbol},
        )
        if data.get("code") != "0" or not data.get("data"):
            raise ProviderError(f"okx instrument {symbol} not found: {data.get('msg')}")
        it = data["data"][0]
        return InstrumentSpec(
            provider=self.name,
            symbol=it["instId"],
            product_type="Spot",
            trading_status=it.get("state", "unknown"),
            base_asset=it.get("baseCcy", ""),
            quote_asset=it.get("quoteCcy", "USDT"),
            tick_size=float(it["tickSz"]),
            qty_step=float(it["lotSz"]),
            min_qty=float(it["minSz"]),
            max_qty=float(it.get("maxMktSz", 0) or 0),
            # okx spot min notional ~5 USDT (doc default — the old `and 5 or 5`
            # expression was dead code that always produced 5)
            min_notional=5.0,
            contract_multiplier=1.0,
            taker_fee_rate=0.001,
            maker_fee_rate=0.0008,
            fee_source="okx spot tier-1 published rates",
            verified_at=datetime.now(timezone.utc),
        )

    async def fetch_klines(self, symbol: str, timeframe: str, limit: int) -> List[Candle]:
        """Paginated fetch — /market/candles gives the recent window (with the
        live confirm flag), /market/history-candles pages back in time so the
        backtester gets real depth (up to ~1500 bars)."""
        need = max(1, min(limit, 1500))
        now_ms = int(time.time() * 1000)
        tf_ms = self._ms(timeframe)
        raw: List[list] = []
        seen: set = set()

        # 1) recent window (freshest, includes the still-open candle)
        try:
            data = await self._get(
                f"{REST_BASE}/api/v5/market/candles",
                params={"instId": symbol, "bar": self.interval_code(timeframe),
                        "limit": min(300, need)},
            )
            if data.get("code") == "0":
                for row in data["data"]:
                    if row[0] not in seen:
                        seen.add(row[0])
                        raw.append(row)
        except Exception as e:
            log.warning("okx recent candles failed: %s", e)

        # 2) page backwards through history for depth
        after = raw[-1][0] if raw else None
        guard = 0
        while len(raw) < need and guard < 20:
            guard += 1
            params = {"instId": symbol, "bar": self.interval_code(timeframe), "limit": 100}
            if after:
                params["after"] = after
            try:
                data = await self._get(f"{REST_BASE}/api/v5/market/history-candles", params=params)
            except Exception as e:
                log.warning("okx history candles failed: %s", e)
                break
            if data.get("code") != "0" or not data.get("data"):
                break
            rows = data["data"]
            for row in rows:
                if row[0] not in seen:
                    seen.add(row[0])
                    raw.append(row)
            after = rows[-1][0]
            if len(rows) < 100:
                break
            await asyncio.sleep(0.12)  # okx history rate limit: 20 req / 2s

        out: List[Candle] = []
        for row in raw:  # [ts, o, h, l, c, vol, volCcy, volCcyQuote, confirm]
            confirmed = row[8] == "1"
            out.append(Candle(
                t=int(row[0]), o=float(row[1]), h=float(row[2]), l=float(row[3]),
                c=float(row[4]), v=float(row[5]),
                closed=confirmed,
            ))
        # safety: anything whose bucket already ended is closed even if confirm lagged
        for c in out:
            if c.t + tf_ms <= now_ms:
                c.closed = True
        out.sort(key=lambda x: x.t)
        return out

    async def fetch_ticker(self, symbol: str) -> "Ticker":  # noqa: F821
        from app.providers.base import Ticker

        data = await self._get(f"{REST_BASE}/api/v5/market/ticker", params={"instId": symbol})
        if data.get("code") != "0" or not data.get("data"):
            raise ProviderError(f"okx ticker error: {data.get('msg')}")
        t = data["data"][0]
        open24 = float(t.get("open24h") or 0)
        last = float(t["last"])
        return Ticker(
            symbol=symbol,
            price=last,
            bid=float(t["bidPx"]) if t.get("bidPx") else None,
            ask=float(t["askPx"]) if t.get("askPx") else None,
            change_pct_24h=((last - open24) / open24 * 100) if open24 else None,
            ts=int(t.get("ts") or time.time() * 1000),
        )

    # --- WS wiring ---
    def ws_url(self) -> str:
        return WS_URL

    def ws_subscriptions(self, symbol: str, timeframe: str) -> dict:
        return {"op": "subscribe", "args": [f"candle{self.interval_code(timeframe)}:{symbol}", f"tickers:{symbol}"]}

    def parse_ws_message(self, raw: str) -> List[dict]:
        if raw in ("pong", "ping"):
            return []
        try:
            msg = json.loads(raw)
        except (ValueError, TypeError):
            return []
        events: List[dict] = []
        arg = msg.get("arg", {})
        ch, inst = arg.get("channel", ""), arg.get("instId", "")
        for row in msg.get("data", []):
            if ch.startswith("candle"):
                # [ts, o, h, l, c, vol, volCcy, volCcyQuote, confirm]
                tf = {v: k for k, v in INTERVAL_MAP.items()}.get(ch.replace("candle", "").split(":")[0], "")
                events.append(
                    {
                        "type": "candle",
                        "tf": tf,
                        "symbol": inst,
                        "candle": Candle(
                            t=int(row[0]),
                            o=float(row[1]),
                            h=float(row[2]),
                            l=float(row[3]),
                            c=float(row[4]),
                            v=float(row[5]),
                            closed=row[8] == "1",
                        ),
                    }
                )
            elif ch == "tickers":
                last = float(row["last"])
                open24 = float(row.get("open24h") or 0)
                events.append(
                    {
                        "type": "ticker",
                        "symbol": inst,
                        "price": last,
                        "bid": float(row["bidPx"]) if row.get("bidPx") else None,
                        "ask": float(row["askPx"]) if row.get("askPx") else None,
                        "change_pct_24h": ((last - open24) / open24 * 100) if open24 else None,
                        "ts": int(row.get("ts") or time.time() * 1000),
                    }
                )
        return events
