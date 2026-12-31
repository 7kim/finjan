"""Keep what the machine reported during each brew, for its graph (#172)."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0044"
down_revision: str | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create ``brew_traces``. Brews from before have none."""
    op.create_table(
        "brew_traces",
        sa.Column("brew_id", sa.Integer(), nullable=False),
        sa.Column("weights", sa.JSON(), nullable=False),
        sa.Column("pours", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["brew_id"], ["brews.id"]),
        sa.PrimaryKeyConstraint("brew_id"),
    )


def downgrade() -> None:
    """Drop it, with the readings."""
    op.drop_table("brew_traces")
