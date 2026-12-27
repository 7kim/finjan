"""Open the local SQLite database and bring it up to date."""

import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, event
from sqlalchemy import create_engine as sa_create_engine
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import ConnectionPoolEntry

DATABASE_PATH_ENV = "FINJAN_DATABASE_PATH"
DATABASE_FILE_NAME = "finjan.sqlite3"
MIGRATIONS_DIR = Path(__file__).parent / "migrations"


class Base(DeclarativeBase):
    """Base class for every table. Later tickets add their models here."""


def default_database_path() -> Path:
    """Where the database lives unless ``FINJAN_DATABASE_PATH`` says otherwise.

    Defaults to ``$XDG_DATA_HOME/finjan/finjan.sqlite3``, which on the Pi is
    ``~/.local/share/finjan/finjan.sqlite3``: outside the code folder, so the
    data survives a reinstall and the daily export can find it.
    """
    override = os.environ.get(DATABASE_PATH_ENV)
    if override:
        return Path(override).expanduser()
    data_home = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(data_home) / "finjan" / DATABASE_FILE_NAME


def database_url(path: Path) -> str:
    """Return the SQLAlchemy URL for a SQLite file."""
    return f"sqlite:///{path}"


def _set_sqlite_pragmas(dbapi_connection: DBAPIConnection, _record: ConnectionPoolEntry) -> None:
    cursor = dbapi_connection.cursor()
    try:
        # Enforce foreign keys, and use the write-ahead log so the screen,
        # the API and the scheduler can read while a brew is being saved.
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
    finally:
        cursor.close()


def create_db_engine(path: Path | None = None) -> Engine:
    """Create an engine for the database file, making its folder if needed."""
    db_path = path if path is not None else default_database_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = sa_create_engine(database_url(db_path))
    event.listen(engine, "connect", _set_sqlite_pragmas)
    return engine


def alembic_config(engine: Engine) -> Config:
    """Build the Alembic configuration in code, so no ini file is needed at runtime."""
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.attributes["engine"] = engine
    return config


def migrate(engine: Engine, revision: str = "head") -> None:
    """Upgrade the database to ``revision`` (the newest migration by default)."""
    command.upgrade(alembic_config(engine), revision)


def head_revision() -> str | None:
    """Return the newest migration id in the code."""
    script = ScriptDirectory(str(MIGRATIONS_DIR))
    return script.get_current_head()


def current_revision(engine: Engine) -> str | None:
    """Return the migration id the database is at, or ``None`` if never migrated."""
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()
