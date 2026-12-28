"""Shared helpers and constants for monitoring-session routes."""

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

def facade_attr(name: str, default):
    """Resolve attributes from the facade module so test patches apply."""
    mod = sys.modules.get("api.routers.monitoring_sessions")
    if mod is not None and hasattr(mod, name):
        return getattr(mod, name)
    return default


_start_locks_guard = threading.Lock()
_start_locks: dict[str, threading.Lock] = {}


def _monitoring_start_lock(session_id: str) -> threading.Lock:
    """Serialize duplicate monitoring start requests for one exam session.

    The DB reconciliation/binding step and the worker registration must run
    as one critical section; otherwise concurrent duplicate requests can
    both bind a worker generation and one fails with a conflict.
    """
    with _start_locks_guard:
        lock = _start_locks.get(session_id)
        if lock is None:
            lock = threading.Lock()
            _start_locks[session_id] = lock
        return lock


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


ALLOWED_EVENT_TYPES = Literal[
    "NO_FACE_DETECTED",
    "MULTIPLE_FACES",
    "HEAD_ORIENTATION_CHANGE",
    "EYE_MOVEMENT",
    "MOUTH_MOVEMENT",
    "PROHIBITED_OBJECT",
    "VOICE_DETECTED",
    "TAB_SWITCH",
    "WINDOW_BLUR",
    "FOCUS_LOSS",
]

SCREEN_RECORDING_MAX_CHUNK_BYTES = 5 * 1024 * 1024
SCREEN_RECORDING_MAX_SESSION_BYTES = int(
    os.environ.get("SCREEN_RECORDING_MAX_SESSION_BYTES", 500 * 1024 * 1024)
)


def _recording_dir():
    configured = os.environ.get("SCREEN_RECORDING_DIR")
    base = (
        Path(configured)
        if configured
        else Path(__file__).resolve().parents[2] / "recordings"
    )
    base.mkdir(parents=True, exist_ok=True)
    return base


def _recording_path(monitoring_session_id):
    return _recording_dir() / f"screen-{monitoring_session_id}.webm"


def _authorize_monitoring_access(
    db, monitoring_session_id, current_user
):
    """Return (monitoring_session, participant) or raise APIError."""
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
        exam_session = participant_service.get_exam_session(
            db, participant.exam_session_id
        )
        if exam_session is not None:
            exam = db.get(Exam, exam_session.exam_id)
            if exam is not None and exam.status == "draft":
                raise APIError(
                    409, "exam_not_published", "Exam is not published."
                )
            if exam_session is not None and exam_session.status in (
                "finished", "cancelled"
            ):
                raise APIError(
                    409, "session_terminal", "Session has ended."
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
        exam_session = participant_service.get_exam_session(
            db, participant.exam_session_id
        )
        if exam_session is not None and exam_session.status in (
            "finished", "cancelled"
        ):
            raise APIError(
                409, "session_terminal", "Session has ended."
            )
    else:
        raise APIError(403, "forbidden", "Insufficient permissions.")
    return monitoring_session, participant


def _record_report_access(
    db, current_user, monitoring_session_id, outcome, reason=None
):
    try:
        MonitoringAuditService.record(
            db,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="monitoring_session.report",
            target_resource_type="monitoring_session",
            target_resource_id=monitoring_session_id,
            outcome=outcome,
            reason=reason,
        )
        db.commit()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass


