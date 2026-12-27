"""Add the profiles: Hakim, his brother and a guest (#26).

Writes the three profiles, adds each profile's favourites, and ties every brew
in history to its profile.

Revision 0005 is the brew stop reason in PR 121 (#16), still open when this
was written. Whichever of the two merges second sets its ``down_revision`` to
the other, so the migrations stay one line.

Revision ID: 0006
Revises: 0004
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PROFILES = [
    # Hakim's xBloom login is the secrets file's [xbloom.hakim], synced since stage 1.
    # The brother's is added to his profile in stage 2 (#41). The guest has none.
    {
        "id": "hakim",
        "name": "Hakim",
        "role": "owner",
        "position": 0,
        "language": "en",
        "usual_recipe_id": None,
        "xbloom_login": "hakim",
    },
    {
        "id": "brother",
        "name": "Brother",
        "role": "member",
        "position": 1,
        "language": "en",
        "usual_recipe_id": None,
        "xbloom_login": None,
    },
    {
        "id": "guest",
        "name": "Guest",
        "role": "guest",
        "position": 2,
        "language": "en",
        "usual_recipe_id": None,
        "xbloom_login": None,
    },
]


def upgrade() -> None:
    """Create ``profiles`` with the three profiles and ``profile_favourites``,
    and give ``brews.profile`` a foreign key to ``profiles``."""
    profiles = op.create_table(
        "profiles",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("language", sa.String(length=8), nullable=False),
        sa.Column("usual_recipe_id", sa.String(length=64), nullable=True),
        sa.Column("xbloom_login", sa.String(length=32), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.bulk_insert(profiles, PROFILES)
    op.create_table(
        "profile_favourites",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("profile", sa.String(length=32), nullable=False),
        sa.Column("account_recipe_id", sa.String(length=64), nullable=False),
        sa.Column("marked_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["profile"], ["profiles.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("profile", "account_recipe_id"),
    )
    # Every brew so far was Hakim's (stage 1 has one profile), so every row has a
    # profile to point at.
    with op.batch_alter_table("brews") as batch:
        batch.create_foreign_key("fk_brews_profile_profiles", "profiles", ["profile"], ["id"])


def downgrade() -> None:
    """Drop the foreign key, ``profile_favourites`` and ``profiles``."""
    with op.batch_alter_table("brews") as batch:
        batch.drop_constraint("fk_brews_profile_profiles", type_="foreignkey")
    op.drop_table("profile_favourites")
    op.drop_table("profiles")
