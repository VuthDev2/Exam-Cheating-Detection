"""Final exam result and publication records."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from api.models.base import (
    Base, created_at_column, updated_at_column, uuid_fk, uuid_pk
)


class ExamResult(Base):
    __tablename__ = "exam_results"
    __table_args__ = (
        UniqueConstraint(
            "attempt_id", name="uq_exam_results_attempt"
        ),
        # SQLite and PostgreSQL both accept this JSON type alias.
    )

    id: Mapped[str] = uuid_pk()
    attempt_id: Mapped[str] = uuid_fk(
        "exam_attempts.id", nullable=False, ondelete="CASCADE",
        unique=True)
    status: Mapped[str] = mapped_column(String, nullable=False)
    awarded_marks: Mapped[int] = mapped_column(Integer, nullable=False)
    max_marks: Mapped[int] = mapped_column(Integer, nullable=False)
    percentage: Mapped[float] = mapped_column(
        Numeric(6, 2), nullable=False)
    needs_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False)
    snapshot: Mapped[dict | None] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    finalized_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False)
    finalized_by: Mapped[str | None] = uuid_fk(
        "users.id", nullable=True, ondelete="SET NULL")
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True)
    published_by: Mapped[str | None] = uuid_fk(
        "users.id", nullable=True, ondelete="SET NULL")

    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()

    attempt = relationship("ExamAttempt")
    finalizer = relationship("User", foreign_keys=[finalized_by])
    publisher = relationship("User", foreign_keys=[published_by])
    publications = relationship(
        "ExamResultPublication", back_populates="result",
        cascade="all, delete-orphan")


class ExamResultPublication(Base):
    __tablename__ = "exam_result_publications"

    id: Mapped[str] = uuid_pk()
    result_id: Mapped[str] = uuid_fk(
        "exam_results.id", nullable=False, ondelete="CASCADE")
    published_by: Mapped[str | None] = uuid_fk(
        "users.id", nullable=True, ondelete="SET NULL")
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False)

    created_at: Mapped[datetime] = created_at_column()

    result = relationship("ExamResult", back_populates="publications")
    publisher = relationship("User")