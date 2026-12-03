"""MarketFeed — keeps the CandleStore in sync with the exchange.

Responsibilities:
  - REST backfill on startup for every working timeframe (+ HTF chain);
  - upstream WebSocket with automatic reconnect (exponential backoff, capped);
  - provider-level ping/keepalive frames;
  - gap repair after reconnect via REST (missing/duplicated candles);
  - staleness tracking: the API never presents old data as "live".

Network reality is surfaced, not hidden: if the upstream WS is down,
market_state.ws_connected=false and clients see it immediately.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import List, Optional

import websockets

from app.config import settings
from app.market.store import CandleStore
from app.providers.base import MarketDataProvider, SUPPORTED_TIMEFRAMES
from app.providers.manager import manager

log = logging.getLogger("emp.feed")


class MarketFeed:
    def __init__(self, store: CandleStore):
        self.store = store
        self.timeframes: List[str] = ["15m", "1h", "4h", "1d"]  # working + HTF chain (config extendable)
        self.ticker = None
        self.ws_connected = False
        self.last_ws_msg_ts: Optional[int] = None
        self._task: Optional[asyncio.Task] = None
        self._stop = asyncio.Event()
        self._live_price: Optional[float] = None
        self._live_price_ts: Optional[int] = None

    # ------------------------------------------------------------------ API
    async def start(self, timeframes: Optional[List[str]] = None) -> None:
        if timeframes:
            self.timeframes = timeframes
        await self.backfill_all()
        # seed the live ticker immediately (REST) so the UI has change% and age
        await self._refresh_ticker()
        if settings.ws_upstream_enabled:
            self._task = asyncio.create_task(self._ws_loop())
            # REST belt-and-braces: keeps candles/ticker fresh even when the
            # upstream ws handshake is rejected or the feed goes quiet
            # (adaptive 5s/30s cadence — see _rest_poll_loop)
            asyncio.create_task(self._rest_poll_loop())
        else:
            self._task = asyncio.create_task(self._rest_poll_loop())

    async def _refresh_ticker(self) -> None:
        try:
            tick = await manager.provider.fetch_ticker(manager.symbol)
            self._live_price = tick.price
            self._live_price_ts = tick.ts
            self.ticker = {
                "type": "ticker", "symbol": tick.symbol, "price": tick.price,
                "bid": tick.bid, "ask": tick.ask,
                "change_pct_24h": tick.change_pct_24h, "ts": tick.ts,
            }
        except Exception as e:
            log.warning("ticker refresh failed: %s", e)

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            self._task.cancel()

    async def backfill_all(self) -> None:
        provider: MarketDataProvider = manager.provider
        for tf in self.timeframes:
            try:
                candles = await provider.fetch_klines(manager.symbol, tf, settings.backfill_limit)
                self.store.seed(manager.symbol, tf, candles)
                gaps = self.store.find_gaps(manager.symbol, tf)
                if gaps:
                    log.warning("%s %s seeded with %d gaps", manager.symbol, tf, len(gaps))
                log.info("backfill %s %s: %d candles (last closed t=%s)", manager.symbol, tf,
                         len([c for c in candles if c.closed]),
                         self.store.last_closed(manager.symbol, tf).t if self.store.last_closed(manager.symbol, tf) else None)
            except Exception as e:
                log.error("backfill failed %s %s: %s", manager.symbol, tf, e)

    async def repair_gaps(self, tf: str) -> None:
        """Fetch a fresh REST window and upsert it — heals gaps/duplicates."""
        provider = manager.provider
        try:
            candles = await provider.fetch_klines(manager.symbol, tf, settings.backfill_limit)
            for c in candles:
                self.store.upsert(manager.symbol, tf, c)
            log.info("gap repair %s %s done, gaps now: %d", manager.symbol, tf,
                     len(self.store.find_gaps(manager.symbol, tf)))
        except Exception as e:
            log.error("gap repair failed %s %s: %s", manager.symbol, tf, e)

    def live_price(self) -> Optional[float]:
        if self._live_price and self._live_price_ts and time.time() * 1000 - self._live_price_ts < 60_000:
            return self._live_price
        return self.store.last_price(manager.symbol)

    def data_age_sec(self) -> Optional[float]:
        if not self._live_price_ts:
            last = self.store.last_closed(manager.symbol, self.timeframes[0])
            return (time.time() * 1000 - last.t) / 1000 if last else None
        return (time.time() * 1000 - self._live_price_ts) / 1000

    # ------------------------------------------------------------- WS loop
    async def _ws_loop(self) -> None:
        provider = manager.provider
        backoff = 2.0
        while not self._stop.is_set():
            try:
                async with websockets.connect(provider.ws_url(), ping_interval=None, close_timeout=5) as ws:
                    self.ws_connected = True
                    backoff = 2.0
                    await ws.send(json.dumps(provider.ws_subscriptions(manager.symbol, self.timeframes[0])))
                    # subscribe remaining timeframes too (cheap)
                    for tf in self.timeframes[1:]:
                        sub = provider.ws_subscriptions(manager.symbol, tf)
                        if provider.name == "bybit":
                            sub = {"op": "subscribe", "args": [f"kline.{provider.interval_code(tf)}.{manager.symbol}"]}
                        elif provider.name == "okx":
                            sub = {"op": "subscribe", "args": [f"candle{provider.interval_code(tf)}:{manager.symbol}"]}
                        await ws.send(json.dumps(sub))
                    log.info("upstream ws connected: %s (%s %s)", provider.ws_url(), provider.name, manager.symbol)
                    # M6: heal gaps on EVERY timeframe right after (re)connect —
                    # the old code repaired only timeframes[0], and did it after
                    # the backoff sleep, before any connection existed.
                    for tf in self.timeframes:
                        await self.repair_gaps(tf)
                    ping_payload, ping_every = provider.ws_ping_frames()
                    last_ping = time.monotonic()

                    async def _pinger():
                        nonlocal last_ping
                        while True:
                            await asyncio.sleep(1.0)
                            if time.monotonic() - last_ping >= ping_every:
                                await ws.send(json.dumps(ping_payload) if isinstance(ping_payload, dict) else ping_payload)
                                last_ping = time.monotonic()

                    pinger = asyncio.create_task(_pinger())
                    try:
                        async for raw in ws:
                            self.last_ws_msg_ts = int(time.time() * 1000)
                            for evt in provider.parse_ws_message(raw if isinstance(raw, str) else raw.decode()):
                                self._handle_event(evt)
                    finally:
                        pinger.cancel()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.warning("upstream ws error: %s — reconnecting in %.0fs", e, backoff)
            finally:
                self.ws_connected = False
            await asyncio.sleep(backoff)
            backoff = min(backoff * 1.8, 60.0)
            # reconnection happens at the top of the loop; gap repair for all
            # timeframes runs right after the (re)connect above (M6)

    def _handle_event(self, evt: dict) -> None:
        if evt.get("type") == "candle" and evt.get("symbol") == manager.symbol and evt.get("tf") in SUPPORTED_TIMEFRAMES:
            self.store.upsert(evt["symbol"], evt["tf"], evt["candle"])
        elif evt.get("type") == "ticker" and evt.get("symbol") == manager.symbol:
            self._live_price = evt["price"]
            self._live_price_ts = evt.get("ts") or int(time.time() * 1000)
            self.ticker = evt

    # ------------------------------------------------- REST polling fallback
    async def _rest_poll_loop(self) -> None:
        """REST fallback for candles + ticker. Runs ALWAYS, even next to the
        upstream ws: healthy ws → 30s freshness top-up; ws down or data stale
        → 5s, so the UI never goes blind (resilience gap hit live: Bybit
        rejects the ws handshake with HTTP 403 while REST keeps working)."""
        tf = self.timeframes[0]
        while not self._stop.is_set():
            healthy = self.ws_connected and not self.store.is_stale(manager.symbol, tf, 2.0)
            try:
                candles = await manager.provider.fetch_klines(manager.symbol, tf, 3)
                for c in candles:
                    self.store.upsert(manager.symbol, tf, c)
                await self._refresh_ticker()
            except Exception as e:
                log.error("rest poll failed: %s", e)
            await asyncio.sleep(5 if not healthy else 30)


# Module-level singletons shared across the app
# (avoids circular imports: main.py, routes.py, orchestrator.py all use these)
global_store = CandleStore(maxlen=800)
feed = MarketFeed(global_store)
