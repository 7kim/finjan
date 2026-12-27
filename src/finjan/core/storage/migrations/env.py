"""Alembic environment for the Finjan database.

Run from code with ``finjan.core.storage.migrate``. For the Alembic command
line (for example ``uv run alembic revision --autogenerate -m "..."``), the
repo's ``alembic.ini`` points here and the database path comes from
``FINJAN_DATABASE_PATH`` or the default.
"""

from alembic import context
from sqlalchemy import Engine

from finjan.core.storage.database import Base, create_db_engine

target_metadata = Base.metadata


def _engine() -> Engine:
    engine = context.config.attributes.get("engine")
    if isinstance(engine, Engine):
        return engine
    return create_db_engine()


def run_migrations() -> None:
    """Run migrations against a live connection.

    ``render_as_batch`` lets Alembic change SQLite tables, which cannot alter
    most columns in place.
    """
    with _engine().connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    msg = "Offline migrations are not used; run them against the database file."
    raise SystemExit(msg)
run_migrations()
