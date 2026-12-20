"""Configurable retention policy foundation.

Stores policy metadata only. No retention duration defaults are
provided and no deletion is performed by this model.
"""

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import (
    Boolean, DateTime, Index, Integer, String, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from api.models.base import (
    Base, created_at_column, updated_at_column, uuid_fk, uuid_pk
)


class RetentionPolicy(Base):
    __tablename__ = "retention_policies"
    __table_args__ = (
        UniqueConstraint(
            "record_category", "policy_version",
            name="uq_retention_policies_category_version",
        ),
        Index(
            "uq_retention_policies_one_active",
            "record_category",
            unique=True,
            postgresql_where=sa.text("active IS TRUE"),
            sqlite_where=sa.text("active = 1"),
        ),
    )

    id: Mapped[str] = uuid_pk()
    record_category: Mapped[str] = mapped_column(
        String, nullable=False
    )
    retention_duration_days: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    policy_version: Mapped[str] = mapped_column(
        String, nullable=False
    )
    approval_status: Mapped[str] = mapped_column(
        String, nullable=False, default="draft"
    )
    effective_date: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    approving_authority: Mapped[str | None] = mapped_column(
        String, nullable=True
    )
    legal_hold_supported: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    created_by: Mapped[str | None] = uuid_fk(
        "users.id", nullable=True
    )
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()
