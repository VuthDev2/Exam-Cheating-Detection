"""Supervisor assignment persistence for exam sessions.

Assignments are explicit and session-scoped. Unassignment closes the
row and keeps history; rows are never deleted on unassignment.
The service never commits; the caller owns the transaction.
"""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from api.models.exam_session import ExamSession
from api.models.exam_session_supervisor import ExamSessionSupervisor
from api.models.user import User


class InvalidSupervisorError(ValueError):
    """Raised when the target user is not an active supervisor."""


class SupervisorAlreadyAssignedError(ValueError):
    """Raised when an active assignment already exists for the pair."""


class AssignmentSessionNotFoundError(ValueError):
    """Raised when the exam session does not exist."""


class AssignmentUserNotFoundError(ValueError):
    """Raised when the supervisor user does not exist."""


class ExamSessionSupervisorService:
    """Assignment operations over a caller-owned session."""

    def list_assignments(
        self,
        session: Session,
        exam_session_id: str,
        *,
        include_inactive: bool = False,
    ) -> list[tuple[ExamSessionSupervisor, User]]:
        statement = (
            select(ExamSessionSupervisor, User)
            .join(User, User.id == ExamSessionSupervisor.supervisor_id)
            .where(
                ExamSessionSupervisor.exam_session_id == exam_session_id
            )
        )
        if not include_inactive:
            statement = statement.where(
                ExamSessionSupervisor.unassigned_at.is_(None)
            )
        statement = statement.order_by(
            ExamSessionSupervisor.assigned_at.asc(),
            ExamSessionSupervisor.id.asc(),
        )
        return [
            (assignment, supervisor)
            for assignment, supervisor in session.execute(statement).all()
        ]

    def assign(
        self,
        session: Session,
        *,
        exam_session_id: str,
        supervisor_id: str,
        assigned_by: str,
    ) -> tuple[ExamSessionSupervisor, User]:
        exam_session = session.get(ExamSession, exam_session_id)
        if exam_session is None:
            raise AssignmentSessionNotFoundError("Exam session not found.")
        supervisor = session.get(User, supervisor_id)
        if supervisor is None:
            raise AssignmentUserNotFoundError("Supervisor not found.")
        if (
            supervisor.role != "supervisor"
            or supervisor.status != "active"
        ):
            raise InvalidSupervisorError(
                "Supervisor must be an active supervisor account."
            )
        existing = session.scalar(
            select(ExamSessionSupervisor.id).where(
                ExamSessionSupervisor.exam_session_id == exam_session_id,
                ExamSessionSupervisor.supervisor_id == supervisor_id,
                ExamSessionSupervisor.unassigned_at.is_(None),
            )
        )
        if existing is not None:
            raise SupervisorAlreadyAssignedError(
                "Supervisor is already assigned to this session."
            )
        now = datetime.now(timezone.utc)
        assignment = ExamSessionSupervisor(
            exam_session_id=exam_session_id,
            supervisor_id=supervisor_id,
            assigned_by=assigned_by,
            assigned_at=now,
        )
        session.add(assignment)
        session.flush()
        return assignment, supervisor

    def unassign(
        self,
        session: Session,
        *,
        exam_session_id: str,
        supervisor_id: str,
        unassigned_by: str,
    ) -> tuple[ExamSessionSupervisor | None, User | None, bool]:
        """Close the active assignment row, if one exists.

        Returns ``(assignment, supervisor, closed)``. A missing
        session raises; a missing or already inactive assignment is
        an idempotent no-op with ``closed=False``.
        """
        exam_session = session.get(ExamSession, exam_session_id)
        if exam_session is None:
            raise AssignmentSessionNotFoundError("Exam session not found.")
        assignment = session.scalar(
            select(ExamSessionSupervisor)
            .where(
                ExamSessionSupervisor.exam_session_id == exam_session_id,
                ExamSessionSupervisor.supervisor_id == supervisor_id,
                ExamSessionSupervisor.unassigned_at.is_(None),
            )
            .limit(1)
        )
        if assignment is None:
            return None, None, False
        assignment.unassigned_by = unassigned_by
        assignment.unassigned_at = datetime.now(timezone.utc)
        session.flush()
        supervisor = session.get(User, supervisor_id)
        return assignment, supervisor, True
