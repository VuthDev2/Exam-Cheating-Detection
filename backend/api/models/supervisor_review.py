"""SupervisorReview model: human decisions, append-only.

Reviews are written only by people (supervisors). The monitoring
engine never creates them. Multiple reviews per session or event
are allowed; later reviews add to the history instead of
replacing earlier ones. Absence of a review means "not reviewed
yet" — there is no pending decision value.

Provisional decisions (deliberately conservative):
  no_issue          reviewed, nothing to address
  needs_attention   supervisor wants another look / follow-up
  inconclusive      evidence is unclear or incomplete

"confirmed_misconduct" is intentionally NOT a check constraint
value yet. Jumping from machine observations to that label needs
institutional policy (due process, evidence standards, appeal
rights) before the schema locks it in. It can be added by a
later migration once policy exists; leaving it out now costs
nothing, because no reviews are written until the API stage.
"""

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.models.base import Base, created_at_column, uuid_fk, uuid_pk, uuid_type

PROVISIONAL_DECISIONS = (
    "no_issue",
    "needs_attention",
    "inconclusive",
)


class SupervisorReview(Base):
    __tablename__ = "supervisor_reviews"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('no_issue', 'needs_attention', "
            "'inconclusive')",
            name="ck_supervisor_reviews_decision_provisional",
        ),
        # When monitoring_event_id is set, the (event, session)
        # pair must match a real monitoring_events row. This is
        # the schema-level cross-session integrity rule: a review
        # cannot point at an event from another monitoring
        # session, even if application code is bypassed.
        ForeignKeyConstraint(
            ["monitoring_event_id", "monitoring_session_id"],
            ["monitoring_events.id",
             "monitoring_events.monitoring_session_id"],
            name="fk_supervisor_reviews_event_session",
        ),
    )

    id: Mapped[str] = uuid_pk()
    monitoring_session_id: Mapped[str] = uuid_fk(
        "monitoring_sessions.id", nullable=False)
    monitoring_event_id: Mapped[str | None] = mapped_column(
        uuid_type(), nullable=True)
    reviewer_id: Mapped[str] = uuid_fk(
        "users.id", nullable=False)
    decision: Mapped[str] = mapped_column(String, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = created_at_column()

    monitoring_session = relationship(
        "MonitoringSession", back_populates="reviews")
    event = relationship(
        "MonitoringEvent", back_populates="reviews", viewonly=True)
    reviewer = relationship("User", back_populates="reviews")
