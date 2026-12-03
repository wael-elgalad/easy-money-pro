"""Easy Money Pro — FastAPI application entrypoint.

Startup sequence:
  1. resolve the market data provider (bybit XAUUSDT — the ONLY source per
     product spec; no cross-exchange fallback so the engine always analyses
     the same market the user trades);
  2. verify REAL instrument specs from the exchange API;
  3. backfill historical candles (REST) and start the upstream WebSocket feed;
  4. seed DB tables and start the signal orchestrator.

WebSocket: /ws — pushes ticker, closed-candle, analysis, signal and
notification events to the mobile UI.
"""
from __future__ import annotations

import asyncio
import logging
import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    stream=sys.stdout,
)
logging.getLogger("websockets").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)

from app.api.routes import router  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import Base, engine  # noqa: E402
from app.market.feed import feed, global_store  # noqa: E402
from app.market.store import CandleStore  # noqa: E402  (re-exported for clarity)
from app.providers.manager import manager  # noqa: E402
from app.services.notifications import hub  # noqa: E402

store = global_store


@asynccontextmanager
async def lifespan(app: FastAPI):
    # --- startup ---
    Base.metadata.create_all(bind=engine)

    # Resilient market-data startup: if no provider is reachable right now
    # (network restrictions, both exchanges blocked), keep SERVING degraded
    # instead of crashing — /api/health reports provider=null and a retry
    # loop re-resolves automatically, so the UI shows a real status instead
    # of the app being down entirely.
    provider = None

    async def _resolve_with_retry() -> None:
        nonlocal provider
        while provider is None:
            try:
                p = await manager.resolve()
                await manager.verify_instrument()
                await feed.start(["15m", "1h", "4h", "1d"])
                provider = p
                logging.getLogger("emp.startup").info(
                    "market data ready — provider=%s symbol=%s tick=%s",
                    provider.name, manager.symbol, manager.spec.tick_size if manager.spec else "?",
                )
            except Exception:
                logging.getLogger("emp.startup").exception(
                    "no market data provider reachable — serving degraded; retrying in 60s",
                )
                await asyncio.sleep(60)

    _provider_task = asyncio.create_task(_resolve_with_retry())

    from app.services.orchestrator import init_orchestrator

    def _rebuild_when_seeded():
        try:
            init_orchestrator(store)
        except Exception:
            logging.getLogger("emp.startup").exception("orchestrator init failed (will retry on next closed candle)")

    loop = asyncio.get_event_loop()
    # give backfill a moment, then build engine state
    loop.call_later(6, _rebuild_when_seeded)
    logging.getLogger("emp.startup").info("Easy Money Pro backend up (market data may still be resolving)")
    yield
    # --- shutdown ---
    _provider_task.cancel()
    await feed.stop()
    if provider is not None:
        await provider.close()


app = FastAPI(title=settings.app_name, version=settings.version, lifespan=lifespan)

_cors_origins = [o for o in settings.cors_list if o != "*"]
app.add_middleware(
    CORSMiddleware,
    # M3: "*" combined with allow_credentials=True reflects ANY origin with
    # credentialed requests. Wildcard stays available for local-only setups
    # but without credentials; explicit origins keep credentials enabled.
    allow_origins=_cors_origins or ["*"],
    allow_credentials=bool(_cors_origins),
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-API-Key"],
)

app.include_router(router)


@app.get("/")
async def root():
    return {"app": settings.app_name, "docs": "/docs", "api": "/api/health"}


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await hub.connect(ws)
    try:
        # initial snapshot so the UI paints instantly
        from app.api.routes import market_state  # local import to avoid cycle

        await ws.send_json({"type": "hello", "state": await market_state()})
        while True:
            # client frames are optional (ping/pong, subscriptions later)
            raw = await ws.receive_text()
            if raw == "ping":
                await ws.send_json({"type": "pong", "time": asyncio.get_event_loop().time()})
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        hub.disconnect(ws)
