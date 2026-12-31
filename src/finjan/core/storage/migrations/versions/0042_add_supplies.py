"""Add the supplies: paper filters, grinder tablets and descaler (#169)."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0042"
down_revision: str | None = "0041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create ``supplies`` with its three items, none of them counted yet."""
    table = op.create_table(
        "supplies",
        sa.Column("item", sa.String(length=32), nullable=False),
        sa.Column("count", sa.Integer(), nullable=True),
        sa.Column("low_level", sa.Integer(), nullable=False),
        sa.Column("listed", sa.Boolean(), nullable=True),
        sa.CheckConstraint("count >= 0", name="ck_supplies_count"),
        sa.PrimaryKeyConstraint("item"),
    )
    op.bulk_insert(
        table,
        [
            {"item": "paper_filters", "low_level": 10},
            {"item": "grinder_tablets", "low_level": 1},
            {"item": "descaler", "low_level": 1},
        ],
    )


def downgrade() -> None:
    """Drop it, with the counts."""
    op.drop_table("supplies")
