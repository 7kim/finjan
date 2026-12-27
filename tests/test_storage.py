"""The local database opens, migrates and matches its models."""

from pathlib import Path

import pytest
from alembic import command
from alembic.util.exc import CommandError
from sqlalchemy import Engine, text

from finjan.core.storage import (
    current_revision,
    default_database_path,
    head_revision,
    migrate,
)
from finjan.core.storage.database import DATABASE_PATH_ENV, alembic_config


def test_new_database_has_no_revision(engine: Engine) -> None:
    assert current_revision(engine) is None


def test_migrate_brings_database_to_head(engine: Engine) -> None:
    migrate(engine)
    assert current_revision(engine) == head_revision()
    assert head_revision() is not None


def test_migrate_twice_is_harmless(engine: Engine) -> None:
    migrate(engine)
    migrate(engine)
    assert current_revision(engine) == head_revision()


def test_models_match_migrations(engine: Engine) -> None:
    """Fails if a model changes without a matching migration."""
    migrate(engine)
    command.check(alembic_config(engine))


def test_check_fails_when_database_is_behind(engine: Engine) -> None:
    # A database that was never migrated is not up to date.
    with pytest.raises(CommandError):
        command.check(alembic_config(engine))


def test_sqlite_pragmas_are_set(engine: Engine) -> None:
    with engine.connect() as connection:
        assert connection.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
        assert connection.execute(text("PRAGMA journal_mode")).scalar_one() == "wal"


def test_engine_creates_missing_folder(engine: Engine) -> None:
    with engine.connect():
        pass
    assert engine.url.database is not None
    assert Path(engine.url.database).parent.is_dir()


def test_default_path_follows_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(DATABASE_PATH_ENV, str(tmp_path / "custom.sqlite3"))
    assert default_database_path() == tmp_path / "custom.sqlite3"


def test_default_path_uses_xdg_data_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(DATABASE_PATH_ENV, raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert default_database_path() == tmp_path / "finjan" / "finjan.sqlite3"


def test_default_path_falls_back_to_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(DATABASE_PATH_ENV, raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert default_database_path() == tmp_path / ".local" / "share" / "finjan" / "finjan.sqlite3"
