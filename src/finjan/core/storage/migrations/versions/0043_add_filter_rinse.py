"""Give each profile a filter rinse, off until they turn it on (#160)."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0043"
down_revision: str | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the water for it. None: no rinse."""
    op.add_column("profiles", sa.Column("rinse_ml", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("profiles", "rinse_ml")
