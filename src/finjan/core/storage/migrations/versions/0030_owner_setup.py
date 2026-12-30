"""Remember the owner's name choice and where a replacement account's sync starts (#192)."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "profiles", sa.Column("owner_named", sa.Boolean(), nullable=False, server_default="0")
    )
    op.add_column("profiles", sa.Column("xbloom_sync_after_id", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("profiles", "xbloom_sync_after_id")
    op.drop_column("profiles", "owner_named")
