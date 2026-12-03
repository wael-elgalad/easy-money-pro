"""WS routing test: Next dev (:3000, rewrites) and gateway (:81, XTransformPort)."""
import asyncio
import json

import websockets


async def probe(url: str, label: str) -> None:
    try:
        async with websockets.connect(url, open_timeout=8) as ws:
            raw = await asyncio.wait_for(ws.recv(), timeout=8)
            msg = json.loads(raw)
            state = msg.get("state") or {}
            print(f"{label}: OK type={msg.get('type')} provider={state.get('provider')} "
                  f"price={state.get('price')}")
    except Exception as e:
        print(f"{label}: FAILED -> {type(e).__name__}: {e}")


async def main():
    await probe("ws://localhost:3000/ws?XTransformPort=3010", "Next :3000/ws (rewrites)")
    await probe("ws://localhost:81/ws?XTransformPort=3010", "Gateway :81/ws (Caddy)")


asyncio.run(main())
