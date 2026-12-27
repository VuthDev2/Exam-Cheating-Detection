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
        if assignment is None:
            raise APIError(
                403, "forbidden", "Insufficient permissions."
            )
        exam = db.get(Exam, exam_session.exam_id)
        if exam is not None and exam.status == "draft":
            raise APIError(
                409, "exam_not_published", "Exam is not published."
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
    "/exam-sessions/{session_id}/participants",
    response_model=ParticipantRead,
    status_code=status.HTTP_201_CREATED,
)
def assign_participant(
    session_id: str,
    payload: ParticipantCreate,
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
    if current_user.role == "administrator":
        pass
    elif current_user.role == "supervisor":
        from api.authorization import require_session_access

        require_session_access(db, current_user, session_id)
    else:
        raise APIError(403, "forbidden", "Insufficient permissions.")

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
        require_role("administrator")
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
    except ExamNotPublishedError as exc:
        raise APIError(409, "exam_not_published", str(exc))
    except SessionTerminalError as exc:
        raise APIError(409, "session_terminal", str(exc))
    except SessionNotRunningError as exc:
        raise APIError(409, "session_not_running", str(exc))
    except ParticipantAbsentError as exc:
        raise APIError(409, "participant_absent", str(exc))
    except JoinWindowClosedError as exc:
        raise APIError(409, "join_window_closed", str(exc))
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

    attempt_service = ExamAttemptService()
    try:
        updated, _attempt = attempt_service.submit_student_exam(
            db, session_id, current_user.id, require_attempt=False
        )
    except ExamNotPublishedError as exc:
        raise APIError(409, "exam_not_published", str(exc))
    except ParticipantNotJoinedError as exc:
        raise APIError(409, "participant_not_joined", str(exc))
    except SessionTerminalError as exc:
        raise APIError(409, "session_terminal", str(exc))
    except SessionNotRunningError as exc:
        raise APIError(409, "session_not_running", str(exc))
    except AttemptParticipantNotFoundError as exc:
        raise APIError(403, "forbidden", str(exc))
    except ConflictError as exc:
        raise APIError(409, "conflict", str(exc))
    except ValueError as exc:
        raise APIError(400, "bad_request", str(exc))

    db.commit()
    db.refresh(updated)

    # Monitoring cleanup is independent of the committed submission.
    try:
        monitoring_service = MonitoringSessionService()
        monitoring_session = monitoring_service.get_by_participant(
            db, assignment.id
        )
        if monitoring_session is not None:
            _cleanup_monitoring_worker(
                request, monitoring_session.id, "ended"
            )
    except Exception:
        pass

    return ParticipantRead.model_validate(updated)


@router.get(
    "/exam-sessions/{session_id}/student-context",
    response_model=StudentExamSessionContext,
)
def get_student_exam_session_context(
    session_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.role != "student":
        raise APIError(403, "forbidden", "Insufficient permissions.")
    participant_service = ParticipantService()
    try:
        context = participant_service.get_student_context(
            db,
            exam_session_id=session_id,
            student_id=current_user.id,
        )
    except ExamSessionNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))
    except ExamNotPublishedError as exc:
        raise APIError(409, "exam_not_published", str(exc))
    except PermissionError as exc:
        raise APIError(403, "forbidden", str(exc))
    return context


@router.get(
    "/exam-sessions/{session_id}/attempt",
    response_model=ExamAttemptRead,
)
def get_exam_attempt(
    session_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("student")),
):
    service = ExamAttemptService()
    try:
        attempt = service.get_attempt(
            db, session_id, current_user.id
        )
    except ExamSessionNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))
    except AttemptParticipantNotFoundError as exc:
        raise APIError(403, "forbidden", str(exc))
    except AttemptNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))
    except ExamNotPublishedError as exc:
        raise APIError(409, "exam_not_published", str(exc))
    return ExamAttemptRead.model_validate(attempt)


@router.post(
    "/exam-sessions/{session_id}/attempt",
    response_model=ExamAttemptRead,
)
def create_exam_attempt(
    session_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("student")),
):
    service = ExamAttemptService()
    try:
        attempt = service.create_or_get_attempt(
            db, session_id, current_user.id
        )
    except ExamSessionNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))
    except AttemptParticipantNotFoundError as exc:
        raise APIError(403, "forbidden", str(exc))
    except ExamNotPublishedError as exc:
        raise APIError(409, "exam_not_published", str(exc))
    except AttemptSessionNotRunningError as exc:
        raise APIError(409, "session_not_running", str(exc))
    except AttemptSubmittedError as exc:
        raise APIError(409, "attempt_submitted", str(exc))
    except SessionTerminalError as exc:
        raise APIError(409, "session_terminal", str(exc))
    except ParticipantNotJoinedError as exc:
        raise APIError(409, "participant_not_joined", str(exc))
    except ParticipantAbsentError as exc:
        raise APIError(409, "participant_absent", str(exc))
    except MonitoringNoticeNotAcknowledgedError as exc:
        raise APIError(409, "monitoring_notice_not_acknowledged", str(exc))
    except MonitoringNotActiveError as exc:
        raise APIError(409, "monitoring_not_active", str(exc))
    db.commit()
    db.refresh(attempt)
    return ExamAttemptRead.model_validate(attempt)


@router.get(
    "/exam-sessions/{session_id}/attempt/questions",
    response_model=list[StudentExamQuestionRead],
)
def get_exam_attempt_questions(
    session_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("student")),
):
    service = ExamAttemptService()
    try:
        questions, attempt = service.get_attempt_questions(
            db, session_id, current_user.id
        )
    except ExamSessionNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))
    except AttemptParticipantNotFoundError as exc:
        raise APIError(403, "forbidden", str(exc))
    except AttemptNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))
    except ExamNotPublishedError as exc:
        raise APIError(409, "exam_not_published", str(exc))
    except AttemptNotActiveError as exc:
        raise APIError(409, "attempt_not_active", str(exc))
    return [
        StudentExamQuestionRead.model_validate(question)
        for question in questions
    ]


@router.get(
    "/exam-sessions/{session_id}/attempt/answers",
    response_model=list[ExamAnswerRead],
)
def list_exam_answers(
    session_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("student")),
):
    service = ExamAnswerService()
    try:
        answers = service.list_answers(
            db, session_id, current_user.id
        )
    except ExamSessionNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))
    except AttemptParticipantNotFoundError as exc:
        raise APIError(403, "forbidden", str(exc))
    except AttemptNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))
    except AttemptNotActiveError as exc:
        raise APIError(409, "attempt_not_active", str(exc))
    except AnswerAttemptNotActiveError as exc:
        raise APIError(409, "attempt_not_active", str(exc))
    except AttemptExpiredError as exc:
        raise APIError(409, "attempt_expired", str(exc))
    return [ExamAnswerRead.model_validate(item) for item in answers]


@router.put(
    "/exam-sessions/{session_id}/attempt/answers/{question_id}",
    response_model=ExamAnswerRead,
)
def save_exam_answer(
    session_id: str,
    question_id: str,
    payload: ExamAnswerSave,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("student")),
):
    service = ExamAnswerService()
    selected = payload.selected_option_ids
    text = payload.text_answer
    try:
        answer = service.save_answer(
            db,
            session_id,
            current_user.id,
            question_id,
            selected,
            text,
        )
    except ExamSessionNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))
    except AttemptParticipantNotFoundError as exc:
        raise APIError(403, "forbidden", str(exc))
    except AttemptNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))
    except AnswerAttemptNotActiveError as exc:
        raise APIError(409, "attempt_not_active", str(exc))
    except AttemptExpiredError as exc:
        raise APIError(409, "attempt_expired", str(exc))
    except QuestionNotInExamError as exc:
        raise APIError(409, "question_not_in_exam", str(exc))
    except InvalidAnswerError as exc:
        raise APIError(409, "invalid_answer", str(exc))
    db.commit()
    db.refresh(answer)
    return ExamAnswerRead.model_validate(answer)


@router.post(
    "/exam-sessions/{session_id}/attempt/submit",
    response_model=ExamAttemptRead,
)
def submit_exam_attempt(
    session_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("student")),
):
    service = ExamAttemptService()
    try:
        attempt = service.submit_attempt(
            db, session_id, current_user.id
        )
    except ExamSessionNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))
    except AttemptParticipantNotFoundError as exc:
        raise APIError(403, "forbidden", str(exc))
    except AttemptNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))
    except ExamNotPublishedError as exc:
        raise APIError(409, "exam_not_published", str(exc))
    except SessionTerminalError as exc:
        raise APIError(409, "session_terminal", str(exc))
    except SessionNotRunningError as exc:
        raise APIError(409, "session_not_running", str(exc))
    except ParticipantNotJoinedError as exc:
        raise APIError(409, "participant_not_joined", str(exc))
    except ValueError as exc:
        raise APIError(400, "bad_request", str(exc))
    db.commit()
    db.refresh(attempt)

    # Monitoring cleanup is independent of finalization.
    try:
        participant_service = ParticipantService()
        assignment = participant_service.find_assignment(
            db, exam_session_id=session_id, student_id=current_user.id
        )
        if assignment is not None:
            monitoring_service = MonitoringSessionService()
            monitoring_session = (
                monitoring_service.get_by_participant(db, assignment.id)
            )
            if monitoring_session is not None:
                _cleanup_monitoring_worker(
                    request, monitoring_session.id, "ended"
                )
    except Exception:
        pass

    return ExamAttemptRead.model_validate(attempt)


@router.get(
    "/exam-sessions/{session_id}/attempt/receipt",
    response_model=SubmissionReceiptRead,
)
def get_submission_receipt(
    session_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("student")),
):
    service = ExamAttemptService()
    try:
        receipt = service.get_receipt(
            db, session_id, current_user.id
        )
    except ExamSessionNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))
    except AttemptParticipantNotFoundError as exc:
        raise APIError(403, "forbidden", str(exc))
    except AttemptNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))
    except ExamNotPublishedError as exc:
        raise APIError(409, "exam_not_published", str(exc))
    return SubmissionReceiptRead.model_validate(receipt)


@router.post(
    "/exam-attempts/{attempt_id}/grade",
    response_model=AttemptGradingRead,
)
def grade_exam_attempt(
    attempt_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    service = GradingService()
    try:
        grade = service.grade_attempt(db, attempt_id)
    except MissingGradingConfigError as exc:
        raise APIError(409, "missing_grading_config", str(exc))
    except AttemptNotFinalizedError as exc:
        raise APIError(409, "attempt_not_finalized", str(exc))
    except ValueError as exc:
        raise APIError(404, "not_found", str(exc))
    db.commit()
    db.refresh(grade)
    question_grades = [
        QuestionGradeRead.model_validate(item)
        for item in grade.question_grades
    ]
    return AttemptGradingRead(
        attempt_id=grade.attempt_id,
        status=grade.status,
        total_awarded_marks=grade.total_awarded_marks,
        total_max_marks=grade.total_max_marks,
        graded_at=grade.graded_at,
        question_grades=question_grades,
    )


@router.get(
    "/exam-attempts/{attempt_id}/grading",
    response_model=AttemptGradingRead,
)
def get_exam_attempt_grading(
    attempt_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    from api.models.exam_grading import ExamAttemptGrade

    grade = db.scalar(
        select(ExamAttemptGrade).where(
            ExamAttemptGrade.attempt_id == attempt_id
        )
    )
    if grade is None:
        raise APIError(404, "not_found", "Grading not found.")
    question_grades = [
        QuestionGradeRead.model_validate(item)
        for item in grade.question_grades
    ]
    return AttemptGradingRead(
        attempt_id=grade.attempt_id,
        status=grade.status,
        total_awarded_marks=grade.total_awarded_marks,
        total_max_marks=grade.total_max_marks,
        graded_at=grade.graded_at,
        question_grades=question_grades,
    )


@router.get(
    "/exam-attempts/{attempt_id}/manual-grading",
    response_model=ManualGradingSummaryRead,
)
def get_manual_grading(
    attempt_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    from api.models.exam_attempt import ExamAttempt
    from api.models.exam_grading import ExamQuestionGrade
    from api.models.exam_answer import ExamAnswer

    attempt = db.get(ExamAttempt, attempt_id)
    if attempt is None:
        raise APIError(404, "not_found", "Attempt not found.")
    exam = attempt.exam_session.exam
    answers = {
        answer.question_id: answer
        for answer in db.scalars(
            select(ExamAnswer).where(
                ExamAnswer.attempt_id == attempt.id
            )
        ).all()
    }
    grades = {
        grade.question_id: grade
        for grade in db.scalars(
            select(ExamQuestionGrade).where(
                ExamQuestionGrade.attempt_id == attempt.id
            )
        ).all()
    }
    from api.models.exam_grading import ExamAttemptGrade

    attempt_grade = db.scalar(
        select(ExamAttemptGrade).where(
            ExamAttemptGrade.attempt_id == attempt.id
        )
    )
    status = attempt_grade.status if attempt_grade else "pending_manual"
    total_awarded = (
        attempt_grade.total_awarded_marks if attempt_grade else 0
    )
    total_max = (
        attempt_grade.total_max_marks
        if attempt_grade
        else sum(q.marks for q in exam.questions)
    )
    graded_at = attempt_grade.graded_at if attempt_grade else None

    question_reads = []
    for question in exam.questions:
        answer = answers.get(question.id)
        grade = grades.get(question.id)
        question_reads.append(
            ManualGradingQuestionRead(
                question_id=question.id,
                prompt=question.prompt,
                question_type=question.question_type,
                max_marks=question.marks,
                student_answer_text=(
                    answer.text_answer if answer is not None else None
                ),
                selected_option_ids=(
                    answer.selected_option_ids or []
                    if answer is not None
                    else []
                ),
                awarded_marks=(
                    grade.awarded_marks if grade is not None else None
                ),
                feedback=(
                    grade.feedback if grade is not None else None
                ),
                grading_status=(
                    grade.grading_status
                    if grade is not None
                    else "pending_manual"
                ),
                grading_method=(
                    grade.grading_method if grade is not None else None
                ),
                grader_id=(
                    grade.grader_id if grade is not None else None
                ),
                graded_at=(
                    grade.graded_at if grade is not None else None
                ),
            )
        )

    return ManualGradingSummaryRead(
        attempt_id=attempt.id,
        status=status,
        total_awarded_marks=total_awarded,
        total_max_marks=total_max,
        graded_at=graded_at,
        questions=question_reads,
    )


@router.put(
    "/exam-attempts/{attempt_id}/manual-grading/questions/{question_id}",
    response_model=ManualGradingQuestionRead,
)
def save_manual_grade(
    attempt_id: str,
    question_id: str,
    payload: ManualGradeSave,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    service = ManualGradingService()
    try:
        grade = service.grade_question(
            db,
            attempt_id,
            question_id,
            payload.awarded_marks,
            payload.feedback,
            current_user.id,
        )
    except ValueError as exc:
        message = str(exc)
        if "not found" in message.lower():
            raise APIError(404, "not_found", message)
        raise APIError(400, "bad_request", message)
    db.commit()
    db.refresh(grade)
    # Need question prompt etc; fetch via summary? Return minimal.
    from api.models.exam_question import ExamQuestion

    from api.models.exam_answer import ExamAnswer

    question = db.get(ExamQuestion, question_id)
    answer = db.scalar(
        select(ExamAnswer).where(
            ExamAnswer.attempt_id == attempt_id,
            ExamAnswer.question_id == question_id,
        )
    )
    return ManualGradingQuestionRead(
        question_id=question.id,
        prompt=question.prompt,
        question_type=question.question_type,
        max_marks=question.marks,
        student_answer_text=(
            answer.text_answer if answer is not None else None
        ),
        selected_option_ids=(
            answer.selected_option_ids or []
            if answer is not None
            else []
        ),
        awarded_marks=grade.awarded_marks,
        feedback=grade.feedback,
        grading_status=grade.grading_status,
        grading_method=grade.grading_method,
        grader_id=grade.grader_id,
        graded_at=grade.graded_at,
    )


@router.get(
    "/results/pending-finalization",
    response_model=list[PendingFinalizationRead],
)
def list_pending_finalization(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    service = ResultService()
    items = service.list_pending_finalization(db)
    output = []
    for attempt, result in items:
        exam = attempt.exam_session.exam
        from api.models.exam_grading import ExamAttemptGrade

        grade = db.scalar(
            select(ExamAttemptGrade).where(
                ExamAttemptGrade.attempt_id == attempt.id
            )
        )
        grading_status = grade.status if grade is not None else "pending"
        output.append(
            PendingFinalizationRead(
                attempt_id=attempt.id,
                exam_title=exam.title,
                grading_status=grading_status,
                needs_review=result.needs_review if result else True,
            )
        )
    return output


@router.get(
    "/exam-attempts/{attempt_id}/result",
    response_model=ResultRead,
)
def get_exam_result(
    attempt_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    from api.models.exam_result import ExamResult

    result = db.scalar(
        select(ExamResult).where(ExamResult.attempt_id == attempt_id)
    )
    if result is None:
        raise APIError(404, "not_found", "Result not found.")
    return ResultRead.model_validate(result)


@router.post(
    "/exam-attempts/{attempt_id}/finalize",
    response_model=ResultRead,
)
def finalize_exam_result(
    attempt_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    service = ResultService()
    try:
        result = service.finalize(db, attempt_id, current_user.id)
    except ResultNotReadyError as exc:
        raise APIError(409, "result_not_ready", str(exc))
    except ValueError as exc:
        raise APIError(404, "not_found", str(exc))
    db.commit()
    db.refresh(result)
    return ResultRead.model_validate(result)


@router.post(
    "/exam-attempts/{attempt_id}/publish",
    response_model=ResultRead,
)
def publish_exam_result(
    attempt_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    service = ResultService()
    try:
        result = service.publish(db, attempt_id, current_user.id)
    except ValueError as exc:
        message = str(exc)
        if "not found" in message.lower():
            raise APIError(404, "not_found", message)
        raise APIError(409, "bad_request", message)
    db.commit()
    db.refresh(result)
    return ResultRead.model_validate(result)


@router.get(
    "/exam-attempts/{attempt_id}/publications",
    response_model=list[PublicationRead],
)
def list_publications(
    attempt_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    from api.models.exam_result import ExamResult, ExamResultPublication

    result = db.scalar(
        select(ExamResult).where(ExamResult.attempt_id == attempt_id)
    )
    if result is None:
        raise APIError(404, "not_found", "Result not found.")
    publications = db.scalars(
        select(ExamResultPublication).where(
            ExamResultPublication.result_id == result.id
        )
    ).all()
    return [PublicationRead.model_validate(item) for item in publications]


@router.get(
    "/me/results",
    response_model=list[StudentResultRead],
)
def list_my_results(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("student")),
):
    service = ResultService()
    items = service.list_student_results(db, current_user.id)
    output = []
    for attempt, result in items:
        exam = attempt.exam_session.exam
        output.append(
            StudentResultRead(
                attempt_id=attempt.id,
                exam_title=exam.title,
                awarded_marks=result.awarded_marks,
                max_marks=result.max_marks,
                percentage=float(result.percentage),
                published_at=result.published_at,
            )
        )
    return output


@router.get(
    "/me/results/{attempt_id}",
    response_model=StudentResultRead,
)
def get_my_result(
    attempt_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("student")),
):
    from api.models.exam_attempt import ExamAttempt
    from api.models.exam_result import ExamResult

    attempt = db.get(ExamAttempt, attempt_id)
    if attempt is None or attempt.participant.student_id != current_user.id:
        raise APIError(404, "not_found", "Result not found.")
    result = db.scalar(
        select(ExamResult).where(
            ExamResult.attempt_id == attempt_id,
            ExamResult.status == "published",
        )
    )
    if result is None:
        raise APIError(404, "not_found", "Result not found.")
    exam = attempt.exam_session.exam
    return StudentResultRead(
        attempt_id=attempt.id,
        exam_title=exam.title,
        awarded_marks=result.awarded_marks,
        max_marks=result.max_marks,
        percentage=float(result.percentage),
        published_at=result.published_at,
    )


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


@router.get(
    "/exam-sessions/{session_id}/supervisors",
    response_model=SupervisorAssignmentListResponse,
)
def list_exam_session_supervisors(
    session_id: str,
    include_inactive: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    service = ExamService()
    exam_session = service.get_exam_session(db, session_id)
    if exam_session is None:
        raise APIError(404, "not_found", "Exam session not found.")
    assignment_service = ExamSessionSupervisorService()
    try:
        rows = assignment_service.list_assignments(
            db, session_id, include_inactive=include_inactive
        )
    except AssignmentSessionNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))
    items = []
    for assignment, supervisor in rows:
        items.append(
            SupervisorAssignmentRead(
                id=str(assignment.id),
                exam_session_id=str(assignment.exam_session_id),
                supervisor_id=str(assignment.supervisor_id),
                supervisor_name=supervisor.full_name,
                supervisor_email=supervisor.email,
                supervisor_status=supervisor.status,
                assigned_by=(
                    str(assignment.assigned_by)
                    if assignment.assigned_by is not None
                    else None
                ),
                assigned_at=assignment.assigned_at,
                unassigned_by=(
                    str(assignment.unassigned_by)
                    if assignment.unassigned_by is not None
                    else None
                ),
                unassigned_at=assignment.unassigned_at,
            )
        )
    return SupervisorAssignmentListResponse(items=items)


@router.post(
    "/exam-sessions/{session_id}/supervisors",
    response_model=SupervisorAssignmentRead,
    status_code=status.HTTP_201_CREATED,
)
def assign_exam_session_supervisor(
    session_id: str,
    payload: SupervisorAssignmentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_role("administrator", "supervisor")
    ),
):
    service = ExamService()
    exam_session = service.get_exam_session(db, session_id)
    if exam_session is None:
        raise APIError(404, "not_found", "Exam session not found.")
    if current_user.role != "administrator" or current_user.status != "active":
        try:
            MonitoringAuditService.record(
                db,
                actor_user_id=current_user.id,
                actor_role=current_user.role,
                action="supervisor_assignment.assign",
                target_resource_type="exam_session",
                target_resource_id=session_id,
                outcome="denied",
                reason="forbidden",
            )
            db.commit()
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
        raise APIError(403, "forbidden", "Insufficient permissions.")
    assignment_service = ExamSessionSupervisorService()
    try:
        assignment, supervisor = assignment_service.assign(
            db,
            exam_session_id=session_id,
            supervisor_id=payload.supervisor_id,
            assigned_by=current_user.id,
        )
    except AssignmentSessionNotFoundError as exc:
        try:
            MonitoringAuditService.record(
                db,
                actor_user_id=current_user.id,
                actor_role=current_user.role,
                action="supervisor_assignment.assign",
                target_resource_type="exam_session",
                target_resource_id=session_id,
                outcome="denied",
                reason="not_found",
            )
            db.commit()
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
        raise APIError(404, "not_found", str(exc))
    except AssignmentUserNotFoundError as exc:
        try:
            MonitoringAuditService.record(
                db,
                actor_user_id=current_user.id,
                actor_role=current_user.role,
                action="supervisor_assignment.assign",
                target_resource_type="exam_session",
                target_resource_id=session_id,
                outcome="denied",
                reason="not_found",
            )
            db.commit()
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
        raise APIError(404, "not_found", str(exc))
    except InvalidSupervisorError as exc:
        try:
            MonitoringAuditService.record(
                db,
                actor_user_id=current_user.id,
                actor_role=current_user.role,
                action="supervisor_assignment.assign",
                target_resource_type="exam_session",
                target_resource_id=session_id,
                outcome="denied",
                reason="invalid_supervisor",
            )
            db.commit()
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
        raise APIError(400, "invalid_supervisor", str(exc))
    except SupervisorAlreadyAssignedError as exc:
        try:
            MonitoringAuditService.record(
                db,
                actor_user_id=current_user.id,
                actor_role=current_user.role,
                action="supervisor_assignment.assign",
                target_resource_type="exam_session",
                target_resource_id=session_id,
                outcome="denied",
                reason="supervisor_already_assigned",
            )
            db.commit()
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
        raise APIError(409, "supervisor_already_assigned", str(exc))
    except (IntegrityError, ValueError) as exc:
        try:
            MonitoringAuditService.record(
                db,
                actor_user_id=current_user.id,
                actor_role=current_user.role,
                action="supervisor_assignment.assign",
                target_resource_type="exam_session",
                target_resource_id=session_id,
                outcome="denied",
                reason="bad_request",
            )
            db.commit()
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
        raise APIError(400, "bad_request", str(exc))
    db.commit()
    db.refresh(assignment)
    read = SupervisorAssignmentRead(
        id=str(assignment.id),
        exam_session_id=str(assignment.exam_session_id),
        supervisor_id=str(assignment.supervisor_id),
        supervisor_name=supervisor.full_name,
        supervisor_email=supervisor.email,
        supervisor_status=supervisor.status,
        assigned_by=(
            str(assignment.assigned_by)
            if assignment.assigned_by is not None
            else None
        ),
        assigned_at=assignment.assigned_at,
        unassigned_by=None,
        unassigned_at=None,
    )
    try:
        MonitoringAuditService.record(
            db,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="supervisor_assignment.assign",
            target_resource_type="exam_session",
            target_resource_id=session_id,
            outcome="success",
            reason=f"supervisor_id={payload.supervisor_id}",
        )
        db.commit()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
    return read


@router.delete(
    "/exam-sessions/{session_id}/supervisors/{supervisor_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def unassign_exam_session_supervisor(
    session_id: str,
    supervisor_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_role("administrator", "supervisor")
    ),
):
    service = ExamService()
    exam_session = service.get_exam_session(db, session_id)
    if exam_session is None:
        try:
            MonitoringAuditService.record(
                db,
                actor_user_id=current_user.id,
                actor_role=current_user.role,
                action="supervisor_assignment.unassign",
                target_resource_type="exam_session",
                target_resource_id=session_id,
                outcome="denied",
                reason="not_found",
            )
            db.commit()
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
        raise APIError(404, "not_found", "Exam session not found.")
    if current_user.role != "administrator" or current_user.status != "active":
        try:
            MonitoringAuditService.record(
                db,
                actor_user_id=current_user.id,
                actor_role=current_user.role,
                action="supervisor_assignment.unassign",
                target_resource_type="exam_session",
                target_resource_id=session_id,
                outcome="denied",
                reason="forbidden",
            )
            db.commit()
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
        raise APIError(403, "forbidden", "Insufficient permissions.")
    assignment_service = ExamSessionSupervisorService()
    try:
        assignment, supervisor, closed = assignment_service.unassign(
            db,
            exam_session_id=session_id,
            supervisor_id=supervisor_id,
            unassigned_by=current_user.id,
        )
    except AssignmentSessionNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))
    except (IntegrityError, ValueError) as exc:
        raise APIError(400, "bad_request", str(exc))
    db.commit()
    if closed:
        try:
            MonitoringAuditService.record(
                db,
                actor_user_id=current_user.id,
                actor_role=current_user.role,
                action="supervisor_assignment.unassign",
                target_resource_type="exam_session",
                target_resource_id=session_id,
                outcome="success",
                reason=f"supervisor_id={supervisor_id}",
            )
            db.commit()
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/exam-sessions/{session_id}/participation",
    response_model=ParticipantRead,
)
def get_participation(
    session_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    service = ExamService()
    exam_session = service.get_exam_session(db, session_id)
    if exam_session is None:
        raise APIError(404, "not_found", "Exam session not found.")
    if current_user.role == "student":
        participant_service = ParticipantService()
        assignment = participant_service.find_assignment(
            db, exam_session_id=session_id, student_id=current_user.id
        )
        if assignment is None:
            raise APIError(403, "forbidden", "Insufficient permissions.")
        exam = db.get(Exam, exam_session.exam_id)
        if exam is not None and exam.status == "draft":
            raise APIError(409, "exam_not_published", "Exam is not published.")
        if exam_session.status in ("finished", "cancelled"):
            # Still allow read; no special gate beyond draft.
            pass
        return ParticipantRead.model_validate(assignment)
    if current_user.role in ("administrator", "supervisor"):
        if current_user.role == "supervisor":
            require_session_access(db, current_user, session_id)
        # For staff, return first? Not specified; return 404? 
        raise APIError(404, "not_found", "Participation not found.")
    raise APIError(403, "forbidden", "Insufficient permissions.")
