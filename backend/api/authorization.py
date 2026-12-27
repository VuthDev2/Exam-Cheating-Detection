"""Centralized staff authorization for exams and exam sessions.

Rules:
- Administrators can access all staff resources.
- Supervisors need an active account, the supervisor role, and an
  active assignment to the exact exam session being accessed.
  Assignment to one session never grants access to another session
  of the same exam.
- Exam reads for supervisors require at least one active session
  assignment for that exam. ``Exam.created_by`` is never used for
  authorization.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from api.errors import APIError
from api.models.exam import Exam
from api.models.exam_session import ExamSession
from api.models.exam_session_supervisor import ExamSessionSupervisor
from api.models.user import User


def require_admin(user: User) -> None:
    """Raise 403 unless the caller is an active administrator."""
    if user.role != "administrator" or user.status != "active":
        raise APIError(403, "forbidden", "Insufficient permissions.")


def is_active_supervisor(user: User) -> bool:
    return user.role == "supervisor" and user.status == "active"


def is_assigned_supervisor(
    db: Session, user: User, exam_session_id: str
) -> bool:
    """Return True when the user may supervise this exact session."""
    if not is_active_supervisor(user):
        return False
    row = db.scalar(
        select(ExamSessionSupervisor.id)
        .where(
            ExamSessionSupervisor.exam_session_id == exam_session_id,
            ExamSessionSupervisor.supervisor_id == user.id,
            ExamSessionSupervisor.unassigned_at.is_(None),
        )
        .limit(1)
    )
    return row is not None


def can_read_exam(db: Session, user: User, exam: Exam) -> bool:
    """Return True when the user may read the exam metadata."""
    if user.role == "administrator" and user.status == "active":
        return True
    if not is_active_supervisor(user):
        return False
    statement = select(ExamSession.id).join(
        ExamSessionSupervisor,
        ExamSessionSupervisor.exam_session_id == ExamSession.id,
    ).where(
        ExamSession.exam_id == exam.id,
        ExamSessionSupervisor.supervisor_id == user.id,
        ExamSessionSupervisor.unassigned_at.is_(None),
    ).limit(1)
    return db.scalar(statement) is not None


def require_exam_read(db: Session, user: User, exam: Exam) -> Exam:
    if not can_read_exam(db, user, exam):
        raise APIError(403, "forbidden", "Insufficient permissions.")
    return exam


def require_session_access(
    db: Session, user: User, exam_session_id: str
) -> ExamSession:
    """Authorize staff access to one exact exam session."""
    exam_session = db.get(ExamSession, exam_session_id)
    if exam_session is None:
        raise APIError(404, "not_found", "Exam session not found.")
    if user.role == "administrator" and user.status == "active":
        return exam_session
    if is_assigned_supervisor(db, user, exam_session_id):
        return exam_session
    raise APIError(403, "forbidden", "Insufficient permissions.")
