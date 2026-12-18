"""Monitoring-session routes (Stages 8.4-K1 and 8.4-K2)."""

import inspect
import time
import uuid

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile, status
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
    MonitoringSessionStopResponse,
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
from api.services.monitoring_session_status_service import (
    StatusUpdateResult,
    update_monitoring_session_status,
)
from api.dependencies import get_session_factory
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
    thread_alive = registry.worker_thread_alive(
        monitoring_session_id
    )
    if (
        entry_state == "running"
        and entry_worker is not None
        and thread_alive
    ):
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
    exam_session = None
    for _ in range(5):
        exam_session = exam_service.get_exam_session(db, session_id)
        if exam_session is not None:
            break
        time.sleep(0.01)
    if exam_session is None:
        raise APIError(404, "not_found", "Exam session not found.")

    participant_service = ParticipantService()
    assignment = None
    for _ in range(5):
        assignment = participant_service.find_assignment(
            db,
            exam_session_id=session_id,
            student_id=current_user.id,
        )
        if assignment is not None:
            break
        time.sleep(0.01)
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

    worker_instance_id = None
    worker_generation = int(
        getattr(monitoring_session, "worker_generation", 0) or 0
    )
    if monitoring_session.status == "pending":
        worker_instance_id = str(uuid.uuid4())
        try:
            worker_generation = monitoring_service.bind_worker(
                db,
                monitoring_session,
                worker_instance_id=worker_instance_id,
            )
        except Exception as exc:
            db.rollback()
            raise APIError(409, "conflict", str(exc))

    db.commit()
    db.refresh(monitoring_session)
    worker_generation = int(
        getattr(monitoring_session, "worker_generation", 0) or 0
    )
    if monitoring_session.status != "connecting":
        worker_instance_id = getattr(
            monitoring_session, "worker_instance_id", None
        )

    registry = request.app.state.worker_registry
    worker_factory = getattr(request.app.state, "worker_factory", None)

    reporter = None
    failure_callback = None
    if worker_instance_id is not None:
        def reporter(expected_statuses, new_status, **kwargs):
            return update_monitoring_session_status(
                get_session_factory(),
                monitoring_session_id=monitoring_session.id,
                worker_instance_id=worker_instance_id,
                worker_generation=worker_generation,
                expected_statuses=expected_statuses,
                new_status=new_status,
                **kwargs,
            )

        def failure_callback(report):
            registry.report_worker_failure(
                monitoring_session_id=monitoring_session.id,
                worker_instance_id=worker_instance_id,
                worker_generation=worker_generation,
                category=(
                    report.get("category")
                    if isinstance(report, dict)
                    else "unexpected_exit"
                ),
            )

    def factory():
        kwargs = {}
        if worker_instance_id is not None:
            kwargs.update(
                worker_instance_id=worker_instance_id,
                worker_generation=worker_generation,
                status_reporter=reporter,
                failure_callback=failure_callback,
            )
        if callable(worker_factory):
            try:
                parameters = inspect.signature(
                    worker_factory
                ).parameters
                accepts_kwargs = (
                    "worker_instance_id" in parameters
                    or any(
                        parameter.kind
                        == inspect.Parameter.VAR_KEYWORD
                        for parameter in parameters.values()
                    )
                )
            except (TypeError, ValueError):
                accepts_kwargs = False
            if accepts_kwargs:
                return worker_factory(
                    monitoring_session.id, **kwargs
                )
            return worker_factory(monitoring_session.id)
        from api.worker_factory import create_monitoring_worker

        return create_monitoring_worker(
            monitoring_session.id, **kwargs
        )

    worker = None
    worker_available = False
    worker_state = "unavailable"
    try:
        worker, _created_worker = registry.start_worker(
            monitoring_session.id, factory
        )
    except (WorkerShutdownError, Exception):
        try:
            monitoring_service.update_status(
                db, monitoring_session, status="failed"
            )
            db.commit()
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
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

@router.post(
    "/monitoring-sessions/{monitoring_session_id}/frame",
    response_model=dict,
)
def submit_monitoring_frame(
    monitoring_session_id: str,
    request: Request,
    frame: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Accept one camera frame for a monitoring session.

    Decodes the uploaded image, runs it through the session worker's
    engine, and returns the resulting observations. The worker must
    already be running (started via the monitoring-session start
    endpoint).
    """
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
    worker = registry.get(monitoring_session_id)
    if worker is None:
        raise APIError(
            503, "service_unavailable",
            "Monitoring worker is not running for this session.",
        )

    contents = frame.file.read()
    if not contents:
        raise APIError(400, "bad_request", "Empty frame.")

    import cv2
    import numpy as np

    try:
        buffer = np.frombuffer(contents, dtype=np.uint8)
        image = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
    except Exception:
        image = None
    if image is None:
        raise APIError(400, "bad_request", "Could not decode image.")

    try:
        observations = worker.submit_frame(image)
    except Exception as exc:
        raise APIError(
            503, "service_unavailable",
            f"Frame processing failed: {type(exc).__name__}: {exc}",
        )

    if not isinstance(observations, dict):
        observations = {"result": observations}
    # Make numpy types JSON-serializable by converting.
    def _clean(value):
        if isinstance(value, np.generic):
            return value.item()
        if isinstance(value, dict):
            return {k: _clean(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [_clean(v) for v in value]
        return value
    observations = _clean(observations)
    return observations


ALLOWED_EVENT_TYPES = Literal[
    "NO_FACE_DETECTED",
    "MULTIPLE_FACES",
    "HEAD_ORIENTATION_CHANGE",
    "EYE_MOVEMENT",
    "MOUTH_MOVEMENT",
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

@router.post(
    "/monitoring-sessions/{monitoring_session_id}/stop",
    response_model=MonitoringSessionStopResponse,
)
def stop_monitoring_session(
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
        # Concurrent requests sharing a connection (e.g. in tests)
        # can observe a stale transaction. Retry after rolling back.
        for _ in range(5):
            try:
                db.rollback()
            except Exception:
                pass
            time.sleep(0.01)
            monitoring_session = monitoring_service.get(
                db, monitoring_session_id
            )
            if monitoring_session is not None:
                break
    if monitoring_session is None:
        raise APIError(404, "not_found", "Monitoring session not found.")

    participant_service = ParticipantService()
    participant = participant_service.get_participant(
        db, monitoring_session.participant_id
    )
    if participant is None:
        for _ in range(5):
            try:
                db.rollback()
            except Exception:
                pass
            time.sleep(0.01)
            participant = participant_service.get_participant(
                db, monitoring_session.participant_id
            )
            if participant is not None:
                break
    if participant is None:
        raise APIError(404, "not_found", "Monitoring session not found.")

    exam_session = participant_service.get_exam_session(
        db, participant.exam_session_id
    )
    if exam_session is None:
        for _ in range(5):
            try:
                db.rollback()
            except Exception:
                pass
            time.sleep(0.01)
            exam_session = participant_service.get_exam_session(
                db, participant.exam_session_id
            )
            if exam_session is not None:
                break
    if exam_session is None:
        raise APIError(404, "not_found", "Monitoring session not found.")

    if current_user.role == "student":
        if participant.student_id != current_user.id:
            raise APIError(403, "forbidden", "Insufficient permissions.")
    elif current_user.role == "supervisor":
        get_managed_exam(db, exam_session.exam_id, current_user)
    elif current_user.role == "administrator":
        pass
    else:
        raise APIError(403, "forbidden", "Insufficient permissions.")

    registry = request.app.state.worker_registry
    ms_id = monitoring_session.id
    entry = registry.get_entry(ms_id)

    if monitoring_session.status == "ended":
        worker = registry.get(ms_id)
        result_code = "already_ended"
        if worker is not None:
            try:
                report = registry.stop(ms_id, timeout=5.0)
                thread_alive = bool(
                    (report or {}).get("delivery_thread_alive", False)
                )
                shutdown_complete = (report or {}).get(
                    "shutdown_complete"
                )
                if shutdown_complete is None:
                    shutdown_complete = not thread_alive
                ok = bool((report or {}).get("ok", False)) and (
                    not thread_alive
                ) and bool(shutdown_complete)
                if not ok:
                    if thread_alive:
                        result_code = "timeout"
                    else:
                        result_code = "failed"
            except WorkerShutdownError as exc:
                report = getattr(exc, "report", {}) or {}
                thread_alive = bool(
                    report.get("delivery_thread_alive", False)
                )
                if thread_alive:
                    result_code = "timeout"
                else:
                    result_code = "failed"
            except Exception:
                result_code = "failed"

        read = MonitoringSessionRead.model_validate(monitoring_session)
        available, state = _worker_availability(registry, ms_id)
        return MonitoringSessionStopResponse(
            monitoring_session=read.model_copy(
                update={
                    "worker_available": available,
                    "worker_state": state,
                }
            ),
            worker_available=available,
            worker_state=state,
            result=result_code,
        )

    if entry is not None and entry.state == "starting":
        registry.wait_for_startup(ms_id, timeout=5.0)
        entry = registry.get_entry(ms_id)

    worker = registry.get(ms_id)
    result_code = "worker_not_found"

    if worker is not None:
        try:
            report = registry.stop(ms_id, timeout=5.0)
            thread_alive = bool(
                (report or {}).get("delivery_thread_alive", False)
            )
            shutdown_complete = (report or {}).get(
                "shutdown_complete"
            )
            if shutdown_complete is None:
                shutdown_complete = not thread_alive
            ok = bool((report or {}).get("ok", False)) and (
                not thread_alive
            ) and bool(shutdown_complete)
            if thread_alive or not shutdown_complete:
                result_code = "timeout"
            else:
                result_code = "stopped" if ok else "failed"
        except WorkerShutdownError as exc:
            report = getattr(exc, "report", {}) or {}
            thread_alive = bool(
                report.get("delivery_thread_alive", False)
            )
            if thread_alive:
                result_code = "timeout"
            else:
                result_code = "failed"
        except Exception:
            result_code = "failed"
    elif entry is not None and entry.state == "stopped":
        result_code = "already_stopped"
    elif entry is not None and entry.state == "failed":
        result_code = "failed"

    db_ok = True
    target_status = None
    if result_code in ("stopped", "already_stopped", "worker_not_found"):
        target_status = "disconnected"
    elif result_code == "failed":
        target_status = "failed"

    if target_status is not None and monitoring_session.status != "ended":
        try:
            if (
                monitoring_session.worker_instance_id is not None
                and target_status in ("disconnected", "failed")
            ):
                sync_result = update_monitoring_session_status(
                    get_session_factory(),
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
                if sync_result != StatusUpdateResult.SUCCESS:
                    try:
                        db.rollback()
                    except Exception:
                        pass
                    db.refresh(monitoring_session)
                    if monitoring_session.status != target_status:
                        # Fall back to a fresh session to avoid stale
                        # reads on shared connections.
                        fresh = get_session_factory()()
                        try:
                            fresh_ms = fresh.get(
                                type(monitoring_session),
                                monitoring_session.id,
                            )
                            fresh_status = (
                                fresh_ms.status if fresh_ms is not None else None
                            )
                        finally:
                            fresh.close()
                        if fresh_status != target_status:
                            db_ok = False
                        else:
                            db_ok = True
                else:
                    db.refresh(monitoring_session)
            else:
                monitoring_service.update_status(
                    db, monitoring_session, status=target_status
                )
                db.commit()
                db.refresh(monitoring_session)
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
            db_ok = False

    if not db_ok:
        result_code = "failed"

    read = MonitoringSessionRead.model_validate(monitoring_session)
    available, state = _worker_availability(registry, ms_id)
    return MonitoringSessionStopResponse(
        monitoring_session=read.model_copy(
            update={
                "worker_available": available,
                "worker_state": state,
            }
        ),
        worker_available=available,
        worker_state=state,
        result=result_code,
    )
