"""Add how dark a bag's beans were roasted (#94)."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0040"
down_revision: str | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Every bag starts with no roast, as nobody has said."""
    op.add_column("bean_bags", sa.Column("roast", sa.String(length=16), nullable=True))


def downgrade() -> None:
    op.drop_column("bean_bags", "roast")
