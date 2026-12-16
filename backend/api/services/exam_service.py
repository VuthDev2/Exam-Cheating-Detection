"""Exam and exam-session service (Stage 8.4-F)."""

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.models.exam import Exam
from api.models.exam_session import ExamSession
from api.models.participant import Participant


class ExamNotFoundError(ValueError):
    """Raised when an exam does not exist."""


class ExamSessionNotFoundError(ValueError):
    """Raised when an exam session does not exist."""


class ConflictError(ValueError):
    """Raised when an operation conflicts with existing data."""


class InvalidStatusTransitionError(ValueError):
    """Raised when a status change is not allowed."""


# Explicit, conservative transition rules. Terminal states do not
# move back to earlier states.
EXAM_STATUS_TRANSITIONS = {
    "draft": {"draft", "published", "archived"},
    "published": {"published", "archived"},
    "archived": {"archived"},
}

EXAM_SESSION_STATUS_TRANSITIONS = {
    "scheduled": {"scheduled", "running", "cancelled"},
    "running": {"running", "finished", "cancelled"},
    "finished": {"finished"},
    "cancelled": {"cancelled"},
}


class ExamService:
    """Database operations for exams and exam sessions."""

    def create_exam(
        self,
        session: Session,
        *,
        title: str,
        description: str | None,
        scheduled_start,
        scheduled_end,
        duration_minutes: int,
        status: str,
        created_by: str,
    ) -> Exam:
        if (
            scheduled_start is not None
            and scheduled_end is not None
            and scheduled_end <= scheduled_start
        ):
            raise ValueError(
                "scheduled_end must be after scheduled_start"
            )
        if status not in ("draft", "published", "archived"):
            raise ValueError("status is invalid")
        exam = Exam(
            title=title,
            description=description,
            scheduled_start=scheduled_start,
            scheduled_end=scheduled_end,
            duration_minutes=duration_minutes,
            status=status,
            created_by=created_by,
        )
        session.add(exam)
        session.flush()
        return exam

    def get_exam(self, session: Session, exam_id: str) -> Exam | None:
        return session.get(Exam, exam_id)

    def list_exams(
        self,
        session: Session,
        *,
        limit: int,
        offset: int,
        status: str | None = None,
        created_by: str | None = None,
    ) -> tuple[list[Exam], int]:
        statement = select(Exam)
        count_statement = select(func.count()).select_from(Exam)
        if status is not None:
            if status not in ("draft", "published", "archived"):
                raise ValueError("status is invalid")
            statement = statement.where(Exam.status == status)
            count_statement = count_statement.where(Exam.status == status)
        if created_by is not None:
            statement = statement.where(Exam.created_by == created_by)
            count_statement = count_statement.where(
                Exam.created_by == created_by
            )
        total = int(session.scalar(count_statement) or 0)
        statement = (
            statement.order_by(Exam.created_at.asc(), Exam.id.asc())
            .offset(offset)
            .limit(limit)
        )
        return list(session.scalars(statement).all()), total

    def update_exam(
        self, session: Session, exam: Exam, **fields
    ) -> Exam:
        allowed = {
            "title",
            "description",
            "scheduled_start",
            "scheduled_end",
            "duration_minutes",
            "status",
        }
        nullable = {"description", "scheduled_start", "scheduled_end"}
        if "status" in fields and fields["status"] is not None:
            new_status = fields["status"]
            allowed_statuses = EXAM_STATUS_TRANSITIONS.get(
                exam.status, set()
            )
            if new_status not in allowed_statuses:
                raise InvalidStatusTransitionError(
                    f"Cannot change exam status from "
                    f"{exam.status} to {new_status}."
                )
        new_start = fields.get("scheduled_start", exam.scheduled_start)
        new_end = fields.get("scheduled_end", exam.scheduled_end)
        if (
            new_start is not None
            and new_end is not None
            and new_end <= new_start
        ):
            raise ValueError(
                "scheduled_end must be after scheduled_start"
            )
        for key, value in fields.items():
            if key not in allowed:
                continue
            if value is None and key not in nullable:
                continue
            setattr(exam, key, value)
        session.flush()
        return exam

    def delete_exam(self, session: Session, exam: Exam) -> None:
        session_count = session.scalar(
            select(func.count())
            .select_from(ExamSession)
            .where(ExamSession.exam_id == exam.id)
        )
        if int(session_count or 0) > 0:
            raise ConflictError(
                "Cannot delete an exam that has sessions."
            )
        session.delete(exam)
        session.flush()

    def create_exam_session(
        self,
        session: Session,
        *,
        exam_id: str,
        scheduled_start,
        scheduled_end,
        status: str,
        started_at,
        ended_at,
    ) -> ExamSession:
        if scheduled_end <= scheduled_start:
            raise ValueError(
                "scheduled_end must be after scheduled_start"
            )
        if status not in (
            "scheduled",
            "running",
            "finished",
            "cancelled",
        ):
            raise ValueError("status is invalid")
        if (
            started_at is not None
            and ended_at is not None
            and ended_at < started_at
        ):
            raise ValueError(
                "ended_at must be after started_at"
            )
        exam = session.get(Exam, exam_id)
        if exam is None:
            raise ExamNotFoundError("Exam not found.")
        if exam.status == "archived":
            raise ConflictError(
                "Cannot create sessions for an archived exam."
            )
        exam_session = ExamSession(
            exam_id=exam_id,
            scheduled_start=scheduled_start,
            scheduled_end=scheduled_end,
            status=status,
            started_at=started_at,
            ended_at=ended_at,
        )
        session.add(exam_session)
        session.flush()
        return exam_session

    def get_exam_session(
        self, session: Session, session_id: str
    ) -> ExamSession | None:
        return session.get(ExamSession, session_id)

    def list_exam_sessions(
        self,
        session: Session,
        *,
        limit: int,
        offset: int,
        exam_id: str | None = None,
        status: str | None = None,
        created_by: str | None = None,
    ) -> tuple[list[ExamSession], int]:
        statement = select(ExamSession)
        count_statement = select(func.count()).select_from(
            ExamSession
        )
        if exam_id is not None:
            statement = statement.where(
                ExamSession.exam_id == exam_id
            )
            count_statement = count_statement.where(
                ExamSession.exam_id == exam_id
            )
        if status is not None:
            if status not in (
                "scheduled",
                "running",
                "finished",
                "cancelled",
            ):
                raise ValueError("status is invalid")
            statement = statement.where(ExamSession.status == status)
            count_statement = count_statement.where(
                ExamSession.status == status
            )
        if created_by is not None:
            statement = statement.join(Exam).where(
                Exam.created_by == created_by
            )
            count_statement = count_statement.join(Exam).where(
                Exam.created_by == created_by
            )
        total = int(session.scalar(count_statement) or 0)
        statement = (
            statement.order_by(
                ExamSession.scheduled_start.asc(),
                ExamSession.id.asc(),
            )
            .offset(offset)
            .limit(limit)
        )
        return list(session.scalars(statement).all()), total

    def update_exam_session(
        self, session: Session, exam_session: ExamSession, **fields
    ) -> ExamSession:
        nullable = {"started_at", "ended_at"}
        if "status" in fields and fields["status"] is not None:
            new_status = fields["status"]
            allowed_statuses = EXAM_SESSION_STATUS_TRANSITIONS.get(
                exam_session.status, set()
            )
            if new_status not in allowed_statuses:
                raise InvalidStatusTransitionError(
                    f"Cannot change exam session status from "
                    f"{exam_session.status} to {new_status}."
                )
        new_start = fields.get(
            "scheduled_start", exam_session.scheduled_start
        )
        new_end = fields.get(
            "scheduled_end", exam_session.scheduled_end
        )
        if new_end <= new_start:
            raise ValueError(
                "scheduled_end must be after scheduled_start"
            )
        new_started = fields.get("started_at", exam_session.started_at)
        new_ended = fields.get("ended_at", exam_session.ended_at)
        if (
            new_started is not None
            and new_ended is not None
            and new_ended < new_started
        ):
            raise ValueError(
                "ended_at must be after started_at"
            )
        for key, value in fields.items():
            if key in {
                "scheduled_start",
                "scheduled_end",
                "status",
                "started_at",
                "ended_at",
            }:
                if value is None and key not in nullable and key not in (
                    "scheduled_start",
                    "scheduled_end",
                ):
                    # scheduled fields are required; None means no change.
                    continue
                if value is None and key in (
                    "scheduled_start",
                    "scheduled_end",
                ):
                    continue
                setattr(exam_session, key, value)
        session.flush()
        return exam_session

    def delete_exam_session(
        self, session: Session, exam_session: ExamSession
    ) -> None:
        participant_count = session.scalar(
            select(func.count())
            .select_from(Participant)
            .where(
                Participant.exam_session_id == exam_session.id
            )
        )
        if int(participant_count or 0) > 0:
            raise ConflictError(
                "Cannot delete an exam session with participants."
            )
        session.delete(exam_session)
        session.flush()