"""Add what the Pi's screensaver shows, and a bag's variety and process."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0046"
down_revision: str | None = "0045"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Nobody has chosen yet, and no bag has a variety or process."""
    op.create_table(
        "screensaver",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.add_column("bean_bags", sa.Column("variety", sa.String(length=200), nullable=True))
    op.add_column("bean_bags", sa.Column("process", sa.String(length=200), nullable=True))


def downgrade() -> None:
    op.drop_column("bean_bags", "process")
    op.drop_column("bean_bags", "variety")
    op.drop_table("screensaver")
