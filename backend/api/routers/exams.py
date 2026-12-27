"""Exam management routes (Stage 8.4-F; UX-2B scoping)."""

from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.authorization import require_exam_read
from api.dependencies import get_db, require_role
from api.errors import APIError
from api.models.user import User
from api.schemas.exam import (
    ExamCreate,
    ExamRead,
    ExamUpdate,
    PaginatedResponse,
)
from api.services.exam_service import (
    ConflictError,
    ExamArchivedError,
    ExamNotDeletableError,
    ExamNotEditableError,
    ExamService,
    InvalidStatusTransitionError,
)


router = APIRouter(tags=["exams"])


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
    assigned_supervisor_id = (
        None if current_user.role == "administrator"
        else current_user.id
    )
    try:
        items, total = service.list_exams(
            db,
            limit=limit,
            offset=offset,
            status=status_filter,
            assigned_supervisor_id=assigned_supervisor_id,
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
    current_user: User = Depends(require_role("administrator")),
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
    require_exam_read(db, current_user, exam)
    return ExamRead.model_validate(exam)


@router.patch("/exams/{exam_id}", response_model=ExamRead)
def update_exam(
    exam_id: str,
    payload: ExamUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    service = ExamService()
    exam = service.get_exam(db, exam_id)
    if exam is None:
        raise APIError(404, "not_found", "Exam not found.")

    fields = payload.model_dump(exclude_unset=True)
    try:
        updated = service.update_exam(db, exam, **fields)
    except ExamArchivedError as exc:
        raise APIError(409, "exam_archived", str(exc))
    except ExamNotEditableError as exc:
        raise APIError(409, "exam_not_editable", str(exc))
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
    current_user: User = Depends(require_role("administrator")),
):
    service = ExamService()
    exam = service.get_exam(db, exam_id)
    if exam is None:
        raise APIError(404, "not_found", "Exam not found.")

    try:
        service.delete_exam(db, exam)
    except ExamNotDeletableError as exc:
        raise APIError(409, "exam_not_deletable", str(exc))
    except ConflictError as exc:
        raise APIError(409, "conflict", str(exc))
    except (IntegrityError, ValueError) as exc:
        raise APIError(409, "conflict", str(exc))

    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
