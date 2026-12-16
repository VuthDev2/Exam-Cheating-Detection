"""Structured monitoring event record (Stage 8.3-K).

One record describes one accepted monitoring event: the same
event type, description, confidence, and face count that the
engine passes to the CSV EventLogger, plus a canonical UUID
identity and a UTC occurrence time.

This module has no database knowledge. A record proves only
that the engine accepted an event and the CSV logger wrote it.
It does not prove database persistence. A later stage delivers
records to the persistence service.

Sink interface: a sink is any object with an ``emit(record)``
method. ``emit`` returns only after the receiver accepts the
handoff, and raises on failure. Successful delivery to a sink
means "handed off", never "committed to a database".
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import NamedTuple


@dataclass(frozen=True)
class StructuredEventRecord:
    """One accepted monitoring event, ready for handoff.

    Frozen: a retry of the same record carries the same ``id``
    and the same ``occurred_at``. Fields match the Stage 8.3-J
    persistence service contract exactly (see ``to_dict``).
    """

    id: str
    event_type: str
    description: str
    confidence: float | None
    face_count: int | None
    occurred_at: datetime

    def __post_init__(self):
        if not isinstance(self.id, str) or str(uuid.UUID(self.id)) != self.id:
            raise ValueError("id must be a canonical UUID string")
        if (
            self.occurred_at.tzinfo is None
            or self.occurred_at.utcoffset() is None
            or self.occurred_at.utcoffset().total_seconds() != 0
        ):
            raise ValueError("occurred_at must be timezone-aware UTC")

    def to_dict(self):
        """Return a dict in the persistence service record format.

        ``occurred_at`` stays an aware UTC datetime. The service
        in Stage 8.3-J accepts this dict unchanged, including
        the caller-supplied canonical ``id``.
        """
        return {
            "id": self.id,
            "event_type": self.event_type,
            "description": self.description,
            "confidence": self.confidence,
            "face_count": self.face_count,
            "occurred_at": self.occurred_at.astimezone(timezone.utc),
        }


class SinkFailure(NamedTuple):
    """One failed structured handoff, retained by the engine.

    ``error_description`` holds only the exception type name and
    message as text. It never holds the exception object or its
    traceback, so retained failures do not keep call frames alive.
    ``record`` is the original frozen record; its ``id`` is the
    acknowledgement key.
    """

    record: StructuredEventRecord
    error_description: str
