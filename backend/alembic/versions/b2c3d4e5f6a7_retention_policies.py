"""retention policies

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-12-20
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b2c3d4e5f6a7"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "retention_policies",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("record_category", sa.String(), nullable=False),
        sa.Column("retention_duration_days", sa.Integer(), nullable=True),
        sa.Column("policy_version", sa.String(), nullable=False),
        sa.Column(
            "approval_status", sa.String(), nullable=False,
            server_default="draft",
        ),
        sa.Column("effective_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approving_authority", sa.String(), nullable=True),
        sa.Column(
            "legal_hold_supported", sa.Boolean(), nullable=False,
            server_default=sa.false(),
        ),
        sa.Column(
            "active", sa.Boolean(), nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "record_category", "policy_version",
            name="uq_retention_policies_category_version",
        ),
    )
    op.create_index(
        "ix_retention_policies_category",
        "retention_policies",
        ["record_category"],
        unique=False,
    )
    op.create_index(
        "uq_retention_policies_one_active",
        "retention_policies",
        ["record_category"],
        unique=True,
        postgresql_where=sa.text("active IS TRUE"),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_retention_policies_category",
        table_name="retention_policies",
    )
    op.drop_table("retention_policies")
"""