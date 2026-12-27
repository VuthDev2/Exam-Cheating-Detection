"""In-memory WebSocket connection manager.

Channels are arbitrary string keys (for example ``monitoring:<id>`` or
``exam-session:<id>``). Connections are grouped by channel so a broadcast
only reaches subscribers of that channel. A connection may subscribe to
several channels at once.
"""

import asyncio
import logging
import threading
from collections import defaultdict
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:
    def __init__(self) -> None:
        # channel -> set of websockets
        self._channels: dict[str, set[WebSocket]] = defaultdict(set)
        # websocket -> set of channels
        self._subscriptions: dict[WebSocket, set[str]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            channels = list(self._subscriptions.get(websocket, ()))
            for channel in channels:
                self._channels[channel].discard(websocket)
            self._subscriptions.pop(websocket, None)

    async def subscribe(self, websocket: WebSocket, channel: str) -> None:
        async with self._lock:
            self._channels[channel].add(websocket)
            self._subscriptions[websocket].add(channel)

    async def unsubscribe(self, websocket: WebSocket, channel: str) -> None:
        async with self._lock:
            self._channels[channel].discard(websocket)
            self._subscriptions[websocket].discard(channel)

    async def broadcast(self, channel: str, message: dict[str, Any]) -> None:
        async with self._lock:
            targets = list(self._channels.get(channel, ()))
        if not targets:
            return
        stale: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(message)
            except Exception:
                stale.append(ws)
        for ws in stale:
            await self.disconnect(ws)

    async def broadcast_many(
        self, channels: list[str], message: dict[str, Any]
    ) -> None:
        for channel in channels:
            await self.broadcast(channel, message)


manager = ConnectionManager()

_live_frames_lock = threading.Lock()
_live_frames: dict[str, bytes] = {}


def set_live_frame(monitoring_session_id: str, data: bytes) -> None:
    """Keep only the latest JPEG frame in memory for live supervisor viewing."""
    with _live_frames_lock:
        _live_frames[monitoring_session_id] = data


def get_live_frame(monitoring_session_id: str) -> bytes | None:
    """Return the latest in-memory JPEG frame for a monitoring session."""
    with _live_frames_lock:
        return _live_frames.get(monitoring_session_id)


def clear_live_frame(monitoring_session_id: str) -> None:
    """Discard any cached live frame when monitoring stops or ends."""
    with _live_frames_lock:
        _live_frames.pop(monitoring_session_id, None)


def broadcast_from_sync(request, channels, message):
    """Schedule a broadcast from a synchronous request handler."""
    loop = getattr(getattr(request, "app", None), "state", None)
    loop = getattr(loop, "event_loop", None) if loop is not None else None
    if loop is None or not loop.is_running():
        return
    try:
        asyncio.run_coroutine_threadsafe(
            manager.broadcast_many(list(channels), message), loop
        )
    except Exception:
        logger.debug("WebSocket broadcast scheduling failed", exc_info=True)