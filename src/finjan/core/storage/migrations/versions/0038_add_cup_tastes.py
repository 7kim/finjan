"""Add how each cup tasted, in up to four scores (#178)."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0038"
down_revision: str | None = "0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create ``cup_tastes``, empty."""
    op.create_table(
        "cup_tastes",
        sa.Column("brew_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("profile", sa.String(length=32), nullable=False),
        sa.Column("sweetness", sa.Integer(), nullable=True),
        sa.Column("acidity", sa.Integer(), nullable=True),
        sa.Column("bitterness", sa.Integer(), nullable=True),
        sa.Column("body", sa.Integer(), nullable=True),
        sa.Column("saved_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["brew_id"], ["brews.id"]),
        sa.ForeignKeyConstraint(["profile"], ["profiles.id"]),
        sa.PrimaryKeyConstraint("brew_id"),
    )
    op.create_index("ix_cup_tastes_profile", "cup_tastes", ["profile"])


def downgrade() -> None:
    op.drop_table("cup_tastes")
