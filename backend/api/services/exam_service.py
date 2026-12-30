"""Exam and exam-session service (Stage 8.4-F)."""

from datetime import datetime, timezone

from sqlalchemy import exists, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.models.exam import Exam
from api.models.exam_attempt import ExamAttempt
from api.models.exam_session import ExamSession
from api.models.exam_session_supervisor import ExamSessionSupervisor
from api.models.participant import Participant
from api.models.monitoring_session import MonitoringSession


class ExamNotFoundError(ValueError):
    """Raised when an exam does not exist."""


class ExamSessionNotFoundError(ValueError):
    """Raised when an exam session does not exist."""


class ConflictError(ValueError):
    """Raised when an operation conflicts with existing data."""


class InvalidStatusTransitionError(ValueError):
    """Raised when a status change is not allowed."""


class ExamNotPublishedError(ValueError):
    """Raised when a draft exam is used for student participation or scheduling."""


class ExamArchivedError(ValueError):
    """Raised when an archived exam is modified or scheduled."""


class ExamNotEditableError(ValueError):
    """Raised when a published exam's details are edited."""


class ExamNotDeletableError(ValueError):
    """Raised when an exam is not in a deletable lifecycle state."""


class SessionNotEditableError(ValueError):
    """Raised when a non-scheduled session's schedule is edited."""


class SessionNotRunningError(ValueError):
    """Raised when a session is not running for a student action."""


class SessionTerminalError(ValueError):
    """Raised when a terminal session blocks a student action."""

class SessionNotEditableError(ValueError):
    """Raised when a non-scheduled session cannot be edited."""


class SessionNotRunningError(ValueError):
    """Raised when a session is not running for a student action."""


class SessionTerminalError(ValueError):
    """Raised when a terminal session blocks a student action."""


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

    def _expire_active_attempts(
        self, session: Session, exam_session_id: str, now
    ) -> None:
        """Expire in-progress attempts when the session becomes terminal.

        Expired attempts keep ``submitted_at = NULL`` and are never marked
        submitted, so the submitted/expired distinction is preserved.
        """
        attempts = session.scalars(
            select(ExamAttempt)
            .where(
                ExamAttempt.exam_session_id == exam_session_id,
                ExamAttempt.status == "in_progress",
            )
            .with_for_update()
        ).all()
        for attempt in attempts:
            attempt.status = "expired"
            attempt.submitted_at = None
        session.flush()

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
        if status != "draft":
            raise ValueError("Exams must be created as draft.")
        exam = Exam(
            title=title,
            description=description,
            scheduled_start=scheduled_start,
            scheduled_end=scheduled_end,
            duration_minutes=duration_minutes,
            status="draft",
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
        assigned_supervisor_id: str | None = None,
    ) -> tuple[list[Exam], int]:
        statement = select(Exam)
        count_statement = select(func.count()).select_from(Exam)
        if status is not None:
            if status not in ("draft", "published", "archived"):
                raise ValueError("status is invalid")
            statement = statement.where(Exam.status == status)
            count_statement = count_statement.where(Exam.status == status)
        if assigned_supervisor_id is not None:
            scope = exists(
                select(ExamSession.id)
                .join(
                    ExamSessionSupervisor,
                    ExamSessionSupervisor.exam_session_id
                    == ExamSession.id,
                )
                .where(
                    ExamSession.exam_id == Exam.id,
                    ExamSessionSupervisor.supervisor_id
                    == assigned_supervisor_id,
                    ExamSessionSupervisor.unassigned_at.is_(None),
                )
            )
            statement = statement.where(scope)
            count_statement = count_statement.where(scope)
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
        # Re-read the row with a lock so concurrent publish/archive requests
        # cannot overwrite a committed state using a stale exam object.
        locked_exam = session.get(
            Exam,
            exam.id,
            populate_existing=True,
            with_for_update=True,
        )
        if locked_exam is None:
            raise ExamNotFoundError("Exam not found.")
        exam = locked_exam
        allowed = {
            "title",
            "description",
            "scheduled_start",
            "scheduled_end",
            "duration_minutes",
            "status",
        }
        nullable = {"description", "scheduled_start", "scheduled_end"}
        if exam.status == "archived":
            mutation_keys = [key for key in fields if key != "status"]
            requested_status = fields.get("status")
            if mutation_keys or (
                requested_status is not None
                and requested_status != "archived"
            ):
                raise ExamArchivedError(
                    "Archived exams are read-only and cannot be changed "
                    "or moved to another status."
                )
            return exam
        if exam.status == "published":
            mutation_keys = [key for key in fields if key != "status"]
            if mutation_keys:
                raise ExamNotEditableError(
                    "Published exams are read-only and cannot be changed. "
                    "Archive the exam first."
                )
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
        if fields.get("status") == "published":
            title = fields.get("title", exam.title)
            duration = fields.get("duration_minutes", exam.duration_minutes)
            if not isinstance(title, str) or not title.strip():
                raise ValueError(
                    "Exam title is required before publishing."
                )
            if duration is None or int(duration) <= 0:
                raise ValueError(
                    "Duration must be positive before publishing."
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
        locked_exam = session.get(
            Exam,
            exam.id,
            populate_existing=True,
            with_for_update=True,
        )
        if locked_exam is None:
            raise ExamNotFoundError("Exam not found.")
        exam = locked_exam
        if exam.status in ("published", "archived"):
            raise ExamNotDeletableError(
                "Only draft exams without sessions can be deleted. "
                "Archive published exams instead."
            )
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
        allow_link_join: bool = False,
        join_code: str | None = None,
    ) -> ExamSession:
        if scheduled_end <= scheduled_start:
            raise ValueError(
                "scheduled_end must be after scheduled_start"
            )
        exam = session.get(
            Exam,
            exam_id,
            populate_existing=True,
            with_for_update=True,
        )
        if exam is None:
            raise ExamNotFoundError("Exam not found.")
        if exam.status == "draft":
            raise ExamNotPublishedError(
                "Cannot create sessions for a draft exam."
            )
        if exam.status == "archived":
            raise ExamArchivedError(
                "Cannot create sessions for an archived exam."
            )
        normalized_code = (
            join_code.strip() if isinstance(join_code, str) and join_code.strip() else None
        )
        exam_session = ExamSession(
            exam_id=exam_id,
            scheduled_start=scheduled_start,
            scheduled_end=scheduled_end,
            status="scheduled",
            allow_link_join=bool(allow_link_join),
            join_code=normalized_code,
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
        assigned_supervisor_id: str | None = None,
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
        if assigned_supervisor_id is not None:
            scope = exists(
                select(ExamSessionSupervisor.id).where(
                    ExamSessionSupervisor.exam_session_id
                    == ExamSession.id,
                    ExamSessionSupervisor.supervisor_id
                    == assigned_supervisor_id,
                    ExamSessionSupervisor.unassigned_at.is_(None),
                )
            )
            statement = statement.where(scope)
            count_statement = count_statement.where(scope)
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
        locked = session.get(
            ExamSession,
            exam_session.id,
            populate_existing=True,
            with_for_update=True,
        )
        if locked is None:
            raise ExamSessionNotFoundError("Exam session not found.")
        exam_session = locked

        # Status changes go through the same lifecycle rules as the
        # explicit action endpoints, so PATCH cannot bypass validation.
        if "status" in fields and fields["status"] is not None:
            new_status = fields["status"]
            if new_status not in EXAM_SESSION_STATUS_TRANSITIONS.get(
                exam_session.status, set()
            ):
                raise InvalidStatusTransitionError(
                    f"Cannot change exam session status from "
                    f"{exam_session.status} to {new_status}."
                )
            if new_status != exam_session.status:
                exam = session.get(Exam, exam_session.exam_id)
                if (
                    new_status == "running"
                    and exam is not None
                    and exam.status == "draft"
                ):
                    raise ExamNotPublishedError(
                        "Cannot start a session for a draft exam."
                    )
                if new_status == "running":
                    exam_session.status = "running"
                    if exam_session.started_at is None:
                        exam_session.started_at = datetime.now(timezone.utc)
                elif new_status == "finished":
                    if exam_session.status != "running":
                        raise InvalidStatusTransitionError(
                            f"Cannot change exam session status from "
                            f"{exam_session.status} to finished."
                        )
                    now = datetime.now(timezone.utc)
                    exam_session.status = "finished"
                    if exam_session.ended_at is None:
                        exam_session.ended_at = now
                    self._expire_active_attempts(
                        session, exam_session.id, now
                    )
                elif new_status == "cancelled":
                    if exam_session.status == "finished":
                        raise InvalidStatusTransitionError(
                            f"Cannot change exam session status from "
                            f"{exam_session.status} to cancelled."
                        )
                    now = datetime.now(timezone.utc)
                    exam_session.status = "cancelled"
                    if exam_session.ended_at is None:
                        exam_session.ended_at = now
                    self._expire_active_attempts(
                        session, exam_session.id, now
                    )
                elif new_status == "scheduled":
                    if exam_session.status != "scheduled":
                        raise InvalidStatusTransitionError(
                            f"Cannot change exam session status from "
                            f"{exam_session.status} to scheduled."
                        )
                else:
                    raise ValueError("status is invalid")

        if exam_session.status != "scheduled":
            if any(
                fields.get(key) is not None
                for key in ("scheduled_start", "scheduled_end")
            ):
                raise SessionNotEditableError(
                    "Only scheduled sessions can be rescheduled."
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
        for key, value in fields.items():
            if key in ("scheduled_start", "scheduled_end"):
                if value is None:
                    continue
                setattr(exam_session, key, value)
            elif key == "allow_link_join" and value is not None:
                exam_session.allow_link_join = bool(value)
            elif key == "join_code":
                exam_session.join_code = (
                    value.strip()
                    if isinstance(value, str) and value.strip()
                    else None
                )
        session.flush()
        return exam_session

    def start_exam_session(
        self, session: Session, exam_session: ExamSession
    ) -> tuple[ExamSession, bool]:
        locked = session.get(
            ExamSession,
            exam_session.id,
            populate_existing=True,
            with_for_update=True,
        )
        if locked is None:
            raise ExamSessionNotFoundError("Exam session not found.")
        exam = session.get(Exam, locked.exam_id)
        if exam is not None and exam.status == "draft":
            raise ExamNotPublishedError(
                "Cannot start a session for a draft exam."
            )
        if locked.status == "running":
            return locked, False
        if locked.status in ("finished", "cancelled"):
            raise InvalidStatusTransitionError(
                f"Cannot change exam session status from "
                f"{locked.status} to running."
            )
        if locked.status != "scheduled":
            raise InvalidStatusTransitionError(
                f"Cannot change exam session status from "
                f"{locked.status} to running."
            )
        locked.status = "running"
        if locked.started_at is None:
            locked.started_at = datetime.now(timezone.utc)
        session.flush()
        return locked, True

    def finish_exam_session(
        self, session: Session, exam_session: ExamSession
    ) -> tuple[ExamSession, bool]:
        locked = session.get(
            ExamSession,
            exam_session.id,
            populate_existing=True,
            with_for_update=True,
        )
        if locked is None:
            raise ExamSessionNotFoundError("Exam session not found.")
        if locked.status == "finished":
            return locked, False
        if locked.status != "running":
            raise InvalidStatusTransitionError(
                f"Cannot change exam session status from "
                f"{locked.status} to finished."
            )
        now = datetime.now(timezone.utc)
        locked.status = "finished"
        if locked.ended_at is None:
            locked.ended_at = now
        self._expire_active_attempts(session, locked.id, now)
        session.flush()
        return locked, True

    def start_due_exam_sessions(
        self,
        session: Session,
        *,
        now: datetime | None = None,
    ) -> list[str]:
        """Start scheduled sessions whose scheduled_start has arrived.

        Only sessions belonging to a published exam and whose
        scheduled_end (if set) has not already passed are started.
        Returns the list of started exam session ids.
        """
        if now is None:
            now = datetime.now(timezone.utc)
        statement = (
            select(ExamSession)
            .join(Exam, Exam.id == ExamSession.exam_id)
            .where(
                ExamSession.status == "scheduled",
                Exam.status == "published",
                ExamSession.scheduled_start.is_not(None),
                ExamSession.scheduled_start <= now,
            )
        )
        due = list(session.scalars(statement).all())
        started_ids: list[str] = []
        for exam_session in due:
            locked = session.get(
                ExamSession,
                exam_session.id,
                populate_existing=True,
                with_for_update=True,
            )
            if locked is None or locked.status != "scheduled":
                continue
            if locked.scheduled_start is None or locked.scheduled_start > now:
                continue
            if locked.scheduled_end is not None and locked.scheduled_end <= now:
                continue
            locked.status = "running"
            if locked.started_at is None:
                locked.started_at = now
            session.flush()
            started_ids.append(locked.id)
        return started_ids

    def finish_expired_exam_sessions(
        self,
        session: Session,
        *,
        now: datetime | None = None,
    ) -> list[str]:
        """Finish running sessions whose scheduled_end has passed.

        Also submits joined participants and ends their monitoring
        sessions. Returns the list of finished exam session ids.
        """
        if now is None:
            now = datetime.now(timezone.utc)
        statement = select(ExamSession).where(
            ExamSession.status == "running",
            ExamSession.scheduled_end.is_not(None),
            ExamSession.scheduled_end <= now,
        )
        expired = list(session.scalars(statement).all())
        finished_ids: list[str] = []
        for exam_session in expired:
            locked = session.get(
                ExamSession,
                exam_session.id,
                populate_existing=True,
                with_for_update=True,
            )
            if locked is None or locked.status != "running":
                continue
            if locked.scheduled_end is None or locked.scheduled_end > now:
                continue
            locked.status = "finished"
            if locked.ended_at is None:
                locked.ended_at = now

            participants = session.scalars(
                select(Participant).where(
                    Participant.exam_session_id == locked.id
                )
            ).all()
            for participant in participants:
                if participant.join_status == "joined":
                    participant.join_status = "submitted"
                    participant.submitted_at = now

            monitoring_sessions = session.scalars(
                select(MonitoringSession).where(
                    MonitoringSession.participant_id.in_(
                        [p.id for p in participants]
                    )
                )
            ).all()
            for monitoring_session in monitoring_sessions:
                if monitoring_session.status != "ended":
                    monitoring_session.status = "ended"
                    if monitoring_session.ended_at is None:
                        monitoring_session.ended_at = now

            self._expire_active_attempts(session, locked.id, now)
            session.flush()
            finished_ids.append(locked.id)
        return finished_ids

    def cancel_exam_session(
        self, session: Session, exam_session: ExamSession
    ) -> tuple[ExamSession, bool]:
        locked = session.get(
            ExamSession,
            exam_session.id,
            populate_existing=True,
            with_for_update=True,
        )
        if locked is None:
            raise ExamSessionNotFoundError("Exam session not found.")
        if locked.status == "cancelled":
            return locked, False
        if locked.status == "finished":
            raise InvalidStatusTransitionError(
                f"Cannot change exam session status from "
                f"{locked.status} to cancelled."
            )
        if locked.status not in ("scheduled", "running"):
            raise InvalidStatusTransitionError(
                f"Cannot change exam session status from "
                f"{locked.status} to cancelled."
            )
        now = datetime.now(timezone.utc)
        locked.status = "cancelled"
        if locked.ended_at is None:
            locked.ended_at = now
        self._expire_active_attempts(session, locked.id, now)
        session.flush()
        return locked, True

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