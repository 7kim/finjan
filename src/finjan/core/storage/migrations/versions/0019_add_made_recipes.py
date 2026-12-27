"""Add the recipes made in Finjan (#42, FR-13).

One row for each recipe a person made in Finjan: the profile that made it, its
name, the recipe in Finjan's own shape, and when it was made and last changed.

It follows 0014, the restore test's runs (#49), the newest migration on main when
this merged. Numbers 0015 to 0018 were left to other tickets and are not used.

Revision ID: 0019
Revises: 0014
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create ``made_recipes``, with an index on its profile."""
    op.create_table(
        "made_recipes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("profile", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("recipe", sa.JSON(), nullable=False),
        sa.Column("made_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["profile"], ["profiles.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_made_recipes_profile", "made_recipes", ["profile"])


def downgrade() -> None:
    """Drop ``made_recipes``. Every recipe made in Finjan is lost."""
    op.drop_index("ix_made_recipes_profile", table_name="made_recipes")
    op.drop_table("made_recipes")
