"""Shared helpers for exam-session routes."""

import sys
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
    AttemptGradingRead,
    ManualGradeSave,
    ManualGradingQuestionRead,
    ManualGradingSummaryRead,
    PendingFinalizationRead,
    PublicationRead,
    ResultRead,
    StudentResultRead,
    ExamAnswerRead,
    ExamAnswerSave,
    QuestionGradeRead,
    SubmissionReceiptRead,
    ExamAttemptRead,
    PaginatedResponse,
    StudentExamQuestionRead,
    StudentExamSessionContext,
)
from api.schemas.supervisor_assignment import (
    SupervisorAssignmentCreate,
    SupervisorAssignmentListResponse,
    SupervisorAssignmentRead,
)
from api.schemas.participant import (
    ParticipantCreate,
    ParticipantRead,
    ParticipantUpdate,
)
from api.services.participant_service import (
    JoinWindowClosedError,
    ParticipantAbsentError,
    ParticipantNotFoundError,
    ParticipantNotJoinedError,
    ParticipantService,
)
from api.services.exam_service import ExamSessionNotFoundError
from api.services.exam_service import (
    ConflictError,
    ExamArchivedError,
    ExamNotFoundError,
    ExamNotPublishedError,
    ExamService,
    InvalidStatusTransitionError,
    SessionNotRunningError,
    SessionTerminalError,
)
from api.authorization import require_session_access
from api.services.exam_session_supervisor_service import (
    ExamSessionSupervisorService,
    AssignmentSessionNotFoundError,
    AssignmentUserNotFoundError,
    InvalidSupervisorError,
    SupervisorAlreadyAssignedError,
)
from api.services.monitoring_audit_service import MonitoringAuditService
from api.services.monitoring_session_service import (
    MonitoringSessionService,
)
from api.services.grading_service import (
    GradingService,
    MissingGradingConfigError,
    AttemptNotFinalizedError,
)
from api.services.manual_grading_service import ManualGradingService
from api.services.result_service import (
    ResultService, ResultNotReadyError
)
from api.services.exam_answer_service import (
    AttemptExpiredError,
    AttemptNotActiveError as AnswerAttemptNotActiveError,
    ExamAnswerService,
    InvalidAnswerError,
    QuestionNotInExamError,
)
from api.services.exam_attempt_service import (
    AttemptNotActiveError,
    AttemptNotFoundError,
    AttemptSubmittedError,
    ExamAttemptService,
    MonitoringNotActiveError,
    MonitoringNoticeNotAcknowledgedError,
    ParticipantNotFoundError as AttemptParticipantNotFoundError,
    SessionNotRunningError as AttemptSessionNotRunningError,
)
from api.services.monitoring_session_status_service import (
    update_monitoring_session_status,
)
from api.dependencies import get_session_factory


def facade_attr(name: str, default):
    """Resolve attributes from the facade module so test patches apply."""
    mod = sys.modules.get("api.routers.exam_sessions")
    if mod is not None and hasattr(mod, name):
        return getattr(mod, name)
    return default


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
        session_factory = facade_attr("get_session_factory", get_session_factory)()
        session = session_factory()
        try:
            monitoring_service = MonitoringSessionService()
            monitoring_session = monitoring_service.get(
                session, monitoring_session_id
            )
            if monitoring_session is None:
                return
            if monitoring_session.status == "ended":
                return
            if monitoring_session.worker_instance_id is not None:
                update_monitoring_session_status(
                    session_factory,
                    monitoring_session_id=monitoring_session.id,
                    worker_instance_id=monitoring_session.worker_instance_id,
                    worker_generation=monitoring_session.worker_generation,
                    expected_statuses=(
                        "pending",
                        "connecting",
                        "calibrating",
                        "monitoring",
                        "disconnected",
                        "failed",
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
    if current_user.role == "administrator" and current_user.status == "active":
        return exam
    raise APIError(403, "forbidden", "Insufficient permissions.")


