"""Login attempt records for authentication abuse protection."""

from datetime import datetime

from sqlalchemy import DateTime, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from api.models.base import Base, created_at_column, uuid_pk


class LoginAttempt(Base):
    __tablename__ = "login_attempts"
    __table_args__ = (
        Index(
            "ix_login_attempts_key_created_at",
            "key",
            "created_at",
        ),
    )

    id: Mapped[str] = uuid_pk()
    key: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = created_at_column()