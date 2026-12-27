"""The simulated xBloom Studio: its states, refusals, brew events and scripted scenarios."""

import asyncio
import logging
from collections.abc import Mapping

import pytest

from finjan.driver.events import Subscription
from finjan.driver.firmware import TESTED_FIRMWARE
from finjan.driver.interface import (
    BrewErrorReason,
    CommandRefusal,
    EventKind,
    LinkState,
    MachineConnectError,
    MachineDriver,
    MachineEvent,
    MachineHeldError,
    MachineNotFoundError,
    MachineRefusedError,
    MachineState,
)
from finjan.driver.refusals import REFUSAL_CODES, refusal_code
from finjan.driver.simulator import (
    BrewTiming,
    SimulatedDriver,
    SimulatedPour,
    SimulatedRecipe,
    SimulatedStudio,
    parse_recipe,
)
from tests.sim_helpers import NO_GRIND_RECIPE, RECIPE, brew_kinds, collect_until, kinds


def queued(stream: object) -> list[MachineEvent]:
    """Every event waiting in a subscription, without waiting for more."""
    assert isinstance(stream, Subscription)
    events = []
    while not stream._queue.empty():
        events.append(stream._queue.get_nowait())
    return events


def link_up(studio: SimulatedStudio) -> bool:
    """Read afresh each time, so the type checker doesn't carry an earlier answer over."""
    return studio.link_open


def state_of(studio: SimulatedStudio) -> MachineState:
    return studio.state


def numbers(events: list[MachineEvent], kind: EventKind, key: str) -> list[float]:
    values = [event.detail[key] for event in events if event.kind is kind]
    assert all(isinstance(value, float) for value in values)
    return [float(value) for value in values if isinstance(value, float)]


def details(events: list[MachineEvent], kind: EventKind) -> list[Mapping[str, object]]:
    return [event.detail for event in events if event.kind is kind]


# --- The interface ------------------------------------------------------------


def test_the_simulated_driver_implements_the_interface() -> None:
    driver: MachineDriver = SimulatedDriver()
    assert isinstance(driver, MachineDriver)


def test_a_new_studio_is_on_standby_with_water_and_the_tested_firmware() -> None:
    studio = SimulatedStudio()
    assert state_of(studio) is MachineState.STANDBY
    assert studio.water_low is False
    assert studio.firmware_version == TESTED_FIRMWARE
    assert not link_up(studio)


# --- The link and the firmware --------------------------------------------------


def test_connect_reads_the_firmware_and_holds_the_link() -> None:
    async def scenario() -> None:
        driver = SimulatedDriver()
        stream = driver.events()
        status = await driver.connect()
        assert status.link is LinkState.CONNECTED
        assert status.firmware_version == TESTED_FIRMWARE
        assert status.firmware_tested is True
        assert status.machine_state is MachineState.STANDBY
        assert status.water_low is False
        assert link_up(driver.studio)
        assert kinds(queued(stream)) == [EventKind.CONNECTED, EventKind.FIRMWARE]

        await driver.connect()  # a second connect reuses the link
        assert driver.studio.link_opens == 1

        await driver.disconnect()
        assert driver.status().link is LinkState.DISCONNECTED
        assert driver.status().machine_state is None
        assert not link_up(driver.studio)
        assert kinds(queued(stream)) == [EventKind.DISCONNECTED]
        await driver.disconnect()  # safe twice

    asyncio.run(scenario())


def test_tests_can_set_the_firmware_and_an_untested_one_warns(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def scenario() -> None:
        driver = SimulatedDriver(SimulatedStudio(firmware_version="V12.0D.600"))
        status = await driver.connect()
        assert status.firmware_version == "V12.0D.600"
        assert status.firmware_tested is False

        await driver.disconnect()
        driver.studio.firmware_version = None
        status = await driver.connect()
        assert status.firmware_version is None
        assert status.firmware_tested is None

    with caplog.at_level(logging.WARNING, logger="finjan.driver.firmware"):
        asyncio.run(scenario())
    assert "V12.0D.600" in caplog.text
    assert "did not report its firmware" in caplog.text


def test_a_link_held_by_another_device_gives_the_held_error() -> None:
    async def scenario() -> None:
        driver = SimulatedDriver()
        driver.studio.hold_link()
        stream = driver.events()
        with pytest.raises(MachineHeldError, match="held by another device"):
            await driver.connect()
        status = driver.status()
        assert status.link is LinkState.HELD_ELSEWHERE
        assert status.detail is not None
        assert "xBloom app" in status.detail
        [failed] = queued(stream)
        assert failed.kind is EventKind.CONNECT_FAILED
        assert failed.detail["state"] == "held_elsewhere"

        # Commands that need the link fail the same way.
        with pytest.raises(MachineHeldError):
            await driver.load_recipe(RECIPE)

        driver.studio.release_link()
        assert (await driver.connect()).link is LinkState.CONNECTED

    asyncio.run(scenario())


def test_another_device_cant_take_the_link_while_finjan_holds_it() -> None:
    async def scenario() -> None:
        driver = SimulatedDriver()
        await driver.connect()
        with pytest.raises(RuntimeError, match="Finjan holds the link"):
            driver.studio.hold_link()
        # A second driver on the same machine finds the link taken.
        with pytest.raises(MachineHeldError):
            await SimulatedDriver(driver.studio).connect()

    asyncio.run(scenario())


def test_a_switched_off_machine_is_not_found() -> None:
    async def scenario() -> None:
        driver = SimulatedDriver()
        driver.studio.switch_off()
        with pytest.raises(MachineNotFoundError):
            await driver.connect()
        assert driver.status().link is LinkState.NOT_FOUND
        driver.studio.switch_on()
        assert (await driver.connect()).link is LinkState.CONNECTED

    asyncio.run(scenario())


def test_a_dropped_link_is_reported() -> None:
    async def scenario() -> None:
        driver = SimulatedDriver()
        stream = driver.events()
        await driver.connect()
        queued(stream)
        driver.studio.drop_link()
        driver.studio.drop_link()  # nothing left to drop
        assert kinds(queued(stream)) == [EventKind.LINK_LOST]
        status = driver.status()
        assert status.link is LinkState.DISCONNECTED
        assert status.detail is not None
        assert "dropped" in status.detail

    asyncio.run(scenario())


def test_the_studio_refuses_commands_from_whoever_lacks_the_link() -> None:
    studio = SimulatedStudio()
    with pytest.raises(MachineConnectError):
        studio.load_recipe(object(), RECIPE)
    studio.close_link(object())  # letting go of a link it never held is fine


# --- States and refusals --------------------------------------------------------


def refused(driver: SimulatedDriver, command: str = "load_recipe") -> MachineRefusedError:
    async def load() -> None:
        await driver.load_recipe(RECIPE)

    commands = {"load_recipe": load, "start": driver.start, "stop": driver.stop}

    async def scenario() -> MachineRefusedError:
        with pytest.raises(MachineRefusedError) as caught:
            await commands[command]()
        return caught.value

    return asyncio.run(scenario())


def test_low_water_refuses_a_brew_with_the_machines_water_code() -> None:
    driver = SimulatedDriver()
    driver.studio.water_low = True
    error = refused(driver)
    assert error.command == "load_recipe"
    assert error.reason is CommandRefusal.NO_WATER
    assert error.code == 0x000040
    # The link was let go after the refused command.
    assert not link_up(driver.studio)


def test_off_the_standby_screen_refuses_with_the_home_screen_code() -> None:
    driver = SimulatedDriver()
    driver.studio.leave_standby()
    assert state_of(driver.studio) is MachineState.NOT_ON_STANDBY
    error = refused(driver)
    assert error.reason is CommandRefusal.NOT_ON_HOME_SCREEN
    assert error.code == 0x000800
    driver.studio.go_to_standby()
    assert state_of(driver.studio) is MachineState.STANDBY


def test_a_busy_machine_refuses_with_the_busy_code() -> None:
    driver = SimulatedDriver()
    driver.studio.busy_elsewhere = True
    assert state_of(driver.studio) is MachineState.BUSY
    error = refused(driver)
    assert error.reason is CommandRefusal.MACHINE_BUSY
    assert error.code == 0x800000


def test_several_conditions_are_ored_and_read_as_the_machine_reads_them() -> None:
    driver = SimulatedDriver()
    driver.studio.water_low = True
    driver.studio.leave_standby()
    error = refused(driver)
    assert error.code == 0x000840
    assert error.reason is CommandRefusal.NO_WATER


def test_a_recipe_the_machine_cant_run_is_rejected() -> None:
    driver = SimulatedDriver()
    bad = {**RECIPE, "pours": []}

    async def scenario() -> None:
        with pytest.raises(MachineRefusedError) as caught:
            await driver.load_recipe(bad)
        assert caught.value.reason is CommandRefusal.RECIPE_REJECTED
        assert caught.value.code == 0x400000

    asyncio.run(scenario())


def test_start_with_nothing_loaded_is_refused() -> None:
    error = refused(SimulatedDriver(), "start")
    assert error.reason is CommandRefusal.MACHINE_BUSY


@pytest.mark.parametrize("reason", [CommandRefusal.NOT_READY, CommandRefusal.RESTORE_INCOMPLETE])
def test_a_scripted_refusal_uses_the_machines_code(reason: CommandRefusal) -> None:
    driver = SimulatedDriver()
    driver.studio.refuse_next(reason, "load_recipe")
    error = refused(driver)
    assert error.reason is reason
    assert error.code == REFUSAL_CODES[reason]

    # It refuses only once.
    asyncio.run(driver.load_recipe(RECIPE))
    assert driver.studio.accepted == ["load_recipe"]


def test_a_scripted_refusal_waits_for_its_command() -> None:
    driver = SimulatedDriver()
    driver.studio.refuse_next(CommandRefusal.NOT_READY, "start")

    async def scenario() -> None:
        await driver.load_recipe(RECIPE)  # not this one
        with pytest.raises(MachineRefusedError) as caught:
            await driver.start()
        assert caught.value.reason is CommandRefusal.NOT_READY

    asyncio.run(scenario())


def test_a_scripted_refusal_for_any_command_and_for_stop() -> None:
    driver = SimulatedDriver()
    driver.studio.refuse_next(CommandRefusal.MACHINE_BUSY)
    assert refused(driver, "stop").code == REFUSAL_CODES[CommandRefusal.MACHINE_BUSY]
    with pytest.raises(ValueError, match="Unknown command"):
        driver.studio.refuse_next(CommandRefusal.NOT_READY, "brew")


def test_a_scripted_refusal_adds_to_the_machines_own() -> None:
    driver = SimulatedDriver()
    driver.studio.water_low = True
    driver.studio.refuse_next(CommandRefusal.RECIPE_REJECTED)
    error = refused(driver)
    assert error.code == refusal_code(CommandRefusal.NO_WATER, CommandRefusal.RECIPE_REJECTED)


def test_stop_when_idle_is_accepted_and_does_nothing() -> None:
    driver = SimulatedDriver()
    asyncio.run(driver.stop())
    assert driver.studio.accepted == ["stop"]
    assert not link_up(driver.studio)


def test_the_water_switch_is_sent_on_every_change() -> None:
    async def scenario() -> None:
        driver = SimulatedDriver()
        stream = driver.events()
        await driver.connect()
        queued(stream)
        driver.studio.water_low = True
        driver.studio.water_low = True  # no change, nothing sent
        assert driver.status().water_low is True
        driver.studio.water_low = False
        assert details(queued(stream), EventKind.WATER_LEVEL) == [{"low": True}, {"low": False}]

    asyncio.run(scenario())


# --- Brews ----------------------------------------------------------------------


def run_brew(studio: SimulatedStudio, recipe: Mapping[str, object] = RECIPE) -> list[MachineEvent]:
    """Load and start ``recipe`` on ``studio`` and return its events up to the end."""

    async def scenario() -> list[MachineEvent]:
        driver = SimulatedDriver(studio)
        stream = driver.events()
        await driver.load_recipe(recipe)
        await driver.start()
        events = await collect_until(stream)
        await studio.wait_until_idle()
        return events

    return asyncio.run(scenario())


def test_a_brew_emits_every_brew_event_in_order() -> None:
    events = run_brew(SimulatedStudio())
    brew = brew_kinds(events)
    # Each command opens and lets go of the link, then the brew holds it to the end.
    assert brew[:4] == [
        EventKind.CONNECTED,
        EventKind.FIRMWARE,
        EventKind.DISCONNECTED,
        EventKind.CONNECTED,
    ]
    assert brew[5:] == [
        EventKind.GRINDER_STARTED,
        EventKind.GRINDER_RAN,
        EventKind.WATERING_STARTED,
        EventKind.POUR,
        EventKind.POUR,
        EventKind.POUR,
        EventKind.BREW_FINISHED,
    ]
    assert details(events, EventKind.POUR) == [
        {"pour": 1, "pours": 3, "target_temperature": 93.0},
        {"pour": 2, "pours": 3, "target_temperature": 93.0},
        {"pour": 3, "pours": 3, "target_temperature": 93.0},
    ]
    assert details(events, EventKind.GRINDER_RAN) == [{"seconds": 7.5}]
    assert details(events, EventKind.BREW_FINISHED) == [{"grams": 225.0, "seconds": 122.5}]


def test_weight_rises_and_time_left_falls_to_zero() -> None:
    events = run_brew(SimulatedStudio())
    weights = numbers(events, EventKind.WEIGHT, "grams")
    assert weights == sorted(weights)
    assert weights[0] == 3.0
    assert weights[-1] == 225.0
    left = numbers(events, EventKind.TIME_LEFT, "seconds")
    assert left == sorted(left, reverse=True)
    assert left[-1] == 0.0


def test_a_recipe_with_no_grinding_skips_the_grinder() -> None:
    events = run_brew(SimulatedStudio(), NO_GRIND_RECIPE)
    assert EventKind.GRINDER_STARTED not in kinds(events)
    assert kinds(events)[-1] is EventKind.BREW_FINISHED


def test_the_whole_bean_path_pours_before_grinding_and_reports_no_error() -> None:
    studio = SimulatedStudio()
    studio.play_whole_bean_path()
    brew = brew_kinds(run_brew(studio))
    watering = brew.index(EventKind.WATERING_STARTED)
    assert watering < brew.index(EventKind.GRINDER_STARTED)
    assert brew.index(EventKind.GRINDER_STARTED) < brew.index(EventKind.GRINDER_RAN)
    assert EventKind.BREW_ERROR not in brew
    assert brew[-1] is EventKind.BREW_FINISHED


def test_a_fault_ends_the_brew_with_its_reason_and_pour() -> None:
    studio = SimulatedStudio()
    studio.fault_at_pour(2, BrewErrorReason.DOSE_WATER_ERROR)
    events = run_brew(studio)
    assert events[-1].kind is EventKind.BREW_ERROR
    assert events[-1].detail == {"reason": "dose_water_error", "pour": 2}
    assert state_of(studio) is MachineState.STANDBY
    assert not link_up(studio)


def test_a_fault_while_grinding_is_on_pour_zero() -> None:
    studio = SimulatedStudio()
    studio.fault_at_pour(0, BrewErrorReason.NO_BEANS)
    events = run_brew(studio)
    assert events[-1].detail == {"reason": "no_beans", "pour": 0}
    assert EventKind.WATERING_STARTED not in kinds(events)


def test_water_running_low_mid_brew_ends_it_with_no_water() -> None:
    studio = SimulatedStudio()
    studio.at_pour(3, lambda machine: setattr(machine, "water_low", True))
    events = run_brew(studio)
    assert {"low": True} in details(events, EventKind.WATER_LEVEL)
    assert events[-1].detail == {"reason": "no_water", "pour": 3}


def test_hooks_for_pours_a_brew_never_reached_are_dropped() -> None:
    studio = SimulatedStudio()
    studio.fault_at_pour(1, BrewErrorReason.GEAR_POSITION_ERROR)
    studio.fault_at_pour(3, BrewErrorReason.NO_BEANS)
    run_brew(studio)
    # The next brew runs clean.
    assert run_brew(studio)[-1].kind is EventKind.BREW_FINISHED
    with pytest.raises(ValueError, match="count from 1"):
        studio.at_pour(-1, lambda machine: None)


def test_a_fault_needs_a_brew() -> None:
    with pytest.raises(RuntimeError, match="during a brew"):
        SimulatedStudio().fault(BrewErrorReason.NO_WATER)


def test_the_machine_is_busy_while_brewing_and_refuses_a_second_brew() -> None:
    async def scenario() -> None:
        studio = SimulatedStudio(timing=BrewTiming(wall_s_per_s=0.001))
        driver = SimulatedDriver(studio)
        await driver.load_recipe(RECIPE)
        await driver.start()
        assert studio.brewing
        assert driver.status().machine_state is MachineState.BUSY
        with pytest.raises(MachineRefusedError) as caught:
            await driver.load_recipe(RECIPE)
        assert caught.value.reason is CommandRefusal.MACHINE_BUSY
        assert driver.status().link is LinkState.CONNECTED  # the brew still holds the link
        await studio.wait_until_idle()
        assert driver.status().link is LinkState.DISCONNECTED
        assert state_of(studio) is MachineState.STANDBY

    asyncio.run(scenario())


def test_stop_ends_a_running_brew() -> None:
    async def scenario() -> None:
        studio = SimulatedStudio(timing=BrewTiming(wall_s_per_s=0.001))
        driver = SimulatedDriver(studio)
        stream = driver.events()
        await driver.load_recipe(RECIPE)
        await driver.start()
        await asyncio.sleep(0.01)
        await driver.stop()
        events = await collect_until(stream)
        assert events[-1].kind is EventKind.BREW_STOPPED
        assert EventKind.BREW_FINISHED not in kinds(events)
        await studio.wait_until_idle()
        assert studio.accepted == ["load_recipe", "start", "stop"]
        assert state_of(studio) is MachineState.STANDBY

    asyncio.run(scenario())


def test_a_brew_keeps_running_without_a_listener_after_the_link_drops() -> None:
    async def scenario() -> None:
        studio = SimulatedStudio()
        driver = SimulatedDriver(studio)
        await driver.load_recipe(RECIPE)
        await driver.start()
        studio.drop_link()
        await studio.wait_until_idle()
        # The machine finished, though nobody heard it.
        assert studio.emitted[-1].kind is EventKind.BREW_FINISHED
        assert driver.status().link is LinkState.DISCONNECTED

    asyncio.run(scenario())


def test_switching_off_mid_brew_stops_it_and_drops_the_link() -> None:
    async def scenario() -> None:
        studio = SimulatedStudio(timing=BrewTiming(wall_s_per_s=0.001))
        driver = SimulatedDriver(studio)
        stream = driver.events()
        await driver.load_recipe(RECIPE)
        await driver.start()
        await asyncio.sleep(0.01)
        studio.switch_off()
        await studio.wait_until_idle()
        assert not studio.brewing
        assert studio.loaded_recipe is None
        assert EventKind.LINK_LOST in kinds(queued(stream))

    asyncio.run(scenario())


def test_wait_until_idle_returns_at_once_with_no_brew() -> None:
    asyncio.run(SimulatedStudio().wait_until_idle())


def test_a_connected_driver_keeps_the_link_after_the_brew() -> None:
    async def scenario() -> None:
        driver = SimulatedDriver()
        await driver.connect()
        await driver.load_recipe(RECIPE)
        await driver.start()
        await driver.studio.wait_until_idle()
        assert driver.status().link is LinkState.CONNECTED
        assert driver.studio.link_opens == 1

    asyncio.run(scenario())


# --- Reading recipes --------------------------------------------------------------


def test_parse_recipe_reads_finjans_recipe_shape() -> None:
    assert parse_recipe(RECIPE) == SimulatedRecipe(
        dose_g=15.0,
        grind=30,
        pours=(
            SimulatedPour(45.0, 3.0, 30.0, 93.0),
            SimulatedPour(90.0, 3.0, 10.0, 93.0),
            SimulatedPour(90.0, 3.0, 0.0, 93.0),
        ),
    )


@pytest.mark.parametrize(
    "change",
    [
        {"dose_g": None},
        {"dose_g": 0},
        {"dose_g": True},
        {"dose_g": float("nan")},
        {"grind": -1},
        {"pours": "45 ml"},
        {"pours": None},
        {"pours": [45]},
        {"pours": [{"water_ml": 0, "flow_ml_s": 3}]},
        {"pours": [{"water_ml": 45, "flow_ml_s": 0}]},
        {"pours": [{"water_ml": 45}]},
        {"pours": [{"water_ml": 45, "flow_ml_s": 3, "pause_s": -1}]},
        {"pours": [{"water_ml": 45, "flow_ml_s": 3}, {"water_ml": "a lot", "flow_ml_s": 3}]},
    ],
)
def test_the_machines_gate_rejects_what_it_cant_run(change: Mapping[str, object]) -> None:
    assert parse_recipe({**RECIPE, **change}) is None


def test_a_missing_grind_means_no_grinding() -> None:
    recipe = {key: value for key, value in RECIPE.items() if key != "grind"}
    parsed = parse_recipe(recipe)
    assert parsed is not None
    assert not parsed.grinds


def test_real_time_brews_take_wall_clock_time() -> None:
    timing = BrewTiming(grind_s_per_g=0.0, tick_s=1.0, wall_s_per_s=0.01)
    recipe = {"dose_g": 15.0, "grind": 0, "pours": [{"water_ml": 9.0, "flow_ml_s": 3.0}]}

    async def scenario() -> float:
        loop = asyncio.get_running_loop()
        studio = SimulatedStudio(timing=timing)
        driver = SimulatedDriver(studio)
        await driver.load_recipe(recipe)
        began = loop.time()
        await driver.start()
        await studio.wait_until_idle()
        return loop.time() - began

    # Three machine seconds at 10 ms each.
    assert asyncio.run(scenario()) >= 0.03
