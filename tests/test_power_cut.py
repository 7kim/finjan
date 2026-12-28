"""A brew cut short by a hub restart, as after a power cut (NFR-15, #40).

The integration test runs the #40 "How to test" in one process: it starts a
brew on the simulated xBloom Studio, stops the hub mid-brew the way a power cut
does (nothing more is written), starts a new hub on the same database, and
checks the record. All values are fake, and nothing reaches a machine.
"""

import asyncio
import logging
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine

import finjan.main as hub_main
from finjan.api.app import API_PREFIX, create_app
from finjan.core.brewing import (
    BrewFailure,
    BrewStatus,
    get_brew,
    interrupt_unfinished_brews,
    list_brews,
)
from finjan.core.brewing.history import add_brew, update_brew
from finjan.core.brewing.queue import RequestStatus
from finjan.core.brewing.restart import INTERRUPTED_RUNNING, INTERRUPTED_STARTING
from finjan.core.hub import Hub, brew_queue
from finjan.core.machine import NoMachineDriver
from finjan.core.secrets import uninstall_log_redaction
from finjan.core.secrets.loader import SECRETS_PATH_ENV
from finjan.core.storage import create_db_engine, migrate
from finjan.core.storage.database import DATABASE_PATH_ENV
from finjan.driver.simulator import BrewTiming, SimulatedDriver
from tests.fake_hub import FROM_PI, PI, READY, seeded_hub
from tests.test_brew import NOW
from tests.test_main import write_secrets

KEY = "power-cut-key-1"
LATER = NOW + timedelta(minutes=5)


def brew_in(engine: Engine, status: BrewStatus, profile: str = "hakim", **changes: Any) -> int:  # noqa: ANN401
    """A brew in history, left as ``status``."""
    record = add_brew(engine, profile, "r-1", NOW)
    if status is not BrewStatus.REQUESTED or changes:
        update_brew(engine, record.id, status=status, **changes)
    return record.id


# --- The integration test (#40 "How to test") -------------------------------


def test_a_brew_cut_short_by_a_restart_is_interrupted_and_never_resumed(
    tmp_path: Path,
) -> None:
    database = tmp_path / "data" / "finjan.sqlite3"
    engine = create_db_engine(database)
    seeded = seeded_hub(engine)
    # Slow enough that the brew is still pouring when the power goes.
    seeded.studio.timing = BrewTiming(wall_s_per_s=5.0)

    async def until_the_power_cut() -> int:
        started = await seeded.hub.start_brew("r-1", KEY, source=PI, ready=READY)
        assert started.view.brew is not None
        assert started.view.brew.status is BrewStatus.STARTED
        await asyncio.sleep(0.05)  # let the hub note the brew id for the key
        return started.view.brew.id

    # Leaving asyncio.run stops every task mid-brew, as a power cut stops the
    # hub: nothing more is written, so history still says the brew is running.
    brew_id = asyncio.run(until_the_power_cut())
    engine.dispose()
    assert get_brew(create_db_engine(database), brew_id).status is BrewStatus.STARTED

    # The Pi comes back: a new hub, a new link to the machine, the same database.
    engine = create_db_engine(database)
    migrate(engine)
    interrupted = interrupt_unfinished_brews(engine, clock=lambda: LATER)
    driver = SimulatedDriver()
    restarted = Hub(engine, seeded.hub._sync, NoMachineDriver(), queue=brew_queue(engine, driver))

    assert [brew.id for brew in interrupted] == [brew_id]
    record = get_brew(engine, brew_id)
    assert record.status is BrewStatus.INTERRUPTED
    assert record.failure is None
    assert not record.ok
    assert record.started_at is not None
    assert record.ended_at == LATER
    assert record.message == INTERRUPTED_RUNNING

    # It is the owner's history, and never resumed or retried: the queue is
    # empty, and a retry with the same key gets the same brew, not a new one.
    assert [brew.id for brew in restarted.profile_brews("hakim")] == [brew_id]
    assert not restarted.brew_queue().busy

    async def retry() -> None:
        restarted._clock = lambda: LATER
        again = await restarted.start_brew("r-1", KEY, source=PI, ready=READY)
        assert again.replayed
        assert again.view.request.status is RequestStatus.DONE
        assert again.view.brew is not None
        assert again.view.brew.id == brew_id
        assert again.view.brew.status is BrewStatus.INTERRUPTED
        await asyncio.sleep(0.05)

    asyncio.run(retry())
    assert driver.studio.received == []
    assert len(list_brews(engine)) == 1


def test_the_api_shows_an_interrupted_brew_in_its_owners_history(engine: Engine) -> None:
    seeded = seeded_hub(engine)
    brew_id = brew_in(engine, BrewStatus.STARTED, started_at=NOW)
    interrupt_unfinished_brews(engine, clock=lambda: LATER)

    with TestClient(create_app(seeded.hub, run_background=False), headers=FROM_PI) as client:
        mine = client.get(f"{API_PREFIX}/profiles/hakim/brews")
        one = client.get(f"{API_PREFIX}/brews/{brew_id}")
        queue = client.get(f"{API_PREFIX}/queue")

    assert mine.status_code == 200
    assert [brew["id"] for brew in mine.json()["brews"]] == [brew_id]
    body = one.json()
    assert body["status"] == "interrupted"
    assert body["ok"] is False
    assert body["failure"] is None
    assert body["message"] == INTERRUPTED_RUNNING
    assert body["ended_at"] is not None
    assert queue.json()["busy"] is False


# --- Which brews are interrupted ---------------------------------------------


def test_only_brews_that_hadnt_ended_are_interrupted(engine: Engine) -> None:
    migrate(engine)
    seeded_hub(engine)
    starting = brew_in(engine, BrewStatus.REQUESTED)
    running = brew_in(engine, BrewStatus.STARTED, started_at=NOW)
    ended = {
        brew_in(engine, BrewStatus.FINISHED, started_at=NOW, ended_at=NOW): BrewStatus.FINISHED,
        brew_in(engine, BrewStatus.STOPPED, started_at=NOW, ended_at=NOW): BrewStatus.STOPPED,
        brew_in(
            engine, BrewStatus.FAILED, failure=BrewFailure.LOW_WATER, ended_at=NOW
        ): BrewStatus.FAILED,
    }

    interrupted = interrupt_unfinished_brews(engine, clock=lambda: LATER)

    assert [brew.id for brew in interrupted] == [starting, running]
    for brew_id, status in ended.items():
        record = get_brew(engine, brew_id)
        assert record.status is status
        assert record.ended_at == NOW


def test_a_brew_the_machine_hadnt_acknowledged_says_it_may_have_started(engine: Engine) -> None:
    seeded_hub(engine)
    brew_id = brew_in(engine, BrewStatus.REQUESTED)

    interrupt_unfinished_brews(engine, clock=lambda: LATER)

    record = get_brew(engine, brew_id)
    assert record.status is BrewStatus.INTERRUPTED
    assert record.started_at is None
    assert record.ended_at == LATER
    assert record.message == INTERRUPTED_STARTING
    assert "may or may not have started" in record.message
    assert "won't try again" in record.message


def test_a_second_start_finds_nothing_more(engine: Engine) -> None:
    seeded_hub(engine)
    brew_id = brew_in(engine, BrewStatus.STARTED, started_at=NOW)
    assert len(interrupt_unfinished_brews(engine, clock=lambda: LATER)) == 1

    assert interrupt_unfinished_brews(engine, clock=lambda: LATER + timedelta(hours=1)) == []
    assert get_brew(engine, brew_id).ended_at == LATER


def test_each_brew_stays_with_the_person_whose_brew_it_was(engine: Engine) -> None:
    seeded = seeded_hub(engine)
    hakims = brew_in(engine, BrewStatus.FINISHED, started_at=NOW, ended_at=NOW)
    brothers = brew_in(engine, BrewStatus.STARTED, profile="brother", started_at=NOW)

    interrupt_unfinished_brews(engine, clock=lambda: LATER)

    assert [b.id for b in seeded.hub.profile_brews("brother")] == [brothers]
    assert [b.status for b in seeded.hub.profile_brews("brother")] == [BrewStatus.INTERRUPTED]
    assert [b.id for b in seeded.hub.profile_brews("hakim")] == [hakims]


def test_nothing_to_do_on_a_clean_start(engine: Engine) -> None:
    migrate(engine)
    assert interrupt_unfinished_brews(engine) == []


def test_each_interrupted_brew_is_logged(engine: Engine, caplog: pytest.LogCaptureFixture) -> None:
    seeded_hub(engine)
    brew_id = brew_in(engine, BrewStatus.STARTED, started_at=NOW)
    with caplog.at_level(logging.WARNING, logger="finjan.core.brewing.restart"):
        interrupt_unfinished_brews(engine, clock=lambda: LATER)
    assert f"Brew {brew_id} was interrupted" in caplog.text


# --- The hub's entry point ---------------------------------------------------


def test_the_hub_closes_off_an_unfinished_brew_before_it_serves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "data" / "finjan.sqlite3"
    engine = create_db_engine(database)
    seeded_hub(engine)
    brew_id = brew_in(engine, BrewStatus.STARTED, started_at=NOW)
    engine.dispose()

    monkeypatch.setenv(SECRETS_PATH_ENV, str(write_secrets(tmp_path)))
    monkeypatch.setenv(DATABASE_PATH_ENV, str(database))
    monkeypatch.setenv("FINJAN_MACHINE", "simulator")
    seen: dict[str, BrewStatus] = {}

    def fake_run(app: FastAPI, **_kwargs: Any) -> None:  # noqa: ANN401
        # And the hub will ask the machine whether it still brews it (#117).
        assert app.state.hub._at_start is not None
        seen["status_when_serving"] = get_brew(create_db_engine(database), brew_id).status

    monkeypatch.setattr(uvicorn, "run", fake_run)
    try:
        hub_main.main()
    finally:
        uninstall_log_redaction()

    assert seen["status_when_serving"] is BrewStatus.INTERRUPTED
