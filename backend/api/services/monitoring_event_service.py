"""Database persistence for monitoring events (Stage 8.3-G).

This service turns validated event records into MonitoringEvent
rows. It is not connected to the live engine or to API routes
yet. The caller later connects them.

Transaction ownership (mandatory): the caller owns the session.
This service never commits, never rolls back as transaction
management, and never closes the supplied session. It adds rows
and flushes so database constraint errors surface to the caller.
On any failure the caller rolls back and decides what to do next.

Event record contract
---------------------
Each record is a dict with these keys:

  id           optional, a canonical UUID string (or a
               uuid.UUID). The caller generates one UUID per
               logical event. The alias "event_id" is also
               accepted; if both are given they must match.
  event_type   required, non-empty text
  description  required, non-empty text
  confidence   optional, a number from 0 to 1, or None
  face_count   optional, a whole number of 0 or more, or None
  occurred_at  optional, a timezone-aware UTC datetime

When occurred_at is omitted or None, the service supplies the
current UTC time. When it is given, the service keeps that time
and requires it to be timezone-aware UTC (offset zero). A naive
datetime or a non-UTC offset is rejected, never guessed.

Event identity (Stage 8.3-J, Option A from Stage 8.3-I): the
same caller-supplied id means the same logical event. When a
record carries that id for this monitoring session and the row
already exists, the service returns the existing row and adds
no second row. The first write wins; a later payload with the
same id does not change the stored row. An id that belongs to
a different monitoring session is rejected. When no id is
given, the service generates one, as before. A supplied id
must be in canonical text form: lowercase, hyphenated, exactly
as str(uuid.UUID(...)) renders it. Any other form is rejected
before any database write. This check and the existing-row
check are not a catch-all: database errors from unrelated
constraints, and a primary-key race with a concurrent writer,
still propagate to the caller at flush.

Note on the live engine today: MonitoringEngine.process_frame()
returns recorded_events as a list of event-type names only
(for example ["NO_FACE_DETECTED"]). It has no description,
timestamp, or face count. So this service does NOT take that
list directly. A later stage must build full records (from the
logger call arguments) before calling this service.

IDs: the service assigns each new event id as text itself
when the caller supplies none. When the caller supplies an
id, the service keeps that exact canonical text and never
generates a fresh one. The models now use Uuid(as_uuid=False)
with a text default (Stage 8.3-G2), matching this service, so
supplied text ids store as native PostgreSQL UUIDs and read
back as strings. The monitoring session id is accepted as a
uuid.UUID or as text, and is stored as canonical text.
"""

import math
import uuid
from datetime import datetime, timezone

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from api.models.monitoring_event import MonitoringEvent
from api.models.monitoring_session import MonitoringSession
from api.models.supervisor_review import SupervisorReview


class MonitoringSessionNotFoundError(ValueError):
    """Raised when no monitoring session matches the given id."""


def _valid_session_id(value):
    """Return the canonical text form of a session id, or raise."""
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, str) and value.strip():
        try:
            return str(uuid.UUID(value.strip()))
        except ValueError:
            raise ValueError(
                "monitoring_session_id must be a valid UUID"
            ) from None
    raise ValueError(
        "monitoring_session_id must be a valid UUID"
    )


def _valid_event_id(value):
    """Return a supplied event id in canonical text form.

    A uuid.UUID object converts to its canonical text. A text
    value must already be canonical: str(uuid.UUID(value))
    must equal the value exactly. Uppercase text, text
    without hyphens, braced text, and padded text are all
    rejected, not normalized. Anything else raises ValueError.
    """
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, str):
        try:
            parsed = uuid.UUID(value)
        except ValueError:
            raise ValueError(
                "id must be a valid canonical UUID string"
            ) from None
        if str(parsed) != value:
            raise ValueError(
                "id must be a valid canonical UUID string"
            )
        return value
    raise ValueError(
        "id must be a valid canonical UUID string"
    )


def _record_event_id(record):
    """Return the event id for one record.

    A supplied "id" wins. The alias "event_id" is accepted
    when "id" is absent. If both are present they must name
    the same event. When neither is present, the service
    generates a fresh id, as it did before Stage 8.3-J.
    """
    has_id = "id" in record
    has_alias = "event_id" in record
    if has_id and has_alias:
        primary = _valid_event_id(record["id"])
        alias = _valid_event_id(record["event_id"])
        if primary != alias:
            raise ValueError(
                "id and event_id must match when both are given"
            )
        return primary
    if has_id:
        return _valid_event_id(record["id"])
    if has_alias:
        return _valid_event_id(record["event_id"])
    return str(uuid.uuid4())


def _required_text(record, field):
    """Return a required non-empty text field, or raise ValueError."""
    value = record.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            f"{field} is required and must be non-empty text"
        )
    return value


def _optional_confidence(value):
    """Return confidence as float or None, or raise ValueError."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(
            "confidence must be a number between 0 and 1, or None"
        )
    number = float(value)
    if not math.isfinite(number) or not 0.0 <= number <= 1.0:
        raise ValueError(
            "confidence must be a number between 0 and 1, or None"
        )
    return number


def _optional_face_count(value):
    """Return face_count as int or None, or raise ValueError."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(
            "face_count must be a whole number of zero or more, or None"
        )
    if value < 0:
        raise ValueError(
            "face_count must be a whole number of zero or more, or None"
        )
    return value


def _occurred_at(value):
    """Return a timezone-aware UTC datetime, or raise ValueError.

    None means "now" (the service supplies the time). A given
    value must already be timezone-aware UTC; the service does
    not guess a zone for naive datetimes.
    """
    if value is None:
        return datetime.now(timezone.utc)
    if not isinstance(value, datetime):
        raise ValueError(
            "occurred_at must be a timezone-aware UTC datetime, or None"
        )
    offset = value.utcoffset()
    if value.tzinfo is None or offset is None:
        raise ValueError(
            "occurred_at must be timezone-aware UTC; "
            "a naive datetime has no known zone"
        )
    if offset.total_seconds() != 0:
        raise ValueError(
            "occurred_at must be UTC (zero offset)"
        )
    return value.astimezone(timezone.utc)


class MonitoringEventService:
    """Persist MonitoringEvent rows through a caller's session.

    The service never commits, never rolls back, and never closes
    the session. The caller owns commit, rollback, and cleanup.
    """

    def create_events(self, session, monitoring_session_id, records):
        """Create events for one monitoring session. Return rows.

        Args:
            session: an existing SQLAlchemy Session owned by
                the caller.
            monitoring_session_id: a uuid.UUID or its text form.
                The monitoring session must already exist.
            records: one record dict, or a list of record dicts.
                See the module docstring for the record contract.
                A record each may carry a caller-generated "id"
                (canonical UUID text); the same id for this
                session returns the existing row, with no new
                row written.

        Returns:
            The flushed MonitoringEvent objects, in input order.
            A repeated id returns the already-stored object, so
            one id appears once per stored row. The caller
            commits when ready.

        Raises:
            ValueError: a record, id, confidence, face_count,
                occurred_at, or session id is invalid, or an
                id belongs to a different monitoring session.
            MonitoringSessionNotFoundError: the monitoring
                session does not exist.
            sqlalchemy.exc.SQLAlchemyError: a database
                constraint fails at flush, including an
                unrelated constraint or a concurrent primary-
                key conflict. The caller rolls back.
        """
        if not isinstance(session, Session):
            raise TypeError(
                "session must be a SQLAlchemy Session"
            )

        session_id = _valid_session_id(monitoring_session_id)

        if isinstance(records, dict):
            record_list = [records]
        elif isinstance(records, (list, tuple)):
            record_list = list(records)
        else:
            raise TypeError(
                "records must be a record dict or a list of record dicts"
            )

        if not record_list:
            raise ValueError("at least one event record is required")

        # Validate every record before any database write, so a
        # bad record cannot leave a partial batch pending. Once
        # validation passes, the session existence check runs.
        validated = []
        for index, record in enumerate(record_list):
            if not isinstance(record, dict):
                raise ValueError(
                    f"event record {index} must be a dict"
                )
            validated.append({
                "id": _record_event_id(record),
                "event_type": _required_text(record, "event_type"),
                "description": _required_text(record, "description"),
                "confidence": _optional_confidence(
                    record.get("confidence")),
                "face_count": _optional_face_count(
                    record.get("face_count")),
                "occurred_at": _occurred_at(record.get("occurred_at")),
            })

        # The session must exist. This check is explicit so the
        # caller gets a clear error, not a bare FK failure. The
        # database foreign key still protects every direct write.
        line = session.get(MonitoringSession, session_id)
        if line is None:
            raise MonitoringSessionNotFoundError(
                f"monitoring session {session_id} does not exist"
            )

        # Caller-supplied identity check, before any insert
        # below: an id that already has a row for this session
        # names that same logical event, so the service returns
        # the stored row instead of writing a second one. An
        # id owned by a different session is rejected here,
        # before writes. This is an existence check, not error
        # handling: nothing is caught, so unrelated database
        # errors still propagate.
        existing_by_id = {}
        for values in validated:
            event_id = values["id"]
            if event_id in existing_by_id:
                continue
            existing = session.get(MonitoringEvent, event_id)
            if existing is None:
                continue
            if existing.monitoring_session_id != session_id:
                raise ValueError(
                    "id already exists for a different "
                    "monitoring session"
                )
            existing_by_id[event_id] = existing

        events = []
        by_id = {}
        for values in validated:
            event_id = values["id"]
            if event_id in by_id:
                # Same logical event again in this batch: the
                # first row stands. Add no second row.
                events.append(by_id[event_id])
                continue
            if event_id in existing_by_id:
                by_id[event_id] = existing_by_id[event_id]
                events.append(existing_by_id[event_id])
                continue
            event = MonitoringEvent(
                id=event_id,
                monitoring_session_id=session_id,
                event_type=values["event_type"],
                description=values["description"],
                confidence=values["confidence"],
                face_count=values["face_count"],
                occurred_at=values["occurred_at"],
            )
            session.add(event)
            by_id[event_id] = event
            events.append(event)

        # Flush now so unique, check, and foreign-key errors
        # surface here. Flush is not commit: the caller still
        # owns the transaction and may roll back.
        session.flush()

        return events

    def list_events(
        self,
        session: Session,
        monitoring_session_id,
        *,
        limit: int = 50,
        offset: int = 0,
        event_type: str | None = None,
        review_status: str | None = None,
        prioritize_unreviewed: bool = False,
    ) -> tuple[list[MonitoringEvent], int]:
        """Return paginated events for one monitoring session.

        Read-only. No commits. Stable ordering by occurred_at, then id.

        ``review_status`` optionally filters to ``unreviewed`` or
        ``reviewed`` events for this monitoring session. A review is
        any supervisor review that names the event. With
        ``prioritize_unreviewed`` the events without a review are
        listed first, keeping occurred_at order inside each group. The
        default ordering and result set are unchanged.
        """
        session_id = _valid_session_id(monitoring_session_id)
        if review_status not in (None, "unreviewed", "reviewed"):
            raise ValueError(
                "review_status must be unreviewed or reviewed"
            )

        reviewed_event_ids = select(
            SupervisorReview.monitoring_event_id
        ).where(
            SupervisorReview.monitoring_session_id == session_id,
            SupervisorReview.monitoring_event_id.is_not(None),
        )

        base = select(MonitoringEvent).where(
            MonitoringEvent.monitoring_session_id == session_id
        )
        count_base = select(func.count()).select_from(
            MonitoringEvent
        ).where(
            MonitoringEvent.monitoring_session_id == session_id
        )
        if event_type is not None:
            base = base.where(
                MonitoringEvent.event_type == event_type
            )
            count_base = count_base.where(
                MonitoringEvent.event_type == event_type
            )
        if review_status == "unreviewed":
            reviewed_condition = MonitoringEvent.id.in_(
                reviewed_event_ids
            )
            base = base.where(~reviewed_condition)
            count_base = count_base.where(~reviewed_condition)
        elif review_status == "reviewed":
            reviewed_condition = MonitoringEvent.id.in_(
                reviewed_event_ids
            )
            base = base.where(reviewed_condition)
            count_base = count_base.where(reviewed_condition)

        total = int(session.scalar(count_base) or 0)
        ordering = []
        if prioritize_unreviewed:
            reviewed_condition = MonitoringEvent.id.in_(
                reviewed_event_ids
            )
            ordering.append(
                case((reviewed_condition, 1), else_=0).asc()
            )
        ordering.extend(
            [
                MonitoringEvent.occurred_at.asc(),
                MonitoringEvent.id.asc(),
            ]
        )
        statement = (
            base.order_by(*ordering)
            .offset(offset)
            .limit(limit)
        )
        return list(session.scalars(statement).all()), total
