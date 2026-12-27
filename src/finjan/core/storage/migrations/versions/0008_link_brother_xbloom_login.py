"""Link the brother's profile to his own xBloom login, and tie the sync to profiles (#41).

- The brother's profile names ``[xbloom.brother]`` in the Pi-only secrets file
  as its login. Only the name is here; the login stays in the secrets file.
- One login can be linked to one profile only.
- The recipe sync's tables and the brew request keys name their profile with a
  foreign key to ``profiles``, as decision 0017 said would come with #41.

Numbered 0008 so it doesn't clash with the migrations of the tickets running
alongside it (#16, #27). It revises 0005, the newest on main when it was
written; whichever of these merges later moves its ``down_revision`` to the
migration before it, so the migrations stay one line.

Revision ID: 0008
Revises: 0005
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BROTHER = "brother"
BROTHERS_LOGIN = "brother"
"""The name of the brother's ``[xbloom.<name>]`` table in the secrets file."""

_TIED_TO_PROFILES = ("synced_recipes", "recipe_sync_runs", "brew_request_keys")

profiles = sa.table(
    "profiles",
    sa.column("id", sa.String),
    sa.column("xbloom_login", sa.String),
)


def _fk_name(table: str) -> str:
    return f"fk_{table}_profile_profiles"


def upgrade() -> None:
    """Link the brother's login, make each login unique, and tie the sync tables to profiles."""
    op.execute(
        profiles.update()
        .where(profiles.c.id == BROTHER, profiles.c.xbloom_login.is_(None))
        .values(xbloom_login=BROTHERS_LOGIN)
    )
    # A unique index, not a rebuilt table: other tables point at profiles.
    op.create_index("ix_profiles_xbloom_login", "profiles", ["xbloom_login"], unique=True)
    # Every row so far is Hakim's (stage 1 synced and brewed as him only), so each
    # has a profile to point at.
    for table in _TIED_TO_PROFILES:
        with op.batch_alter_table(table) as batch:
            batch.create_foreign_key(_fk_name(table), "profiles", ["profile"], ["id"])


def downgrade() -> None:
    """Untie the sync tables, drop the unique login, and unlink the brother's login."""
    for table in reversed(_TIED_TO_PROFILES):
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(_fk_name(table), type_="foreignkey")
    op.drop_index("ix_profiles_xbloom_login", table_name="profiles")
    op.execute(
        profiles.update()
        .where(profiles.c.id == BROTHER, profiles.c.xbloom_login == BROTHERS_LOGIN)
        .values(xbloom_login=None)
    )
