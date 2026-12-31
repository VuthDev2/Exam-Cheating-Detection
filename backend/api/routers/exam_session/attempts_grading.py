"""Exam-session attempt, answer, grading, and result routes."""

import random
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
    ExamScoreSummaryRead,
    PendingFinalizationRead,
    PublicationRead,
    ResultRead,
    StudentResultRead,
    StudentResultReviewRead,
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


router = APIRouter(tags=["exam-sessions"])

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
    dtos = [
        StudentExamQuestionRead.model_validate(question)
        for question in questions
    ]
    if len(dtos) > 1:
        random.Random(f"questions:{attempt.id}").shuffle(dtos)
    for pos, dto in enumerate(dtos, start=1):
        dto.position = pos
        if dto.question_type in ("multiple_choice", "multiple_select") and len(dto.options) > 1:
            shuffled_opts = list(dto.options)
            random.Random(f"options:{attempt.id}:{dto.id}").shuffle(shuffled_opts)
            for opt_pos, opt in enumerate(shuffled_opts, start=1):
                opt.position = opt_pos
            dto.options = shuffled_opts
    return dtos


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

    # Grade objective questions right away so the result is ready to
    # finalize. A missing grading config does not block the submission.
    try_auto_grade_attempt(db, attempt.id)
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
    "/results/summary",
    response_model=list[ExamScoreSummaryRead],
)
def list_score_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    service = ResultService()
    return [
        ExamScoreSummaryRead(**item)
        for item in service.score_summary_by_exam(db)
    ]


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
    "/me/results/{attempt_id}/review",
    response_model=StudentResultReviewRead,
)
def get_my_result_review(
    attempt_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("student")),
):
    service = ResultService()
    review = service.get_student_review(db, current_user.id, attempt_id)
    if review is None:
        raise APIError(404, "not_found", "Result not found.")
    return StudentResultReviewRead(**review)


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


