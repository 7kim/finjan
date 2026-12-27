"""Keep every version of the recipes made in Finjan (#43, FR-16).

One row for each save of a recipe made in Finjan: its number, the recipe as
that save left it, when, by which profile and from which surface, and the
earlier version it restored, if it was a restore. ``made_recipes`` gains
``version``, the number of the newest one, which is what it holds.

A recipe made before this migration gets one version, number 1, from what it
holds now: when it was last saved, by the profile that made it, with the
surface unknown. Its earlier states weren't kept, so they can't come back.

It follows 0019, the recipes made in Finjan (#42), the newest migration on its
base when this was written. Numbers 0020 to 0025 were left to other tickets.

Revision ID: 0026
Revises: 0019
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create ``made_recipe_versions`` and give each recipe already made its version 1."""
    # The column first: SQLite rebuilds the table to add it, which it can't do
    # once another table refers to it.
    with op.batch_alter_table("made_recipes") as batch:
        batch.add_column(sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
    op.create_table(
        "made_recipe_versions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("recipe_id", sa.Integer(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("recipe", sa.JSON(), nullable=False),
        sa.Column("saved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("saved_by", sa.String(length=32), nullable=False),
        sa.Column("surface", sa.String(length=16), nullable=True),
        sa.Column("ai", sa.String(length=16), nullable=True),
        sa.Column("restored_from", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["recipe_id"], ["made_recipes.id"]),
        sa.ForeignKeyConstraint(["saved_by"], ["profiles.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("recipe_id", "number"),
    )
    op.create_index("ix_made_recipe_versions_recipe_id", "made_recipe_versions", ["recipe_id"])
    op.execute(
        "INSERT INTO made_recipe_versions (recipe_id, number, name, recipe, saved_at, saved_by) "
        "SELECT id, 1, name, recipe, changed_at, profile FROM made_recipes"
    )


def downgrade() -> None:
    """Drop every version. Each recipe keeps only its newest settings, as before."""
    op.drop_index("ix_made_recipe_versions_recipe_id", table_name="made_recipe_versions")
    op.drop_table("made_recipe_versions")
    with op.batch_alter_table("made_recipes") as batch:
        batch.drop_column("version")
