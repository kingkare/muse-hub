"""In-process WebSocket connection manager scoped by channel subscription."""

import logging
from typing import Any

from fastapi import WebSocket
from fastapi.encoders import jsonable_encoder

logger = logging.getLogger("muse.realtime")


class ConnectionManager:
    """Track sockets and the set of channels each one subscribed to."""

    def __init__(self) -> None:
        self._subscriptions: dict[WebSocket, set[int]] = {}

    @property
    def connection_count(self) -> int:
        """Number of currently accepted sockets."""
        return len(self._subscriptions)

    async def connect(self, websocket: WebSocket) -> None:
        """Accept a socket and start with no channel subscriptions."""
        await websocket.accept()
        self._subscriptions[websocket] = set()

    def disconnect(self, websocket: WebSocket) -> None:
        """Drop a socket and all of its subscriptions."""
        self._subscriptions.pop(websocket, None)

    async def subscribe(self, websocket: WebSocket, channel_id: int) -> None:
        """Subscribe a connected socket to one channel."""
        if websocket in self._subscriptions:
            self._subscriptions[websocket].add(channel_id)

    async def unsubscribe(self, websocket: WebSocket, channel_id: int) -> None:
        """Remove one channel subscription."""
        if websocket in self._subscriptions:
            self._subscriptions[websocket].discard(channel_id)

    async def broadcast(self, channel_id: int, kind: str, payload: dict[str, Any]) -> None:
        """Send a standard event to every socket subscribed to the channel."""
        event = jsonable_encoder({"type": "event", "channel_id": channel_id, "event": {"kind": kind, "payload": payload}})
        dead: list[WebSocket] = []
        for websocket, channels in list(self._subscriptions.items()):
            if channel_id not in channels:
                continue
            try:
                await websocket.send_json(event)
            except Exception:
                dead.append(websocket)
        for websocket in dead:
            self.disconnect(websocket)

    async def broadcast_event(self, channel_id: int, kind: str, payload: dict[str, Any]) -> None:
        """Backward-compatible alias used by future bridge code."""
        await self.broadcast(channel_id, kind, payload)


manager = ConnectionManager()
