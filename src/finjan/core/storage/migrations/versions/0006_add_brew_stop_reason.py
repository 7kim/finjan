"""Add why Finjan stopped a brew (#16).

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add ``brews.stop_reason``."""
    with op.batch_alter_table("brews") as batch:
        batch.add_column(sa.Column("stop_reason", sa.String(length=32), nullable=True))


def downgrade() -> None:
    """Drop ``brews.stop_reason``."""
    with op.batch_alter_table("brews") as batch:
        batch.drop_column("stop_reason")
