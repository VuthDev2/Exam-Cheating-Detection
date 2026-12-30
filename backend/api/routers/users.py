"""User administration routes (Stage 8.4-E)."""

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.dependencies import get_db, require_role
from api.errors import APIError
from api.models.auth_session import AuthSession
from api.models.login_attempt import LoginAttempt
from api.models.user import User
from api.schemas.user import (
    UserCreate,
    UserPasswordReset,
    UserRead,
    UserUpdate,
)
from api.services.user_service import (
    LastAdministratorError,
    SupervisorHasActiveAssignmentsError,
    UserService,
)

router = APIRouter(tags=["users"])


@router.get("/users", response_model=list[UserRead])
def list_users(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    role: Literal["student", "supervisor", "administrator"] | None = Query(
        default=None
    ),
    status_filter: Literal["active", "disabled"] | None = Query(
        default=None, alias="status"
    ),
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_role("administrator")),
):
    service = UserService()
    try:
        users = service.list_users(
            db, limit=limit, offset=offset, role=role, status=status_filter
        )
    except ValueError as exc:
        raise APIError(400, "bad_request", str(exc))
    return [UserRead.model_validate(user) for user in users]


@router.post(
    "/users", response_model=UserRead, status_code=status.HTTP_201_CREATED
)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_role("administrator")),
):
    service = UserService()
    try:
        user = service.create_user(
            db,
            email=payload.email,
            full_name=payload.full_name,
            password=payload.password,
            role=payload.role,
        )
    except IntegrityError:
        raise APIError(
            409, "duplicate_email", "Email already exists."
        )
    except ValueError as exc:
        raise APIError(400, "bad_request", str(exc))

    db.commit()
    db.refresh(user)
    return UserRead.model_validate(user)


@router.get("/users/{user_id}", response_model=UserRead)
def get_user(
    user_id: str,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_role("administrator")),
):
    user = db.get(User, user_id)
    if user is None:
        raise APIError(404, "not_found", "User not found.")
    return UserRead.model_validate(user)


@router.patch("/users/{user_id}", response_model=UserRead)
def update_user(
    user_id: str,
    payload: UserUpdate,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_role("administrator")),
):
    user = db.get(User, user_id)
    if user is None:
        raise APIError(404, "not_found", "User not found.")

    service = UserService()
    try:
        updated = service.update_user(
            db,
            user,
            full_name=payload.full_name,
            role=payload.role,
            status=payload.status,
        )
    except LastAdministratorError as exc:
        raise APIError(409, "conflict", str(exc))
    except SupervisorHasActiveAssignmentsError as exc:
        raise APIError(
            409, "supervisor_has_active_assignments", str(exc)
        )
    except ValueError as exc:
        raise APIError(400, "bad_request", str(exc))

    if payload.status == "disabled":
        try:
            sessions = db.scalars(
                select(AuthSession).where(
                    AuthSession.user_id == user.id,
                    AuthSession.revoked_at.is_(None),
                )
            ).all()
            for session in sessions:
                session.revoked_at = datetime.now(timezone.utc)
            db.flush()
        except Exception:
            db.rollback()
            raise
    db.commit()
    db.refresh(updated)
    return UserRead.model_validate(updated)


@router.post(
    "/users/{user_id}/password-reset",
    status_code=status.HTTP_204_NO_CONTENT,
)
def reset_user_password(
    user_id: str,
    payload: UserPasswordReset,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_role("administrator")),
):
    user = db.get(User, user_id)
    if user is None:
        raise APIError(404, "not_found", "User not found.")

    service = UserService()
    try:
        service.reset_password(db, user, password=payload.password)
        # Old sign-in sessions must stop working after a reset.
        now = datetime.now(timezone.utc)
        sessions = db.scalars(
            select(AuthSession).where(
                AuthSession.user_id == user.id,
                AuthSession.revoked_at.is_(None),
            )
        ).all()
        for session in sessions:
            session.revoked_at = now
        # Clear failed-login counters so the user can sign in with the new
        # password.
        account_key = f"account:{user.email.strip().lower()}"
        db.query(LoginAttempt).filter(
            LoginAttempt.key == account_key
        ).delete()
    except ValueError as exc:
        db.rollback()
        raise APIError(400, "bad_request", str(exc))

    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: str,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_role("administrator")),
):
    user = db.get(User, user_id)
    if user is None:
        raise APIError(404, "not_found", "User not found.")

    service = UserService()
    try:
        service.delete_user(db, user)
    except LastAdministratorError as exc:
        raise APIError(409, "conflict", str(exc))
    except IntegrityError:
        raise APIError(
            409, "conflict", "User is referenced by existing records."
        )
    except ValueError as exc:
        raise APIError(400, "bad_request", str(exc))

    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)