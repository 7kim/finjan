"""Add dial-in mode: three test cups of a bean (#93)."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0039"
down_revision: str | None = "0038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create ``dial_ins``, empty."""
    op.create_table(
        "dial_ins",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("profile", sa.String(length=32), nullable=False),
        sa.Column("bag_id", sa.Integer(), nullable=False),
        sa.Column("account_recipe_id", sa.String(length=64), nullable=False),
        sa.Column("dose_g", sa.Float(), nullable=False),
        sa.Column("ratio", sa.Float(), nullable=False),
        sa.Column("grinds", sa.JSON(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("open", sa.Boolean(), nullable=False),
        sa.Column("made_recipe_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["profile"], ["profiles.id"]),
        sa.ForeignKeyConstraint(["bag_id"], ["bean_bags.id"]),
        sa.ForeignKeyConstraint(["made_recipe_id"], ["made_recipes.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_dial_ins_profile", "dial_ins", ["profile"])


def downgrade() -> None:
    op.drop_table("dial_ins")
