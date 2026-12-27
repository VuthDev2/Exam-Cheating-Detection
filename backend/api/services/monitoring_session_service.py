"""Monitoring session persistence service (Stage 8.4-J).

The service owns monitoring-session database rules. It does not
register workers, start monitoring engines, or touch HTTP. Callers
own transactions.
"""

from datetime import datetime, timezone

from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.models.exam import Exam
from api.models.exam_session import ExamSession
from api.models.monitoring_session import MonitoringSession
from api.models.participant import Participant
from api.models.user import User
from api.services.exam_service import ConflictError

VALID_MONITORING_STATUSES = {
    "pending",
    "connecting",
    "calibrating",
    "monitoring",
    "disconnected",
    "failed",
    "ended",
}

VALID_CALIBRATION_STATUSES = {
    "not_started",
    "collecting",
    "calibrated",
    "failed",
}

MONITORING_STATUS_TRANSITIONS = {
    "pending": {"pending", "connecting", "failed", "ended"},
    "connecting": {
        "connecting", "calibrating", "monitoring", "failed",
        "ended", "disconnected"
    },
    "calibrating": {
        "calibrating", "monitoring", "failed", "ended",
        "disconnected"
    },
    "monitoring": {"monitoring", "disconnected", "failed", "ended"},
    "disconnected": {
        "disconnected", "connecting", "monitoring", "failed", "ended"
    },
    "failed": {"failed", "ended", "connecting"},
    "ended": {"ended"},
}

CALIBRATION_STATUS_TRANSITIONS = {
    "not_started": {"not_started", "collecting", "failed"},
    "collecting": {"collecting", "calibrated", "failed"},
    "calibrated": {"calibrated", "failed"},
    "failed": {"failed"},
}

from api.services.exam_service import InvalidStatusTransitionError


class MonitoringSessionNotFoundError(ValueError):
    """Raised when a monitoring session does not exist."""


class IneligibleParticipantError(ValueError):
    """Raised when a participant cannot have a monitoring session."""


class MonitoringSessionService:
    """Database operations for monitoring sessions."""

    def get(self, session: Session, monitoring_session_id: str):
        return session.get(MonitoringSession, monitoring_session_id)

    def get_by_participant(
        self, session: Session, participant_id: str
    ) -> MonitoringSession | None:
        return session.scalar(
            select(MonitoringSession).where(
                MonitoringSession.participant_id == participant_id
            )
        )

    def list_for_exam_session(
        self,
        session: Session,
        exam_session_id: str,
        *,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[MonitoringSession]:
        statement = (
            select(MonitoringSession)
            .join(Participant)
            .where(Participant.exam_session_id == exam_session_id)
            .order_by(
                MonitoringSession.created_at.asc(),
                MonitoringSession.id.asc(),
            )
        )
        if offset:
            statement = statement.offset(offset)
        if limit is not None:
            statement = statement.limit(limit)
        return list(session.scalars(statement).all())

    def count_for_exam_session(
        self, session: Session, exam_session_id: str
    ) -> int:
        base = (
            select(MonitoringSession)
            .join(Participant)
            .where(Participant.exam_session_id == exam_session_id)
        )
        return int(
            session.scalar(
                select(func.count()).select_from(base.subquery())
            )
            or 0
        )

    def list_for_student(
        self,
        session: Session,
        *,
        student_id: str,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[MonitoringSession], int]:
        base = (
            select(MonitoringSession)
            .join(Participant)
            .join(
                ExamSession,
                Participant.exam_session_id == ExamSession.id,
            )
            .join(Exam, ExamSession.exam_id == Exam.id)
            .where(
                Participant.student_id == student_id,
                Exam.status != "draft",
            )
        )
        total = session.scalar(
            select(func.count()).select_from(base.subquery())
        )
        statement = (
            base.order_by(
                MonitoringSession.created_at.asc(),
                MonitoringSession.id.asc(),
            )
            .offset(offset)
            .limit(limit)
        )
        return list(session.scalars(statement).all()), int(total or 0)

    def _validate_eligibility(
        self, session: Session, participant: Participant
    ) -> None:
        if participant is None:
            raise IneligibleParticipantError(
                "Participant does not exist."
            )
        student = session.get(User, participant.student_id)
        if (
            student is None
            or student.role != "student"
            or student.status != "active"
        ):
            raise IneligibleParticipantError(
                "Student is not an active student account."
            )
        if participant.join_status != "joined":
            raise IneligibleParticipantError(
                "Participant must have joined before monitoring."
            )
        exam_session = session.get(
            ExamSession, participant.exam_session_id
        )
        if exam_session is None:
            raise IneligibleParticipantError(
                "Exam session does not exist."
            )
        if exam_session.status in ("cancelled", "finished"):
            raise IneligibleParticipantError(
                "Monitoring is not allowed for this exam session."
            )

    def create(
        self,
        session: Session,
        *,
        participant_id: str,
    ) -> MonitoringSession:
        participant = session.get(Participant, participant_id)
        self._validate_eligibility(session, participant)

        existing = self.get_by_participant(session, participant_id)
        if existing is not None:
            raise ConflictError(
                "Monitoring session already exists for this participant."
            )

        monitoring_session = MonitoringSession(
            participant_id=participant_id,
            status="pending",
            calibration_status="not_started",
        )
        try:
            with session.no_autoflush:
                session.execute(text("SELECT 1"))
            with session.begin_nested():
                session.add(monitoring_session)
                session.flush()
        except IntegrityError as error:
            existing = self.get_by_participant(session, participant_id)
            if existing is not None:
                raise ConflictError(
                    "Monitoring session already exists for this participant."
                ) from error
            raise
        return monitoring_session

    def create_monitoring_session(self, session, *, participant_id):
        return self.create(session, participant_id=participant_id)

    def get_or_create(
        self,
        session: Session,
        *,
        participant_id: str,
    ) -> tuple[MonitoringSession, bool]:
        for _ in range(5):
            existing = self.get_by_participant(session, participant_id)
            if existing is not None:
                return existing, False
            try:
                created = self.create(session, participant_id=participant_id)
                return created, True
            except ConflictError:
                existing = self.get_by_participant(session, participant_id)
                if existing is not None:
                    return existing, False
        raise ConflictError(
            "Monitoring session already exists for this participant."
        )

    def bind_worker(
        self,
        session: Session,
        monitoring_session: MonitoringSession,
        *,
        worker_instance_id: str,
    ) -> int:
        """Bind a new worker to a pending or disconnected session.

        Returns the new worker generation. The status changes to
        connecting. Raises InvalidStatusTransitionError when the
        session cannot accept a new worker.
        """
        if monitoring_session.status not in (
            "pending", "disconnected", "failed"
        ):
            raise InvalidStatusTransitionError(
                f"Cannot bind a worker while monitoring session "
                f"status is {monitoring_session.status}."
            )
        monitoring_session.worker_instance_id = worker_instance_id
        monitoring_session.worker_generation = (
            int(monitoring_session.worker_generation or 0) + 1
        )
        monitoring_session.status = "connecting"
        monitoring_session.calibration_status = "not_started"
        if monitoring_session.started_at is None:
            monitoring_session.started_at = datetime.now(timezone.utc)
        session.flush()
        return int(monitoring_session.worker_generation)

    def update_status(
        self,
        session: Session,
        monitoring_session: MonitoringSession,
        *,
        status: str | None = None,
        calibration_status: str | None = None,
        started_at=None,
        ended_at=None,
        connection_id=None,
    ) -> MonitoringSession:
        if status is not None:
            if status not in VALID_MONITORING_STATUSES:
                raise ValueError("status is invalid")
            allowed = MONITORING_STATUS_TRANSITIONS.get(
                monitoring_session.status, set()
            )
            if status not in allowed:
                raise InvalidStatusTransitionError(
                    f"Cannot change monitoring session status from "
                    f"{monitoring_session.status} to {status}."
                )
            monitoring_session.status = status
        if calibration_status is not None:
            if calibration_status not in VALID_CALIBRATION_STATUSES:
                raise ValueError("calibration_status is invalid")
            allowed = CALIBRATION_STATUS_TRANSITIONS.get(
                monitoring_session.calibration_status, set()
            )
            if calibration_status not in allowed:
                raise InvalidStatusTransitionError(
                    f"Cannot change calibration status from "
                    f"{monitoring_session.calibration_status} to "
                    f"{calibration_status}."
                )
            monitoring_session.calibration_status = calibration_status
        if started_at is not None:
            monitoring_session.started_at = started_at
        if ended_at is not None:
            monitoring_session.ended_at = ended_at
        if status == "ended" and monitoring_session.ended_at is None:
            monitoring_session.ended_at = datetime.now(timezone.utc)
        if connection_id is not None:
            monitoring_session.connection_id = connection_id
        session.flush()
        return monitoring_session

    def update_monitoring_session(self, *args, **kwargs):
        return self.update_status(*args, **kwargs)

    def transition_status(self, *args, **kwargs):
        return self.update_status(*args, **kwargs)


def reconcile_stale_monitoring_sessions(session_factory, registry=None):
    """Mark active sessions without a live worker as disconnected or ended.

    This is intended for application startup after an unexpected
    process termination. It does not reconstruct workers. Sessions
    whose exam session is already terminal become ``ended``; other
    stale sessions become ``disconnected`` so the student can retry.
    """
    stale_statuses = ("connecting", "calibrating", "monitoring")
    session = session_factory()
    try:
        rows = session.scalars(
            select(MonitoringSession).where(
                MonitoringSession.status.in_(stale_statuses)
            )
        ).all()
        identified = len(rows)
        disconnected = 0
        ended = 0
        for row in rows:
            if registry is not None and registry.get(row.id) is not None:
                continue
            participant = session.get(Participant, row.participant_id)
            exam_session = (
                session.get(ExamSession, participant.exam_session_id)
                if participant is not None
                else None
            )
            terminal = (
                exam_session is not None
                and exam_session.status in ("finished", "cancelled")
            )
            target_status = "ended" if terminal else "disconnected"
            result = session.execute(
                update(MonitoringSession)
                .where(MonitoringSession.id == row.id)
                .where(
                    MonitoringSession.status.in_(stale_statuses)
                )
                .where(
                    MonitoringSession.worker_instance_id
                    == row.worker_instance_id
                )
                .where(
                    MonitoringSession.worker_generation
                    == row.worker_generation
                )
                .values(status=target_status)
            )
            if result.rowcount == 1:
                if target_status == "ended":
                    ended += 1
                else:
                    disconnected += 1
        session.commit()
        return {
            "identified": identified,
            "disconnected": disconnected,
            "ended": ended,
        }
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()