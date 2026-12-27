"""Shared test fixtures."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine

from finjan.core.storage import create_db_engine


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    """An engine for a fresh database file in a temporary folder."""
    db_engine = create_db_engine(tmp_path / "data" / "finjan.sqlite3")
    yield db_engine
    db_engine.dispose()
