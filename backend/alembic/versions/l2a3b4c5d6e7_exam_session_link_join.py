"""Add allow_link_join and join_code to exam_sessions."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "l2a3b4c5d6e7"
down_revision: Union[str, Sequence[str], None] = "k1f2g3h4i5j6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "exam_sessions",
        sa.Column(
            "allow_link_join",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "exam_sessions",
        sa.Column("join_code", sa.String(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("exam_sessions", "join_code")
    op.drop_column("exam_sessions", "allow_link_join")
