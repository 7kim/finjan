"""Shared test fixtures."""

from collections.abc import Iterator
from pathlib import Path

import aiohttp
import pytest
from sqlalchemy import Engine

from finjan.core.storage import create_db_engine


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    """An engine for a fresh database file in a temporary folder."""
    db_engine = create_db_engine(tmp_path / "data" / "finjan.sqlite3")
    yield db_engine
    db_engine.dispose()


@pytest.fixture(autouse=True)
def no_real_xbloom(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test may open a real HTTP session, so none can reach the xBloom service."""

    def refuse(*_args: object, **_kwargs: object) -> None:
        msg = "tests must not open a real HTTP session; use tests/fake_xbloom_http.py"
        raise AssertionError(msg)

    monkeypatch.setattr(aiohttp, "ClientSession", refuse)
