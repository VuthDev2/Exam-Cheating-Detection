"""Participant assignment and student exam lifecycle service."""

from datetime import datetime, timezone


def _as_utc(value):
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.models.exam import Exam
from api.models.exam_attempt import ExamAttempt
from api.models.exam_session import ExamSession
from api.models.participant import Participant
from api.models.user import User
from api.services.exam_service import (
    ConflictError,
    ExamNotPublishedError,
    ExamSessionNotFoundError,
    InvalidStatusTransitionError,
    SessionNotRunningError,
    SessionTerminalError,
)


class ParticipantAbsentError(ValueError):
    """Raised when a participant is marked absent."""


class JoinWindowClosedError(ValueError):
    """Raised when joining is outside the permitted window."""


class ParticipantNotJoinedError(ValueError):
    """Raised when a participant has not joined before submitting."""


class InvalidJoinCodeError(PermissionError):
    """Raised when a student supplies an invalid exam join code."""
from api.services.monitoring_notice_acknowledgement_service import (
    MonitoringNoticeAcknowledgementService,
    CURRENT_MONITORING_NOTICE_VERSION,
)
from api.services.monitoring_session_service import (
    MonitoringSessionService,
)

# Participant join-status transitions allowed through the supervisor
# PATCH endpoint. Join and submit themselves are handled by explicit
# student operations, not by arbitrary PATCH values.
PARTICIPANT_PATCH_TRANSITIONS = {
    "invited": {"invited", "absent"},
    "joined": {"joined", "absent"},
    "submitted": {"submitted"},
    "absent": {"absent"},
}

VALID_JOIN_STATUSES = {"invited", "joined", "submitted", "absent"}


class ParticipantNotFoundError(ValueError):
    """Raised when a participant does not exist."""


class ParticipantService:
    """Operations for participant assignment and student lifecycle."""

    def assign_participant(
        self,
        session: Session,
        *,
        exam_session_id: str,
        student_id: str,
    ) -> Participant:
        exam_session = session.get(ExamSession, exam_session_id)
        if exam_session is None:
            raise ExamSessionNotFoundError("Exam session not found.")

        student = session.get(User, student_id)
        if (
            student is None
            or student.role != "student"
            or student.status != "active"
        ):
            raise ValueError("Student must be an active student account.")

        existing = session.scalar(
            select(Participant).where(
                Participant.exam_session_id == exam_session_id,
                Participant.student_id == student_id,
            )
        )
        if existing is not None:
            raise ConflictError("Participant is already assigned.")

        participant = Participant(
            exam_session_id=exam_session_id,
            student_id=student_id,
        )
        session.add(participant)
        session.flush()
        return participant

    def get_exam_session(
        self, session: Session, exam_session_id: str
    ) -> ExamSession | None:
        return session.get(ExamSession, exam_session_id)

    def get_participant(
        self, session: Session, participant_id: str
    ) -> Participant | None:
        return session.get(Participant, participant_id)

    def list_participants(
        self, session: Session, exam_session_id: str
    ) -> list[Participant]:
        exam_session = session.get(ExamSession, exam_session_id)
        if exam_session is None:
            raise ExamSessionNotFoundError("Exam session not found.")
        statement = (
            select(Participant)
            .where(Participant.exam_session_id == exam_session_id)
            .order_by(Participant.created_at.asc(), Participant.id.asc())
        )
        return list(session.scalars(statement).all())

    def update_participant(
        self,
        session: Session,
        participant: Participant,
        *,
        join_status: str | None = None,
    ) -> Participant:
        if join_status is not None:
            if join_status not in VALID_JOIN_STATUSES:
                raise ValueError("join_status is invalid")
            allowed = PARTICIPANT_PATCH_TRANSITIONS.get(
                participant.join_status, set()
            )
            if join_status not in allowed:
                raise InvalidStatusTransitionError(
                    f"Cannot change participant status from "
                    f"{participant.join_status} to {join_status}."
                )
            participant.join_status = join_status
        session.flush()
        return participant

    def find_assignment(
        self,
        session: Session,
        *,
        exam_session_id: str,
        student_id: str,
    ) -> Participant | None:
        return session.scalar(
            select(Participant).where(
                Participant.exam_session_id == exam_session_id,
                Participant.student_id == student_id,
            )
        )

    def list_student_sessions(
        self, session: Session, *, student_id: str
    ) -> list[ExamSession]:
        participants = session.scalars(
            select(Participant)
            .join(
                ExamSession,
                Participant.exam_session_id == ExamSession.id,
            )
            .join(Exam, ExamSession.exam_id == Exam.id)
            .where(
                Participant.student_id == student_id,
                Exam.status != "draft",
            )
        ).all()
        sessions = [item.exam_session for item in participants]
        sessions.sort(
            key=lambda item: (
                item.scheduled_start,
                item.id,
            )
        )
        return sessions

    def _ensure_exam_not_draft(
        self, session: Session, exam_session: ExamSession
    ) -> None:
        exam = session.get(Exam, exam_session.exam_id)
        if exam is not None and exam.status == "draft":
            raise ExamNotPublishedError("Exam is not published.")

    def join(
        self,
        session: Session,
        *,
        participant: Participant,
        now: datetime | None = None,
    ) -> Participant:
        if now is None:
            now = datetime.now(timezone.utc)
        # Lock the participant row so concurrent join requests cannot both
        # write a join timestamp.
        locked = session.get(
            Participant,
            participant.id,
            populate_existing=True,
            with_for_update=True,
        )
        if locked is not None:
            participant = locked
        exam_session = participant.exam_session
        if exam_session is None:
            exam_session = session.get(
                ExamSession, participant.exam_session_id
            )
        self._ensure_exam_not_draft(session, exam_session)
        if exam_session.status in ("cancelled", "finished"):
            raise SessionTerminalError(
                "Cannot join a finished or cancelled session."
            )
        if exam_session.status != "running":
            raise SessionNotRunningError(
                "Cannot join a session that is not running."
            )
        start = _as_utc(exam_session.scheduled_start)
        end = _as_utc(exam_session.scheduled_end)
        if now < start or now > end:
            raise JoinWindowClosedError(
                "Join is outside the permitted window."
            )
        if participant.join_status == "absent":
            raise ParticipantAbsentError("Participant is marked absent.")
        if participant.join_status in ("joined", "submitted"):
            return participant
        participant.join_status = "joined"
        participant.joined_at = now
        session.flush()
        return participant

    def join_via_link(
        self,
        session: Session,
        *,
        exam_session: ExamSession,
        student_id: str,
        join_code: str | None = None,
        now: datetime | None = None,
    ) -> Participant:
        """Auto-enroll and join a student for a link-join-enabled session."""
        if now is None:
            now = datetime.now(timezone.utc)
        self._ensure_exam_not_draft(session, exam_session)
        if exam_session.status in ("cancelled", "finished"):
            raise SessionTerminalError(
                "Cannot join a finished or cancelled session."
            )
        if exam_session.status != "running":
            raise SessionNotRunningError(
                "Cannot join a session that is not running."
            )
        start = _as_utc(exam_session.scheduled_start)
        end = _as_utc(exam_session.scheduled_end)
        if now < start or now > end:
            raise JoinWindowClosedError(
                "Join is outside the permitted window."
            )
        if not exam_session.allow_link_join:
            raise PermissionError("Insufficient permissions.")
        expected = (exam_session.join_code or "").strip()
        if expected:
            supplied = (join_code or "").strip()
            if supplied.upper() != expected.upper():
                raise InvalidJoinCodeError(
                    "Invalid or missing exam join code."
                )

        existing = self.find_assignment(
            session,
            exam_session_id=exam_session.id,
            student_id=student_id,
        )
        if existing is not None:
            return self.join(session, participant=existing, now=now)

        participant = Participant(
            exam_session_id=exam_session.id,
            student_id=student_id,
            join_status="joined",
            joined_at=now,
        )
        session.add(participant)
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            existing = self.find_assignment(
                session,
                exam_session_id=exam_session.id,
                student_id=student_id,
            )
            if existing is None:
                raise
            return self.join(session, participant=existing, now=now)
        return participant

    def submit(
        self,
        session: Session,
        *,
        participant: Participant,
        now: datetime | None = None,
    ) -> Participant:
        if now is None:
            now = datetime.now(timezone.utc)
        locked = session.get(
            Participant,
            participant.id,
            populate_existing=True,
            with_for_update=True,
        )
        if locked is not None:
            participant = locked
        if participant.join_status not in ("joined", "submitted"):
            raise ParticipantNotJoinedError("Must join before submitting.")
        exam_session = participant.exam_session
        if exam_session is None:
            exam_session = session.get(
                ExamSession, participant.exam_session_id
            )
        self._ensure_exam_not_draft(session, exam_session)
        if exam_session.status in ("cancelled", "finished"):
            raise SessionTerminalError(
                "Cannot submit to a finished or cancelled session."
            )
        if exam_session.status != "running":
            raise SessionNotRunningError(
                "Cannot submit to a session that is not running."
            )
        if participant.join_status == "submitted":
            return participant
        participant.join_status = "submitted"
        participant.submitted_at = now
        session.flush()
        return participant

    def get_student_context(
        self,
        session: Session,
        *,
        exam_session_id: str,
        student_id: str,
    ):
        exam_session = session.get(ExamSession, exam_session_id)
        if exam_session is None:
            raise ExamSessionNotFoundError("Exam session not found.")
        participant = self.find_assignment(
            session,
            exam_session_id=exam_session_id,
            student_id=student_id,
        )
        if participant is None and not exam_session.allow_link_join:
            raise PermissionError("Insufficient permissions.")
        exam = session.get(Exam, exam_session.exam_id)
        if exam is not None and exam.status == "draft":
            raise ExamNotPublishedError("Exam is not published.")

        ack_service = MonitoringNoticeAcknowledgementService()
        record = ack_service.get_for_student_exam(
            session,
            student_id=student_id,
            exam_session_id=exam_session_id,
            notice_version=CURRENT_MONITORING_NOTICE_VERSION,
        )
        acknowledged = record is not None
        acknowledged_at = (
            record.acknowledged_at if record is not None else None
        )

        monitoring_service = MonitoringSessionService()
        monitoring_session = (
            monitoring_service.get_by_participant(session, participant.id)
            if participant is not None
            else None
        )
        attempt = (
            session.scalar(
                select(ExamAttempt).where(
                    ExamAttempt.exam_session_id == exam_session_id,
                    ExamAttempt.participant_id == participant.id,
                )
            )
            if participant is not None
            else None
        )
        monitoring_active = (
            monitoring_session is not None
            and monitoring_session.status
            in ("connecting", "calibrating", "monitoring")
        )

        now = datetime.now(timezone.utc)
        terminal = exam_session.status in ("finished", "cancelled")
        running = exam_session.status == "running"
        join_status = participant.join_status if participant is not None else "invited"
        joined = join_status in ("joined", "submitted")

        blocking_reasons = []
        if exam is not None and exam.status == "draft":
            blocking_reasons.append("exam_not_published")
        if terminal:
            blocking_reasons.append("session_terminal")
        if not running and not terminal:
            blocking_reasons.append("session_not_running")
        if not acknowledged:
            blocking_reasons.append("notice_not_acknowledged")
        if not joined:
            blocking_reasons.append("not_joined")
        if (
            monitoring_session is not None
            and monitoring_session.status == "ended"
        ):
            blocking_reasons.append("monitoring_ended")

        # readiness
        if terminal:
            readiness = "completed"
        elif join_status == "submitted":
            readiness = "completed"
        elif not running:
            readiness = "not_running"
        elif not acknowledged:
            readiness = "awaiting_notice"
        elif not joined:
            readiness = "awaiting_join"
        elif monitoring_session is None:
            readiness = "ready"
        elif monitoring_session.status == "pending":
            readiness = "ready"
        elif monitoring_session.status in ("disconnected", "failed"):
            readiness = "needs_attention"
        elif monitoring_session.status in ("connecting", "calibrating"):
            readiness = "starting"
        elif monitoring_session.status == "monitoring":
            readiness = "active"
        elif monitoring_session.status == "ended":
            readiness = "completed"
        else:
            readiness = "not_started"

        can_join = (
            running
            and not terminal
            and join_status == "invited"
            and now >= _as_utc(exam_session.scheduled_start)
            and now <= _as_utc(exam_session.scheduled_end)
        )
        can_acknowledge = (
            exam is not None
            and exam.status != "draft"
            and exam_session.status in ("scheduled", "running")
            and join_status not in ("absent", "submitted")
            and not acknowledged
        )
        can_start_monitoring = (
            running
            and not terminal
            and joined
            and acknowledged
            and (
                monitoring_session is None
                or monitoring_session.status == "pending"
            )
        )
        can_restart_monitoring = (
            running
            and not terminal
            and joined
            and acknowledged
            and monitoring_session is not None
            and monitoring_session.status in ("disconnected", "failed")
        )
        can_submit = (
            running
            and not terminal
            and join_status == "joined"
        )
        can_start_attempt = (
            running
            and not terminal
            and join_status == "joined"
            and acknowledged
            and monitoring_active
            and (participant is None or participant.submitted_at is None)
            and (attempt is None or attempt.status == "in_progress")
        )

        return {
            "session": {
                "id": exam_session.id,
                "status": exam_session.status,
                "scheduled_start": exam_session.scheduled_start,
                "scheduled_end": exam_session.scheduled_end,
                "started_at": exam_session.started_at,
                "ended_at": exam_session.ended_at,
                "allow_link_join": bool(exam_session.allow_link_join),
                "requires_join_code": bool(exam_session.join_code),
            },
            "exam": {
                "title": exam.title if exam is not None else "",
                "instructions": (
                    exam.description if exam is not None else None
                ),
                "duration_minutes": (
                    exam.duration_minutes if exam is not None else 0
                ),
                "external_exam_url": None,
            },
            "participation": {
                "join_status": join_status,
                "joined_at": participant.joined_at if participant is not None else None,
                "submitted_at": participant.submitted_at if participant is not None else None,
            },
            "monitoring_notice": {
                "notice_version": CURRENT_MONITORING_NOTICE_VERSION,
                "acknowledged": acknowledged,
                "acknowledged_at": acknowledged_at,
            },
            "monitoring": {
                "id": monitoring_session.id if monitoring_session else None,
                "status": (
                    monitoring_session.status
                    if monitoring_session
                    else None
                ),
                "calibration_status": (
                    monitoring_session.calibration_status
                    if monitoring_session
                    else None
                ),
                "started_at": (
                    monitoring_session.started_at
                    if monitoring_session
                    else None
                ),
                "ended_at": (
                    monitoring_session.ended_at
                    if monitoring_session
                    else None
                ),
                "readiness": readiness,
                "blocking_reasons": blocking_reasons,
            },
            "attempt": (
                {
                    "id": attempt.id,
                    "status": attempt.status,
                    "started_at": attempt.started_at,
                    "deadline": attempt.deadline,
                    "submitted_at": attempt.submitted_at,
                }
                if attempt is not None
                else None
            ),
            "actions": {
                "can_acknowledge_notice": can_acknowledge,
                "can_join": can_join,
                "can_start_monitoring": can_start_monitoring,
                "can_restart_monitoring": can_restart_monitoring,
                "can_submit": can_submit,
                "can_start_attempt": can_start_attempt,
            },
        }