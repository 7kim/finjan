"""Give each bag of beans an optional resting range, in days after roast (#52, FR-24)."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the range's two ends. Bags already typed in have none."""
    op.add_column("bean_bags", sa.Column("rest_from_days", sa.Integer(), nullable=True))
    op.add_column("bean_bags", sa.Column("rest_to_days", sa.Integer(), nullable=True))


def downgrade() -> None:
    """Drop the ranges. The bags and their grams stay."""
    op.drop_column("bean_bags", "rest_to_days")
    op.drop_column("bean_bags", "rest_from_days")
