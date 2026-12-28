"""Exam-session CRUD and lifecycle routes."""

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


from api.routers.exam_session.shared import (
    _cleanup_monitoring_worker,
    get_managed_exam,
)

router = APIRouter(tags=["exam-sessions"])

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
    assigned_supervisor_id = (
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
            assigned_supervisor_id=assigned_supervisor_id,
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
        require_role("administrator")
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
            allow_link_join=payload.allow_link_join,
            join_code=payload.join_code,
        )
    except ExamNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))
    except ExamNotPublishedError as exc:
        raise APIError(409, "exam_not_published", str(exc))
    except ExamArchivedError as exc:
        raise APIError(409, "exam_archived", str(exc))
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
    if current_user.role == "administrator":
        pass
    elif current_user.role == "supervisor":
        require_session_access(db, current_user, session_id)
    elif current_user.role == "student":
        participant_service = ParticipantService()
        assignment = participant_service.find_assignment(
            db,
            exam_session_id=session_id,
            student_id=current_user.id,
        )
        if assignment is None and not exam_session.allow_link_join:
            raise APIError(
                403, "forbidden", "Insufficient permissions."
            )
        exam = db.get(Exam, exam_session.exam_id)
        if exam is not None and exam.status == "draft":
            raise APIError(
                409, "exam_not_published", "Exam is not published."
            )
        result = ExamSessionRead.model_validate(exam_session)
        result.join_code = None
        return result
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
        require_role("administrator")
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
        require_role("administrator")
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
    "/exam-sessions/{session_id}/start",
    response_model=ExamSessionRead,
)
def start_exam_session_route(
    session_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    service = ExamService()
    exam_session = service.get_exam_session(db, session_id)
    if exam_session is None:
        raise APIError(404, "not_found", "Exam session not found.")
    try:
        updated, changed = service.start_exam_session(db, exam_session)
    except ExamNotPublishedError as exc:
        raise APIError(409, "exam_not_published", str(exc))
    except InvalidStatusTransitionError as exc:
        raise APIError(409, "invalid_status_transition", str(exc))
    except ExamSessionNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))
    except (IntegrityError, ValueError) as exc:
        raise APIError(400, "bad_request", str(exc))
    db.commit()
    db.refresh(updated)
    return ExamSessionRead.model_validate(updated)


@router.post(
    "/exam-sessions/{session_id}/finish",
    response_model=ExamSessionRead,
)
def finish_exam_session_route(
    session_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    service = ExamService()
    exam_session = service.get_exam_session(db, session_id)
    if exam_session is None:
        raise APIError(404, "not_found", "Exam session not found.")
    try:
        updated, changed = service.finish_exam_session(db, exam_session)
    except InvalidStatusTransitionError as exc:
        raise APIError(409, "invalid_status_transition", str(exc))
    except ExamSessionNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))
    except (IntegrityError, ValueError) as exc:
        raise APIError(400, "bad_request", str(exc))
    db.commit()
    db.refresh(updated)
    if changed and updated.status == "finished":
        monitoring_service = MonitoringSessionService()
        monitoring_sessions = monitoring_service.list_for_exam_session(
            db, session_id
        )
        for monitoring_session in monitoring_sessions:
            _cleanup_monitoring_worker(
                request, monitoring_session.id, "ended"
            )
    return ExamSessionRead.model_validate(updated)


@router.post(
    "/exam-sessions/finish-expired",
    response_model=dict,
)
def finish_expired_exam_sessions_route(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_role("administrator")
    ),
):
    service = ExamService()
    finished_ids = service.finish_expired_exam_sessions(db)
    db.commit()
    # Clean up monitoring workers for finished sessions.
    monitoring_service = MonitoringSessionService()
    for session_id in finished_ids:
        monitoring_sessions = monitoring_service.list_for_exam_session(
            db, session_id
        )
        for monitoring_session in monitoring_sessions:
            _cleanup_monitoring_worker(
                request, monitoring_session.id, "ended"
            )
    return {"finished": len(finished_ids), "session_ids": finished_ids}


@router.post(
    "/exam-sessions/{session_id}/cancel",
    response_model=ExamSessionRead,
)
def cancel_exam_session_route(
    session_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    service = ExamService()
    exam_session = service.get_exam_session(db, session_id)
    if exam_session is None:
        raise APIError(404, "not_found", "Exam session not found.")
    try:
        updated, changed = service.cancel_exam_session(db, exam_session)
    except InvalidStatusTransitionError as exc:
        raise APIError(409, "invalid_status_transition", str(exc))
    except ExamSessionNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))
    except (IntegrityError, ValueError) as exc:
        raise APIError(400, "bad_request", str(exc))
    db.commit()
    db.refresh(updated)
    if changed and updated.status == "cancelled":
        monitoring_service = MonitoringSessionService()
        monitoring_sessions = monitoring_service.list_for_exam_session(
            db, session_id
        )
        for monitoring_session in monitoring_sessions:
            _cleanup_monitoring_worker(
                request, monitoring_session.id, "ended"
            )
    return ExamSessionRead.model_validate(updated)


