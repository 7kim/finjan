"""Add the guest menu (#38, FR-06).

One row for each recipe Hakim put on the guest menu: whose synced recipe it is,
its id in that xBloom account, and when it was added. The menu starts empty, so
the Pi shows no Guest button until Hakim picks a recipe.

It follows 0026, the recipe versions (#43), the newest migration on main
when this was written. If another migration merges first, this one's
``down_revision`` moves to it, so the history stays one line.

Revision ID: 0024
Revises: 0026
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create ``guest_menu``."""
    op.create_table(
        "guest_menu",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("recipe_profile", sa.String(length=32), nullable=False),
        sa.Column("account_recipe_id", sa.String(length=64), nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["recipe_profile"], ["profiles.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("recipe_profile", "account_recipe_id"),
    )


def downgrade() -> None:
    """Drop ``guest_menu``."""
    op.drop_table("guest_menu")
