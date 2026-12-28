"""Monitoring-session lifecycle, notice, and listing routes."""

import inspect
import os
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.authorization import require_session_access
from api.dependencies import get_current_user, get_db, get_session_factory, require_role
from api.errors import APIError
from api.models.exam import Exam
from api.models.supervisor_review import SupervisorReview
from api.models.user import User
from api.schemas.exam import PaginatedResponse
from api.schemas.monitoring_session import (
    MonitoringAudioSample,
    MonitoringEventRead,
    MonitoringNoticeAcknowledgementCreate,
    MonitoringNoticeAcknowledgementRead,
    MonitoringSessionRead,
    MonitoringSessionStartResponse,
    MonitoringSessionStopResponse,
    StudentMonitoringSessionRead,
    StudentMonitoringSessionStartResponse,
    StudentMonitoringSessionStopResponse,
    SupervisorReviewCreate,
    SupervisorReviewRead,
)
from api.services.exam_service import ExamService
from api.services.monitoring_audit_service import MonitoringAuditService
from api.services.monitoring_event_service import MonitoringEventService
from api.services.monitoring_notice_acknowledgement_service import (
    CURRENT_MONITORING_NOTICE_VERSION,
    MonitoringNoticeAcknowledgementService,
)
from api.services.monitoring_report_service import (
    build_report_data,
    render_report_html,
    render_report_pdf,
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
from api.services.participant_service import ParticipantService
from api.services.supervisor_review_service import (
    InvalidReviewDecisionError,
    SupervisorReviewService,
)
from api.websocket_manager import (
    broadcast_from_sync,
    clear_live_frame,
    get_live_frame,
    set_live_frame,
)
from api.worker_registry import WorkerShutdownError
from monitoring.performance_metrics import frame_metrics
from api.routers.monitoring.shared import (
    _monitoring_start_lock,
    _worker_availability,
    facade_attr,
)

router = APIRouter(tags=["monitoring-sessions"])

@router.post(
    "/exam-sessions/{session_id}/monitoring-session",
    response_model=StudentMonitoringSessionStartResponse,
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
        MonitoringAuditService.record(
            db,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="monitoring_session.start",
            target_resource_type="monitoring_session",
            target_resource_id=session_id,
            outcome="denied",
            reason="forbidden",
        )
        db.commit()
        raise APIError(403, "forbidden", "Insufficient permissions.")

    with _monitoring_start_lock(f"{session_id}:{current_user.id}"):
        exam = db.get(Exam, exam_session.exam_id)
        if exam is not None and exam.status == "draft":
            MonitoringAuditService.record(
                db,
                actor_user_id=current_user.id,
                actor_role=current_user.role,
                action="monitoring_session.start",
                target_resource_type="monitoring_session",
                target_resource_id=session_id,
                outcome="denied",
                reason="exam_not_published",
            )
            db.commit()
            raise APIError(409, "exam_not_published", "Exam is not published.")

        if exam_session.status in ("finished", "cancelled"):
            raise APIError(
                409, "session_terminal", "Session has ended."
            )
        if exam_session.status != "running":
            raise APIError(
                409, "session_not_running", "Session has not started."
            )

        if getattr(assignment, "join_status", None) != "joined":
            raise APIError(
                409, "participant_not_joined",
                "Join before starting monitoring.",
            )

        ack_service = MonitoringNoticeAcknowledgementService()
        if not ack_service.has_acknowledged(
            db,
            student_id=current_user.id,
            exam_session_id=session_id,
            notice_version=CURRENT_MONITORING_NOTICE_VERSION,
        ):
            MonitoringAuditService.record(
                db,
                actor_user_id=current_user.id,
                actor_role=current_user.role,
                action="monitoring_session.start",
                target_resource_type="monitoring_session",
                target_resource_id=session_id,
                outcome="denied",
                reason="monitoring_notice_not_acknowledged",
            )
            db.commit()
            raise APIError(
                409,
                "monitoring_notice_not_acknowledged",
                "Monitoring notice has not been acknowledged.",
            )

        monitoring_service = MonitoringSessionService()
        try:
            monitoring_session, created = monitoring_service.get_or_create(
                db, participant_id=assignment.id
            )
        except IneligibleParticipantError as exc:
            raise APIError(409, "conflict", str(exc))
        except ConflictError as exc:
            raise APIError(409, "conflict", str(exc))

        if monitoring_session.status == "ended":
            raise APIError(
                409, "monitoring_ended", "Monitoring is finished for this session."
            )

        registry = request.app.state.worker_registry
        entry = (
            registry.get_entry(monitoring_session.id)
            if registry is not None
            else None
        )
        thread_alive = (
            registry.worker_thread_alive(monitoring_session.id)
            if registry is not None
            else False
        )
        live_worker = (
            entry is not None
            and getattr(entry, "state", None) == "running"
            and registry.get(monitoring_session.id) is not None
            and thread_alive
        )

        # Reconcile an active row that has no live worker.
        if (
            monitoring_session.status
            in ("connecting", "calibrating", "monitoring")
            and not live_worker
        ):
            try:
                monitoring_service.update_status(
                    db, monitoring_session, status="disconnected"
                )
                db.commit()
                db.refresh(monitoring_session)
            except Exception:
                try:
                    db.rollback()
                except Exception:
                    pass

        worker_instance_id = None
        worker_generation = int(
            getattr(monitoring_session, "worker_generation", 0) or 0
        )
        if monitoring_session.status in ("pending", "disconnected", "failed"):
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
        MonitoringAuditService.record(
            db,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="monitoring_session.start",
            target_resource_type="monitoring_session",
            target_resource_id=monitoring_session.id,
            outcome="success",
        )
        db.commit()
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
                return facade_attr("update_monitoring_session_status", update_monitoring_session_status)(
                    facade_attr("get_session_factory", get_session_factory)(),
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
                    db, monitoring_session, status="disconnected"
                )
                db.commit()
            except Exception:
                try:
                    db.rollback()
                except Exception:
                    pass
            raise APIError(
                503, "monitoring_worker_unavailable",
                "Monitoring worker is unavailable.",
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
            503, "monitoring_worker_unavailable",
            "Monitoring worker is unavailable.",
        )

    if created:
        response.status_code = status.HTTP_201_CREATED
    else:
        response.status_code = status.HTTP_200_OK
    monitoring_read = StudentMonitoringSessionRead.model_validate(
        monitoring_session
    )
    try:
        broadcast_from_sync(
            request,
            [
                f"exam-session:{session_id}",
                f"monitoring:{monitoring_session.id}",
            ],
            {
                "type": "monitoring_started",
                "monitoring_session_id": monitoring_session.id,
                "status": monitoring_read.status,
            },
        )
    except Exception:
        pass
    return StudentMonitoringSessionStartResponse(
        monitoring_session=monitoring_read,
    )


@router.get(
    "/exam-sessions/{session_id}/monitoring-notice-acknowledgement",
    response_model=MonitoringNoticeAcknowledgementRead,
)
def get_monitoring_notice_acknowledgement(
    session_id: str,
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
    if assignment is None and not exam_session.allow_link_join:
        raise APIError(403, "forbidden", "Insufficient permissions.")
    exam = db.get(Exam, exam_session.exam_id)
    if exam is not None and exam.status == "draft":
        raise APIError(409, "exam_not_published", "Exam is not published.")

    service = MonitoringNoticeAcknowledgementService()
    record = service.get_for_student_exam(
        db,
        student_id=current_user.id,
        exam_session_id=session_id,
        notice_version=CURRENT_MONITORING_NOTICE_VERSION,
    )
    return MonitoringNoticeAcknowledgementRead(
        notice_version=CURRENT_MONITORING_NOTICE_VERSION,
        acknowledged=record is not None,
        acknowledged_at=record.acknowledged_at if record else None,
    )


@router.post(
    "/exam-sessions/{session_id}/monitoring-notice-acknowledgement",
    response_model=MonitoringNoticeAcknowledgementRead,
)
def acknowledge_monitoring_notice(
    session_id: str,
    payload: MonitoringNoticeAcknowledgementCreate,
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
    if assignment is None and not exam_session.allow_link_join:
        raise APIError(403, "forbidden", "Insufficient permissions.")
    exam = db.get(Exam, exam_session.exam_id)
    if exam is not None and exam.status == "draft":
        raise APIError(409, "exam_not_published", "Exam is not published.")
    if exam_session.status in ("finished", "cancelled"):
        raise APIError(
            409,
            "session_terminal",
            "Cannot acknowledge the notice for a finished or cancelled session.",
        )

    service = MonitoringNoticeAcknowledgementService()
    try:
        record = service.acknowledge(
            db,
            student_id=current_user.id,
            exam_session_id=session_id,
            notice_version=payload.notice_version,
        )
    except ValueError as exc:
        message = str(exc)
        if message == "Unsupported notice version.":
            raise APIError(
                422, "validation_error", message
            )
        if message in ("Student is not eligible.", "Insufficient permissions."):
            raise APIError(403, "forbidden", message)
        if message == "Exam session not found.":
            raise APIError(404, "not_found", message)
        raise APIError(422, "validation_error", message)

    db.commit()
    db.refresh(record)
    return MonitoringNoticeAcknowledgementRead(
        notice_version=record.notice_version,
        acknowledged=True,
        acknowledged_at=record.acknowledged_at,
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
        MonitoringAuditService.record(
            db,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="exam_session.monitoring_sessions.list",
            target_resource_type="exam_session",
            target_resource_id=session_id,
            outcome="denied",
            reason="not_found",
        )
        db.commit()
        raise APIError(404, "not_found", "Exam session not found.")

    try:
        require_session_access(db, current_user, exam_session.id)
    except APIError as exc:
        MonitoringAuditService.record(
            db,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="exam_session.monitoring_sessions.list",
            target_resource_type="exam_session",
            target_resource_id=session_id,
            outcome="denied",
            reason=exc.code,
        )
        db.commit()
        raise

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
    MonitoringAuditService.record(
        db,
        actor_user_id=current_user.id,
        actor_role=current_user.role,
        action="exam_session.monitoring_sessions.list",
        target_resource_type="exam_session",
        target_resource_id=session_id,
        outcome="success",
    )
    db.commit()

    return PaginatedResponse[MonitoringSessionRead](
        items=response_items,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/me/monitoring-sessions",
    response_model=PaginatedResponse[StudentMonitoringSessionRead],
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
    response_items = []
    for item in items:
        response_items.append(
            StudentMonitoringSessionRead.model_validate(item)
        )
    return PaginatedResponse[StudentMonitoringSessionRead](
        items=response_items,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/monitoring-sessions/{monitoring_session_id}",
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
        MonitoringAuditService.record(
            db,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="monitoring_session.read",
            target_resource_type="monitoring_session",
            target_resource_id=monitoring_session_id,
            outcome="denied",
            reason="not_found",
        )
        db.commit()
        raise APIError(404, "not_found", "Monitoring session not found.")

    participant_service = ParticipantService()
    participant = participant_service.get_participant(
        db, monitoring_session.participant_id
    )
    if participant is None:
        MonitoringAuditService.record(
            db,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="monitoring_session.read",
            target_resource_type="monitoring_session",
            target_resource_id=monitoring_session_id,
            outcome="denied",
            reason="not_found",
        )
        db.commit()
        raise APIError(404, "not_found", "Monitoring session not found.")

    try:
        if current_user.role == "student":
            if participant.student_id != current_user.id:
                raise APIError(
                    403, "forbidden", "Insufficient permissions."
                )
            exam_session = participant_service.get_exam_session(
                db, participant.exam_session_id
            )
            if exam_session is not None:
                exam = db.get(Exam, exam_session.exam_id)
                if exam is not None and exam.status == "draft":
                    raise APIError(
                        409, "exam_not_published", "Exam is not published."
                    )
        elif current_user.role == "supervisor":
            exam_session = participant_service.get_exam_session(
                db, participant.exam_session_id
            )
            if exam_session is None:
                raise APIError(
                    404, "not_found", "Monitoring session not found."
                )
            require_session_access(db, current_user, exam_session.id)
        elif current_user.role == "administrator":
            pass
        else:
            raise APIError(
                403, "forbidden", "Insufficient permissions."
            )
    except APIError as exc:
        MonitoringAuditService.record(
            db,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="monitoring_session.read",
            target_resource_type="monitoring_session",
            target_resource_id=monitoring_session_id,
            outcome="denied",
            reason=exc.code,
        )
        db.commit()
        raise

    MonitoringAuditService.record(
        db,
        actor_user_id=current_user.id,
        actor_role=current_user.role,
        action="monitoring_session.read",
        target_resource_type="monitoring_session",
        target_resource_id=monitoring_session_id,
        outcome="success",
    )
    db.commit()

    if current_user.role == "student":
        return StudentMonitoringSessionRead.model_validate(
            monitoring_session
        )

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
    "/monitoring-sessions/{monitoring_session_id}/stop",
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
        MonitoringAuditService.record(
            db,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="monitoring_session.stop",
            target_resource_type="monitoring_session",
            target_resource_id=monitoring_session_id,
            outcome="denied",
            reason="not_found",
        )
        db.commit()
        raise APIError(404, "not_found", "Monitoring session not found.")

    try:
        if current_user.role == "student":
            if participant.student_id != current_user.id:
                raise APIError(403, "forbidden", "Insufficient permissions.")
        elif current_user.role == "supervisor":
            require_session_access(db, current_user, exam_session.id)
        elif current_user.role == "administrator":
            pass
        else:
            raise APIError(403, "forbidden", "Insufficient permissions.")
    except APIError as exc:
        MonitoringAuditService.record(
            db,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="monitoring_session.stop",
            target_resource_type="monitoring_session",
            target_resource_id=monitoring_session_id,
            outcome="denied",
            reason=exc.code,
        )
        db.commit()
        raise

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

        outcome = "success" if result_code in (
            "already_ended", "stopped", "already_stopped",
            "worker_not_found",
        ) else "failed"
        MonitoringAuditService.record(
            db,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="monitoring_session.stop",
            target_resource_type="monitoring_session",
            target_resource_id=monitoring_session_id,
            outcome=outcome,
            reason=result_code,
        )
        db.commit()

        if current_user.role == "student":
            return StudentMonitoringSessionStopResponse(
                monitoring_session=StudentMonitoringSessionRead.model_validate(
                    monitoring_session
                ),
                result=result_code,
            )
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
                sync_result = facade_attr("update_monitoring_session_status", update_monitoring_session_status)(
                    facade_attr("get_session_factory", get_session_factory)(),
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
                        fresh = facade_attr("get_session_factory", get_session_factory)()()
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

    outcome = "success" if result_code in (
        "stopped", "already_stopped", "already_ended",
        "worker_not_found",
    ) else "failed"
    MonitoringAuditService.record(
        db,
        actor_user_id=current_user.id,
        actor_role=current_user.role,
        action="monitoring_session.stop",
        target_resource_type="monitoring_session",
        target_resource_id=monitoring_session_id,
        outcome=outcome,
        reason=result_code,
    )
    db.commit()

    if current_user.role == "student":
        try:
            broadcast_from_sync(
                request,
                [f"monitoring:{monitoring_session_id}"],
                {
                    "type": "monitoring_stopped",
                    "monitoring_session_id": monitoring_session_id,
                    "status": monitoring_session.status,
                    "result": result_code,
                },
            )
        except Exception:
            pass
        return StudentMonitoringSessionStopResponse(
            monitoring_session=StudentMonitoringSessionRead.model_validate(
                monitoring_session
            ),
            result=result_code,
        )

    read = MonitoringSessionRead.model_validate(monitoring_session)
    available, state = _worker_availability(registry, ms_id)
    try:
        broadcast_from_sync(
            request,
            [f"monitoring:{monitoring_session_id}"],
            {
                "type": "monitoring_stopped",
                "monitoring_session_id": monitoring_session_id,
                "status": read.status,
                "worker_available": available,
                "worker_state": state,
                "result": result_code,
            },
        )
    except Exception:
        pass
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
