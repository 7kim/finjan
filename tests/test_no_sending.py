"""Sending a recipe to the Pi is gone (#254), and its old log entries still show."""

import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

import finjan
from finjan.api.app import API_PREFIX, create_app, openapi_document
from finjan.core.activity import (
    DONE,
    ActivityAction,
    ActivitySource,
    NewEntry,
    Surface,
    record_activity,
)
from finjan.core.profiles import HAKIM
from tests.fake_hub import seeded_hub

SOURCE = Path(finjan.__file__).parent
SENDING = re.compile(r"sent[-_ ]?recipe|send[-_ ]?recipe|send to the pi|sent\\.send", re.IGNORECASE)
OLD = ("recipe_sent", "recipe_send_cancelled", "recipe_send_expired")


def test_no_page_script_or_route_mentions_it() -> None:
    # The driver sends recipes to the machine, which is another thing.
    folders = [SOURCE / name for name in ("api", "core", "mcp")]
    files = [
        path
        for folder in folders
        for path in folder.rglob("*")
        if path.suffix in {".py", ".js", ".html", ".css"}
    ]
    assert len(files) > 100
    found = [str(path) for path in files if SENDING.search(path.read_text(encoding="utf-8"))]
    assert found == []
    assert SENDING.search(str(openapi_document()["paths"])) is None


@pytest.mark.parametrize("action", OLD)
def test_an_old_entry_still_shows(engine: Engine, action: str) -> None:
    hub = seeded_hub(engine).hub
    record_activity(
        engine,
        NewEntry(
            at=datetime(2026, 12, 31, tzinfo=UTC),
            source=ActivitySource(Surface.IPHONE),
            profile=HAKIM,
            action=ActivityAction(action),
            outcome=DONE,
            detail="House omni",
        ),
    )
    with TestClient(create_app(hub)) as client:
        entries = client.get(f"{API_PREFIX}/activity").json()["entries"]
        assert action in [entry["action"] for entry in entries]
        assert client.get("/log").status_code == 200
