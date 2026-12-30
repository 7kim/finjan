"""Add the household's waters, and the one each brew used (#54, FR-26)."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create ``waters`` and ``brew_waters``. Brews already in history have no water."""
    op.create_table(
        "waters",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("in_use", sa.Boolean(), nullable=False),
        sa.Column("removed", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "brew_waters",
        sa.Column("brew_id", sa.Integer(), nullable=False),
        sa.Column("water_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["brew_id"], ["brews.id"]),
        sa.ForeignKeyConstraint(["water_id"], ["waters.id"]),
        sa.PrimaryKeyConstraint("brew_id"),
    )
    op.create_index("ix_brew_waters_water_id", "brew_waters", ["water_id"])


def downgrade() -> None:
    """Drop both. The brews stay."""
    op.drop_table("brew_waters")
    op.drop_table("waters")
