"""Integration: the real xBloom Studio driver, over the simulated link, against the simulator (#11).

Everything from ``XBloomDriver`` down runs as it will on the machine: the
recipe is read and sent, refusals come back as the machine's refusal field and
are read bit by bit, and the brew events are worked out from the machine's own
notifications. Only the Bluetooth radio is replaced.
"""

import asyncio

import pytest

from finjan.driver.interface import (
    BrewErrorReason,
    CommandRefusal,
    EventKind,
    LinkState,
    MachineDriver,
    MachineEvent,
    MachineNoReplyError,
    MachineRefusedError,
    MachineState,
)
from finjan.driver.simulator import (
    BrewTiming,
    SimulatedDriver,
    SimulatedStudio,
    simulated_link_factory,
)
from finjan.driver.xbloom_driver import XBloomDriver
from tests.sim_helpers import RECIPE, collect_until

# What a brew shows, without the repeated readings and the passed-on notices.
_QUIET = frozenset(
    {
        EventKind.WEIGHT,
        EventKind.WATER,
        EventKind.TIME_LEFT,
        EventKind.MACHINE_NOTICE,
        EventKind.WATER_LEVEL,
    }
)


def shown(events: list[MachineEvent]) -> list[EventKind]:
    return [event.kind for event in events if event.kind not in _QUIET]


def details(events: list[MachineEvent], kind: EventKind) -> list[object]:
    return [event.detail for event in events if event.kind is kind]


def real_driver(studio: SimulatedStudio) -> XBloomDriver:
    return XBloomDriver(simulated_link_factory(studio))


def test_a_full_brew_through_the_real_driver() -> None:
    studio = SimulatedStudio()
    driver = real_driver(studio)

    async def scenario() -> list[MachineEvent]:
        stream = driver.events()
        await driver.load_recipe(RECIPE)
        assert studio.loaded_recipe is not None
        assert not studio.brewing
        await driver.start()
        events = await collect_until(stream)
        await studio.wait_until_idle()
        await asyncio.sleep(0)
        return events

    events = asyncio.run(scenario())
    assert shown(events) == [
        EventKind.CONNECTED,
        EventKind.FIRMWARE,
        EventKind.GRINDER_RAN,
        EventKind.WATERING_STARTED,
        EventKind.POUR,
        EventKind.POUR,
        EventKind.POUR,
        EventKind.BREW_FINISHED,
    ]
    assert details(events, EventKind.POUR) == [
        {"pour": n, "pours": 3, "target_temperature": 93.0} for n in (1, 2, 3)
    ]
    assert details(events, EventKind.BREW_FINISHED)[0]["grams"] == 225.0  # type: ignore[index]
    weights = [float(str(e.detail["grams"])) for e in events if e.kind is EventKind.WEIGHT]
    assert weights == sorted(weights)
    water = details(events, EventKind.WATER)
    assert (water[0], water[-1]) == ({"ml": 0, "of_ml": 225.0}, {"ml": 225, "of_ml": 225.0})
    left = [event.detail for event in events if event.kind is EventKind.TIME_LEFT]
    assert left[0] == {"seconds": 115, "estimated": True}
    assert left[-1]["seconds"] == 0
    assert studio.received == ["load_recipe", "start"]
    assert driver.status().link is LinkState.DISCONNECTED
    assert not studio.link_open


def test_load_and_start_keep_one_link() -> None:
    studio = SimulatedStudio()
    driver = real_driver(studio)

    async def scenario() -> None:
        await driver.load_recipe(RECIPE)
        assert studio.link_open
        await driver.start()
        await studio.wait_until_idle()

    asyncio.run(scenario())
    assert studio.link_opens == 1


def test_low_water_is_refused_with_the_water_needed() -> None:
    studio = SimulatedStudio()
    studio.water_low = True
    studio.leave_standby()
    driver = real_driver(studio)

    with pytest.raises(MachineRefusedError) as caught:
        asyncio.run(driver.load_recipe(RECIPE))
    err = caught.value
    assert err.reasons == (CommandRefusal.NO_WATER, CommandRefusal.NOT_ON_HOME_SCREEN)
    assert err.water_needed_ml == 225.0
    assert "225 ml" in str(err)
    assert studio.received == ["load_recipe"]
    assert not studio.link_open


def test_off_the_standby_screen_is_refused_in_plain_words() -> None:
    studio = SimulatedStudio()
    driver = real_driver(studio)

    async def scenario() -> None:
        await driver.load_recipe(RECIPE)
        studio.leave_standby()
        with pytest.raises(MachineRefusedError) as caught:
            await driver.start()
        assert caught.value.reason is CommandRefusal.NOT_ON_HOME_SCREEN
        assert "standby screen" in str(caught.value)
        # Back on standby, the same recipe starts.
        studio.go_to_standby()
        await driver.start()
        await studio.wait_until_idle()

    asyncio.run(scenario())
    assert studio.received == ["load_recipe", "start", "start"]
    assert studio.accepted == ["load_recipe", "start"]


def test_stop_during_a_brew() -> None:
    studio = SimulatedStudio(timing=BrewTiming(wall_s_per_s=0.001))
    driver = real_driver(studio)

    async def scenario() -> list[MachineEvent]:
        stream = driver.events()
        await driver.load_recipe(RECIPE)
        await driver.start()
        await asyncio.sleep(0.02)
        await driver.stop()
        events = await collect_until(stream)
        await studio.wait_until_idle()
        return events

    events = asyncio.run(scenario())
    assert events[-1].kind is EventKind.BREW_STOPPED
    assert events[-1].detail["by"] == "finjan"
    assert EventKind.BREW_FINISHED not in shown(events)
    assert studio.accepted == ["load_recipe", "start", "stop"]
    assert studio.state is MachineState.STANDBY


@pytest.mark.parametrize(
    "reason",
    [
        BrewErrorReason.NO_BEANS,
        BrewErrorReason.DOSE_WATER_ERROR,
        BrewErrorReason.GEAR_POSITION_ERROR,
        BrewErrorReason.NO_WATER,
    ],
)
def test_a_fault_ends_the_brew_with_the_machines_reason(reason: BrewErrorReason) -> None:
    studio = SimulatedStudio()
    studio.fault_at_pour(2, reason)
    driver = real_driver(studio)

    async def scenario() -> list[MachineEvent]:
        stream = driver.events()
        await driver.load_recipe(RECIPE)
        await driver.start()
        events = await collect_until(stream)
        await studio.wait_until_idle()
        return events

    events = asyncio.run(scenario())
    assert events[-1] == MachineEvent(EventKind.BREW_ERROR, {"reason": reason.value, "pour": 2})


def test_the_tank_running_low_mid_brew_ends_it_as_no_water() -> None:
    studio = SimulatedStudio()
    studio.at_pour(2, lambda machine: setattr(machine, "water_low", True))
    driver = real_driver(studio)

    async def scenario() -> list[MachineEvent]:
        stream = driver.events()
        await driver.load_recipe(RECIPE)
        await driver.start()
        events = await collect_until(stream)
        await studio.wait_until_idle()
        return events

    events = asyncio.run(scenario())
    assert events[-1] == MachineEvent(EventKind.BREW_ERROR, {"reason": "no_water", "pour": 2})
    assert details(events, EventKind.WATER_LEVEL) == [{"low": True}]


def test_the_whole_bean_path_shows_water_before_the_grinder() -> None:
    studio = SimulatedStudio()
    studio.play_whole_bean_path()
    driver = real_driver(studio)

    async def scenario() -> list[MachineEvent]:
        stream = driver.events()
        await driver.load_recipe(RECIPE)
        await driver.start()
        return await collect_until(stream)

    kinds = shown(asyncio.run(scenario()))
    assert kinds.index(EventKind.WATERING_STARTED) < kinds.index(EventKind.GRINDER_RAN)


@pytest.mark.parametrize("took_it", [False, True])
def test_an_unanswered_start_is_never_sent_again(took_it: bool) -> None:
    studio = SimulatedStudio()
    studio.stay_silent_next("start", took_it=took_it)
    driver = real_driver(studio)

    async def scenario() -> None:
        await driver.load_recipe(RECIPE)
        with pytest.raises(MachineNoReplyError):
            await driver.start()
        await studio.wait_until_idle()

    asyncio.run(scenario())
    assert studio.received == ["load_recipe", "start"]
    assert studio.accepted == (["load_recipe", "start"] if took_it else ["load_recipe"])


@pytest.mark.parametrize("make", [real_driver, SimulatedDriver])
def test_both_drivers_report_a_refusal_the_same_way(
    make: "type[SimulatedDriver] | object",
) -> None:
    studio = SimulatedStudio()
    studio.water_low = True
    driver: MachineDriver = make(studio)  # type: ignore[operator]
    with pytest.raises(MachineRefusedError) as caught:
        asyncio.run(driver.load_recipe(RECIPE))
    assert caught.value.reasons == (CommandRefusal.NO_WATER,)
    assert caught.value.water_needed_ml == 225.0
    assert caught.value.code == 0x000040


@pytest.mark.parametrize("command", ["load_recipe", "start", "stop"])
def test_the_simulator_can_leave_any_command_unanswered(command: str) -> None:
    studio = SimulatedStudio()
    driver = SimulatedDriver(studio)

    async def scenario() -> None:
        if command == "start":
            await driver.load_recipe(RECIPE)
        studio.stay_silent_next(command)
        send = {
            "load_recipe": lambda: driver.load_recipe(RECIPE),
            "start": driver.start,
            "stop": driver.stop,
        }[command]
        with pytest.raises(MachineNoReplyError):
            await send()

    asyncio.run(scenario())
    assert studio.received.count(command) == 1
    assert command not in studio.accepted


def test_stay_silent_next_names_a_known_command() -> None:
    with pytest.raises(ValueError, match="Unknown command"):
        SimulatedStudio().stay_silent_next("brew")


def test_a_silently_taken_stop_still_stops_the_brew() -> None:
    studio = SimulatedStudio(timing=BrewTiming(wall_s_per_s=0.001))
    driver = SimulatedDriver(studio)

    async def scenario() -> None:
        await driver.load_recipe(RECIPE)
        await driver.start()
        studio.stay_silent_next("stop", took_it=True)
        with pytest.raises(MachineNoReplyError):
            await driver.stop()
        await studio.wait_until_idle()

    asyncio.run(scenario())
    assert studio.accepted == ["load_recipe", "start", "stop"]
    assert EventKind.BREW_STOPPED in [event.kind for event in studio.emitted]
