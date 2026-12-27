"""User model: students, supervisors, administrators."""

from datetime import datetime

from sqlalchemy import CheckConstraint, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.models.base import Base, created_at_column, updated_at_column, uuid_pk


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('student', 'supervisor', 'administrator')",
            name="ck_users_role",
        ),
        CheckConstraint(
            "status IN ('active', 'disabled')",
            name="ck_users_status",
        ),
    )

    id: Mapped[str] = uuid_pk()
    email: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    full_name: Mapped[str] = mapped_column(String, nullable=False)
    # Hash only. Passwords are never stored in plain text.
    password_hash: Mapped[str] = mapped_column(String, nullable=False)
    role: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(
        String, nullable=False, default="active")

    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()

    # Relationships (owned side is the FK holder).
    exams_created = relationship("Exam", back_populates="creator")
    participations = relationship(
        "Participant", back_populates="student")
    reviews = relationship("SupervisorReview", back_populates="reviewer")
    session_assignments = relationship(
        "ExamSessionSupervisor",
        foreign_keys="ExamSessionSupervisor.supervisor_id",
        back_populates="supervisor",
    )
