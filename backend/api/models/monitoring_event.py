"""MonitoringEvent model: engine observations, insert-only.

These rows are facts written by the monitoring engine. They
describe measurements, never a judgment about a student. There
is deliberately no review-status column here: "not reviewed"
means no SupervisorReview row exists yet.

The (id, monitoring_session_id) UNIQUE constraint exists so a
SupervisorReview can reference one event *and* its session with
a composite foreign key, which makes it impossible at the
database level for a review to point at another student's event.
"""

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.models.base import Base, created_at_column, uuid_fk, uuid_pk


class MonitoringEvent(Base):
    __tablename__ = "monitoring_events"
    __table_args__ = (
        CheckConstraint(
            "confidence IS NULL OR "
            "(confidence >= 0 AND confidence <= 1)",
            name="ck_monitoring_events_confidence_range",
        ),
        CheckConstraint(
            "face_count IS NULL OR face_count >= 0",
            name="ck_monitoring_events_face_count_nonnegative",
        ),
        # Target of the composite FK from supervisor_reviews.
        UniqueConstraint(
            "id", "monitoring_session_id",
            name="uq_monitoring_events_id_session",
        ),
        Index(
            "ix_monitoring_events_session_occurred",
            "monitoring_session_id", "occurred_at",
        ),
    )

    id: Mapped[str] = uuid_pk()
    monitoring_session_id: Mapped[str] = uuid_fk(
        "monitoring_sessions.id", nullable=False)
    event_type: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    # NULL means "not applicable" (the engine's current behavior
    # for most events), never an implicit 0.
    confidence: Mapped[float | None] = mapped_column(
        Float, nullable=True)
    # NULL means detection was unavailable; it is not zero faces.
    face_count: Mapped[int | None] = mapped_column(
        Integer, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False)

    created_at: Mapped[datetime] = created_at_column()

    session = relationship(
        "MonitoringSession", back_populates="events")
    reviews = relationship(
        "SupervisorReview", back_populates="event", viewonly=True)
