"""monitoring data access audit

Revision ID: a1b2c3d4e5f6
Revises: f421monitoringnoticeack
Create Date: 2026-12-20
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a1b2c3d4e5f6"
down_revision = "f421monitoringnoticeack"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "monitoring_data_access_audits",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("actor_role", sa.String(), nullable=True),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("target_resource_type", sa.String(), nullable=False),
        sa.Column("target_resource_id", sa.String(), nullable=False),
        sa.Column("outcome", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(
            ["actor_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_monitoring_data_access_audits_actor",
        "monitoring_data_access_audits",
        ["actor_user_id"],
        unique=False,
    )
    op.create_index(
        "ix_monitoring_data_access_audits_target",
        "monitoring_data_access_audits",
        ["target_resource_type", "target_resource_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_monitoring_data_access_audits_target",
        table_name="monitoring_data_access_audits",
    )
    op.drop_index(
        "ix_monitoring_data_access_audits_actor",
        table_name="monitoring_data_access_audits",
    )
    op.drop_table("monitoring_data_access_audits")
"""