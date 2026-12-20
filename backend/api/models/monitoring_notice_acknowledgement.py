"""Monitoring notice acknowledgement model.

Durable record that a student acknowledged a specific version
of the monitoring notice for an exam session.
"""

from datetime import datetime

from sqlalchemy import DateTime, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from api.models.base import (
    Base, created_at_column, uuid_fk, uuid_pk, uuid_type
)


class MonitoringNoticeAcknowledgement(Base):
    __tablename__ = "monitoring_notice_acknowledgements"
    __table_args__ = (
        UniqueConstraint(
            "student_id",
            "exam_session_id",
            "notice_version",
            name="uq_monitoring_notice_ack_student_session_version",
        ),
    )

    id: Mapped[str] = uuid_pk()
    student_id: Mapped[str] = uuid_fk(
        "users.id", nullable=False
    )
    exam_session_id: Mapped[str] = uuid_fk(
        "exam_sessions.id", nullable=False
    )
    notice_version: Mapped[str] = mapped_column(
        String, nullable=False
    )
    acknowledged_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    created_at: Mapped[datetime] = created_at_column()