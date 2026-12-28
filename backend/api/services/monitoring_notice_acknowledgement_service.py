"""Monitoring notice acknowledgement service."""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from api.models.exam_session import ExamSession
from api.models.monitoring_notice_acknowledgement import (
    MonitoringNoticeAcknowledgement,
)
from api.models.participant import Participant
from api.models.user import User

CURRENT_MONITORING_NOTICE_VERSION = "1"


class MonitoringNoticeAcknowledgementService:
    def get_for_student_exam(
        self,
        session: Session,
        *,
        student_id: str,
        exam_session_id: str,
        notice_version: str = CURRENT_MONITORING_NOTICE_VERSION,
    ) -> MonitoringNoticeAcknowledgement | None:
        return session.scalar(
            select(MonitoringNoticeAcknowledgement).where(
                MonitoringNoticeAcknowledgement.student_id
                == student_id,
                MonitoringNoticeAcknowledgement.exam_session_id
                == exam_session_id,
                MonitoringNoticeAcknowledgement.notice_version
                == notice_version,
            )
        )

    def has_acknowledged(
        self,
        session: Session,
        *,
        student_id: str,
        exam_session_id: str,
        notice_version: str = CURRENT_MONITORING_NOTICE_VERSION,
    ) -> bool:
        return (
            self.get_for_student_exam(
                session,
                student_id=student_id,
                exam_session_id=exam_session_id,
                notice_version=notice_version,
            )
            is not None
        )

    def acknowledge(
        self,
        session: Session,
        *,
        student_id: str,
        exam_session_id: str,
        notice_version: str,
    ) -> MonitoringNoticeAcknowledgement:
        if notice_version != CURRENT_MONITORING_NOTICE_VERSION:
            raise ValueError("Unsupported notice version.")

        user = session.get(User, student_id)
        if (
            user is None
            or user.role != "student"
            or user.status != "active"
        ):
            raise ValueError("Student is not eligible.")

        exam_session = session.get(ExamSession, exam_session_id)
        if exam_session is None:
            raise ValueError("Exam session not found.")

        assignment = session.scalar(
            select(Participant).where(
                Participant.exam_session_id == exam_session_id,
                Participant.student_id == student_id,
            )
        )
        if assignment is None and not exam_session.allow_link_join:
            raise ValueError("Insufficient permissions.")

        existing = self.get_for_student_exam(
            session,
            student_id=student_id,
            exam_session_id=exam_session_id,
            notice_version=notice_version,
        )
        if existing is not None:
            return existing

        record = MonitoringNoticeAcknowledgement(
            student_id=student_id,
            exam_session_id=exam_session_id,
            notice_version=notice_version,
            acknowledged_at=datetime.now(timezone.utc),
        )
        session.add(record)
        session.flush()
        return record