"""Mark a bag as decaf, and give each profile a caffeine cut-off hour (#78, FR-31)."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0036"
down_revision: str | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """No bag is decaf and nobody has a cut-off until a person says so."""
    op.add_column(
        "bean_bags", sa.Column("decaf", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.add_column("profiles", sa.Column("caffeine_cut_off_hour", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("profiles", "caffeine_cut_off_hour")
    op.drop_column("bean_bags", "decaf")
