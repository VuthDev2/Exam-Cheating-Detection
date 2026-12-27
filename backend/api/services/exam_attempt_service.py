"""Exam attempt service."""

from datetime import datetime, timedelta, timezone
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.models.exam import Exam
from api.models.exam_answer import ExamAnswer
from api.models.exam_attempt import ExamAttempt
from api.models.exam_session import ExamSession
from api.models.participant import Participant
from api.services.exam_service import (
    ExamNotPublishedError,
    SessionNotRunningError,
    SessionTerminalError,
)
from api.services.monitoring_notice_acknowledgement_service import (
    CURRENT_MONITORING_NOTICE_VERSION,
    MonitoringNoticeAcknowledgementService,
)
from api.services.monitoring_session_service import MonitoringSessionService
from api.services.participant_service import (
    ParticipantAbsentError,
    ParticipantNotJoinedError,
    ParticipantService,
)

ACTIVE_MONITORING_STATUSES = ("connecting", "calibrating", "monitoring")


def _as_utc(value):
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class ExamSessionNotFoundError(ValueError):
    pass


class ParticipantNotFoundError(ValueError):
    pass


class AttemptNotFoundError(ValueError):
    pass


class AttemptNotActiveError(ValueError):
    pass


class AttemptSubmittedError(ValueError):
    pass


class MonitoringNoticeNotAcknowledgedError(ValueError):
    pass


class MonitoringNotActiveError(ValueError):
    pass


def _mark_participant_submitted(participant: Participant, now) -> None:
    if participant.join_status == "joined":
        participant.join_status = "submitted"
    if participant.submitted_at is None:
        participant.submitted_at = now


class ExamAttemptService:
    def __init__(self):
        self.participant_service = ParticipantService()

    def _context(
        self, session: Session, exam_session_id: str, student_id: str
    ):
        exam_session = session.get(ExamSession, exam_session_id)
        if exam_session is None:
            raise ExamSessionNotFoundError("Exam session not found.")
        participant = self.participant_service.find_assignment(
            session,
            exam_session_id=exam_session_id,
            student_id=student_id,
        )
        if participant is None:
            raise ParticipantNotFoundError("Insufficient permissions.")
        exam = session.get(Exam, exam_session.exam_id)
        if exam is None or exam.status != "published":
            raise ExamNotPublishedError("Exam is not published.")
        return exam_session, participant, exam

    def get_attempt(
        self, session: Session, exam_session_id: str, student_id: str
    ) -> ExamAttempt:
        exam_session, participant, exam = self._context(
            session, exam_session_id, student_id
        )
        attempt = session.scalar(
            select(ExamAttempt).where(
                ExamAttempt.exam_session_id == exam_session.id,
                ExamAttempt.participant_id == participant.id,
            )
        )
        if attempt is None:
            raise AttemptNotFoundError("Attempt not found.")
        return attempt

    def create_or_get_attempt(
        self, session: Session, exam_session_id: str, student_id: str
    ) -> ExamAttempt:
        exam_session, participant, exam = self._context(
            session, exam_session_id, student_id
        )

        # Serialize against session termination (session -> participant ->
        # attempt lock order).
        locked_session = session.get(
            ExamSession,
            exam_session.id,
            populate_existing=True,
            with_for_update=True,
        )
        if locked_session is None:
            raise ExamSessionNotFoundError("Exam session not found.")
        exam_session = locked_session
        if exam_session.status in ("finished", "cancelled"):
            raise SessionTerminalError(
                "Cannot start an attempt for a finished or cancelled session."
            )
        if exam_session.status != "running":
            raise SessionNotRunningError("Exam session is not running.")

        locked_participant = session.get(
            Participant,
            participant.id,
            populate_existing=True,
            with_for_update=True,
        )
        if locked_participant is not None:
            participant = locked_participant

        if participant.join_status == "absent":
            raise ParticipantAbsentError("Participant is marked absent.")
        if participant.join_status not in ("joined", "submitted"):
            raise ParticipantNotJoinedError(
                "Must join before starting the exam attempt."
            )
        if participant.submitted_at is not None:
            raise AttemptSubmittedError(
                "Attempt has already been submitted."
            )

        existing = session.scalar(
            select(ExamAttempt).where(
                ExamAttempt.exam_session_id == exam_session.id,
                ExamAttempt.participant_id == participant.id,
            )
        )
        if existing is not None:
            return existing

        ack_service = MonitoringNoticeAcknowledgementService()
        if not ack_service.has_acknowledged(
            session,
            student_id=student_id,
            exam_session_id=exam_session.id,
            notice_version=CURRENT_MONITORING_NOTICE_VERSION,
        ):
            raise MonitoringNoticeNotAcknowledgedError(
                "Monitoring notice has not been acknowledged."
            )

        monitoring_service = MonitoringSessionService()
        monitoring_session = monitoring_service.get_by_participant(
            session, participant.id
        )
        if (
            monitoring_session is None
            or monitoring_session.status not in ACTIVE_MONITORING_STATUSES
        ):
            raise MonitoringNotActiveError(
                "Monitoring must be active before the attempt starts."
            )

        now = datetime.now(timezone.utc)
        deadline = now + timedelta(minutes=exam.duration_minutes)
        scheduled_end = _as_utc(exam_session.scheduled_end)
        if scheduled_end is not None and scheduled_end < deadline:
            deadline = scheduled_end
        attempt = ExamAttempt(
            exam_session_id=exam_session.id,
            participant_id=participant.id,
            status="in_progress",
            started_at=now,
            deadline=deadline,
        )
        session.add(attempt)
        session.flush()
        return attempt

    def get_attempt_questions(
        self, session: Session, exam_session_id: str, student_id: str
    ):
        attempt = self.get_attempt(
            session, exam_session_id, student_id
        )
        exam_session, participant, exam = self._context(
            session, exam_session_id, student_id
        )
        return exam.questions, attempt

    def submit_student_exam(
        self,
        session: Session,
        exam_session_id: str,
        student_id: str,
        *,
        require_attempt: bool = False,
        now: datetime | None = None,
    ) -> tuple[Participant, ExamAttempt | None]:
        """Single authoritative submission path for both submit routes.

        Locks the session row first, then participant, then attempt, which is
        the same order used by session termination and attempt creation.
        """
        if now is None:
            now = datetime.now(timezone.utc)
        exam_session = session.get(
            ExamSession,
            exam_session_id,
            populate_existing=True,
            with_for_update=True,
        )
        if exam_session is None:
            raise ExamSessionNotFoundError("Exam session not found.")
        participant = self.participant_service.find_assignment(
            session,
            exam_session_id=exam_session_id,
            student_id=student_id,
        )
        if participant is None:
            raise ParticipantNotFoundError("Insufficient permissions.")
        participant = session.get(
            Participant,
            participant.id,
            populate_existing=True,
            with_for_update=True,
        )
        exam = session.get(Exam, exam_session.exam_id)
        if exam is None or exam.status != "published":
            raise ExamNotPublishedError("Exam is not published.")
        if exam_session.status in ("finished", "cancelled"):
            raise SessionTerminalError(
                "Cannot submit to a finished or cancelled session."
            )
        if exam_session.status != "running":
            raise SessionNotRunningError(
                "Cannot submit to a session that is not running."
            )
        if participant.join_status not in ("joined", "submitted"):
            raise ParticipantNotJoinedError("Must join before submitting.")

        attempt = session.execute(
            select(ExamAttempt)
            .where(
                ExamAttempt.exam_session_id == exam_session.id,
                ExamAttempt.participant_id == participant.id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if require_attempt and attempt is None:
            raise AttemptNotFoundError("Attempt not found.")

        if attempt is not None:
            if attempt.status == "submitted":
                submitted_at = (
                    attempt.submitted_at
                    or participant.submitted_at
                    or now
                )
                attempt.submitted_at = submitted_at
                _mark_participant_submitted(participant, submitted_at)
                session.flush()
                return participant, attempt
            if attempt.status == "expired":
                _mark_participant_submitted(participant, now)
                session.flush()
                return participant, attempt

            deadline = _as_utc(attempt.deadline)
            scheduled_end = _as_utc(exam_session.scheduled_end)
            if (
                deadline is not None
                and now > deadline
            ) or (
                scheduled_end is not None
                and now > scheduled_end
            ):
                attempt.status = "expired"
                attempt.submitted_at = None
                _mark_participant_submitted(participant, now)
                session.flush()
                return participant, attempt

            attempt.status = "submitted"
            attempt.submitted_at = now
            _mark_participant_submitted(participant, now)
            session.flush()
            return participant, attempt

        _mark_participant_submitted(participant, now)
        session.flush()
        return participant, None

    def submit_attempt(
        self, session: Session, exam_session_id: str, student_id: str
    ) -> ExamAttempt:
        _participant, attempt = self.submit_student_exam(
            session,
            exam_session_id,
            student_id,
            require_attempt=True,
        )
        return attempt

    def get_receipt(
        self, session: Session, exam_session_id: str, student_id: str
    ):
        exam_session, participant, exam = self._context(
            session, exam_session_id, student_id
        )
        attempt = session.execute(
            select(ExamAttempt).where(
                ExamAttempt.exam_session_id == exam_session.id,
                ExamAttempt.participant_id == participant.id,
            )
        ).scalar_one_or_none()
        if attempt is None:
            raise AttemptNotFoundError("Attempt not found.")
        from api.models.exam_answer import ExamAnswer

        answered = session.scalar(
            select(func.count())
            .select_from(ExamAnswer)
            .where(ExamAnswer.attempt_id == attempt.id)
        )
        total = len(exam.questions)
        return {
            "exam_title": exam.title,
            "status": attempt.status,
            "submitted_at": attempt.submitted_at,
            "answered_count": int(answered or 0),
            "unanswered_count": max(total - int(answered or 0), 0),
            "total_questions": total,
        }
