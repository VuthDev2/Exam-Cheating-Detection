"""Monitoring-session frame, audio, and screen-recording routes."""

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
    SCREEN_RECORDING_MAX_CHUNK_BYTES,
    SCREEN_RECORDING_MAX_SESSION_BYTES,
    _authorize_monitoring_access,
    _recording_path,
)

router = APIRouter(tags=["monitoring-sessions"])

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
        MonitoringAuditService.record(
            db,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="monitoring_session.frame",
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
            action="monitoring_session.frame",
            target_resource_type="monitoring_session",
            target_resource_id=monitoring_session_id,
            outcome="denied",
            reason="not_found",
        )
        db.commit()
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
        if exam_session.status in ("finished", "cancelled"):
            raise APIError(
                409, "session_terminal", "Session has ended."
            )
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

    registry = request.app.state.worker_registry
    worker = registry.get(monitoring_session_id)
    if worker is None:
        raise APIError(
            503, "service_unavailable",
            "Monitoring worker is not running for this session.",
        )

    endpoint_started = time.perf_counter()
    validation_started = endpoint_started

    # Enforce declared MIME type (image/jpeg, case-insensitive,
    # ignoring parameters).
    declared_mime = (frame.content_type or "").split(";")[0].strip().lower()
    if declared_mime != "image/jpeg":
        raise APIError(
            415, "unsupported_media_type",
            "Unsupported media type. Only image/jpeg is accepted.",
        )

    settings_obj = getattr(
        request.app.state, "settings", None
    )
    frame_limit = 2 * 1024 * 1024
    if settings_obj is not None:
        frame_limit = getattr(
            settings_obj, "monitoring_frame_max_bytes", frame_limit
        )
    frame_limit = int(frame_limit)

    # Read at most the configured limit plus one byte.
    contents = frame.file.read(frame_limit + 1)
    if len(contents) > frame_limit:
        raise APIError(
            413, "payload_too_large",
            "Frame exceeds the maximum allowed size.",
        )
    if not contents:
        raise APIError(400, "bad_request", "Empty frame.")

    frame_metrics.record_duration(
        "request_validation_seconds",
        time.perf_counter() - validation_started,
    )

    # Validate JPEG and dimensions before OpenCV decoding.
    import io

    from PIL import Image

    try:
        with Image.open(io.BytesIO(contents)) as img:
            if (img.format or "").upper() != "JPEG":
                raise APIError(
                    400, "bad_request", "Could not decode image."
                )
            width, height = img.size
            if (
                width < 1
                or height < 1
                or width > 4096
                or height > 4096
            ):
                raise APIError(
                    400, "bad_request",
                    "Image dimensions exceed the allowed maximum.",
                )
            if width * height > 16777216:
                raise APIError(
                    400, "bad_request",
                    "Image pixel count exceeds the allowed maximum.",
                )
            img.verify()
    except APIError:
        raise
    except Exception:
        raise APIError(
            400, "bad_request", "Could not decode image."
        )

    set_live_frame(monitoring_session_id, contents)

    import cv2
    import numpy as np

    decode_started = time.perf_counter()
    try:
        buffer = np.frombuffer(contents, dtype=np.uint8)
        image = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
    except Exception:
        image = None
    frame_metrics.record_duration(
        "jpeg_decode_seconds", time.perf_counter() - decode_started
    )
    if image is None:
        raise APIError(400, "bad_request", "Could not decode image.")

    submit_started = time.perf_counter()
    try:
        observations = worker.submit_frame(image)
    except Exception as exc:
        frame_metrics.increment("frame_failures")
        import logging

        logging.getLogger(__name__).exception(
            "Frame processing failed"
        )
        raise APIError(
            503, "service_unavailable",
            "Frame processing failed.",
        )
    frame_metrics.record_duration(
        "worker_submit_seconds",
        time.perf_counter() - submit_started,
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
    calibration = observations.get("calibration")
    if isinstance(calibration, dict) and monitoring_session.worker_instance_id:
        calibration_state = str(calibration.get("state") or "").upper()
        calibrated = calibration.get("calibrated") is True or (
            calibration_state == "CALIBRATED"
        )
        current_status = monitoring_session.status
        current_calibration = monitoring_session.calibration_status
        try:
            if calibrated and (
                current_status != "monitoring"
                or current_calibration != "calibrated"
            ):
                update_monitoring_session_status(
                    get_session_factory(),
                    monitoring_session_id=monitoring_session.id,
                    worker_instance_id=monitoring_session.worker_instance_id,
                    worker_generation=monitoring_session.worker_generation,
                    expected_statuses=(
                        "connecting",
                        "calibrating",
                        "monitoring",
                    ),
                    new_status="monitoring",
                    calibration_status="calibrated",
                )
            elif (
                not calibrated
                and calibration_state == "COLLECTING"
                and current_calibration != "collecting"
                and current_status in ("connecting", "calibrating")
            ):
                update_monitoring_session_status(
                    get_session_factory(),
                    monitoring_session_id=monitoring_session.id,
                    worker_instance_id=monitoring_session.worker_instance_id,
                    worker_generation=monitoring_session.worker_generation,
                    expected_statuses=("connecting", "calibrating"),
                    new_status=current_status,
                    calibration_status="collecting",
                )
        except Exception:
            pass
    try:
        broadcast_from_sync(
            request,
            [
                f"monitoring:{monitoring_session_id}",
                f"exam-session:{participant.exam_session_id}",
            ],
            {
                "type": "frame_observed",
                "monitoring_session_id": monitoring_session_id,
                "observations": observations,
            },
        )
    except Exception:
        pass
    frame_metrics.increment("http_frames_accepted")
    frame_metrics.record_duration(
        "endpoint_seconds", time.perf_counter() - endpoint_started
    )
    return observations


@router.get("/monitoring-sessions/{monitoring_session_id}/live-frame")
def get_monitoring_live_frame(
    monitoring_session_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator", "supervisor")),
):
    """Return the latest in-memory camera frame for live proctor viewing."""
    monitoring_service = MonitoringSessionService()
    monitoring_session = monitoring_service.get(db, monitoring_session_id)
    if monitoring_session is None:
        raise APIError(404, "not_found", "Monitoring session not found.")

    participant_service = ParticipantService()
    participant = participant_service.get_participant(
        db, monitoring_session.participant_id
    )
    if participant is None:
        raise APIError(404, "not_found", "Monitoring session not found.")

    if current_user.role == "supervisor":
        require_session_access(db, current_user, participant.exam_session_id)

    if monitoring_session.status in ("ended", "failed", "disconnected"):
        clear_live_frame(monitoring_session_id)
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    frame_bytes = get_live_frame(monitoring_session_id)
    if not frame_bytes:
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    return Response(
        content=frame_bytes,
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store"},
    )


@router.post(
    "/monitoring-sessions/{monitoring_session_id}/audio",
    response_model=dict,
)
def submit_monitoring_audio(
    monitoring_session_id: str,
    payload: MonitoringAudioSample,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Accept one microphone loudness sample for a monitoring session."""
    monitoring_session, _participant = _authorize_monitoring_access(
        db, monitoring_session_id, current_user
    )
    registry = request.app.state.worker_registry
    worker = registry.get(monitoring_session.id)
    if worker is None:
        raise APIError(
            503,
            "service_unavailable",
            "Monitoring worker is not running for this session.",
        )
    try:
        recorded = worker.submit_audio(payload.level)
    except Exception:
        raise APIError(
            503, "service_unavailable", "Audio processing failed."
        )
    if not isinstance(recorded, (list, tuple)):
        recorded = []
    recorded = [str(item) for item in recorded]
    if recorded:
        try:
            broadcast_from_sync(
                request,
                [f"monitoring:{monitoring_session_id}"],
                {
                    "type": "audio_observed",
                    "monitoring_session_id": monitoring_session_id,
                    "recorded_events": recorded,
                },
            )
        except Exception:
            pass
    return {"recorded_events": recorded}



@router.post(
    "/monitoring-sessions/{monitoring_session_id}/screen-recording",
    response_model=dict,
)
def upload_screen_recording_chunk(
    monitoring_session_id: str,
    request: Request,
    chunk: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Append one screen-recording chunk to the session recording."""
    monitoring_session, _participant = _authorize_monitoring_access(
        db, monitoring_session_id, current_user
    )
    declared_mime = (
        (chunk.content_type or "").split(";")[0].strip().lower()
    )
    allowed = {
        "video/webm",
        "video/mp4",
        "application/octet-stream",
    }
    if declared_mime not in allowed:
        raise APIError(
            415,
            "unsupported_media_type",
            "Unsupported media type. Only screen recordings are accepted.",
        )
    contents = chunk.file.read(SCREEN_RECORDING_MAX_CHUNK_BYTES + 1)
    if len(contents) > SCREEN_RECORDING_MAX_CHUNK_BYTES:
        raise APIError(
            413,
            "payload_too_large",
            "Screen recording chunk exceeds the maximum allowed size.",
        )
    if not contents:
        raise APIError(400, "bad_request", "Empty recording chunk.")

    if monitoring_session.status == "ended":
        raise APIError(
            409,
            "session_terminal",
            "Monitoring session has already ended.",
        )

    path = _recording_path(monitoring_session.id)
    existing_size = path.stat().st_size if path.exists() else 0
    if existing_size + len(contents) > SCREEN_RECORDING_MAX_SESSION_BYTES:
        raise APIError(
            413,
            "payload_too_large",
            "Screen recording exceeds the maximum allowed session size.",
        )
    with open(path, "ab") as handle:
        handle.write(contents)
    size = path.stat().st_size
    try:
        broadcast_from_sync(
            request,
            [f"monitoring:{monitoring_session_id}"],
            {
                "type": "screen_recording_updated",
                "monitoring_session_id": monitoring_session_id,
                "size": size,
            },
        )
    except Exception:
        pass
    return {"size": size, "recording_available": True}


@router.get("/monitoring-sessions/{monitoring_session_id}/screen-recording")
def download_screen_recording(
    monitoring_session_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_role("administrator", "supervisor")
    ),
):
    """Download the stored screen recording for a monitoring session."""
    monitoring_session, _participant = _authorize_monitoring_access(
        db, monitoring_session_id, current_user
    )
    path = _recording_path(monitoring_session.id)
    if not path.is_file() or path.stat().st_size == 0:
        raise APIError(404, "not_found", "No screen recording is available.")
    return FileResponse(
        path,
        media_type="video/webm",
        filename=f"screen-recording-{monitoring_session.id}.webm",
    )


