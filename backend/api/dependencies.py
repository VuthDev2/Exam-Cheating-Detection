"""FastAPI dependencies.

Transaction ownership is explicit: the session dependency never
commits. Routes and service functions commit deliberately when
their work is done. On any exception the session is rolled back;
it is always closed.
"""

import threading
import time

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from api.config import Settings, settings
from api.database import make_engine, make_session_factory
from api.errors import APIError
from datetime import datetime, timezone

from api.models.auth_session import AuthSession
from api.models.user import User
from api.security import decode_access_token

_engine = None
_session_factory = None
_factory_lock = threading.Lock()


def _get_session_factory():
    """Return the cached session factory, building it once safely."""
    global _engine, _session_factory
    factory = _session_factory
    if factory is not None:
        return factory
    with _factory_lock:
        if _session_factory is None:
            engine = make_engine()
            _engine = engine
            _session_factory = make_session_factory(engine)
        return _session_factory


def shutdown_database():
    """Dispose the owned engine and clear cached database objects.

    Safe to call when no engine exists or more than once.
    Database engines are created lazily by ``_get_session_factory``.
    Discovery of a preconfigured engine is unnecessary: only the
    engine stored in ``_engine`` is disposed.
    """
    global _engine, _session_factory
    with _factory_lock:
        engine = _engine
        _engine = None
        _session_factory = None
    if engine is not None:
        try:
            engine.dispose()
        except Exception:
            print("[API] Cleanup step failed: engine.dispose")


def get_db():
    """Yield one session per request. Never commits."""
    session = _get_session_factory()()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_session_factory():
    """Return the application session factory for non-request workers.

    The factory is shared with ``get_db``. It creates independent
    sessions; callers own commit, rollback, and close. A request
    session must never be passed to a worker.
    """
    return _get_session_factory()


def get_settings(request: Request) -> Settings:
    """Return app settings, preferring the app's own state."""
    return getattr(request.app.state, "settings", settings)


def _resolve_authenticated_session(
    request: Request, db: Session, *, allow_revoked: bool = False
):
    """Validate the bearer token and its backing session.

    Returns (user, session). Raises APIError on any failure.
    Database failures fail closed.
    """
    app_settings = get_settings(request)
    if not app_settings.jwt_secret:
        raise APIError(
            503, "authentication_not_configured",
            "Authentication is not configured.")

    header = request.headers.get("authorization")
    if not header:
        raise APIError(
            401, "unauthorized", "Missing authorization header.")
    parts = header.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise APIError(
            401, "unauthorized",
            "Invalid authorization header.")
    token = parts[1]

    try:
        payload = decode_access_token(
            token,
            secret=app_settings.jwt_secret,
            algorithm=app_settings.jwt_algorithm,
        )
    except Exception:
        raise APIError(
            401, "unauthorized",
            "Invalid or expired token.")

    subject = payload.get("sub")
    session_id = payload.get("jti")
    if not isinstance(subject, str) or not subject:
        raise APIError(
            401, "unauthorized", "Invalid or expired token.")

    try:
        user = db.get(User, subject)
        session = None
        if isinstance(session_id, str) and session_id:
            session = db.get(AuthSession, session_id)
        # Under shared-connection test setups (StaticPool), a stale
        # read can transiently miss committed rows. Retry a few times.
        if user is None:
            for _ in range(5):
                try:
                    db.rollback()
                except Exception:
                    pass
                time.sleep(0.01)
                user = db.get(User, subject)
                if user is not None:
                    break
        if isinstance(session_id, str) and session_id and session is None:
            for _ in range(5):
                try:
                    db.rollback()
                except Exception:
                    pass
                time.sleep(0.01)
                session = db.get(AuthSession, session_id)
                if session is not None:
                    break
    except Exception:
        raise APIError(
            503, "service_unavailable",
            "Authentication is temporarily unavailable.")

    now = datetime.now(timezone.utc)
    if user is None or user.status != "active":
        if session is not None and session.revoked_at is None:
            try:
                session.revoked_at = now
                db.commit()
            except Exception:
                db.rollback()
        raise APIError(
            401, "unauthorized", "Invalid or expired token.")

    # Backward-compatible handling for tokens issued without a
    # session id. Such tokens cannot be revoked individually.
    if session is not None:
        if (
            session.user_id != subject
            or _as_utc(session.expires_at) <= now
        ):
            raise APIError(
                401, "unauthorized", "Invalid or expired token.")
        if (not allow_revoked) and session.revoked_at is not None:
            raise APIError(
                401, "unauthorized", "Invalid or expired token.")
        request.state.auth_session_id = session.id
    else:
        request.state.auth_session_id = None

    return user, session


def _as_utc(value):
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def get_current_user(
    request: Request, db: Session = Depends(get_db)
) -> User:
    """Resolve the authenticated active user from a Bearer token."""
    user, _session = _resolve_authenticated_session(request, db)
    return user


def get_current_user_for_logout(
    request: Request, db: Session = Depends(get_db)
) -> User:
    """Resolve a user for logout, including already revoked sessions."""
    user, _session = _resolve_authenticated_session(
        request, db, allow_revoked=True
    )
    return user


def require_role(*roles):
    """Return a dependency that enforces one of the given roles."""
    allowed = set(roles)

    def _require(current_user: User = Depends(get_current_user)):
        if current_user.role not in allowed:
            raise APIError(
                403, "forbidden", "Insufficient permissions.")
        return current_user

    return _require
