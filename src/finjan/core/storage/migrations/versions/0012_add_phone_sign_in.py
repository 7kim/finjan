"""Add phone sign-in (#30, Q-12, FR-49).

Two tables: the phones signed in to a profile, and the one-time codes made on
the Pi that sign a phone in. Both keep hashes only, never a code or a phone's
secret.

It follows 0009, the activity log (#27), the newest migration on this branch's
base. Numbers 0010 and 0011 are left for other tickets' open work; if one of
them merges first, this migration's ``down_revision`` moves to it, so the
migrations stay one line.

Revision ID: 0012
Revises: 0009
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create ``phones`` and ``phone_sign_in_codes``."""
    op.create_table(
        "phones",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("profile", sa.String(length=32), nullable=False),
        sa.Column("secret_hash", sa.String(length=64), nullable=False),
        sa.Column("signed_in_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["profile"], ["profiles.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("secret_hash"),
    )
    op.create_index("ix_phones_profile", "phones", ["profile"])
    op.create_table(
        "phone_sign_in_codes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("profile", sa.String(length=32), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("made_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("wrong_tries", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["profile"], ["profiles.id"]),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    """Drop both tables. Every phone is signed out."""
    op.drop_table("phone_sign_in_codes")
    op.drop_index("ix_phones_profile", table_name="phones")
    op.drop_table("phones")
