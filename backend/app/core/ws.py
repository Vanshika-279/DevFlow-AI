"""WebSocket connection manager for real-time project & agent updates."""

import asyncio
import json
import logging
from typing import Dict, Set
from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:
    """Manages active WebSocket connections grouped by project_id and global org channels."""

    def __init__(self) -> None:
        self._channels: Dict[str, Set[WebSocket]] = {}
        self._lock = asyncio.Lock()

    async def connect(self, channel: str, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._channels.setdefault(channel, set()).add(websocket)

    async def disconnect(self, channel: str, websocket: WebSocket) -> None:
        async with self._lock:
            conns = self._channels.get(channel)
            if conns:
                conns.discard(websocket)
                if not conns:
                    del self._channels[channel]

    async def broadcast(self, channel: str, event_type: str, data: dict) -> None:
        message = json.dumps({"type": event_type, "channel": channel, "data": data})
        async with self._lock:
            conns = list(self._channels.get(channel, set()))
        stale: list[WebSocket] = []
        for ws in conns:
            try:
                await ws.send_text(message)
            except Exception:
                stale.append(ws)
        if stale:
            async with self._lock:
                for ws in stale:
                    ch = self._channels.get(channel)
                    if ch:
                        ch.discard(ws)

    def broadcast_sync(self, channel: str, event_type: str, data: dict) -> None:
        """Fire-and-forget wrapper callable from synchronous worker/service code."""
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self.broadcast(channel, event_type, data))
        except RuntimeError:
            pass


ws_manager = ConnectionManager()
