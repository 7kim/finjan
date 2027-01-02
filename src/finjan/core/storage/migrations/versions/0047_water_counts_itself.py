"""Keep the low-water switch's last reading, and what a brew that ended early poured (#252)."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0047"
down_revision: str | None = "0046"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """An amount someone typed stays, until the first refill is seen."""
    with op.batch_alter_table("tank") as tank:
        tank.add_column(sa.Column("low", sa.Boolean(), nullable=True))
        tank.alter_column("ml", existing_type=sa.Float(), nullable=True)
        tank.alter_column("at", existing_type=sa.DateTime(timezone=True), nullable=True)
    op.add_column("brews", sa.Column("poured_ml", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("brews", "poured_ml")
    op.execute("DELETE FROM tank WHERE ml IS NULL OR at IS NULL")
    with op.batch_alter_table("tank") as tank:
        tank.alter_column("at", existing_type=sa.DateTime(timezone=True), nullable=False)
        tank.alter_column("ml", existing_type=sa.Float(), nullable=False)
        tank.drop_column("low")
