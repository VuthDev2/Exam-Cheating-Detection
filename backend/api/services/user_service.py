"""User administration service (Stage 8.4-E).

Business rules for creating, listing, updating, and deleting users.
The service never commits, rolls back, or closes the supplied session.
Callers own those transaction steps.
"""

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.models.exam import Exam
from api.models.exam_session_supervisor import ExamSessionSupervisor
from api.models.participant import Participant
from api.models.supervisor_review import SupervisorReview
from api.models.user import User
from api.security import hash_password

VALID_ROLES = ("student", "supervisor", "administrator")
VALID_STATUSES = ("active", "disabled")


class UserNotFoundError(ValueError):
    """Raised when a requested user does not exist."""


class LastAdministratorError(ValueError):
    """Raised when an action would remove the last active administrator."""


class SupervisorHasActiveAssignmentsError(ValueError):
    """Raised when a supervisor role change meets active assignments."""


class UserService:
    """User administration operations over a caller-owned session."""

    def create_user(
        self,
        session: Session,
        *,
        email: str,
        full_name: str,
        password: str,
        role: str,
    ) -> User:
        if role not in VALID_ROLES:
            raise ValueError("role is invalid")
        if not isinstance(email, str) or not email.strip():
            raise ValueError("email is required")
        if not isinstance(full_name, str) or not full_name.strip():
            raise ValueError("full_name is required")
        if not isinstance(password, str) or not password:
            raise ValueError("password is required")

        user = User(
            email=email,
            full_name=full_name,
            password_hash=hash_password(password),
            role=role,
            status="active",
        )
        session.add(user)
        session.flush()
        return user

    def get_user(self, session: Session, user_id: str) -> User | None:
        return session.get(User, user_id)

    def list_users(
        self,
        session: Session,
        *,
        limit: int,
        offset: int,
        role: str | None = None,
        status: str | None = None,
    ) -> list[User]:
        statement = select(User)
        if role is not None:
            if role not in VALID_ROLES:
                raise ValueError("role filter is invalid")
            statement = statement.where(User.role == role)
        if status is not None:
            if status not in VALID_STATUSES:
                raise ValueError("status filter is invalid")
            statement = statement.where(User.status == status)
        statement = (
            statement.order_by(User.created_at.asc(), User.id.asc())
            .offset(offset)
            .limit(limit)
        )
        return list(session.scalars(statement).all())

    def update_user(
        self,
        session: Session,
        user: User,
        *,
        full_name: str | None = None,
        role: str | None = None,
        status: str | None = None,
    ) -> User:
        if full_name is not None:
            if (
                not isinstance(full_name, str)
                or not full_name.strip()
            ):
                raise ValueError("full_name is invalid")
        if role is not None and role not in VALID_ROLES:
            raise ValueError("role is invalid")
        if status is not None and status not in VALID_STATUSES:
            raise ValueError("status is invalid")

        if (
            user.role == "supervisor"
            and role is not None
            and role != "supervisor"
            and self._has_active_assignments(session, user.id)
        ):
            raise SupervisorHasActiveAssignmentsError(
                "Cannot change role while the supervisor has active "
                "session assignments. Unassign the supervisor first."
            )

        removes_active_admin = (
            user.role == "administrator"
            and user.status == "active"
            and (
                (role is not None and role != "administrator")
                or (status is not None and status != "active")
            )
        )
        if removes_active_admin:
            other_active_admins = self._active_admin_count(
                session, exclude_user_id=user.id
            )
            if other_active_admins == 0:
                raise LastAdministratorError(
                    "Cannot deactivate or demote the last active "
                    "administrator."
                )

        if full_name is not None:
            user.full_name = full_name
        if role is not None:
            user.role = role
        if status is not None:
            user.status = status

        session.flush()
        return user

    def reset_password(
        self,
        session: Session,
        user: User,
        *,
        password: str,
    ) -> User:
        """Set a new password for a user chosen by an administrator."""
        if not isinstance(password, str) or not password:
            raise ValueError("password is required")
        user.password_hash = hash_password(password)
        session.flush()
        return user

    def delete_user(self, session: Session, user: User) -> None:
        """Delete a user, or deactivate them when history references them."""
        if user.role == "administrator" and user.status == "active":
            other_active_admins = self._active_admin_count(
                session, exclude_user_id=user.id
            )
            if other_active_admins == 0:
                raise LastAdministratorError(
                    "Cannot delete the last active administrator."
                )

        if self._has_references(session, user.id):
            user.status = "disabled"
            session.flush()
            return

        try:
            session.delete(user)
            session.flush()
        except IntegrityError:
            # A concurrent or unlisted reference makes physical
            # deletion unsafe. Fall back to deactivation.
            session.rollback()
            reloaded = session.get(User, user.id)
            if reloaded is None:
                return
            reloaded.status = "disabled"
            session.flush()

    def _active_admin_count(
        self, session: Session, *, exclude_user_id: str | None = None
    ) -> int:
        statement = select(func.count()).select_from(User).where(
            User.role == "administrator", User.status == "active"
        )
        if exclude_user_id is not None:
            statement = statement.where(User.id != exclude_user_id)
        return int(session.scalar(statement) or 0)

    def _has_active_assignments(
        self, session: Session, user_id: str
    ) -> bool:
        count = session.scalar(
            select(func.count())
            .select_from(ExamSessionSupervisor)
            .where(
                ExamSessionSupervisor.supervisor_id == user_id,
                ExamSessionSupervisor.unassigned_at.is_(None),
            )
        )
        return int(count or 0) > 0

    def _has_references(self, session: Session, user_id: str) -> bool:
        checks = (
            (Exam, Exam.created_by),
            (Participant, Participant.student_id),
            (SupervisorReview, SupervisorReview.reviewer_id),
            (ExamSessionSupervisor, ExamSessionSupervisor.supervisor_id),
            (ExamSessionSupervisor, ExamSessionSupervisor.assigned_by),
            (ExamSessionSupervisor, ExamSessionSupervisor.unassigned_by),
        )
        for model, column in checks:
            count = session.scalar(
                select(func.count()).select_from(model).where(
                    column == user_id
                )
            )
            if int(count or 0) > 0:
                return True
        return False