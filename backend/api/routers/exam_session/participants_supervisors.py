"""Exam-session participant and supervisor assignment routes."""

import sys
from typing import Literal

from fastapi import APIRouter, Body, Depends, Query, Request, Response, status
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
    StudentJoinRequest,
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
    InvalidJoinCodeError,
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
    try_auto_grade_attempt,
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


from api.routers.exam_session.shared import _cleanup_monitoring_worker, get_managed_exam

router = APIRouter(tags=["exam-sessions"])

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
    payload: StudentJoinRequest | None = Body(default=None),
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
    if assignment is None and not exam_session.allow_link_join:
        raise APIError(403, "forbidden", "Insufficient permissions.")

    try:
        if assignment is not None:
            updated = participant_service.join(
                db, participant=assignment
            )
        else:
            updated = participant_service.join_via_link(
                db,
                exam_session=exam_session,
                student_id=current_user.id,
                join_code=payload.join_code if payload is not None else None,
            )
    except InvalidJoinCodeError as exc:
        raise APIError(403, "invalid_join_code", str(exc))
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

    # Grade objective questions right away so the result is ready to
    # finalize. A missing grading config does not block the submission.
    if _attempt is not None:
        try_auto_grade_attempt(db, _attempt.id)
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
