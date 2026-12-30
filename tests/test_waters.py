"""Which water a brew used (#54, FR-26), on the simulated xBloom Studio. Every value is fake."""

import asyncio

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import Engine, inspect

from finjan.api.app import API_PREFIX, create_app
from finjan.core.activity import ActivityAction, ActivitySource, Surface
from finjan.core.brewing import BrewStatus
from finjan.core.errors import BrewNotStartedError
from finjan.core.hub import Hub
from finjan.core.storage import migrate
from finjan.core.storage.database import alembic_config
from finjan.core.waters import WaterInvalidError, WaterNotFoundError
from tests.fake_hub import PI, READY, SeededHub, seeded_hub
from tests.test_profiles import keep_copy

IPHONE = ActivitySource(Surface.IPHONE)


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    return seeded_hub(engine)


@pytest.fixture
def hub(seeded: SeededHub) -> Hub:
    return seeded.hub


def _brew(seeded: SeededHub, key: str, profile: str = "hakim") -> int:
    async def run() -> None:
        await seeded.hub.start_brew("r-1", key, profile, source=PI, ready=READY)
        await seeded.studio.wait_until_idle()
        async with asyncio.timeout(5):
            while seeded.hub.brew_queue().busy:
                await asyncio.sleep(0.005)

    asyncio.run(run())
    return seeded.hub.brews(1)[0].id


def test_two_waters_across_brews_and_history_filtered_by_each(
    seeded: SeededHub, engine: Engine
) -> None:
    hub = seeded.hub
    keep_copy(engine, "brother", "r-1")
    before = _brew(seeded, "no-water")
    jug = hub.add_water("Filter jug", source=IPHONE)[0]
    assert jug.in_use is True  # the first on the list
    first = _brew(seeded, "jug-1")
    bottled = hub.add_water("Bottled", source=IPHONE)[1]
    assert bottled.in_use is False
    hub.use_water(bottled.id, source=IPHONE)
    second = _brew(seeded, "bottled-1", "brother")
    third = _brew(seeded, "bottled-2")
    hub.use_water(None, source=IPHONE)
    last = _brew(seeded, "none")

    def ids(water_id: int | None) -> list[int]:
        return [brew.id for brew in hub.brews(water_id=water_id)]

    assert ids(jug.id) == [first]
    assert ids(bottled.id) == [third, second]
    assert ids(None) == [last, third, second, first, before]
    assert [brew.id for brew in hub.profile_brews("brother", water_id=bottled.id)] == [second]
    assert hub.brew(first).water_name == "Filter jug"
    assert (hub.brew(before).water_id, hub.brew(last).water_id) == (None, None)

    with TestClient(create_app(hub, run_background=False)) as client:
        for path in ("/brews", "/profiles/hakim/brews"):
            found = client.get(f"{API_PREFIX}{path}?water_id={bottled.id}").json()["brews"]
            assert found[0]["water"] == {"id": bottled.id, "name": "Bottled"}


def test_renaming_and_removing_a_water_keep_its_brews(seeded: SeededHub) -> None:
    hub = seeded.hub
    water = hub.add_water("Botled", source=IPHONE)[0]
    brew = _brew(seeded, "cup-1")
    hub.rename_water(water.id, "Bottled", source=IPHONE)
    assert hub.brew(brew).water_name == "Bottled"
    assert hub.remove_water(water.id, source=IPHONE) == []
    assert hub.brew(_brew(seeded, "cup-2")).water_id is None  # none is in use now
    assert [found.id for found in hub.brews(water_id=water.id)] == [brew]
    # The same name again is the same water, not a second one.
    assert hub.add_water("bottled", source=IPHONE)[0].id == water.id
    assert [found.id for found in hub.brews(water_id=water.id)] == [brew]


@pytest.mark.parametrize("name", ["", "   ", "x" * 101, "filter JUG", " Filter jug "])
def test_a_name_that_cant_be_used_is_refused(hub: Hub, name: str) -> None:
    hub.add_water("Filter jug", source=IPHONE)
    bottled = hub.add_water("Bottled", source=IPHONE)[1]
    before = hub.waters()
    with pytest.raises(WaterInvalidError):
        hub.add_water(name, source=IPHONE)
    with pytest.raises(WaterInvalidError):
        hub.rename_water(bottled.id, name, source=IPHONE)
    assert hub.waters() == before
    hub.rename_water(bottled.id, "BOTTLED", source=IPHONE)  # its own name is fine


def test_a_water_not_on_the_list_is_refused_and_changes_nothing(hub: Hub) -> None:
    hub.add_water("Filter jug", source=IPHONE)
    before = hub.waters()
    with pytest.raises(WaterNotFoundError):
        hub.use_water(99, source=IPHONE)
    with pytest.raises(WaterNotFoundError):
        hub.remove_water(99, source=IPHONE)
    assert hub.waters() == before


def test_a_brew_that_never_started_used_no_water(seeded: SeededHub) -> None:
    seeded.hub.add_water("Filter jug", source=IPHONE)

    async def run() -> None:
        with pytest.raises(BrewNotStartedError):
            await seeded.hub.start_brew("r-1", "no-check", source=PI)

    asyncio.run(run())
    assert seeded.hub.brews()[0].water_id is None


def test_noting_the_water_never_stops_a_brew(
    seeded: SeededHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    seeded.hub.add_water("Filter jug", source=IPHONE)

    def broken(*_args: object) -> None:
        raise RuntimeError("the database is busy")

    monkeypatch.setattr("finjan.core.brewing.brew.note_water", broken)
    brew = seeded.hub.brew(_brew(seeded, "cup-1"))
    assert (brew.status, brew.water_id) == (BrewStatus.FINISHED, None)


def test_each_change_writes_one_log_entry(hub: Hub) -> None:
    water = hub.add_water("Filter jug", source=IPHONE)[0]
    hub.rename_water(water.id, "Jug", source=IPHONE)
    hub.use_water(None, source=IPHONE)
    hub.remove_water(water.id, "brother", source=IPHONE)
    hub.waters()
    assert [(e.action, e.profile, e.detail) for e in hub.activity(limit=10)] == [
        (ActivityAction.WATER_REMOVED, "brother", "#1"),
        (ActivityAction.WATER_CHOSEN, "hakim", "none"),
        (ActivityAction.WATER_RENAMED, "hakim", "#1 Jug"),
        (ActivityAction.WATER_ADDED, "hakim", "Filter jug"),
    ]


def test_migration_0032_adds_and_removes_the_tables(engine: Engine) -> None:
    migrate(engine)
    assert {"waters", "brew_waters"} <= set(inspect(engine).get_table_names())
    command.downgrade(alembic_config(engine), "0031")
    assert not {"waters", "brew_waters"} & set(inspect(engine).get_table_names())
