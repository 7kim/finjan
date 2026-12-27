"""The whole-bean check (NFR-21, #16), against the simulated xBloom Studio.

The simulator's whole-bean path pours the first pour before the grinder runs
and reports no error, as the real machine can. The hub must stop the brew at
the first pour, save why and show it. A normal brew and a brew that doesn't
grind must never be stopped.
"""

import asyncio
from dataclasses import replace

import pytest
from sqlalchemy import Engine

from finjan.core.brewing import (
    WHOLE_BEANS_STOPPED,
    BrewFailure,
    BrewRecord,
    BrewStatus,
    StopReason,
    WholeBeanCheck,
    get_brew,
    list_brews,
)
from finjan.core.brewing.queue import NOT_STARTED_MESSAGE, BrewQueue, RequestStatus
from finjan.core.storage import migrate
from finjan.driver.interface import CommandRefusal, EventKind, MachineDriver, MachineEvent
from finjan.driver.simulator import SimulatedDriver, SimulatedStudio
from tests.test_brew import NOW, RECIPE_ID, USUAL, brewer, keep_local_copy, real_driver

DRIVERS = ["simulated", "real on a simulated link"]


@pytest.fixture
def db(engine: Engine) -> Engine:
    migrate(engine)
    return engine


def driver_for(studio: SimulatedStudio, which: str) -> MachineDriver:
    return SimulatedDriver(studio) if which == "simulated" else real_driver(studio)


def brew_and_wait(engine: Engine, driver: MachineDriver, studio: SimulatedStudio) -> BrewRecord:
    """Brew to the end, then wait for the simulated machine to be idle too."""

    async def scenario() -> BrewRecord:
        run = await brewer(engine, driver).brew(RECIPE_ID)
        assert run.started.status is BrewStatus.STARTED
        async with asyncio.timeout(5):
            ended = await run.ended()
            await studio.wait_until_idle()
        return ended

    return asyncio.run(scenario())


def stopped_event(studio: SimulatedStudio) -> MachineEvent:
    [event] = [e for e in studio.emitted if e.kind is EventKind.BREW_STOPPED]
    return event


def event(kind: EventKind) -> MachineEvent:
    return MachineEvent(kind)


# --- The check on its own -----------------------------------------------------


def test_the_check_is_armed_for_a_recipe_that_grinds() -> None:
    assert WholeBeanCheck(USUAL).armed


def test_the_check_is_not_armed_for_grind_0() -> None:
    check = WholeBeanCheck(replace(USUAL, grind=0))

    assert not check.armed
    assert not check.tripped_by(event(EventKind.WATERING_STARTED))


def test_water_before_the_grinder_trips_the_check_once() -> None:
    check = WholeBeanCheck(USUAL)

    assert not check.tripped_by(event(EventKind.GRINDER_STARTED))
    assert check.tripped_by(event(EventKind.WATERING_STARTED))
    assert not check.tripped_by(MachineEvent(EventKind.POUR, {"pour": 1}))
    assert not check.armed


def test_a_pour_before_the_grinder_trips_the_check_too() -> None:
    assert WholeBeanCheck(USUAL).tripped_by(MachineEvent(EventKind.POUR, {"pour": 1}))


def test_water_after_the_grinder_ran_is_the_normal_path() -> None:
    check = WholeBeanCheck(USUAL)

    assert not check.tripped_by(event(EventKind.GRINDER_STARTED))
    assert not check.tripped_by(MachineEvent(EventKind.GRINDER_RAN, {"seconds": 7.5}))
    assert not check.armed
    assert not check.tripped_by(event(EventKind.WATERING_STARTED))


# --- Brewing ------------------------------------------------------------------


@pytest.mark.parametrize("which", DRIVERS)
def test_water_before_the_grinder_stops_the_brew_at_the_first_pour(db: Engine, which: str) -> None:
    keep_local_copy(db)
    studio = SimulatedStudio()
    studio.play_whole_bean_path()

    ended = brew_and_wait(db, driver_for(studio, which), studio)

    assert ended.status is BrewStatus.STOPPED
    assert ended.stop_reason is StopReason.WHOLE_BEANS
    assert ended.message == WHOLE_BEANS_STOPPED
    assert ended.failure is None
    assert not ended.ok
    # One stop, sent once, and the machine stopped during the first pour,
    # before it ever started grinding.
    assert studio.received == ["load_recipe", "start", "stop"]
    assert stopped_event(studio).detail == {"pour": 1, "by": "finjan"}
    emitted = [e.kind for e in studio.emitted]
    assert EventKind.GRINDER_STARTED not in emitted
    assert EventKind.GRINDER_RAN not in emitted
    assert emitted.count(EventKind.POUR) == 1
    assert not studio.brewing
    assert not studio.link_open
    # Saved in history, with the reason and the message the person sees.
    assert get_brew(db, ended.id) == ended
    assert list_brews(db) == [ended]


@pytest.mark.parametrize("which", DRIVERS)
def test_a_normal_brew_is_not_stopped(db: Engine, which: str) -> None:
    keep_local_copy(db)
    studio = SimulatedStudio()

    ended = brew_and_wait(db, driver_for(studio, which), studio)

    assert ended.status is BrewStatus.FINISHED
    assert ended.stop_reason is None
    assert ended.message is None
    assert studio.received == ["load_recipe", "start"]
    emitted = [e.kind for e in studio.emitted]
    assert emitted.index(EventKind.GRINDER_RAN) < emitted.index(EventKind.WATERING_STARTED)


@pytest.mark.parametrize("which", DRIVERS)
@pytest.mark.parametrize("whole_bean_path", [False, True])
def test_a_brew_with_grind_0_is_not_stopped(db: Engine, which: str, whole_bean_path: bool) -> None:
    keep_local_copy(db, replace(USUAL, grind=0))
    studio = SimulatedStudio()
    studio.play_whole_bean_path(whole_bean_path)

    ended = brew_and_wait(db, driver_for(studio, which), studio)

    assert ended.status is BrewStatus.FINISHED
    assert ended.stop_reason is None
    assert studio.received == ["load_recipe", "start"]
    assert EventKind.GRINDER_RAN not in [e.kind for e in studio.emitted]


@pytest.mark.parametrize("which", DRIVERS)
def test_a_refused_stop_is_saved_and_not_sent_again(db: Engine, which: str) -> None:
    keep_local_copy(db)
    studio = SimulatedStudio()
    studio.play_whole_bean_path()
    studio.refuse_next(CommandRefusal.NOT_READY, "stop")

    ended = brew_and_wait(db, driver_for(studio, which), studio)

    assert ended.status is BrewStatus.FAILED
    assert ended.failure is BrewFailure.STOP_FAILED
    assert ended.stop_reason is StopReason.WHOLE_BEANS
    assert ended.message is not None
    assert ended.message.startswith("Water started before the grinder had run")
    assert "Stop it at the machine now." in ended.message
    assert "Finjan won't try again by itself." in ended.message
    assert studio.received == ["load_recipe", "start", "stop"]
    assert get_brew(db, ended.id) == ended


def test_an_unanswered_stop_is_saved_and_not_sent_again(db: Engine) -> None:
    keep_local_copy(db)
    studio = SimulatedStudio()
    studio.play_whole_bean_path()
    studio.stay_silent_next("stop")

    ended = brew_and_wait(db, SimulatedDriver(studio), studio)

    assert ended.status is BrewStatus.FAILED
    assert ended.failure is BrewFailure.STOP_FAILED
    assert ended.stop_reason is StopReason.WHOLE_BEANS
    assert ended.message is not None
    assert "didn't answer" in ended.message
    assert studio.received == ["load_recipe", "start", "stop"]


class StopBreaksDriver(SimulatedDriver):
    """A driver whose stop fails with an error that isn't a driver error."""

    def __init__(self, studio: SimulatedStudio) -> None:
        super().__init__(studio)
        self.stops = 0

    async def stop(self) -> None:
        self.stops += 1
        raise OSError("the Bluetooth link dropped")


def test_an_unexpected_error_from_the_stop_is_saved_as_a_failed_stop(db: Engine) -> None:
    keep_local_copy(db)
    studio = SimulatedStudio()
    studio.play_whole_bean_path()
    driver = StopBreaksDriver(studio)

    ended = brew_and_wait(db, driver, studio)

    assert ended.status is BrewStatus.FAILED
    assert ended.failure is BrewFailure.STOP_FAILED
    assert ended.stop_reason is StopReason.WHOLE_BEANS
    assert ended.ended_at is not None
    assert ended.message is not None
    assert ended.message.startswith("Water started before the grinder had run")
    assert "(OSError)" in ended.message
    assert "Stop it at the machine now." in ended.message
    assert "Finjan won't try again by itself." in ended.message
    assert driver.stops == 1
    assert get_brew(db, ended.id) == ended


def test_an_unexpected_stop_error_holds_back_the_requests_waiting(db: Engine) -> None:
    keep_local_copy(db)
    keep_local_copy(db, recipe_id="acct-2")
    studio = SimulatedStudio()
    studio.play_whole_bean_path()
    driver = StopBreaksDriver(studio)

    async def scenario() -> None:
        queue = BrewQueue(brewer(db, driver), clock=lambda: NOW)
        first = queue.request(RECIPE_ID)
        second = queue.request("acct-2")
        async with asyncio.timeout(5):
            record = await first.ended()
            await second.ended()
            await studio.wait_until_idle()
        assert record is not None
        assert record.failure is BrewFailure.STOP_FAILED
        held = queue.get(second.request_id)
        assert held.status is RequestStatus.NOT_STARTED
        assert not queue.state().busy

    asyncio.run(scenario())

    assert driver.stops == 1


# --- The queue ----------------------------------------------------------------


@pytest.mark.parametrize("refuse_the_stop", [False, True])
def test_a_whole_bean_stop_holds_back_the_requests_waiting(
    db: Engine, refuse_the_stop: bool
) -> None:
    keep_local_copy(db)
    keep_local_copy(db, recipe_id="acct-2")
    studio = SimulatedStudio()
    studio.play_whole_bean_path()
    if refuse_the_stop:
        studio.refuse_next(CommandRefusal.NOT_READY, "stop")

    async def scenario() -> None:
        queue = BrewQueue(brewer(db, SimulatedDriver(studio)), clock=lambda: NOW)
        first = queue.request(RECIPE_ID)
        second = queue.request("acct-2")
        async with asyncio.timeout(5):
            record = await first.ended()
            await second.ended()
            await studio.wait_until_idle()
        assert record is not None
        assert record.stop_reason is StopReason.WHOLE_BEANS
        held = queue.get(second.request_id)
        assert held.status is RequestStatus.NOT_STARTED
        assert held.message == NOT_STARTED_MESSAGE

    asyncio.run(scenario())

    assert studio.received == ["load_recipe", "start", "stop"]


def test_a_normal_brew_lets_the_next_request_go_on(db: Engine) -> None:
    keep_local_copy(db)
    keep_local_copy(db, recipe_id="acct-2")
    studio = SimulatedStudio()

    async def scenario() -> None:
        queue = BrewQueue(brewer(db, SimulatedDriver(studio)), clock=lambda: NOW)
        first = queue.request(RECIPE_ID)
        second = queue.request("acct-2")
        async with asyncio.timeout(5):
            await first.ended()
            record = await second.ended()
        assert record is not None
        assert record.status is BrewStatus.FINISHED

    asyncio.run(scenario())

    assert studio.received == ["load_recipe", "start", "load_recipe", "start"]
