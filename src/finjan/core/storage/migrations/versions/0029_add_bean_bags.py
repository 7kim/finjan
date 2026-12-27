"""Add the shared bean stock (#51, FR-23, FR-25).

Three tables: ``bean_bags`` (one row per bag, with the grams it has left),
``bean_draws`` (the dose each brew took, and from which bag) and
``bean_stock`` (one row: the bag in use and the low level, 50 g to start).

It follows 0027, writing recipes made in Finjan to xBloom (#44), the newest
migration on main when this was written. Other numbers up to 0028 are held by
other open tickets; the reviewer re-points ``down_revision`` at merge if one
lands first.

Revision ID: 0029
Revises: 0027
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0029"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LOW_BELOW_G = 50.0
"""The low level the stock starts with (decision 0043)."""


def upgrade() -> None:
    """Create the bean tables, and the stock's one row with no bag and the 50 g level."""
    op.create_table(
        "bean_bags",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("origin", sa.String(length=200), nullable=True),
        sa.Column("roast_date", sa.Date(), nullable=True),
        sa.Column("weight_g", sa.Float(), nullable=False),
        sa.Column("grams_left", sa.Float(), nullable=False),
        sa.Column("price", sa.Float(), nullable=True),
        sa.Column("added_by", sa.String(length=32), nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["added_by"], ["profiles.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "bean_draws",
        sa.Column("brew_id", sa.Integer(), nullable=False),
        sa.Column("bag_id", sa.Integer(), nullable=False),
        sa.Column("grams", sa.Float(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["brew_id"], ["brews.id"]),
        sa.ForeignKeyConstraint(["bag_id"], ["bean_bags.id"]),
        sa.PrimaryKeyConstraint("brew_id"),
    )
    op.create_index("ix_bean_draws_bag_id", "bean_draws", ["bag_id"])
    stock = op.create_table(
        "bean_stock",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("bag_in_use", sa.Integer(), nullable=True),
        sa.Column("low_below_g", sa.Float(), nullable=False),
        sa.Column("chosen_by", sa.String(length=32), nullable=True),
        sa.ForeignKeyConstraint(["bag_in_use"], ["bean_bags.id"]),
        sa.ForeignKeyConstraint(["chosen_by"], ["profiles.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.bulk_insert(stock, [{"id": 1, "bag_in_use": None, "low_below_g": LOW_BELOW_G}])


def downgrade() -> None:
    """Drop the bean tables. Every bag and every brew's dose are lost."""
    op.drop_table("bean_stock")
    op.drop_index("ix_bean_draws_bag_id", table_name="bean_draws")
    op.drop_table("bean_draws")
    op.drop_table("bean_bags")
