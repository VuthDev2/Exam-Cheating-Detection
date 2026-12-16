"""Exam management routes (Stage 8.4-F)."""

from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.dependencies import get_db, require_role
from api.errors import APIError
from api.models.exam import Exam
from api.models.user import User
from api.schemas.exam import (
    ExamCreate,
    ExamRead,
    ExamUpdate,
    PaginatedResponse,
)
from api.services.exam_service import (
    ConflictError,
    ExamService,
    InvalidStatusTransitionError,
)


router = APIRouter(tags=["exams"])


def can_manage_exam(user: User, exam: Exam) -> bool:
    if user.role == "administrator":
        return True
    if user.role == "supervisor":
        return exam.created_by == user.id
    return False


@router.get("/exams", response_model=PaginatedResponse[ExamRead])
def list_exams(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status_filter: Literal["draft", "published", "archived"] | None = Query(
        default=None, alias="status"
    ),
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_role("administrator", "supervisor")
    ),
):
    service = ExamService()
    created_by = (
        None if current_user.role == "administrator"
        else current_user.id
    )
    try:
        items, total = service.list_exams(
            db,
            limit=limit,
            offset=offset,
            status=status_filter,
            created_by=created_by,
        )
    except ValueError as exc:
        raise APIError(400, "bad_request", str(exc))
    return PaginatedResponse[ExamRead](
        items=[ExamRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/exams", response_model=ExamRead, status_code=status.HTTP_201_CREATED
)
def create_exam(
    payload: ExamCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_role("administrator", "supervisor")
    ),
):
    service = ExamService()
    try:
        exam = service.create_exam(
            db,
            title=payload.title,
            description=payload.description,
            scheduled_start=payload.scheduled_start,
            scheduled_end=payload.scheduled_end,
            duration_minutes=payload.duration_minutes,
            status=payload.status,
            created_by=current_user.id,
        )
    except (IntegrityError, ValueError) as exc:
        raise APIError(400, "bad_request", str(exc))
    db.commit()
    db.refresh(exam)
    return ExamRead.model_validate(exam)


@router.get("/exams/{exam_id}", response_model=ExamRead)
def get_exam(
    exam_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_role("administrator", "supervisor")
    ),
):
    service = ExamService()
    exam = service.get_exam(db, exam_id)
    if exam is None:
        raise APIError(404, "not_found", "Exam not found.")
    if not can_manage_exam(current_user, exam):
        raise APIError(403, "forbidden", "Insufficient permissions.")
    return ExamRead.model_validate(exam)


@router.patch("/exams/{exam_id}", response_model=ExamRead)
def update_exam(
    exam_id: str,
    payload: ExamUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_role("administrator", "supervisor")
    ),
):
    service = ExamService()
    exam = service.get_exam(db, exam_id)
    if exam is None:
        raise APIError(404, "not_found", "Exam not found.")
    if not can_manage_exam(current_user, exam):
        raise APIError(403, "forbidden", "Insufficient permissions.")

    fields = payload.model_dump(exclude_unset=True)
    try:
        updated = service.update_exam(db, exam, **fields)
    except InvalidStatusTransitionError as exc:
        raise APIError(
            409, "invalid_status_transition", str(exc)
        )
    except (IntegrityError, ValueError) as exc:
        raise APIError(400, "bad_request", str(exc))
    db.commit()
    db.refresh(updated)
    return ExamRead.model_validate(updated)


@router.delete(
    "/exams/{exam_id}", status_code=status.HTTP_204_NO_CONTENT
)
def delete_exam(
    exam_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_role("administrator", "supervisor")
    ),
):
    service = ExamService()
    exam = service.get_exam(db, exam_id)
    if exam is None:
        raise APIError(404, "not_found", "Exam not found.")
    if not can_manage_exam(current_user, exam):
        raise APIError(403, "forbidden", "Insufficient permissions.")

    try:
        service.delete_exam(db, exam)
    except ConflictError as exc:
        raise APIError(409, "conflict", str(exc))
    except (IntegrityError, ValueError) as exc:
        raise APIError(409, "conflict", str(exc))

    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)