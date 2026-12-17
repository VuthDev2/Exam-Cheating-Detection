"""MonitoringSession model: one per participant.

This row is the lifetime of one student's MonitoringEngine:
created when monitoring starts, ended when the engine closes.
Statuses mirror the engine's real states, not invented ones.
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.models.base import (
    Base, created_at_column, updated_at_column, uuid_fk, uuid_pk,
    uuid_type
)


class MonitoringSession(Base):
    __tablename__ = "monitoring_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'connecting', 'calibrating', "
            "'monitoring', 'disconnected', 'failed', 'ended')",
            name="ck_monitoring_sessions_status",
        ),
        CheckConstraint(
            "calibration_status IN ('not_started', 'collecting', "
            "'calibrated', 'failed')",
            name="ck_monitoring_sessions_calibration_status",
        ),
        CheckConstraint(
            "ended_at IS NULL OR started_at IS NULL "
            "OR ended_at >= started_at",
            name="ck_monitoring_sessions_run_range",
        ),
    )

    id: Mapped[str] = uuid_pk()
    # One monitoring session per participant, enforced by UNIQUE.
    participant_id: Mapped[str] = uuid_fk(
        "participants.id", nullable=False, unique=True)
    status: Mapped[str] = mapped_column(
        String, nullable=False, default="pending")
    calibration_status: Mapped[str] = mapped_column(
        String, nullable=False, default="not_started")
    # Opaque transport handle for diagnostics. Not identity.
    connection_id: Mapped[str | None] = mapped_column(
        String, nullable=True)
    # Identity of the worker currently allowed to publish lifecycle
    # updates for this monitoring session. NULL means no worker is
    # bound.
    worker_instance_id: Mapped[str | None] = mapped_column(
        uuid_type(), nullable=True)
    # Monotonic generation for the bound worker. A higher value means
    # a newer worker binding.
    worker_generation: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()

    participant = relationship(
        "Participant", back_populates="monitoring_session")
    events = relationship("MonitoringEvent", back_populates="session")
    reviews = relationship(
        "SupervisorReview", back_populates="monitoring_session")
