"""Monitoring-session routes (Stages 8.4-K1 and 8.4-K2)."""

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from api.dependencies import get_current_user, get_db, require_role
from api.errors import APIError
from api.models.user import User
from api.routers.exam_sessions import get_managed_exam
from api.schemas.exam import PaginatedResponse
from typing import Literal

from api.schemas.monitoring_session import (
    MonitoringEventRead,
    MonitoringSessionRead,
    MonitoringSessionStartResponse,
    SupervisorReviewCreate,
    SupervisorReviewRead,
)
from api.services.exam_service import ExamService
from api.services.monitoring_event_service import (
    MonitoringEventService,
)
from api.services.monitoring_session_service import (
    ConflictError,
    IneligibleParticipantError,
    MonitoringSessionService,
)
from api.services.supervisor_review_service import (
    SupervisorReviewService,
    InvalidReviewDecisionError,
)
from api.services.participant_service import ParticipantService
from api.worker_registry import WorkerShutdownError

router = APIRouter(tags=["monitoring-sessions"])


def _worker_availability(registry, monitoring_session_id):
    """Return worker availability from the authoritative registry state."""
    entry = registry.get_entry(monitoring_session_id)
    entry_state = getattr(entry, "state", None) if entry is not None else None
    entry_worker = (
        getattr(entry, "worker", None) if entry is not None else None
    )
    if entry_state == "running" and entry_worker is not None:
        return True, "running"
    return False, "unavailable"


@router.post(
    "/exam-sessions/{session_id}/monitoring-session",
    response_model=MonitoringSessionStartResponse,
)
def start_monitoring_session(
    session_id: str,
    response: Response,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("student")),
):
    exam_service = ExamService()
    exam_session = exam_service.get_exam_session(db, session_id)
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

    monitoring_service = MonitoringSessionService()
    try:
        monitoring_session, created = monitoring_service.get_or_create(
            db, participant_id=assignment.id
        )
    except IneligibleParticipantError as exc:
        raise APIError(409, "conflict", str(exc))
    except ConflictError as exc:
        raise APIError(409, "conflict", str(exc))

    db.commit()
    db.refresh(monitoring_session)

    registry = request.app.state.worker_registry
    worker_factory = getattr(request.app.state, "worker_factory", None)

    def factory():
        if callable(worker_factory):
            return worker_factory(monitoring_session.id)
        from api.worker_factory import create_monitoring_worker

        return create_monitoring_worker(monitoring_session.id)

    worker = None
    worker_available = False
    worker_state = "unavailable"
    try:
        worker, _created_worker = registry.start_worker(
            monitoring_session.id, factory
        )
    except (WorkerShutdownError, Exception):
        raise APIError(
            503, "service_unavailable", "Monitoring worker is unavailable."
        )

    # Availability is authoritative from the registry lifecycle
    # state, not from the worker object's own state.
    entry = registry.get_entry(monitoring_session.id)
    entry_state = getattr(entry, "state", None)
    entry_worker = getattr(entry, "worker", None) if entry is not None else None
    if entry_state == "running" and entry_worker is not None:
        worker_available = True
        worker_state = "running"
    else:
        worker_available = False
        worker_state = "unavailable"

    if worker is None:
        raise APIError(
            503, "service_unavailable", "Monitoring worker is unavailable."
        )

    if created:
        response.status_code = status.HTTP_201_CREATED
    else:
        response.status_code = status.HTTP_200_OK
    monitoring_read = MonitoringSessionRead.model_validate(
        monitoring_session
    ).model_copy(
        update={
            "worker_available": worker_available,
            "worker_state": worker_state,
        }
    )
    return MonitoringSessionStartResponse(
        monitoring_session=monitoring_read,
        worker_available=worker_available,
        worker_state=worker_state,
    )


@router.get(
    "/exam-sessions/{session_id}/monitoring-sessions",
    response_model=PaginatedResponse[MonitoringSessionRead],
)
def list_exam_session_monitoring_sessions(
    session_id: str,
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_role("administrator", "supervisor")
    ),
):
    exam_service = ExamService()
    exam_session = exam_service.get_exam_session(db, session_id)
    if exam_session is None:
        raise APIError(404, "not_found", "Exam session not found.")

    get_managed_exam(db, exam_session.exam_id, current_user)

    monitoring_service = MonitoringSessionService()
    items = monitoring_service.list_for_exam_session(
        db,
        session_id,
        limit=limit,
        offset=offset,
    )
    total = monitoring_service.count_for_exam_session(db, session_id)
    registry = request.app.state.worker_registry
    response_items = []
    for item in items:
        read = MonitoringSessionRead.model_validate(item)
        available, state = _worker_availability(
            registry, item.id
        )
        response_items.append(
            read.model_copy(
                update={
                    "worker_available": available,
                    "worker_state": state,
                }
            )
        )
    return PaginatedResponse[MonitoringSessionRead](
        items=response_items,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/me/monitoring-sessions",
    response_model=PaginatedResponse[MonitoringSessionRead],
)
def list_my_monitoring_sessions(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("student")),
):
    monitoring_service = MonitoringSessionService()
    items, total = monitoring_service.list_for_student(
        db,
        student_id=current_user.id,
        limit=limit,
        offset=offset,
    )
    registry = request.app.state.worker_registry
    response_items = []
    for item in items:
        read = MonitoringSessionRead.model_validate(item)
        available, state = _worker_availability(
            registry, item.id
        )
        response_items.append(
            read.model_copy(
                update={
                    "worker_available": available,
                    "worker_state": state,
                }
            )
        )
    return PaginatedResponse[MonitoringSessionRead](
        items=response_items,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/monitoring-sessions/{monitoring_session_id}",
    response_model=MonitoringSessionRead,
)
def get_monitoring_session(
    monitoring_session_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    monitoring_service = MonitoringSessionService()
    monitoring_session = monitoring_service.get(
        db, monitoring_session_id
    )
    if monitoring_session is None:
        raise APIError(404, "not_found", "Monitoring session not found.")

    participant_service = ParticipantService()
    participant = participant_service.get_participant(
        db, monitoring_session.participant_id
    )
    if participant is None:
        raise APIError(404, "not_found", "Monitoring session not found.")

    if current_user.role == "student":
        if participant.student_id != current_user.id:
            raise APIError(
                403, "forbidden", "Insufficient permissions."
            )
    elif current_user.role == "supervisor":
        exam_session = participant_service.get_exam_session(
            db, participant.exam_session_id
        )
        if exam_session is None:
            raise APIError(
                404, "not_found", "Monitoring session not found."
            )
        get_managed_exam(db, exam_session.exam_id, current_user)
    elif current_user.role == "administrator":
        pass
    else:
        raise APIError(403, "forbidden", "Insufficient permissions.")

    registry = request.app.state.worker_registry
    read = MonitoringSessionRead.model_validate(monitoring_session)
    available, state = _worker_availability(
        registry, monitoring_session.id
    )
    return read.model_copy(
        update={
            "worker_available": available,
            "worker_state": state,
        }
    )

ALLOWED_EVENT_TYPES = Literal[
    "NO_FACE_DETECTED",
    "MULTIPLE_FACES",
    "HEAD_ORIENTATION_CHANGE",
]


@router.get(
    "/monitoring-sessions/{monitoring_session_id}/events",
    response_model=PaginatedResponse[MonitoringEventRead],
)
def list_monitoring_session_events(
    monitoring_session_id: str,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    event_type: ALLOWED_EVENT_TYPES | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_role("administrator", "supervisor")
    ),
):
    monitoring_service = MonitoringSessionService()
    monitoring_session = monitoring_service.get(
        db, monitoring_session_id
    )
    if monitoring_session is None:
        raise APIError(404, "not_found", "Monitoring session not found.")

    participant_service = ParticipantService()
    participant = participant_service.get_participant(
        db, monitoring_session.participant_id
    )
    if participant is None:
        raise APIError(404, "not_found", "Monitoring session not found.")

    exam_session = participant_service.get_exam_session(
        db, participant.exam_session_id
    )
    if exam_session is None:
        raise APIError(404, "not_found", "Monitoring session not found.")

    get_managed_exam(db, exam_session.exam_id, current_user)

    event_service = MonitoringEventService()
    items, total = event_service.list_events(
        db,
        monitoring_session_id,
        limit=limit,
        offset=offset,
        event_type=event_type,
    )
    return PaginatedResponse[MonitoringEventRead](
        items=[
            MonitoringEventRead.model_validate(item)
            for item in items
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/monitoring-sessions/{monitoring_session_id}/reviews",
    response_model=SupervisorReviewRead,
    status_code=status.HTTP_201_CREATED,
)
def create_monitoring_session_review(
    monitoring_session_id: str,
    payload: SupervisorReviewCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_role("supervisor")
    ),
):
    monitoring_service = MonitoringSessionService()
    monitoring_session = monitoring_service.get(
        db, monitoring_session_id
    )
    if monitoring_session is None:
        raise APIError(404, "not_found", "Monitoring session not found.")

    participant_service = ParticipantService()
    participant = participant_service.get_participant(
        db, monitoring_session.participant_id
    )
    if participant is None:
        raise APIError(404, "not_found", "Monitoring session not found.")

    exam_session = participant_service.get_exam_session(
        db, participant.exam_session_id
    )
    if exam_session is None:
        raise APIError(404, "not_found", "Monitoring session not found.")

    get_managed_exam(db, exam_session.exam_id, current_user)

    service = SupervisorReviewService()
    try:
        review = service.create(
            db,
            monitoring_session_id=monitoring_session_id,
            reviewer_id=current_user.id,
            decision=payload.decision,
            monitoring_event_id=payload.monitoring_event_id,
            notes=payload.notes,
        )
    except (InvalidReviewDecisionError, ValueError) as exc:
        raise APIError(422, "validation_error", str(exc))

    db.commit()
    db.refresh(review)
    return SupervisorReviewRead.model_validate(review)


@router.get(
    "/monitoring-sessions/{monitoring_session_id}/reviews",
    response_model=PaginatedResponse[SupervisorReviewRead],
)
def list_monitoring_session_reviews(
    monitoring_session_id: str,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_role("administrator", "supervisor")
    ),
):
    monitoring_service = MonitoringSessionService()
    monitoring_session = monitoring_service.get(
        db, monitoring_session_id
    )
    if monitoring_session is None:
        raise APIError(404, "not_found", "Monitoring session not found.")

    participant_service = ParticipantService()
    participant = participant_service.get_participant(
        db, monitoring_session.participant_id
    )
    if participant is None:
        raise APIError(404, "not_found", "Monitoring session not found.")

    exam_session = participant_service.get_exam_session(
        db, participant.exam_session_id
    )
    if exam_session is None:
        raise APIError(404, "not_found", "Monitoring session not found.")

    get_managed_exam(db, exam_session.exam_id, current_user)

    service = SupervisorReviewService()
    items, total = service.list_reviews(
        db,
        monitoring_session_id,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse[SupervisorReviewRead](
        items=[
            SupervisorReviewRead.model_validate(item)
            for item in items
        ],
        total=total,
        limit=limit,
        offset=offset,
    )
