"""A Bluetooth drop during a brew, and a machine still brewing after a restart (#117)."""

import asyncio
from collections.abc import Callable, Mapping

import pytest
from sqlalchemy import Engine

from finjan.core.brewing import (
    Brewer,
    BrewFailure,
    BrewRecord,
    BrewStatus,
    wait_out_running_brew,
)
from finjan.core.hub import Hub
from finjan.core.machine import DriverMachineStatus, NoMachineDriver
from finjan.core.storage import migrate
from finjan.core.sync import SyncResult, SyncTrigger
from finjan.driver.brew_events import ENJOY, MACHINE_ACTIVITY, says_brew_over, says_brewing
from finjan.driver.interface import EventKind, LinkState, MachineDriver, MachineState
from finjan.driver.simulator import (
    BrewTiming,
    SimulatedDriver,
    SimulatedStudio,
    simulated_link_factory,
)
from finjan.driver.xbloom_driver import XBloomDriver
from tests.fake_link import TESTED_INFO, FakeLinkFactory, LinkScript
from tests.sim_helpers import NO_GRIND_RECIPE, RECIPE, collect_until
from tests.test_brew import RECIPE_ID, keep_local_copy

LOST = frozenset({EventKind.LINK_LOST})
BREWING_INFO = {**TESTED_INFO, "system_status": 3, "ui_state": 35}


async def until(done: Callable[[], bool]) -> None:
    async with asyncio.timeout(3):
        while not done():
            await asyncio.sleep(0.005)


# --- A drop during a brew ----------------------------------------------------


def test_a_drop_during_a_brew_is_reported_without_asking_for_the_status() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        await driver.load_recipe(RECIPE)
        await driver.start()
        stream = driver.events()
        factory.links[0].drop()
        events = await collect_until(stream, LOST, timeout_s=2)
        assert [event.kind for event in events] == [EventKind.LINK_LOST]
        assert driver.status().link is LinkState.DISCONNECTED
        assert driver.status().machine_state is None

    asyncio.run(scenario())


def test_a_drop_ends_the_brew_in_history_on_the_real_driver(engine: Engine) -> None:
    migrate(engine)
    keep_local_copy(engine)
    studio = SimulatedStudio()
    studio.at_pour(2, lambda machine: machine.drop_link())

    async def scenario() -> BrewRecord:
        run = await Brewer(engine, XBloomDriver(simulated_link_factory(studio))).brew(RECIPE_ID)
        async with asyncio.timeout(3):
            return await run.ended()

    ended = asyncio.run(scenario())
    assert ended.status is BrewStatus.FAILED
    assert ended.failure is BrewFailure.LINK_LOST
    assert studio.received == ["load_recipe", "start"]


def test_a_silent_link_counts_as_dropped_and_is_let_go() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory, watch_every_s=0.01, silent_after_s=0.2)
        await driver.load_recipe(RECIPE)
        await driver.start()
        stream = driver.events()
        # Any report from the machine keeps the link.
        for _ in range(6):
            await asyncio.sleep(0.05)
            await factory.links[0].notify({"cmd": 9999})
        assert driver.status().link is LinkState.CONNECTED
        await collect_until(stream, LOST, timeout_s=2)
        await until(lambda: factory.open_links == [])
        assert driver.status().link is LinkState.DISCONNECTED

    asyncio.run(scenario())


def test_an_idle_link_may_be_silent() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory, watch_every_s=0.01, silent_after_s=0.03)
        await driver.connect()
        await asyncio.sleep(0.15)
        assert driver.status().link is LinkState.CONNECTED

    asyncio.run(scenario())


# --- What the machine says it is doing ---------------------------------------


@pytest.mark.parametrize(
    ("info", "brewing"),
    [
        ({"system_status": 3, "ui_state": 35}, True),
        ({"system_status": 12, "ui_state": 12}, True),
        ({"ui_state": 31}, True),
        ({"system_status": 0, "ui_state": 35}, False),  # the system status decides
        ({"system_status": 0, "ui_state": 65}, False),
        ({"system_status": 9, "ui_state": 77}, False),
        ({}, False),
    ],
)
def test_the_status_reply_says_whether_a_brew_runs(
    info: Mapping[str, object], brewing: bool
) -> None:
    assert says_brewing(info) is brewing


def test_only_an_end_or_a_resting_screen_says_a_brew_is_over() -> None:
    assert says_brew_over({"cmd": ENJOY})
    assert says_brew_over({"cmd": MACHINE_ACTIVITY, "activity": 1})
    assert not says_brew_over({"cmd": MACHINE_ACTIVITY, "activity": 35})
    assert not says_brew_over({"cmd": 40523, "water_ml": 1.0})


# --- After a hub restart -----------------------------------------------------


@pytest.mark.parametrize("real_driver", [True, False])
def test_a_machine_still_brewing_after_a_restart_is_waited_out(
    engine: Engine, real_driver: bool
) -> None:
    migrate(engine)
    keep_local_copy(engine)
    studio = SimulatedStudio(timing=BrewTiming(wall_s_per_s=0.01))

    async def scenario() -> None:
        before = SimulatedDriver(studio)
        await before.load_recipe(NO_GRIND_RECIPE)
        await before.start()
        studio.drop_link()  # the old hub is gone; the machine brews on

        driver: MachineDriver = (
            XBloomDriver(simulated_link_factory(studio), watch_every_s=0.01)
            if real_driver
            else SimulatedDriver(studio)
        )
        waiting = asyncio.create_task(wait_out_running_brew(driver, check_every_s=0.01))
        await until(lambda: driver.status().machine_state is MachineState.BUSY)

        # Every surface reads it as busy, and another brew is refused.
        assert (await DriverMachineStatus(driver).machine_status()).busy
        refused = (await Brewer(engine, driver).brew(RECIPE_ID)).started
        assert refused.failure is BrewFailure.MACHINE_BUSY
        assert studio.brewing
        assert studio.link_open

        async with asyncio.timeout(5):
            await waiting
        await until(lambda: not studio.brewing and not studio.link_open)
        assert studio.received == ["load_recipe", "start"]  # nothing from the new hub

    asyncio.run(scenario())


def test_an_idle_machine_after_a_restart_is_let_go_at_once() -> None:
    studio = SimulatedStudio()
    asyncio.run(wait_out_running_brew(XBloomDriver(simulated_link_factory(studio))))
    assert studio.link_opens == 1
    assert not studio.link_open
    assert studio.received == []


def test_a_machine_that_cant_be_reached_after_a_restart_is_left_alone() -> None:
    studio = SimulatedStudio()
    studio.powered_on = False
    asyncio.run(wait_out_running_brew(XBloomDriver(simulated_link_factory(studio))))
    assert studio.received == []


def test_the_wait_ends_when_the_end_is_never_heard() -> None:
    factory = FakeLinkFactory(LinkScript(machine_info=BREWING_INFO))
    driver = XBloomDriver(factory)
    asyncio.run(wait_out_running_brew(driver, check_every_s=0.01, give_up_after_s=0.05))
    assert factory.open_links == []
    assert factory.links[0].sent == []


def test_the_hub_runs_its_start_check_with_the_timed_work(engine: Engine) -> None:
    ran = asyncio.Event()

    class Sync:
        async def sync_now(self, profile: str = "hakim") -> SyncResult:
            return SyncResult(profile, SyncTrigger.ON_DEMAND, ok=True)

        async def run_on_timer(self) -> None:
            await asyncio.Event().wait()

    async def check() -> None:
        ran.set()

    async def scenario() -> None:
        hub = Hub(engine, Sync(), NoMachineDriver(), at_start=check)  # type: ignore[arg-type]
        task = asyncio.create_task(hub.run_background())
        async with asyncio.timeout(2):
            await ran.wait()
        assert not task.done()
        task.cancel()

    asyncio.run(scenario())
