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
        self._fail_streak = 0
        self._last_failover = 0.0
        self._ws_ok_ts = 0.0  # last time the upstream ws was connected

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
        # push the live ticker to connected UIs and watch provider health
        self._ws_ok_ts = time.monotonic()
        asyncio.create_task(self._ui_push_loop())
        asyncio.create_task(self._provider_health_loop())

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
                            # Bybit server pings must be answered (echo the same
                            # message back) or the server eventually drops the
                            # connection. ACK responses to OUR pings carry
                            # success:true — those must NOT be echoed (feedback loop).
                            if isinstance(raw, str) and raw.lstrip().startswith("{"):
                                try:
                                    probe = json.loads(raw)
                                except ValueError:
                                    probe = None
                                if isinstance(probe, dict) and probe.get("op") == "ping" and not probe.get("success"):
                                    await ws.send(raw)
                                    continue
                            for evt in provider.parse_ws_message(raw if isinstance(raw, str) else raw.decode()):
                                self._handle_event(evt)
                    finally:
                        pinger.cancel()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.warning(
                    "upstream ws error: %s: %r — reconnecting in %.0fs",
                    type(e).__name__, e, backoff, exc_info=True,
                )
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

    # ------------------------------------------------- UI push + health watch
    async def _ui_push_loop(self) -> None:
        """Broadcast the live ticker to connected UIs every ~2.5s.

        The app-level WebSocket previously only pushed closed-candle analysis
        (once every 15 minutes!) — the header price froze on the hello snapshot
        while the LIVE badge stayed green. This loop makes the price tick."""
        from app.services.notifications import hub  # local import avoids cycle

        while not self._stop.is_set():
            await asyncio.sleep(2.5)
            if not hub.active or self._live_price is None:
                continue
            try:
                await hub.broadcast({
                    "type": "ticker",
                    "symbol": manager.symbol,
                    "provider": manager.provider.name if manager.provider else None,
                    "price": self._live_price,
                    "bid": self.ticker.get("bid") if self.ticker else None,
                    "ask": self.ticker.get("ask") if self.ticker else None,
                    "change_pct_24h": self.ticker.get("change_pct_24h") if self.ticker else None,
                    "ts": int(time.time() * 1000),
                })
            except Exception as e:
                log.debug("ui push failed: %s", e)

    async def _provider_health_loop(self) -> None:
        """Watch feed health and surface degradation honestly — NO cross-exchange
        failover (OKX was removed: the engine must stay on Bybit XAUUSDT, the
        market the user actually trades). Two triggers: price stale ~2.5 min,
        or upstream ws not connected for 4 min while REST keeps data crawling.
        Broadcasts one notification per episode (~10 min cooldown) instead of
        silently freezing on stale data."""
        while not self._stop.is_set():
            await asyncio.sleep(20)
            if manager.provider is None:
                continue
            if self._last_failover and time.monotonic() - self._last_failover < 600:
                continue  # one notice per ~10 min per episode
            if self.ws_connected:
                self._ws_ok_ts = time.monotonic()
            age_ms = (time.time() * 1000 - self._live_price_ts) if self._live_price_ts else None
            price_dead = age_ms is not None and age_ms >= 150_000
            ws_dead = (
                settings.ws_upstream_enabled
                and not self.ws_connected
                and time.monotonic() - self._ws_ok_ts > 240
            )
            if not price_dead and not ws_dead:
                self._fail_streak = 0
                continue
            self._fail_streak += 1
            if self._fail_streak < 3:  # require ~60s of confirmed degraded feed
                continue
            log.warning(
                "feed degraded on %s (price_age=%.0fs ws_connected=%s) — REST poll keeps retrying, no fallback source",
                manager.provider.name, (age_ms or 0) / 1000, self.ws_connected,
            )
            self._fail_streak = 0
            self._last_failover = time.monotonic()
            try:
                from app.services.notifications import hub

                await hub.broadcast({
                    "type": "notification", "kind": "FEED_DEGRADED", "severity": "warning",
                    "title": "Bybit feed degraded",
                    "body": (
                        f"ws_connected={self.ws_connected}, price age {int((age_ms or 0) / 1000)}s — "
                        "REST poll keeps retrying. Data stays on XAUUSDT only (no fallback source)."
                    ),
                    "ts": int(time.time() * 1000),
                })
            except Exception:
                pass


# Module-level singletons shared across the app
# (avoids circular imports: main.py, routes.py, orchestrator.py all use these)
global_store = CandleStore(maxlen=800)
feed = MarketFeed(global_store)
