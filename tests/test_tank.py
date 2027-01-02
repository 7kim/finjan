"""The water left in the tank, which the hub counts by itself (#252). Every value is fake.

The brews go through the real brew action, on the simulated xBloom Studio.
House omni takes 340 ml.
"""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime

import pytest
from sqlalchemy import Engine, text, update
from sqlalchemy.orm import Session

from finjan.core.ai.chat import told
from finjan.core.brewing.brew import Brewer
from finjan.core.errors import BrewNotStartedError, ProfileNotFoundError
from finjan.core.hub import Hub
from finjan.core.machine import DriverMachineStatus
from finjan.core.profiles import GUEST, HAKIM
from finjan.core.storage import BrewRow, migrate
from finjan.core.tank import CUP_ML, TANK_ML, Tank, note_switch, tank
from finjan.driver.interface import CommandRefusal
from finjan.driver.simulator import SimulatedDriver, SimulatedStudio
from finjan.driver.simulator.sim_link import simulated_link_factory
from finjan.driver.xbloom_driver import XBloomDriver
from tests.fake_hub import PI, READY, SeededHub, hold_water, seeded_hub
from tests.test_insights import _brew

WATER = 340
LOW = Tank(low=True)
NOT_SEEN = Tank()


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    return seeded_hub(engine)


def _touch(seeded: SeededHub) -> None:
    """Someone touches the Pi: the hub opens the link, hears the switch and lets it go."""

    async def run() -> None:
        await seeded.driver.connect()
        await seeded.driver.release()

    asyncio.run(run())


def _refill(seeded: SeededHub) -> None:
    """The tank ran low while the hub was linked, and was filled while it wasn't."""
    seeded.studio.tank_reads_low()
    _touch(seeded)
    seeded.studio.fill_tank()
    _touch(seeded)


def test_it_says_ok_or_low_until_a_refill_is_seen(seeded: SeededHub) -> None:
    assert seeded.hub.tank() == NOT_SEEN
    _brew(seeded, HAKIM)  # the switch reads enough, which says nothing about how much
    assert seeded.hub.tank() == NOT_SEEN
    seeded.studio.tank_reads_low()
    _touch(seeded)
    assert seeded.hub.tank() == LOW


def test_from_low_to_enough_is_a_full_tank_and_brews_count_down(seeded: SeededHub) -> None:
    _brew(seeded, HAKIM)  # before the refill, so it doesn't count
    _refill(seeded)
    assert seeded.hub.tank() == Tank(left_ml=TANK_ML)
    left = []
    for _ in range(3):
        _brew(seeded, HAKIM)
        left.append(seeded.hub.tank().left_ml)
        assert seeded.hub.tank().left_ml == left[-1]  # reading takes nothing
    # The switch still says enough, so it stays at what a tank has when it trips.
    assert left == [TANK_ML - WATER, 270, 270]
    assert seeded.hub.tank().low is False
    assert seeded.hub.tank().cups == 1


def test_enough_again_without_low_in_between_is_no_refill(seeded: SeededHub) -> None:
    hold_water(seeded, 600)
    _touch(seeded)
    assert seeded.hub.tank().left_ml == 600


def test_a_refill_during_a_restart_still_counts(engine: Engine) -> None:
    seeded = seeded_hub(engine)
    seeded.studio.tank_reads_low()
    _touch(seeded)

    restarted = SimulatedDriver()  # a new hub on the same database; the tank was filled meanwhile
    Brewer(engine, restarted)
    asyncio.run(restarted.connect())
    assert tank(engine) == Tank(left_ml=TANK_ML)


def test_the_switch_is_heard_while_the_link_is_open(seeded: SeededHub) -> None:
    async def run() -> list[Tank]:
        await seeded.driver.connect()
        seen = []
        for change in (seeded.studio.tank_reads_low, seeded.studio.fill_tank):
            change()
            seen.append(seeded.hub.tank())
        await seeded.driver.release()
        return seen

    assert asyncio.run(run()) == [LOW, Tank(left_ml=TANK_ML)]


def test_the_real_driver_says_it_on_connect_and_while_linked(engine: Engine) -> None:
    migrate(engine)
    studio = SimulatedStudio()
    driver = XBloomDriver(simulated_link_factory(studio))
    Brewer(engine, driver)

    async def run() -> list[Tank]:
        seen = []
        studio.tank_reads_low()
        await driver.connect()
        seen.append(tank(engine))
        studio.fill_tank()
        async with asyncio.timeout(5):
            while tank(engine).low:
                await asyncio.sleep(0.005)
        seen.append(tank(engine))
        await driver.disconnect()
        return seen

    assert asyncio.run(run()) == [LOW, Tank(left_ml=TANK_ML)]


def test_a_touch_on_the_pi_notices_a_refill(seeded: SeededHub, engine: Engine) -> None:
    driver = seeded.driver
    hub = Hub(engine, seeded.hub._sync, DriverMachineStatus(driver), driver=driver)
    driver.studio.tank_reads_low()
    asyncio.run(hub.connect_machine())
    assert hub.tank() == LOW
    driver.studio.fill_tank()
    asyncio.run(hub.connect_machine())
    assert hub.tank() == Tank(left_ml=TANK_ML)


@pytest.mark.parametrize(
    ("status", "poured", "taken"),
    [
        ("started", None, WATER),
        ("finished", None, WATER),
        ("stopped", 120.0, 120),
        ("stopped", 0.0, 0),
        ("stopped", None, WATER),
        ("interrupted", None, WATER),
    ],
)
def test_a_brew_takes_its_plan_or_what_the_machine_said_it_poured(
    seeded: SeededHub, engine: Engine, status: str, poured: float | None, taken: float
) -> None:
    hold_water(seeded, TANK_ML)
    brew = _brew(seeded, HAKIM)
    with Session(engine) as session, session.begin():
        ended = update(BrewRow).where(BrewRow.id == brew)
        session.execute(ended.values(status=status, poured_ml=poured))
    assert seeded.hub.tank().left_ml == TANK_ML - taken


def _ends_early(seeded: SeededHub, end: Callable[[], None]) -> float | None:
    """A brew that ``end`` ends as its second pour starts: what it took from the tank."""
    hold_water(seeded, TANK_ML)
    seeded.studio.at_pour(2, lambda _: end())
    _brew(seeded, HAKIM)
    left = seeded.hub.tank().left_ml
    return None if left is None else TANK_ML - left


def test_a_stopped_brew_takes_what_was_poured(seeded: SeededHub) -> None:
    taken = _ends_early(seeded, lambda: seeded.studio.stop(seeded.driver))
    assert taken == 150  # the first pour; the whole recipe is 340


def test_after_a_dropped_link_the_whole_plan_counts(seeded: SeededHub) -> None:
    assert _ends_early(seeded, seeded.studio.drop_link) == WATER


def test_running_dry_reads_low_and_the_next_fill_is_full(seeded: SeededHub) -> None:
    hold_water(seeded, TANK_ML)
    assert _ends_early(seeded, lambda: seeded.studio.tank_reads_low(0)) is None
    assert seeded.hub.tank() == LOW
    seeded.studio.fill_tank()
    _touch(seeded)
    assert seeded.hub.tank() == Tank(left_ml=TANK_ML)


def test_a_refusal_over_water_reads_low_even_when_the_switch_said_enough(
    seeded: SeededHub,
) -> None:
    hold_water(seeded, 700)
    seeded.studio.refuse_next(CommandRefusal.NO_WATER)
    with pytest.raises(BrewNotStartedError):
        asyncio.run(seeded.hub.start_brew("r-1", "dry", HAKIM, source=PI, ready=READY))
    assert seeded.hub.tank() == LOW
    _touch(seeded)
    assert seeded.hub.tank() == Tank(left_ml=TANK_ML)


def test_the_warning_before_a_brew_goes_by_the_switch_alone(seeded: SeededHub) -> None:
    hold_water(seeded, 1)
    _brew(seeded, HAKIM)  # the estimate is at its lowest, and nothing warns
    hold_water(seeded, TANK_ML)
    seeded.studio.tank_reads_low()
    with pytest.raises(BrewNotStartedError, match="reads low"):
        asyncio.run(seeded.hub.start_brew("r-1", "low", HAKIM, source=PI, ready=READY))
    assert seeded.hub.tank() == LOW


def test_cups_are_this_persons_usual(seeded: SeededHub) -> None:
    hold_water(seeded, 720)
    assert [seeded.hub.tank(one).cups for one in (None, GUEST, HAKIM)] == [3, 3, 3]
    seeded.hub.set_usual(HAKIM, "r-1", source=PI)
    mine = seeded.hub.tank(HAKIM)
    assert (mine.cup_ml, mine.cups) == (WATER, 2)
    assert (seeded.hub.tank().cup_ml, seeded.hub.idle_screen().tank) == (CUP_ML, seeded.hub.tank())
    with pytest.raises(ProfileNotFoundError):
        seeded.hub.tank("cousin")


def test_gahwaji_and_mcp_get_the_same_estimate(seeded: SeededHub) -> None:
    hold_water(seeded, 720)
    seeded.hub.set_usual(HAKIM, "r-1", source=PI)

    def shared() -> object:
        return told(seeded.hub.chat_facts(HAKIM))["shared_tank"]

    assert shared() == {"reads_low": False, "estimated_left_ml": 720, "estimated_cups": 2}
    seeded.studio.tank_reads_low()
    _touch(seeded)
    assert shared() == {"reads_low": True}


def test_a_reading_that_cant_be_saved_never_stops_a_brew(
    seeded: SeededHub, engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE tank"))
    _brew(seeded, HAKIM)
    assert seeded.hub.brews(1)[0].status == "finished"
    assert "switch's reading couldn't be saved" in caplog.text


def test_an_amount_typed_before_counts_until_the_first_refill(engine: Engine) -> None:
    migrate(engine, "0046")
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO tank VALUES (1, 500, '2026-12-31 10:00:00')"))
    migrate(engine)
    assert tank(engine).left_ml == 500
    now = datetime.now(UTC)
    for low in (False, True, False):
        note_switch(engine, low, clock=lambda: now)
    assert tank(engine).left_ml == TANK_ML
