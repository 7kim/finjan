"""Write recipes made in Finjan to the maker's xBloom account (#44, FR-13).

Each recipe made in Finjan gets a count of its saves, its id in the maker's
account and which save is there: the newest, or an older one, with the reason
the last try failed. A recipe made before this counts as saved once and not
yet written, so the next sync writes it. Each sync run gets how many it wrote and how many failed.

It follows 0026, the recipe versions (#43), the newest migration on main when
this merged.

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the xBloom columns to ``made_recipes`` and the write counts to ``recipe_sync_runs``."""
    with op.batch_alter_table("made_recipes") as table:
        table.add_column(sa.Column("xbloom_recipe_id", sa.String(length=64), nullable=True))
        table.add_column(sa.Column("saves", sa.Integer(), nullable=False, server_default="1"))
        table.add_column(sa.Column("xbloom_written_save", sa.Integer(), nullable=True))
        table.add_column(sa.Column("xbloom_written_at", sa.DateTime(timezone=True), nullable=True))
        table.add_column(sa.Column("xbloom_write_error", sa.Text(), nullable=True))
        table.add_column(
            sa.Column("xbloom_write_failed_at", sa.DateTime(timezone=True), nullable=True)
        )
    with op.batch_alter_table("recipe_sync_runs") as table:
        table.add_column(sa.Column("written", sa.Integer(), nullable=False, server_default="0"))
        table.add_column(
            sa.Column("write_failed", sa.Integer(), nullable=False, server_default="0")
        )


def downgrade() -> None:
    """Drop the columns. The recipes stay in Finjan, but which xBloom recipe each is, is lost."""
    with op.batch_alter_table("recipe_sync_runs") as table:
        table.drop_column("write_failed")
        table.drop_column("written")
    # SQLite's own DROP COLUMN, not a rebuild of the table: made_recipe_versions
    # (0026, #43) refers to made_recipes, so SQLite refuses to drop and rebuild it.
    # These columns have no index or constraint, so dropping them in place works.
    for column in (
        "xbloom_write_failed_at",
        "xbloom_write_error",
        "xbloom_written_at",
        "xbloom_written_save",
        "saves",
        "xbloom_recipe_id",
    ):
        op.execute(f"ALTER TABLE made_recipes DROP COLUMN {column}")
