"""WebSocket routes for real-time monitoring updates."""

import json
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from api import dependencies as deps
from api.dependencies import get_settings
from api.models.auth_session import AuthSession
from api.models.user import User
from api.security import decode_access_token
from api.websocket_manager import manager

logger = logging.getLogger(__name__)

router = APIRouter(tags=["websocket"])


def _as_utc(value):
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


async def _authenticate(websocket: WebSocket, token: str | None):
    if not token:
        await websocket.close(code=4401)
        return None
    app_settings = get_settings(websocket)
    if not app_settings.jwt_secret:
        await websocket.close(code=1011)
        return None
    try:
        payload = decode_access_token(
            token,
            secret=app_settings.jwt_secret,
            algorithm=app_settings.jwt_algorithm,
        )
    except Exception:
        await websocket.close(code=4401)
        return None
    subject = payload.get("sub")
    session_id = payload.get("jti")
    if not isinstance(subject, str) or not subject:
        await websocket.close(code=4401)
        return None
    try:
        session_factory = deps.get_session_factory()
        db = session_factory()
    except Exception:
        await websocket.close(code=1011)
        return None
    try:
        user = db.get(User, subject)
        auth_session = None
        if isinstance(session_id, str) and session_id:
            auth_session = db.get(AuthSession, session_id)
    except Exception:
        user = None
        auth_session = None
    finally:
        db.close()
    if user is None or user.status != "active":
        await websocket.close(code=4401)
        return None
    if auth_session is not None:
        now = datetime.now(timezone.utc)
        if (
            auth_session.user_id != subject
            or _as_utc(auth_session.expires_at) <= now
            or auth_session.revoked_at is not None
        ):
            await websocket.close(code=4401)
            return None
    return user


@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    token: str | None = Query(default=None),
):
    user = await _authenticate(websocket, token)
    if user is None:
        return

    await manager.connect(websocket)
    try:
        while True:
            try:
                raw = await websocket.receive_text()
            except WebSocketDisconnect:
                break
            try:
                message = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send_json(
                    {"type": "error", "detail": "invalid json"}
                )
                continue

            action = message.get("action")
            if action == "subscribe":
                channel = message.get("channel")
                if isinstance(channel, str) and channel:
                    await manager.subscribe(websocket, channel)
                    await websocket.send_json(
                        {"type": "subscribed", "channel": channel}
                    )
            elif action == "unsubscribe":
                channel = message.get("channel")
                if isinstance(channel, str) and channel:
                    await manager.unsubscribe(websocket, channel)
                    await websocket.send_json(
                        {"type": "unsubscribed", "channel": channel}
                    )
            elif action == "ping":
                await websocket.send_json({"type": "pong"})
            elif action == "live_frame":
                channel = message.get("channel")
                frame_data = message.get("frame")
                if (
                    isinstance(channel, str)
                    and channel.startswith("monitoring:")
                    and isinstance(frame_data, str)
                    and frame_data.startswith("data:image/jpeg;base64,")
                    and len(frame_data) <= 150_000
                ):
                    await manager.broadcast(
                        channel,
                        {
                            "type": "live_frame",
                            "channel": channel,
                            "frame": frame_data,
                        },
                    )
            elif action == "chat_message":
                channel = message.get("channel")
                text = message.get("text")
                if (
                    isinstance(channel, str)
                    and (
                        channel.startswith("monitoring:")
                        or channel.startswith("exam-session:")
                    )
                    and isinstance(text, str)
                    and 1 <= len(text.strip()) <= 1000
                ):
                    await manager.broadcast(
                        channel,
                        {
                            "type": "chat_message",
                            "channel": channel,
                            "sender_id": user.id,
                            "sender_name": user.full_name,
                            "sender_role": user.role,
                            "text": text.strip(),
                            "sent_at": datetime.now(timezone.utc).isoformat(),
                        },
                    )
            else:
                await websocket.send_json(
                    {"type": "error", "detail": "unknown action"}
                )
    except WebSocketDisconnect:
        pass
    finally:
        await manager.disconnect(websocket)
