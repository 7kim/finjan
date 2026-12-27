"""Add cup ratings (#55, FR-29).

One row for each rated cup: the brew it came from, that brew's profile and
recipe, the score from 1 to 5, and when it was given. A second score for the
same brew replaces the first, so ``brew_id`` is unique.

It follows 0014, the restore test's runs (#49), the newest migration on main when
this branch was cut. Numbers 0015 to 0019 are left for other tickets' open work;
if one of them merges first, this migration's ``down_revision`` moves to it, so
the migrations stay one line.

Revision ID: 0020
Revises: 0014
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create ``cup_ratings``."""
    op.create_table(
        "cup_ratings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("brew_id", sa.Integer(), nullable=False),
        sa.Column("profile", sa.String(length=32), nullable=False),
        sa.Column("account_recipe_id", sa.String(length=64), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("rated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["brew_id"], ["brews.id"]),
        sa.ForeignKeyConstraint(["profile"], ["profiles.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("brew_id"),
    )
    op.create_index("ix_cup_ratings_profile", "cup_ratings", ["profile"])


def downgrade() -> None:
    """Drop ``cup_ratings``. Every rating is lost."""
    op.drop_index("ix_cup_ratings_profile", table_name="cup_ratings")
    op.drop_table("cup_ratings")
