"""WebSocket routes for real-time monitoring updates."""

import asyncio
import json
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from api import dependencies as deps
from api.authorization import is_assigned_supervisor
from api.dependencies import get_settings
from api.models.auth_session import AuthSession
from api.models.monitoring_session import MonitoringSession
from api.models.participant import Participant
from api.models.user import User
from api.security import decode_access_token
from api.websocket_manager import manager

logger = logging.getLogger(__name__)

router = APIRouter(tags=["websocket"])

AUTH_TIMEOUT_SECONDS = 5.0

# WebRTC signaling limits. Offers and answers carry SDP text; candidates are
# small JSON objects. Keep both bounded so a client cannot flood the channel.
WEBRTC_PEER_ID_MAX_LENGTH = 64
WEBRTC_SDP_MAX_LENGTH = 20_000
WEBRTC_CANDIDATE_MAX_LENGTH = 2_000


def _is_valid_peer_id(value: object) -> bool:
    return (
        isinstance(value, str)
        and 1 <= len(value) <= WEBRTC_PEER_ID_MAX_LENGTH
    )


def _is_valid_signal(role: str, kind: object, message: dict) -> bool:
    if kind == "offer":
        sdp = message.get("sdp")
        return (
            role == "student"
            and isinstance(sdp, str)
            and 0 < len(sdp) <= WEBRTC_SDP_MAX_LENGTH
        )
    if kind == "answer":
        sdp = message.get("sdp")
        return (
            role in ("administrator", "supervisor")
            and isinstance(sdp, str)
            and 0 < len(sdp) <= WEBRTC_SDP_MAX_LENGTH
        )
    if kind == "ice":
        candidate = message.get("candidate")
        if not isinstance(candidate, dict):
            return False
        try:
            encoded = json.dumps(candidate)
        except (TypeError, ValueError):
            return False
        return len(encoded) <= WEBRTC_CANDIDATE_MAX_LENGTH
    return False


def _as_utc(value):
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _verify_token_and_session(websocket: WebSocket, token: str | None) -> tuple[User | None, int | None]:
    """Validate JWT and its backing AuthSession.

    Returns (user, close_code). On failure, user is None and close_code
    is the WebSocket close code to send.
    """
    if not token:
        return None, 4401
    app_settings = get_settings(websocket)
    if not app_settings.jwt_secret:
        return None, 1011
    try:
        payload = decode_access_token(
            token,
            secret=app_settings.jwt_secret,
            algorithm=app_settings.jwt_algorithm,
        )
    except Exception:
        return None, 4401

    subject = payload.get("sub")
    session_id = payload.get("jti")
    if (
        not isinstance(subject, str)
        or not subject
        or not isinstance(session_id, str)
        or not session_id
    ):
        return None, 4401

    try:
        session_factory = deps.get_session_factory()
        db = session_factory()
    except Exception:
        return None, 1011

    try:
        user = db.get(User, subject)
        auth_session = db.get(AuthSession, session_id)
    except Exception:
        return None, 1011
    finally:
        db.close()

    if user is None or user.status != "active":
        return None, 4401
    if auth_session is None:
        return None, 4401

    now = datetime.now(timezone.utc)
    if (
        auth_session.user_id != subject
        or _as_utc(auth_session.expires_at) <= now
        or auth_session.revoked_at is not None
    ):
        return None, 4401
    return user, None


def _authorize_channel(user_id: str, channel: str, action: str) -> bool:
    """Verify the user is permitted to perform `action` on `channel`."""
    if not isinstance(channel, str) or ":" not in channel:
        return False
    prefix, target_id = channel.split(":", 1)
    if not target_id:
        return False

    try:
        session_factory = deps.get_session_factory()
        db = session_factory()
    except Exception:
        return False

    try:
        user = db.get(User, user_id)
        if user is None or user.status != "active":
            return False

        if prefix == "monitoring":
            monitoring_session = db.get(MonitoringSession, target_id)
            if monitoring_session is None:
                return False
            participant = db.get(
                Participant, monitoring_session.participant_id
            )
            if participant is None:
                return False

            if action == "live_frame":
                # Only the student owning the monitoring session may
                # stream their own live camera frames.
                return (
                    user.role == "student"
                    and participant.student_id == user.id
                )

            if user.role == "administrator":
                return True
            if user.role == "supervisor":
                return is_assigned_supervisor(
                    db, user, participant.exam_session_id
                )
            if user.role == "student":
                return participant.student_id == user.id
            return False

        if prefix == "exam-session":
            if action == "live_frame":
                return False
            if user.role == "administrator":
                return True
            if user.role == "supervisor":
                return is_assigned_supervisor(db, user, target_id)
            if user.role == "student":
                participant_id = db.scalar(
                    select(Participant.id)
                    .where(
                        Participant.exam_session_id == target_id,
                        Participant.student_id == user.id,
                    )
                    .limit(1)
                )
                return participant_id is not None
            return False

        return False
    except Exception:
        logger.debug("WebSocket channel authorization failed", exc_info=True)
        return False
    finally:
        db.close()


@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    token: str | None = Query(default=None),
):
    user: User | None = None
    if token is not None:
        user, close_code = _verify_token_and_session(websocket, token)
        if user is None:
            await websocket.close(code=close_code or 4401)
            return
        await manager.connect(websocket)
    else:
        await manager.connect(websocket)
        try:
            raw_auth = await asyncio.wait_for(
                websocket.receive_text(),
                timeout=AUTH_TIMEOUT_SECONDS,
            )
            auth_msg = json.loads(raw_auth)
        except (asyncio.TimeoutError, WebSocketDisconnect, json.JSONDecodeError):
            await websocket.close(code=4401)
            return
        if not isinstance(auth_msg, dict) or auth_msg.get("action") != "auth":
            await websocket.close(code=4401)
            return
        user, close_code = _verify_token_and_session(
            websocket, auth_msg.get("token")
        )
        if user is None:
            await websocket.close(code=close_code or 4401)
            return
        await websocket.send_json({"type": "authenticated"})

    # Live frames arrive many times per second. Remember channels that this
    # connection may already stream to, so a permission query does not run on
    # every frame.
    authorized_live_frame_channels: set[str] = set()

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

            if not isinstance(message, dict):
                await websocket.send_json(
                    {"type": "error", "detail": "invalid message"}
                )
                continue

            action = message.get("action")
            if action == "subscribe":
                channel = message.get("channel")
                if not isinstance(channel, str) or not channel:
                    await websocket.send_json(
                        {"type": "error", "detail": "invalid channel"}
                    )
                    continue
                if not _authorize_channel(user.id, channel, "subscribe"):
                    await websocket.send_json(
                        {"type": "error", "detail": "forbidden"}
                    )
                    continue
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
                    if channel not in authorized_live_frame_channels:
                        if not _authorize_channel(user.id, channel, "live_frame"):
                            await websocket.send_json(
                                {"type": "error", "detail": "forbidden"}
                            )
                            continue
                        authorized_live_frame_channels.add(channel)
                    await manager.broadcast(
                        channel,
                        {
                            "type": "live_frame",
                            "channel": channel,
                            "frame": frame_data,
                        },
                        exclude=websocket,
                    )
            elif action == "webrtc_request":
                channel = message.get("channel")
                peer_id = message.get("peer_id")
                if (
                    not isinstance(channel, str)
                    or not channel.startswith("monitoring:")
                    or not _is_valid_peer_id(peer_id)
                ):
                    await websocket.send_json(
                        {"type": "error", "detail": "invalid message"}
                    )
                    continue
                # Only a viewer (administrator or supervisor) may ask the
                # student to start a WebRTC stream.
                if user.role not in ("administrator", "supervisor"):
                    await websocket.send_json(
                        {"type": "error", "detail": "forbidden"}
                    )
                    continue
                if not _authorize_channel(user.id, channel, "subscribe"):
                    await websocket.send_json(
                        {"type": "error", "detail": "forbidden"}
                    )
                    continue
                await manager.broadcast(
                    channel,
                    {
                        "type": "webrtc_request",
                        "channel": channel,
                        "peer_id": peer_id,
                    },
                    exclude=websocket,
                )
            elif action == "webrtc_signal":
                channel = message.get("channel")
                peer_id = message.get("peer_id")
                kind = message.get("kind")
                if (
                    not isinstance(channel, str)
                    or not channel.startswith("monitoring:")
                    or not _is_valid_peer_id(peer_id)
                    or not _is_valid_signal(user.role, kind, message)
                ):
                    await websocket.send_json(
                        {"type": "error", "detail": "invalid message"}
                    )
                    continue
                if not _authorize_channel(user.id, channel, "webrtc"):
                    await websocket.send_json(
                        {"type": "error", "detail": "forbidden"}
                    )
                    continue
                relay: dict = {
                    "type": "webrtc_signal",
                    "channel": channel,
                    "peer_id": peer_id,
                    "kind": kind,
                }
                if kind in ("offer", "answer"):
                    relay["sdp"] = message["sdp"]
                else:
                    relay["candidate"] = message["candidate"]
                await manager.broadcast(channel, relay, exclude=websocket)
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
                    if not _authorize_channel(user.id, channel, "chat_message"):
                        await websocket.send_json(
                            {"type": "error", "detail": "forbidden"}
                        )
                        continue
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
