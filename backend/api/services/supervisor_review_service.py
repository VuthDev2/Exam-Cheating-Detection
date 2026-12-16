"""Supervisor review persistence (Stage 8.4-M4).

Reviews are append-only human decisions. The service flushes but
does not commit; the caller owns the transaction.
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.models.monitoring_event import MonitoringEvent
from api.models.supervisor_review import SupervisorReview

VALID_DECISIONS = {
    "no_issue",
    "needs_attention",
    "inconclusive",
}


class InvalidReviewDecisionError(ValueError):
    """Raised when a review decision is not supported."""


class SupervisorReviewService:
    """Database operations for supervisor reviews."""

    def create(
        self,
        session: Session,
        *,
        monitoring_session_id: str,
        reviewer_id: str,
        decision: str,
        monitoring_event_id: str | None = None,
        notes: str | None = None,
    ) -> SupervisorReview:
        if decision not in VALID_DECISIONS:
            raise InvalidReviewDecisionError(
                "decision is not supported"
            )

        if monitoring_event_id is not None:
            event = session.get(MonitoringEvent, monitoring_event_id)
            if (
                event is None
                or event.monitoring_session_id
                != monitoring_session_id
            ):
                raise ValueError(
                    "monitoring_event_id does not belong to this "
                    "monitoring session"
                )

        review = SupervisorReview(
            monitoring_session_id=monitoring_session_id,
            monitoring_event_id=monitoring_event_id,
            reviewer_id=reviewer_id,
            decision=decision,
            notes=notes,
        )
        session.add(review)
        session.flush()
        return review

    def list_reviews(
        self,
        session: Session,
        monitoring_session_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[SupervisorReview], int]:
        base = select(SupervisorReview).where(
            SupervisorReview.monitoring_session_id
            == monitoring_session_id
        )
        count_base = select(func.count()).select_from(
            SupervisorReview
        ).where(
            SupervisorReview.monitoring_session_id
            == monitoring_session_id
        )
        total = int(session.scalar(count_base) or 0)
        statement = (
            base.order_by(
                SupervisorReview.created_at.asc(),
                SupervisorReview.id.asc(),
            )
            .offset(offset)
            .limit(limit)
        )
        return list(session.scalars(statement).all()), total
