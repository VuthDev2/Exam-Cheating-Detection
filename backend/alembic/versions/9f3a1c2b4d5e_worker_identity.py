"""worker identity and generation

Revision ID: 9f3a1c2b4d5e
Revises: 8e6957814351
Create Date: 2026-12-16
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "9f3a1c2b4d5e"
down_revision = "8e6957814351"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "monitoring_sessions",
        sa.Column(
            "worker_instance_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
    )
    op.add_column(
        "monitoring_sessions",
        sa.Column(
            "worker_generation",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )


def downgrade() -> None:
    op.drop_column("monitoring_sessions", "worker_generation")
    op.drop_column("monitoring_sessions", "worker_instance_id")
