"""The estimated water left in the tank (#166). Every value is fake.

The brews go through the real brew action, on the simulated xBloom Studio.
House omni takes 340 ml.
"""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine, update
from sqlalchemy.orm import Session

from finjan.core.activity import ActivityAction, list_activity
from finjan.core.errors import BrewNotStartedError, ProfileNotFoundError
from finjan.core.storage import BrewRow
from finjan.core.tank import TANK_ML, Tank, cap_low_tank
from tests.fake_hub import PI, READY, SeededHub, seeded_hub
from tests.test_insights import _brew

WATER = 340


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    return seeded_hub(engine)


def _fill(seeded: SeededHub, ml: float = TANK_ML, *, added: bool = False) -> Tank:
    return seeded.hub.set_tank(ml, added=added, source=PI)


def test_it_is_unknown_until_someone_says_and_a_brew_does_not_change_that(
    seeded: SeededHub, engine: Engine
) -> None:
    _brew(seeded, "hakim")
    cap_low_tank(engine, clock=lambda: datetime.now(UTC))
    assert seeded.hub.tank() == Tank(None, uncertain=False)


def test_each_started_brew_takes_its_water_once(seeded: SeededHub) -> None:
    _brew(seeded, "hakim")  # before the refill, so it doesn't count
    _fill(seeded)
    assert seeded.hub.tank() == Tank(TANK_ML, uncertain=False)
    _brew(seeded, "hakim")
    assert seeded.hub.tank().left_ml == TANK_ML - WATER
    assert seeded.hub.tank().left_ml == TANK_ML - WATER  # reading takes nothing
    with pytest.raises(BrewNotStartedError):
        asyncio.run(seeded.hub.start_brew("r-1", "not-ready", source=PI))
    assert seeded.hub.tank() == Tank(TANK_ML - WATER, uncertain=False)


def test_refills_add_up_to_a_full_tank_and_can_be_corrected(seeded: SeededHub) -> None:
    # Added to a tank nobody measured: at least this much is there.
    assert _fill(seeded, 300, added=True).left_ml == 300
    assert _fill(seeded, 200, added=True).left_ml == 500
    assert _fill(seeded, 900, added=True).left_ml == TANK_ML
    assert _fill(seeded, 420).left_ml == 420
    _brew(seeded, "hakim")
    assert _fill(seeded, 100, added=True).left_ml == 520 - WATER


def test_it_never_goes_below_nothing(seeded: SeededHub) -> None:
    _fill(seeded, 10)
    _brew(seeded, "hakim")
    assert seeded.hub.tank().left_ml == 0
    assert _fill(seeded, 100, added=True).left_ml == 100


@pytest.mark.parametrize(
    ("status", "uncertain"),
    [
        ("started", False),
        ("finished", False),
        ("stopped", True),
        ("failed", True),
        ("interrupted", True),
    ],
)
def test_a_brew_that_ended_early_takes_its_plan_and_is_uncertain(
    seeded: SeededHub, engine: Engine, status: str, uncertain: bool
) -> None:
    _fill(seeded)
    brew = _brew(seeded, "hakim")
    with Session(engine) as session, session.begin():
        session.execute(update(BrewRow).where(BrewRow.id == brew).values(status=status))
    assert seeded.hub.tank() == Tank(TANK_ML - WATER, uncertain=uncertain)
    assert _fill(seeded).uncertain is False


def test_the_low_switch_caps_it_and_the_cap_stays(seeded: SeededHub) -> None:
    _fill(seeded)
    seeded.studio.tank_reads_low()
    with pytest.raises(BrewNotStartedError):  # the low-water warning, as before
        asyncio.run(seeded.hub.start_brew("r-1", "low", "hakim", source=PI, ready=READY))
    assert seeded.hub.tank() == Tank(270, uncertain=False)
    assert _fill(seeded, 300, added=True).left_ml == 570


def test_the_switch_tripping_during_a_brew_caps_it_at_the_end(seeded: SeededHub) -> None:
    _fill(seeded)

    async def run() -> None:
        await seeded.hub.start_brew("r-1", "trips", "hakim", source=PI, ready=READY)
        seeded.studio.tank_reads_low()
        await seeded.studio.wait_until_idle()
        async with asyncio.timeout(5):
            while seeded.hub.brew_queue().busy:
                await asyncio.sleep(0.005)

    asyncio.run(run())
    assert seeded.hub.tank().left_ml == 270


def test_a_cap_never_raises_the_estimate(seeded: SeededHub, engine: Engine) -> None:
    _fill(seeded, 100)
    cap_low_tank(engine, clock=lambda: datetime.now(UTC) + timedelta(seconds=1))
    assert seeded.hub.tank().left_ml == 100


def test_refills_and_corrections_are_logged(seeded: SeededHub, engine: Engine) -> None:
    _fill(seeded, 400)
    _fill(seeded, 100, added=True)
    with pytest.raises(ProfileNotFoundError):
        seeded.hub.set_tank(1, "cousin", added=False, source=PI)
    logged = [e for e in list_activity(engine) if e.action is ActivityAction.TANK_FILLED]
    assert [(entry.ok, entry.detail) for entry in logged] == [
        (True, "added 100 ml: now 500 ml, was 400 ml"),
        (True, "holds 400 ml: now 400 ml, was unknown"),
    ]
