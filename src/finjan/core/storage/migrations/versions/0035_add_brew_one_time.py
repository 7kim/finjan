"""Mark the brews made with a one-time change (#171)."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add ``brews.one_time``. Every brew so far was its recipe as saved.

    In place, not by rebuilding the table: ratings and bean draws point at its rows.
    """
    op.add_column(
        "brews", sa.Column("one_time", sa.Boolean(), nullable=False, server_default=sa.false())
    )


def downgrade() -> None:
    """Drop the column. The settings each brew was sent with stay."""
    op.drop_column("brews", "one_time")
