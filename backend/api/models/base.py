"""Shared declarative base and column conventions.

Every table uses a UUID primary key and timezone-aware UTC
timestamps. UUID columns use SQLAlchemy's portable Uuid type
with as_uuid=False (Stage 8.3-G2): Python values stay strings,
PostgreSQL storage stays native UUID (matching the initial
migration, which is not rewritten), and SQLite storage stays
compatible for tests. Do not use plain String for UUID columns.
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Uuid
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


def uuid_type():
    """Portable UUID type. String values in, string values out."""
    return Uuid(as_uuid=False)


def uuid_pk():
    return mapped_column(
        uuid_type(), default=lambda: str(uuid.uuid4()),
        primary_key=True)


def uuid_fk(references, **kwargs):
    """Foreign-key column with the same UUID type as the PK."""
    ondelete = kwargs.pop("ondelete", None)
    fk_kwargs = {"ondelete": ondelete} if ondelete is not None else {}
    return mapped_column(
        uuid_type(), ForeignKey(references, **fk_kwargs), **kwargs
    )


def timestamp_column(**kwargs):
    return mapped_column(
        DateTime(timezone=True), default=utcnow, **kwargs)


def created_at_column():
    return timestamp_column(nullable=False)


def updated_at_column():
    return timestamp_column(
        nullable=False, onupdate=utcnow)
