"""Exam session management routes (Stage 8.4-F)."""

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.dependencies import get_current_user, get_db, require_role
from api.errors import APIError
from api.models.exam import Exam
from api.models.exam_session import ExamSession
from api.models.user import User
from api.schemas.exam import (
    ExamSessionCreate,
    ExamSessionRead,
    ExamSessionUpdate,
    PaginatedResponse,
)
from api.schemas.participant import (
    ParticipantCreate,
    ParticipantRead,
    ParticipantUpdate,
)
from api.services.participant_service import (
    ParticipantNotFoundError,
    ParticipantService,
)
from api.services.exam_service import ExamSessionNotFoundError
from api.services.exam_service import (
    ConflictError,
    ExamNotFoundError,
    ExamService,
    InvalidStatusTransitionError,
)
from api.services.monitoring_session_service import (
    MonitoringSessionService,
)
from api.services.monitoring_session_status_service import (
    update_monitoring_session_status,
)
from api.dependencies import get_session_factory


def _cleanup_monitoring_worker(request, monitoring_session_id, target_status):
    """Best-effort worker stop and status update after commit."""
    registry = getattr(request.app.state, "worker_registry", None)
    if registry is not None:
        worker = registry.get(monitoring_session_id)
        if worker is not None:
            try:
                registry.stop(monitoring_session_id, timeout=5.0)
            except Exception as error:
                print(
                    "[MONITOR] Cleanup stop failed. "
                    f"session={monitoring_session_id} "
                    f"error={type(error).__name__}: {error}"
                )
    try:
        session_factory = get_session_factory()
        session = session_factory()
        try:
            monitoring_service = MonitoringSessionService()
            monitoring_session = monitoring_service.get(
                session, monitoring_session_id
            )
            if monitoring_session is None:
                return
            if monitoring_session.status not in (
                "connecting",
                "calibrating",
                "monitoring",
            ):
                return
            if monitoring_session.worker_instance_id is not None:
                update_monitoring_session_status(
                    session_factory,
                    monitoring_session_id=monitoring_session.id,
                    worker_instance_id=monitoring_session.worker_instance_id,
                    worker_generation=monitoring_session.worker_generation,
                    expected_statuses=(
                        "connecting",
                        "calibrating",
                        "monitoring",
                    ),
                    new_status=target_status,
                )
            else:
                monitoring_service.update_status(
                    session, monitoring_session, status=target_status
                )
                session.commit()
        finally:
            session.close()
    except Exception as error:
        print(
            "[MONITOR] Cleanup status update failed. "
            f"session={monitoring_session_id} "
            f"error={type(error).__name__}: {error}"
        )


router = APIRouter(tags=["exam-sessions"])


def get_managed_exam(
    db: Session, exam_id: str, current_user: User
) -> Exam:
    from api.models.exam import Exam

    exam = db.get(Exam, exam_id)
    if exam is None:
        raise APIError(404, "not_found", "Exam not found.")
    if current_user.role == "administrator":
        return exam
    if (
        current_user.role == "supervisor"
        and exam.created_by == current_user.id
    ):
        return exam
    raise APIError(403, "forbidden", "Insufficient permissions.")


@router.get(
    "/exam-sessions", response_model=PaginatedResponse[ExamSessionRead]
)
def list_exam_sessions(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    exam_id: str | None = Query(default=None),
    status_filter: Literal[
        "scheduled", "running", "finished", "cancelled"
    ] | None = Query(default=None, alias="status"),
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
    if exam_id is not None:
        get_managed_exam(db, exam_id, current_user)
    try:
        items, total = service.list_exam_sessions(
            db,
            limit=limit,
            offset=offset,
            exam_id=exam_id,
            status=status_filter,
            created_by=created_by,
        )
    except ValueError as exc:
        raise APIError(400, "bad_request", str(exc))
    return PaginatedResponse[ExamSessionRead](
        items=[
            ExamSessionRead.model_validate(item) for item in items
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/exam-sessions",
    response_model=ExamSessionRead,
    status_code=status.HTTP_201_CREATED,
)
def create_exam_session(
    payload: ExamSessionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_role("administrator", "supervisor")
    ),
):
    get_managed_exam(db, payload.exam_id, current_user)
    service = ExamService()
    try:
        session = service.create_exam_session(
            db,
            exam_id=payload.exam_id,
            scheduled_start=payload.scheduled_start,
            scheduled_end=payload.scheduled_end,
            status=payload.status,
            started_at=payload.started_at,
            ended_at=payload.ended_at,
        )
    except ExamNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))
    except ConflictError as exc:
        raise APIError(409, "conflict", str(exc))
    except (IntegrityError, ValueError) as exc:
        raise APIError(400, "bad_request", str(exc))
    db.commit()
    db.refresh(session)
    return ExamSessionRead.model_validate(session)


@router.get(
    "/exam-sessions/{session_id}", response_model=ExamSessionRead
)
def get_exam_session(
    session_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    service = ExamService()
    exam_session = service.get_exam_session(db, session_id)
    if exam_session is None:
        raise APIError(404, "not_found", "Exam session not found.")
    if current_user.role in ("administrator", "supervisor"):
        get_managed_exam(db, exam_session.exam_id, current_user)
    elif current_user.role == "student":
        participant_service = ParticipantService()
        assignment = participant_service.find_assignment(
            db,
            exam_session_id=session_id,
            student_id=current_user.id,
        )
        if assignment is None:
            raise APIError(
                403, "forbidden", "Insufficient permissions."
            )
    else:
        raise APIError(403, "forbidden", "Insufficient permissions.")
    return ExamSessionRead.model_validate(exam_session)


@router.patch(
    "/exam-sessions/{session_id}",
    response_model=ExamSessionRead,
)
def update_exam_session(
    session_id: str,
    payload: ExamSessionUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_role("administrator", "supervisor")
    ),
):
    service = ExamService()
    exam_session = service.get_exam_session(db, session_id)
    if exam_session is None:
        raise APIError(404, "not_found", "Exam session not found.")
    get_managed_exam(db, exam_session.exam_id, current_user)

    fields = payload.model_dump(exclude_unset=True)
    try:
        updated = service.update_exam_session(
            db, exam_session, **fields
        )
    except InvalidStatusTransitionError as exc:
        raise APIError(
            409, "invalid_status_transition", str(exc)
        )
    except (IntegrityError, ValueError) as exc:
        raise APIError(400, "bad_request", str(exc))
    db.commit()
    db.refresh(updated)

    if updated.status in ("finished", "cancelled"):
        monitoring_service = MonitoringSessionService()
        monitoring_sessions = (
            monitoring_service.list_for_exam_session(db, session_id)
        )
        for monitoring_session in monitoring_sessions:
            _cleanup_monitoring_worker(
                request, monitoring_session.id, "ended"
            )

    return ExamSessionRead.model_validate(updated)


@router.delete(
    "/exam-sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_exam_session(
    session_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_role("administrator", "supervisor")
    ),
):
    service = ExamService()
    exam_session = service.get_exam_session(db, session_id)
    if exam_session is None:
        raise APIError(404, "not_found", "Exam session not found.")
    get_managed_exam(db, exam_session.exam_id, current_user)

    try:
        service.delete_exam_session(db, exam_session)
    except ConflictError as exc:
        raise APIError(409, "conflict", str(exc))
    except (IntegrityError, ValueError) as exc:
        raise APIError(409, "conflict", str(exc))

    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

@router.post(
    "/exam-sessions/{session_id}/participants",
    response_model=ParticipantRead,
    status_code=status.HTTP_201_CREATED,
)
def assign_participant(
    session_id: str,
    payload: ParticipantCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_role("administrator", "supervisor")
    ),
):
    service = ExamService()
    exam_session = service.get_exam_session(db, session_id)
    if exam_session is None:
        raise APIError(404, "not_found", "Exam session not found.")
    get_managed_exam(db, exam_session.exam_id, current_user)

    participant_service = ParticipantService()
    try:
        participant = participant_service.assign_participant(
            db,
            exam_session_id=session_id,
            student_id=payload.student_id,
        )
    except ExamSessionNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))
    except ConflictError as exc:
        raise APIError(409, "conflict", str(exc))
    except IntegrityError:
        raise APIError(
            409, "conflict", "Participant is already assigned."
        )
    except ValueError as exc:
        raise APIError(400, "bad_request", str(exc))

    db.commit()
    db.refresh(participant)
    return ParticipantRead.model_validate(participant)


@router.get(
    "/exam-sessions/{session_id}/participants",
    response_model=list[ParticipantRead],
)
def list_participants(
    session_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_role("administrator", "supervisor")
    ),
):
    service = ExamService()
    exam_session = service.get_exam_session(db, session_id)
    if exam_session is None:
        raise APIError(404, "not_found", "Exam session not found.")
    get_managed_exam(db, exam_session.exam_id, current_user)

    participant_service = ParticipantService()
    try:
        participants = participant_service.list_participants(
            db, session_id
        )
    except ExamSessionNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))

    student_ids = {item.student_id for item in participants}
    names: dict[str, str] = {}
    if student_ids:
        students = db.scalars(
            select(User).where(User.id.in_(student_ids))
        ).all()
        names = {student.id: student.full_name for student in students}

    return [
        ParticipantRead.model_validate(item).model_copy(
            update={"student_name": names.get(item.student_id)}
        )
        for item in participants
    ]


@router.patch(
    "/participants/{participant_id}",
    response_model=ParticipantRead,
)
def update_participant(
    participant_id: str,
    payload: ParticipantUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_role("administrator", "supervisor")
    ),
):
    participant_service = ParticipantService()
    participant = participant_service.get_participant(
        db, participant_id
    )
    if participant is None:
        raise APIError(404, "not_found", "Participant not found.")

    exam_session = participant_service.get_exam_session(
        db, participant.exam_session_id
    )
    if exam_session is None:
        raise APIError(404, "not_found", "Exam session not found.")
    get_managed_exam(db, exam_session.exam_id, current_user)

    fields = payload.model_dump(exclude_unset=True)
    try:
        updated = participant_service.update_participant(
            db,
            participant,
            join_status=fields.get("join_status"),
        )
    except InvalidStatusTransitionError as exc:
        raise APIError(
            409, "invalid_status_transition", str(exc)
        )
    except ValueError as exc:
        raise APIError(400, "bad_request", str(exc))

    db.commit()
    db.refresh(updated)
    return ParticipantRead.model_validate(updated)


@router.get(
    "/me/exam-sessions", response_model=list[ExamSessionRead]
)
def my_exam_sessions(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("student")),
):
    participant_service = ParticipantService()
    sessions = participant_service.list_student_sessions(
        db, student_id=current_user.id
    )
    return [
        ExamSessionRead.model_validate(item) for item in sessions
    ]


@router.post(
    "/exam-sessions/{session_id}/join",
    response_model=ParticipantRead,
)
def join_exam_session(
    session_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("student")),
):
    service = ExamService()
    exam_session = service.get_exam_session(db, session_id)
    if exam_session is None:
        raise APIError(404, "not_found", "Exam session not found.")

    participant_service = ParticipantService()
    assignment = participant_service.find_assignment(
        db,
        exam_session_id=session_id,
        student_id=current_user.id,
    )
    if assignment is None:
        raise APIError(403, "forbidden", "Insufficient permissions.")

    try:
        updated = participant_service.join(
            db, participant=assignment
        )
    except ConflictError as exc:
        raise APIError(409, "conflict", str(exc))
    except ValueError as exc:
        raise APIError(400, "bad_request", str(exc))

    db.commit()
    db.refresh(updated)
    return ParticipantRead.model_validate(updated)


@router.post(
    "/exam-sessions/{session_id}/submit",
    response_model=ParticipantRead,
)
def submit_exam_session(
    session_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("student")),
):
    service = ExamService()
    exam_session = service.get_exam_session(db, session_id)
    if exam_session is None:
        raise APIError(404, "not_found", "Exam session not found.")

    participant_service = ParticipantService()
    assignment = participant_service.find_assignment(
        db,
        exam_session_id=session_id,
        student_id=current_user.id,
    )
    if assignment is None:
        raise APIError(403, "forbidden", "Insufficient permissions.")

    try:
        updated = participant_service.submit(
            db, participant=assignment
        )
    except ConflictError as exc:
        raise APIError(409, "conflict", str(exc))
    except ValueError as exc:
        raise APIError(400, "bad_request", str(exc))

    db.commit()
    db.refresh(updated)

    monitoring_service = MonitoringSessionService()
    monitoring_session = monitoring_service.get_by_participant(
        db, assignment.id
    )
    if monitoring_session is not None:
        _cleanup_monitoring_worker(
            request, monitoring_session.id, "disconnected"
        )

    return ParticipantRead.model_validate(updated)
