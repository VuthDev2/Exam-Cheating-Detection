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

from api.models.exam_session import ExamSession
from api.models.participant import Participant
from api.models.user import User
from api.services.exam_service import (
    ConflictError,
    ExamSessionNotFoundError,
    InvalidStatusTransitionError,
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
            select(Participant).where(Participant.student_id == student_id)
        ).all()
        sessions = [item.exam_session for item in participants]
        sessions.sort(
            key=lambda item: (
                item.scheduled_start,
                item.id,
            )
        )
        return sessions

    def join(
        self,
        session: Session,
        *,
        participant: Participant,
        now: datetime | None = None,
    ) -> Participant:
        if now is None:
            now = datetime.now(timezone.utc)
        exam_session = participant.exam_session
        if exam_session is None:
            exam_session = session.get(
                ExamSession, participant.exam_session_id
            )
        if exam_session.status in ("cancelled", "finished"):
            raise ConflictError(
                "Cannot join a cancelled or finished session."
            )
        start = _as_utc(exam_session.scheduled_start)
        end = _as_utc(exam_session.scheduled_end)
        if now < start or now > end:
            raise ConflictError(
                "Join is outside the permitted window."
            )
        if participant.join_status == "absent":
            raise ConflictError("Participant is marked absent.")
        if participant.join_status in ("joined", "submitted"):
            return participant
        participant.join_status = "joined"
        participant.joined_at = now
        session.flush()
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
        if participant.join_status not in ("joined", "submitted"):
            raise ConflictError("Must join before submitting.")
        exam_session = participant.exam_session
        if exam_session is None:
            exam_session = session.get(
                ExamSession, participant.exam_session_id
            )
        if exam_session.status in ("cancelled", "finished"):
            raise ConflictError(
                "Cannot submit to a cancelled or finished session."
            )
        end = _as_utc(exam_session.scheduled_end)
        if now > end:
            raise ConflictError(
                "Submission is outside the permitted window."
            )
        if participant.join_status == "submitted":
            return participant
        participant.join_status = "submitted"
        participant.submitted_at = now
        session.flush()
        return participant