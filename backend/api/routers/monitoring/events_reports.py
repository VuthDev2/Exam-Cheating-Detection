"""Monitoring-session events, reviews, and report routes."""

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
    ALLOWED_EVENT_TYPES,
    _authorize_monitoring_access,
    _record_report_access,
)

router = APIRouter(tags=["monitoring-sessions"])

@router.post(
    "/monitoring-sessions/{monitoring_session_id}/client-event",
    response_model=dict,
)
def record_monitoring_client_event(
    monitoring_session_id: str,
    payload: dict,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Record a client-reported monitoring event.

    Used by the student client to report events that the camera
    pipeline cannot observe directly, such as leaving the exam
    screen or switching browser tabs. The event is stored like
    any other monitoring event and becomes part of the review
    trail.
    """
    monitoring_session, _participant = _authorize_monitoring_access(
        db, monitoring_session_id, current_user
    )

    if current_user.role != "student":
        raise APIError(
            403, "forbidden", "Insufficient permissions."
        )

    if not isinstance(payload, dict):
        raise APIError(
            400, "bad_request", "Invalid payload."
        )

    event_type = str(payload.get("event_type") or "").strip().upper()
    if not event_type:
        raise APIError(
            400, "bad_request", "event_type is required."
        )
    allowed = {"TAB_SWITCH", "WINDOW_BLUR", "FOCUS_LOSS"}
    if event_type not in allowed:
        raise APIError(
            400, "bad_request", "Unsupported event type."
        )

    description = str(
        payload.get("description")
        or f"Student {event_type.lower().replace('_', ' ')}."
    ).strip()
    if not description:
        description = f"Student {event_type.lower().replace('_', ' ')}."

    from api.services.monitoring_event_service import (
        MonitoringEventService,
    )

    try:
        service = MonitoringEventService()
        rows = service.create_events(
            db,
            monitoring_session.id,
            {
                "event_type": event_type,
                "description": description,
                "confidence": None,
                "face_count": None,
            },
        )
        db.commit()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise APIError(
            503, "service_unavailable", "Could not record event."
        )

    recorded = [row.event_type for row in rows]
    try:
        broadcast_from_sync(
            request,
            [f"monitoring:{monitoring_session_id}"],
            {
                "type": "client_event_recorded",
                "monitoring_session_id": monitoring_session_id,
                "recorded_events": recorded,
            },
        )
    except Exception:
        pass
    return {"recorded_events": recorded}



@router.get("/monitoring-sessions/{monitoring_session_id}/report")
def get_monitoring_report(
    monitoring_session_id: str,
    format: Literal["html", "pdf"] = Query(default="html"),
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_role("administrator", "supervisor")
    ),
):
    """Return an HTML or PDF monitoring report for one session."""
    try:
        monitoring_session, participant = _authorize_monitoring_access(
            db, monitoring_session_id, current_user
        )
    except APIError as exc:
        _record_report_access(
            db, current_user, monitoring_session_id, "denied", exc.code
        )
        raise

    event_service = MonitoringEventService()
    events, _total = event_service.list_events(
        db, monitoring_session_id, limit=100000, offset=0
    )
    reviews = list(
        db.scalars(
            select(SupervisorReview)
            .where(
                SupervisorReview.monitoring_session_id
                == monitoring_session_id
            )
            .order_by(SupervisorReview.created_at.asc())
        ).all()
    )
    student_name = None
    try:
        student = db.get(User, participant.student_id)
        if student is not None:
            student_name = student.full_name
    except Exception:
        student_name = None
    data = build_report_data(
        monitoring_session,
        events,
        reviews=reviews,
        participant=participant,
        student_name=student_name,
    )
    _record_report_access(
        db, current_user, monitoring_session_id, "success"
    )
    if format == "pdf":
        body = render_report_pdf(data)
        return Response(
            content=body,
            media_type="application/pdf",
            headers={
                "Content-Disposition": (
                    'attachment; filename="monitoring-report-'
                    f'{monitoring_session.id}.pdf"'
                )
            },
        )
    body = render_report_html(data)
    return Response(
        content=body,
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Disposition": (
                'attachment; filename="monitoring-report-'
                f'{monitoring_session.id}.html"'
            )
        },
    )


@router.get(
    "/monitoring-sessions/{monitoring_session_id}/events",
    response_model=PaginatedResponse[MonitoringEventRead],
)
def list_monitoring_session_events(
    monitoring_session_id: str,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    event_type: ALLOWED_EVENT_TYPES | None = Query(default=None),
    review_status: Literal["all", "unreviewed", "reviewed"] = Query(
        default="all"
    ),
    prioritize_unreviewed: bool = Query(default=False),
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
        MonitoringAuditService.record(
            db,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="monitoring_events.list",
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
            action="monitoring_events.list",
            target_resource_type="monitoring_session",
            target_resource_id=monitoring_session_id,
            outcome="denied",
            reason="not_found",
        )
        db.commit()
        raise APIError(404, "not_found", "Monitoring session not found.")

    exam_session = participant_service.get_exam_session(
        db, participant.exam_session_id
    )
    if exam_session is None:
        MonitoringAuditService.record(
            db,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="monitoring_events.list",
            target_resource_type="monitoring_session",
            target_resource_id=monitoring_session_id,
            outcome="denied",
            reason="not_found",
        )
        db.commit()
        raise APIError(404, "not_found", "Monitoring session not found.")

    try:
        require_session_access(db, current_user, exam_session.id)
    except APIError as exc:
        MonitoringAuditService.record(
            db,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="monitoring_events.list",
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
        action="monitoring_events.list",
        target_resource_type="monitoring_session",
        target_resource_id=monitoring_session_id,
        outcome="success",
    )
    db.commit()

    event_service = MonitoringEventService()
    items, total = event_service.list_events(
        db,
        monitoring_session_id,
        limit=limit,
        offset=offset,
        event_type=event_type,
        review_status=None if review_status == "all" else review_status,
        prioritize_unreviewed=prioritize_unreviewed,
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
        MonitoringAuditService.record(
            db,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="monitoring_review.create",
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
            action="monitoring_review.create",
            target_resource_type="monitoring_session",
            target_resource_id=monitoring_session_id,
            outcome="denied",
            reason="not_found",
        )
        db.commit()
        raise APIError(404, "not_found", "Monitoring session not found.")

    exam_session = participant_service.get_exam_session(
        db, participant.exam_session_id
    )
    if exam_session is None:
        MonitoringAuditService.record(
            db,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="monitoring_review.create",
            target_resource_type="monitoring_session",
            target_resource_id=monitoring_session_id,
            outcome="denied",
            reason="not_found",
        )
        db.commit()
        raise APIError(404, "not_found", "Monitoring session not found.")

    try:
        require_session_access(db, current_user, exam_session.id)
    except APIError as exc:
        MonitoringAuditService.record(
            db,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="monitoring_review.create",
            target_resource_type="monitoring_session",
            target_resource_id=monitoring_session_id,
            outcome="denied",
            reason=exc.code,
        )
        db.commit()
        raise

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
        MonitoringAuditService.record(
            db,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="monitoring_review.create",
            target_resource_type="monitoring_session",
            target_resource_id=monitoring_session_id,
            outcome="denied",
            reason="validation_error",
        )
        db.commit()
        raise APIError(422, "validation_error", str(exc))

    MonitoringAuditService.record(
        db,
        actor_user_id=current_user.id,
        actor_role=current_user.role,
        action="monitoring_review.create",
        target_resource_type="monitoring_session",
        target_resource_id=monitoring_session_id,
        outcome="success",
    )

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
        MonitoringAuditService.record(
            db,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="monitoring_reviews.list",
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
            action="monitoring_reviews.list",
            target_resource_type="monitoring_session",
            target_resource_id=monitoring_session_id,
            outcome="denied",
            reason="not_found",
        )
        db.commit()
        raise APIError(404, "not_found", "Monitoring session not found.")

    exam_session = participant_service.get_exam_session(
        db, participant.exam_session_id
    )
    if exam_session is None:
        MonitoringAuditService.record(
            db,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="monitoring_reviews.list",
            target_resource_type="monitoring_session",
            target_resource_id=monitoring_session_id,
            outcome="denied",
            reason="not_found",
        )
        db.commit()
        raise APIError(404, "not_found", "Monitoring session not found.")

    try:
        require_session_access(db, current_user, exam_session.id)
    except APIError as exc:
        MonitoringAuditService.record(
            db,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="monitoring_reviews.list",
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
        action="monitoring_reviews.list",
        target_resource_type="monitoring_session",
        target_resource_id=monitoring_session_id,
        outcome="success",
    )
    db.commit()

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

