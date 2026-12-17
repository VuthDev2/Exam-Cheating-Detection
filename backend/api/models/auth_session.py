"""Authentication session records for JWT revocation.

Each issued access token carries one session id as its ``jti``.
A token is valid only while the matching session row exists,
is not revoked, and has not expired. Revoking the row
invalidates the token across every worker.
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from api.models.base import Base, created_at_column, uuid_fk, uuid_pk


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    __table_args__ = (
        Index("ix_auth_sessions_user_id", "user_id"),
        Index("ix_auth_sessions_expires_at", "expires_at"),
    )

    id: Mapped[str] = uuid_pk()
    user_id: Mapped[str] = uuid_fk("users.id", nullable=False)
    created_at: Mapped[datetime] = created_at_column()
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True)