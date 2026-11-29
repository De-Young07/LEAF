"""Small WebSocket event hub for live command, field, and connector updates."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket


class EventHub:
    def __init__(self) -> None:
        self.connections: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.connections.add(websocket)
        await websocket.send_json({"type": "connected", "at": self._now(), "message": "LEAF live command feed connected"})

    def disconnect(self, websocket: WebSocket) -> None:
        self.connections.discard(websocket)

    async def broadcast(self, event_type: str, payload: dict[str, Any]) -> None:
        event = {"type": event_type, "at": self._now(), "payload": payload}
        failed: list[WebSocket] = []
        for websocket in self.connections:
            try:
                await websocket.send_text(json.dumps(event, ensure_ascii=False))
            except Exception:
                failed.append(websocket)
        for websocket in failed:
            self.connections.discard(websocket)

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()
