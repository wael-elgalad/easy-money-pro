"""Easy Money Pro — FastAPI application entrypoint.

Startup sequence:
  1. resolve the market data provider (bybit per spec; okx gold fallback when
     bybit is unreachable from the network, e.g. in this sandbox);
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
    provider = await manager.resolve()
    await manager.verify_instrument()
    await feed.start(["15m", "1h", "4h", "1d"])

    from app.services.orchestrator import init_orchestrator

    def _rebuild_when_seeded():
        try:
            init_orchestrator(store)
        except Exception:
            logging.getLogger("emp.startup").exception("orchestrator init failed (will retry on next closed candle)")

    loop = asyncio.get_event_loop()
    # give backfill a moment, then build engine state
    loop.call_later(6, _rebuild_when_seeded)
    logging.getLogger("emp.startup").info(
        "Easy Money Pro backend up — provider=%s symbol=%s tick=%s",
        provider.name, manager.symbol, manager.spec.tick_size if manager.spec else "?",
    )
    yield
    # --- shutdown ---
    await feed.stop()
    await provider.close()


app = FastAPI(title=settings.app_name, version=settings.version, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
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
