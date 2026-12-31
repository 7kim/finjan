"""Remember which signed-in phones are computers with an AI on them (#247)."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0045"
down_revision: str | None = "0044"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add ``ai``. Links from before stay listed as phones."""
    op.add_column("phones", sa.Column("ai", sa.String(length=16), nullable=True))


def downgrade() -> None:
    """Drop it."""
    op.drop_column("phones", "ai")
