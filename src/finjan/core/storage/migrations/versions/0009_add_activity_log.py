"""Add the activity log (#27, FR-51).

One row for every core action: what was done, when, for which profile, from
which surface and, where an AI was involved, which AI.

It follows 0008, PR 130's link of the brother's xBloom login (#41), so the
migrations stay one line.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create ``activity_log``, with an index on its profile and on its surface."""
    op.create_table(
        "activity_log",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("profile", sa.String(length=32), nullable=False),
        sa.Column("surface", sa.String(length=16), nullable=False),
        sa.Column("ai", sa.String(length=16), nullable=True),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.Column("recipe_id", sa.String(length=64), nullable=True),
        sa.Column("request_id", sa.Integer(), nullable=True),
        sa.Column("brew_id", sa.Integer(), nullable=True),
        sa.Column("detail", sa.String(length=200), nullable=True),
        sa.ForeignKeyConstraint(["brew_id"], ["brews.id"]),
        sa.ForeignKeyConstraint(["profile"], ["profiles.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_activity_log_profile", "activity_log", ["profile"])
    op.create_index("ix_activity_log_surface", "activity_log", ["surface"])


def downgrade() -> None:
    """Drop ``activity_log`` and its indexes."""
    op.drop_index("ix_activity_log_surface", table_name="activity_log")
    op.drop_index("ix_activity_log_profile", table_name="activity_log")
    op.drop_table("activity_log")
