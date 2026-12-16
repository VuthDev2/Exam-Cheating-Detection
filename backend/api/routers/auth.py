"""Authentication routes (Stage 8.4-D)."""

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.dependencies import get_current_user, get_db, get_settings
from api.errors import APIError
from api.models.user import User
from api.schemas.auth import LoginRequest, TokenResponse
from api.schemas.user import UserRead
from api.security import (
    create_access_token,
    dummy_password_hash,
    verify_password,
)

router = APIRouter(tags=["auth"])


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
        raise APIError(
            401, "unauthorized", "Invalid email or password.")

    token = create_access_token(
        subject=user.id,
        secret=app_settings.jwt_secret,
        algorithm=app_settings.jwt_algorithm,
        expires_minutes=app_settings.jwt_access_token_expire_minutes,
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
