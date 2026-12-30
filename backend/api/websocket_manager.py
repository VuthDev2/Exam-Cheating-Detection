"""WebSocket connection manager with pluggable realtime backend.

By default, uses an in-memory backend suitable for single-process
deployments. When ``REDIS_URL`` is configured (and ``redis`` is
installed), ``RedisRealtimeBackend`` enables cross-worker WebSocket
broadcasts via Redis Pub/Sub and live-frame caching in Redis with TTL.
"""

import asyncio
import json
import logging
import threading
from collections import defaultdict
from typing import Any, Protocol

from fastapi import WebSocket

logger = logging.getLogger(__name__)

LIVE_FRAME_TTL_SECONDS = 30


class RealtimeBackend(Protocol):
    async def publish(
        self,
        channel: str,
        message: dict[str, Any],
        exclude: WebSocket | None = None,
    ) -> None: ...
    def set_live_frame(self, monitoring_session_id: str, data: bytes) -> None: ...
    def get_live_frame(self, monitoring_session_id: str) -> bytes | None: ...
    def clear_live_frame(self, monitoring_session_id: str) -> None: ...


class InMemoryRealtimeBackend:
    """Process-local realtime backend for single-worker deployments."""

    def __init__(self, local_manager: "ConnectionManager") -> None:
        self._manager = local_manager
        self._frames_lock = threading.Lock()
        self._frames: dict[str, bytes] = {}

    async def publish(
        self,
        channel: str,
        message: dict[str, Any],
        exclude: WebSocket | None = None,
    ) -> None:
        await self._manager.deliver_local(channel, message, exclude=exclude)

    def set_live_frame(self, monitoring_session_id: str, data: bytes) -> None:
        with self._frames_lock:
            self._frames[monitoring_session_id] = data

    def get_live_frame(self, monitoring_session_id: str) -> bytes | None:
        with self._frames_lock:
            return self._frames.get(monitoring_session_id)

    def clear_live_frame(self, monitoring_session_id: str) -> None:
        with self._frames_lock:
            self._frames.pop(monitoring_session_id, None)


class RedisRealtimeBackend:
    """Redis Pub/Sub + live-frame cache for multi-worker deployments."""

    CHANNEL_PREFIX = "kit_exam:ws:"
    FRAME_PREFIX = "kit_exam:live_frame:"

    def __init__(
        self, redis_url: str, local_manager: "ConnectionManager"
    ) -> None:
        import redis as sync_redis
        import redis.asyncio as async_redis

        self._redis_url = redis_url
        self._manager = local_manager
        self._sync = sync_redis.Redis.from_url(redis_url)
        self._async = async_redis.Redis.from_url(redis_url)
        self._subscriber_task: asyncio.Task[None] | None = None

    def ensure_listener(self, loop: asyncio.AbstractEventLoop | None) -> None:
        if loop is None or not loop.is_running():
            return
        if self._subscriber_task is not None and not self._subscriber_task.done():
            return
        self._subscriber_task = asyncio.run_coroutine_threadsafe(
            self._listen(), loop
        )  # type: ignore[assignment]

    async def _listen(self) -> None:
        pubsub = self._async.pubsub()
        await pubsub.psubscribe(f"{self.CHANNEL_PREFIX}*")
        try:
            async for raw in pubsub.listen():
                if raw.get("type") != "pmessage":
                    continue
                raw_channel = raw.get("channel")
                if isinstance(raw_channel, bytes):
                    raw_channel = raw_channel.decode("utf-8", errors="ignore")
                channel = str(raw_channel).removeprefix(self.CHANNEL_PREFIX)
                data = raw.get("data")
                if isinstance(data, bytes):
                    data = data.decode("utf-8", errors="ignore")
                try:
                    payload = json.loads(data)
                except Exception:
                    continue
                await self._manager.deliver_local(channel, payload)
        except asyncio.CancelledError:
            pass
        finally:
            await pubsub.close()

    async def publish(
        self,
        channel: str,
        message: dict[str, Any],
        exclude: WebSocket | None = None,
    ) -> None:
        payload = dict(message)
        if exclude is not None:
            payload["_exclude_socket_id"] = id(exclude)
        await self._async.publish(
            f"{self.CHANNEL_PREFIX}{channel}",
            json.dumps(payload),
        )

    def set_live_frame(self, monitoring_session_id: str, data: bytes) -> None:
        self._sync.setex(
            f"{self.FRAME_PREFIX}{monitoring_session_id}",
            LIVE_FRAME_TTL_SECONDS,
            data,
        )

    def get_live_frame(self, monitoring_session_id: str) -> bytes | None:
        return self._sync.get(f"{self.FRAME_PREFIX}{monitoring_session_id}")

    def clear_live_frame(self, monitoring_session_id: str) -> None:
        self._sync.delete(f"{self.FRAME_PREFIX}{monitoring_session_id}")


class ConnectionManager:
    def __init__(self) -> None:
        # channel -> set of websockets
        self._channels: dict[str, set[WebSocket]] = defaultdict(set)
        # websocket -> set of channels
        self._subscriptions: dict[WebSocket, set[str]] = defaultdict(set)
        self._lock = asyncio.Lock()
        self._backend: RealtimeBackend = InMemoryRealtimeBackend(self)

    def set_backend(self, backend: RealtimeBackend) -> None:
        self._backend = backend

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

    async def deliver_local(
        self,
        channel: str,
        message: dict[str, Any],
        exclude: WebSocket | None = None,
    ) -> None:
        exclude_id = None
        if isinstance(message, dict) and "_exclude_socket_id" in message:
            exclude_id = message.get("_exclude_socket_id")
            message = {
                key: value
                for key, value in message.items()
                if key != "_exclude_socket_id"
            }
        if exclude is not None:
            exclude_id = id(exclude)
        async with self._lock:
            targets = [
                ws
                for ws in self._channels.get(channel, ())
                if ws is not exclude
                and (exclude_id is None or id(ws) != exclude_id)
            ]
        if not targets:
            return

        # Send to every subscriber at the same time so that one slow or
        # stalled client cannot delay frames for the other viewers.
        async def send_one(ws: WebSocket) -> WebSocket | None:
            try:
                await ws.send_json(message)
            except Exception:
                return ws
            return None

        results = await asyncio.gather(
            *(send_one(ws) for ws in targets)
        )
        for ws in results:
            if ws is not None:
                await self.disconnect(ws)

    async def broadcast(
        self,
        channel: str,
        message: dict[str, Any],
        exclude: WebSocket | None = None,
    ) -> None:
        await self._backend.publish(channel, message, exclude=exclude)

    async def broadcast_many(
        self,
        channels: list[str],
        message: dict[str, Any],
        exclude: WebSocket | None = None,
    ) -> None:
        for channel in channels:
            await self.broadcast(channel, message, exclude=exclude)


manager = ConnectionManager()


def configure_realtime_backend(
    redis_url: str, loop: asyncio.AbstractEventLoop | None = None
) -> None:
    """Configure Redis realtime backend when REDIS_URL is provided."""
    url = (redis_url or "").strip()
    if not url:
        manager.set_backend(InMemoryRealtimeBackend(manager))
        return
    try:
        backend = RedisRealtimeBackend(url, manager)
        backend.ensure_listener(loop)
        manager.set_backend(backend)
        logger.info("Configured Redis realtime WebSocket backend.")
    except Exception as exc:
        logger.warning(
            "Failed to configure Redis realtime backend (%s); "
            "falling back to in-memory backend.",
            exc,
        )
        manager.set_backend(InMemoryRealtimeBackend(manager))


def set_live_frame(monitoring_session_id: str, data: bytes) -> None:
    """Keep only the latest JPEG frame for live supervisor viewing."""
    manager._backend.set_live_frame(monitoring_session_id, data)


def get_live_frame(monitoring_session_id: str) -> bytes | None:
    """Return the latest JPEG frame for a monitoring session."""
    return manager._backend.get_live_frame(monitoring_session_id)


def clear_live_frame(monitoring_session_id: str) -> None:
    """Discard any cached live frame when monitoring stops or ends."""
    manager._backend.clear_live_frame(monitoring_session_id)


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