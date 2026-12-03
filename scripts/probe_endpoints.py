"""Probe which market-data endpoints are actually reachable from this host.

Checks, per provider:
  - public time endpoint (what ping() used to test)
  - klines endpoint (what the feed actually needs)
  - websocket handshake (what live streaming needs)
Run: python /home/z/my-project/scripts/probe_endpoints.py
"""
import asyncio
import json

import httpx

BYBIT_REST = "https://api.bybit.com"
OKX_REST = "https://www.okx.com"


async def rest_probe(client: httpx.AsyncClient, url: str, params: dict) -> str:
    try:
        r = await client.get(url, params=params, timeout=8)
        body = (r.text or "")[:80].replace("\n", " ")
        return f"HTTP {r.status_code} — {body}"
    except Exception as e:
        return f"FAIL {type(e).__name__}: {str(e)[:80]}"


async def ws_probe(url: str, sub: dict | None = None) -> str:
    try:
        import websockets

        async with websockets.connect(url, ping_interval=None, close_timeout=3) as ws:
            if sub:
                await ws.send(json.dumps(sub))
            raw = await asyncio.wait_for(ws.recv(), timeout=8)
            return f"WS OK — first frame: {str(raw)[:80]}"
    except Exception as e:
        return f"WS FAIL {type(e).__name__}: {str(e)[:90]}"


async def main() -> None:
    async with httpx.AsyncClient() as client:
        print("== Bybit ==")
        print(" time  :", await rest_probe(client, f"{BYBIT_REST}/v5/market/time", {}))
        print(" kline :", await rest_probe(client, f"{BYBIT_REST}/v5/market/kline",
              {"category": "linear", "symbol": "XAUUSDT", "interval": "15", "limit": "2"}))
        print(" ws    :", await ws_probe("wss://stream.bybit.com/v5/public/linear"))

        print("== OKX ==")
        print(" time  :", await rest_probe(client, f"{OKX_REST}/api/v5/public/time", {}))
        print(" candle:", await rest_probe(client, f"{OKX_REST}/api/v5/market/candles",
              {"instId": "XAUT-USDT", "bar": "15m", "limit": "2"}))
        print(" ws    :", await ws_probe("wss://ws.okx.com:8443/ws/v5/public",
              {"op": "subscribe", "args": [{"channel": "candle15m", "instId": "XAUT-USDT"}]}))


asyncio.run(main())
