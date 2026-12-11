"""Event bus (core banking + app telemetry stream) and WebSocket hub (live UI updates)."""
from __future__ import annotations

import asyncio
import json
import logging

from fastapi import WebSocket

from .utils import iso, now

log = logging.getLogger("novabank.events")


class EventBus:
    def __init__(self) -> None:
        self.queue: asyncio.Queue[dict] = asyncio.Queue()

    def publish(self, event_type: str, **payload) -> None:
        self.queue.put_nowait({"type": event_type, "ts": iso(now()), **payload})

    async def get(self) -> dict:
        return await self.queue.get()


class Hub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.clients.discard(ws)

    async def broadcast(self, message: dict) -> None:
        if not self.clients:
            return
        data = json.dumps(message, default=str)
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_text(data)
            except Exception:  # client went away
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)

    async def refresh(self) -> None:
        await self.broadcast({"type": "refresh"})
