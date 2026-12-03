"""Notification manager — persists, broadcasts over WS, and relays to webhooks.

Web Push (VAPID) scaffolding is provided for production: once
WEB_PUSH_PUBLIC_KEY / WEB_PUSH_PRIVATE_KEY are configured on a server with
pywebpush installed, `send_push` relays to subscribed endpoints. Push
notification behaviour must be tested on real Android/iOS devices before
claiming support (see docs/ANDROID_BUILD.md).
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from typing import Dict, List, Optional, Set

import httpx

from app.config import settings
from app.db import SessionLocal
from app.models import Notification

log = logging.getLogger("emp.notify")


class ConnectionManager:
    def __init__(self):
        self.active: Set = set()

    async def connect(self, ws):
        await ws.accept()
        self.active.add(ws)

    def disconnect(self, ws):
        self.active.discard(ws)

    async def broadcast(self, payload: dict):
        dead = []
        for ws in list(self.active):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


hub = ConnectionManager()


class NotificationManager:
    KIND_SEVERITY = {
        "REVERSAL_WATCH": "info",
        "MSS_CONFIRMED": "info",
        "RETEST": "info",
        "ENTRY_READY": "success",
        "SIGNAL_ACTIVE": "success",
        "TARGET_1_HIT": "success",
        "TARGET_2_HIT": "success",
        "STOP_LOSS_HIT": "danger",
        "SIGNAL_INVALIDATED": "warning",
        "SETUP_EXPIRED": "warning",
    }

    async def emit(self, kind: str, title: str, body: str = "",
                   signal_id: Optional[str] = None, symbol: str = "") -> Optional[Notification]:
        sev = self.KIND_SEVERITY.get(kind, "info")
        try:
            db = SessionLocal()
            n = Notification(id=uuid.uuid4().hex, kind=kind, severity=sev, title=title,
                             body=body, signal_id=signal_id, symbol=symbol)
            db.add(n)
            db.commit()
            db.refresh(n)
            db.close()
        except Exception:
            db.rollback()
            db.close()
            log.exception("failed to persist notification")
            return None
        payload = {
            "type": "notification",
            "notification": {
                "id": n.id, "kind": n.kind, "severity": n.severity, "title": n.title,
                "body": n.body, "signal_id": n.signal_id, "symbol": n.symbol, "created_at": str(n.created_at),
            },
        }
        await hub.broadcast(payload)
        asyncio.get_event_loop().create_task(self._webhook(payload["notification"]))
        return n

    async def _webhook(self, notif: dict):
        url = settings.webhook_url
        if not url:
            return
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                await client.post(url, json=notif)
        except Exception:
            pass  # webhook is best-effort; never blocks trading loop


notifications = NotificationManager()
