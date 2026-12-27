"""Authentication routes (Stage 8.4-D)."""

import ipaddress
import logging
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.config import Settings
from api.dependencies import (
    get_current_user,
    get_current_user_for_logout,
    get_db,
    get_settings,
)
from api.errors import APIError
from api.models.auth_session import AuthSession
from api.models.login_attempt import LoginAttempt
from api.models.user import User
from api.schemas.auth import LoginRequest, TokenResponse
from api.schemas.user import UserRead
from api.security import (
    create_access_token,
    dummy_password_hash,
    verify_password,
)

router = APIRouter(tags=["auth"])


def _client_ip(request: Request, settings: Settings) -> str:
    remote = request.client.host if request.client else None
    if remote is not None and remote in set(settings.trusted_proxy_ips):
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            candidate = forwarded.split(",")[0].strip()
            try:
                ipaddress.ip_address(candidate)
                return candidate
            except ValueError:
                pass
    return remote or "unknown"


def _rate_limit_keys(request: Request, email: str, settings: Settings):
    ip = _client_ip(request, settings)
    normalized_email = email.strip().lower()
    return f"ip:{ip}", f"account:{normalized_email}"


def _cutoff(now: datetime, window_seconds: int) -> datetime:
    return now - timedelta(seconds=window_seconds)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _recent_attempts(
    db: Session, key: str, cutoff: datetime
) -> list[datetime]:
    rows = db.scalars(
        select(LoginAttempt.created_at).where(
            LoginAttempt.key == key
        )
    ).all()
    result = []
    for value in rows:
        normalized = _as_utc(value)
        if normalized >= cutoff:
            result.append(normalized)
    return result


def _count_attempts(
    db: Session, key: str, cutoff: datetime
) -> int:
    return len(_recent_attempts(db, key, cutoff))


def _oldest_attempt(
    db: Session, key: str, cutoff: datetime
) -> datetime | None:
    attempts = _recent_attempts(db, key, cutoff)
    return min(attempts) if attempts else None


def _record_attempt(db: Session, key: str) -> None:
    db.add(LoginAttempt(key=key))


def _clear_account_attempts(db: Session, account_key: str) -> None:
    db.query(LoginAttempt).filter(
        LoginAttempt.key == account_key
    ).delete()


@router.post("/auth/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    app_settings = get_settings(request)
    if not app_settings.jwt_secret:
        raise APIError(
            503, "authentication_not_configured",
            "Authentication is not configured.")

    if (
        app_settings.login_rate_limit_window_seconds <= 0
        or app_settings.login_rate_limit_max_attempts_per_ip <= 0
        or app_settings.login_rate_limit_max_attempts_per_account <= 0
    ):
        raise APIError(
            503, "authentication_not_configured",
            "Authentication is not configured.")

    now = datetime.now(timezone.utc)
    cutoff = _cutoff(
        now, app_settings.login_rate_limit_window_seconds)
    ip_key, account_key = _rate_limit_keys(
        request, payload.email, app_settings)

    # Rate-limit storage is part of abuse protection. A read failure
    # means the configured protection cannot be evaluated safely, so
    # the request is rejected with a controlled service error instead
    # of being treated as unlimited.
    rate_limited = False
    retry_after = 1
    storage_unavailable = False
    try:
        ip_count = _count_attempts(db, ip_key, cutoff)
        account_count = _count_attempts(db, account_key, cutoff)
        if ip_count >= app_settings.login_rate_limit_max_attempts_per_ip:
            rate_limited = True
            oldest = _oldest_attempt(db, ip_key, cutoff)
        elif account_count >= app_settings.login_rate_limit_max_attempts_per_account:
            rate_limited = True
            oldest = _oldest_attempt(db, account_key, cutoff)
        else:
            oldest = None
        if rate_limited:
            if oldest is not None:
                retry_after = int(
                    (
                        oldest
                        + timedelta(
                            seconds=app_settings.login_rate_limit_window_seconds
                        )
                        - now
                    ).total_seconds()
                )
            if retry_after < 1:
                retry_after = 1
    except Exception as error:
        storage_unavailable = True
        logger.error(
            "Login rate-limit storage unavailable: %s",
            type(error).__name__,
        )

    if storage_unavailable:
        raise APIError(
            503, "authentication_unavailable",
            "Authentication is temporarily unavailable.")

    if rate_limited:
        raise APIError(
            429, "rate_limited", "Too many login attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    user = db.scalars(
        select(User).where(User.email == payload.email)
    ).first()

    password_ok = False
    if user is None:
        # Equalize timing for unknown emails.
        verify_password(payload.password, dummy_password_hash())
    else:
        password_ok = verify_password(payload.password, user.password_hash)

    if (
        user is None
        or not password_ok
        or user.status != "active"
    ):
        try:
            _record_attempt(db, ip_key)
            _record_attempt(db, account_key)
            db.commit()
        except Exception as error:
            db.rollback()
            logger.warning(
                "Failed login attempt could not be recorded: %s",
                type(error).__name__,
            )
        raise APIError(
            401, "unauthorized", "Invalid email or password.")

    try:
        _clear_account_attempts(db, account_key)
        db.commit()
    except Exception as error:
        db.rollback()
        logger.warning(
            "Login rate-limit counters could not be cleared: %s",
            type(error).__name__,
        )

    expires_at = now + timedelta(
        minutes=app_settings.jwt_access_token_expire_minutes)
    session = AuthSession(
        user_id=user.id, expires_at=expires_at)
    db.add(session)
    try:
        db.commit()
        db.refresh(session)
    except Exception:
        db.rollback()
        raise APIError(
            503, "service_unavailable",
            "Authentication is temporarily unavailable.")

    token = create_access_token(
        subject=user.id,
        secret=app_settings.jwt_secret,
        algorithm=app_settings.jwt_algorithm,
        expires_minutes=app_settings.jwt_access_token_expire_minutes,
        jti=session.id,
    )
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=app_settings.jwt_access_token_expire_minutes * 60,
        user=UserRead.model_validate(user),
    )


@router.get("/auth/me", response_model=UserRead)
def me(current_user: User = Depends(get_current_user)):
    return UserRead.model_validate(current_user)


def _now() -> datetime:
    return datetime.now(timezone.utc)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
@router.post(
    "/auth/signout", status_code=status.HTTP_204_NO_CONTENT,
    include_in_schema=False)
@router.post(
    "/auth/revoke", status_code=status.HTTP_204_NO_CONTENT,
    include_in_schema=False)
def logout(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user_for_logout),
):
    session_id = getattr(request.state, "auth_session_id", None)
    if session_id:
        try:
            session = db.get(AuthSession, session_id)
            if session is not None and session.revoked_at is None:
                session.revoked_at = _now()
                db.commit()
        except Exception:
            db.rollback()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/auth/logout-all", status_code=status.HTTP_204_NO_CONTENT,
    include_in_schema=False)
@router.post(
    "/auth/revoke-all", status_code=status.HTTP_204_NO_CONTENT,
    include_in_schema=False)
@router.post(
    "/auth/sessions/revoke-all", status_code=status.HTTP_204_NO_CONTENT,
    include_in_schema=False)
def logout_all(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        sessions = db.scalars(
            select(AuthSession).where(
                AuthSession.user_id == current_user.id,
                AuthSession.revoked_at.is_(None),
            )
        ).all()
        for session in sessions:
            session.revoked_at = _now()
        db.commit()
    except Exception:
        db.rollback()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/auth/sessions")
@router.get(
    "/auth/me/sessions", include_in_schema=False)
def list_sessions(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    sessions = db.scalars(
        select(AuthSession).where(
            AuthSession.user_id == current_user.id
        )
    ).all()
    result = []
    for session in sessions:
        result.append({
            "id": session.id,
            "user_id": session.user_id,
            "created_at": session.created_at.isoformat()
            if session.created_at else None,
            "expires_at": session.expires_at.isoformat()
            if session.expires_at else None,
            "revoked_at": session.revoked_at.isoformat()
            if session.revoked_at else None,
            "active": session.revoked_at is None,
        })
    return result


@router.delete(
    "/auth/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT)
@router.post(
    "/auth/sessions/{session_id}/revoke",
    status_code=status.HTTP_204_NO_CONTENT,
    include_in_schema=False)
@router.post(
    "/auth/revoke/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    include_in_schema=False)
def revoke_session(
    session_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        session = db.get(AuthSession, session_id)
        if (
            session is None
            or session.user_id != current_user.id
        ):
            raise APIError(404, "not_found", "Session not found.")
        if session.revoked_at is None:
            session.revoked_at = _now()
            db.commit()
    except APIError:
        raise
    except Exception:
        db.rollback()
        raise APIError(
            503, "service_unavailable",
            "Authentication is temporarily unavailable.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)