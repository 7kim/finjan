"""The Bluetooth link opens on a touch and stays a while after the last use (decision 0063)."""

import asyncio
from collections.abc import Callable

import pytest
from sqlalchemy import Engine

from finjan.core.hub import Hub
from finjan.core.machine import LINK_KEPT_S, DriverMachineStatus, MachineStatus
from finjan.driver.interface import LinkState, MachineDriver, MachineState
from finjan.driver.simulator import SimulatedDriver, SimulatedStudio
from finjan.driver.xbloom_driver import XBloomDriver
from finjan.main import machine_driver
from tests.fake_hub import PI, READY, seeded_hub
from tests.fake_link import TESTED_INFO, FakeLinkFactory, LinkScript

KEPT = 0.05
WATER_ONLY = {
    "name": "Water",
    "dripper": "omni",
    "dose_g": 5,
    "grind": 0,
    "pours": [{"water_ml": 45, "temperature": 92, "flow_ml_s": 3.0}],
}
ENJOY = {"cmd": 40512}
LOW_WATER = 0x40


def hub_on(engine: Engine, driver: MachineDriver) -> Hub:
    """A hub with only the machine's link to look after: no brew queue."""
    hub = seeded_hub(engine).hub
    return Hub(engine, hub._sync, DriverMachineStatus(driver), driver=driver)


Make = Callable[[], MachineDriver]


@pytest.fixture(params=["real", "simulated"])
def make(request: pytest.FixtureRequest) -> Make:
    if request.param == "real":
        return lambda: XBloomDriver(FakeLinkFactory(), release_after_s=KEPT)
    return lambda: SimulatedDriver(release_after_s=KEPT)


def test_the_link_is_kept_for_15_minutes() -> None:
    assert LINK_KEPT_S == 15 * 60
    driver = machine_driver({"FINJAN_MACHINE": "xbloom", "FINJAN_BLUETOOTH_NAME": "XBLOOM T"})
    assert isinstance(driver, XBloomDriver)
    assert driver._release_after_s == LINK_KEPT_S


def test_a_touch_opens_the_link_and_it_goes_after_a_while(engine: Engine, make: Make) -> None:
    hub = hub_on(engine, make())

    async def scenario() -> None:
        assert (await hub.machine_status()).link is LinkState.DISCONNECTED
        opened = await hub.connect_machine()
        assert (opened.connected, opened.link) == (True, LinkState.CONNECTED)
        await asyncio.sleep(KEPT * 0.6)
        await hub.connect_machine()  # another touch starts the wait again
        await asyncio.sleep(KEPT * 0.6)
        assert (await hub.machine_status()).connected
        await asyncio.sleep(KEPT * 2)
        assert not (await hub.machine_status()).connected

    asyncio.run(scenario())


def test_disconnect_and_the_hub_stopping_let_the_link_go_at_once(
    engine: Engine, make: Make
) -> None:
    hub = hub_on(engine, make())

    async def scenario() -> None:
        await hub.connect_machine()
        assert (await hub.disconnect_machine()).link is LinkState.DISCONNECTED
        await hub.connect_machine()
        await hub.close()
        assert not (await hub.machine_status()).connected

    asyncio.run(scenario())


def test_a_machine_that_cant_be_reached_is_a_status_not_an_error(engine: Engine) -> None:
    factory = FakeLinkFactory(LinkScript(open_error=OSError("no such device")))
    hub = hub_on(engine, XBloomDriver(factory))

    async def scenario() -> None:
        status = await hub.connect_machine()
        assert not status.connected
        assert status.link in (LinkState.NOT_FOUND, LinkState.FAILED)

    asyncio.run(scenario())


def test_a_hub_with_no_machine_has_no_link(engine: Engine) -> None:
    hub = seeded_hub(engine).hub
    alone = Hub(engine, hub._sync, hub._machine)
    assert asyncio.run(alone.connect_machine()).link is None
    assert asyncio.run(alone.disconnect_machine()).link is None


def test_the_link_stays_after_a_brew_ends_then_goes() -> None:
    async def scenario() -> None:
        factory = FakeLinkFactory()
        driver = XBloomDriver(factory, release_after_s=KEPT)
        await driver.connect()
        await driver.load_recipe(WATER_ONLY)
        await driver.start()
        await driver.release()
        await asyncio.sleep(KEPT * 2)
        assert len(factory.open_links) == 1  # a running brew keeps it, however long
        await driver.disconnect()
        assert len(factory.open_links) == 1
        await factory.links[0].notify(ENJOY)
        assert len(factory.open_links) == 1
        await asyncio.sleep(KEPT * 2)
        assert factory.open_links == []

    asyncio.run(scenario())


def test_disconnect_doesnt_wait_for_a_recipe_the_machine_refused_to_start() -> None:
    async def scenario() -> None:
        factory = FakeLinkFactory(LinkScript(refuse={"start": LOW_WATER}))
        driver = XBloomDriver(factory, release_after_s=60)
        await driver.load_recipe(WATER_ONLY)
        with pytest.raises(Exception, match="short of water"):
            await driver.start()
        await driver.disconnect()
        assert factory.open_links == []

    asyncio.run(scenario())


def test_a_brew_on_a_kept_link_reads_the_machine_again() -> None:
    async def scenario() -> None:
        factory = FakeLinkFactory(LinkScript(machine_info={**TESTED_INFO, "water_enough": 0}))
        driver = XBloomDriver(factory, release_after_s=60)
        assert (await driver.connect()).water_low is True
        await driver.release()
        factory.links[0].script.machine_info = {
            **TESTED_INFO,
            "water_enough": 1,
            "system_status": 3,
        }
        status = await driver.connect()
        assert (status.water_low, status.machine_state) == (False, MachineState.BUSY)
        assert len(factory.links) == 1
        await driver.disconnect()

    asyncio.run(scenario())


def test_a_kept_link_that_stopped_answering_is_replaced_before_a_brew() -> None:
    async def scenario() -> None:
        factory = FakeLinkFactory()
        driver = XBloomDriver(factory, release_after_s=60)
        await driver.connect()
        await driver.release()
        factory.links[0].script.machine_info = None
        assert (await driver.connect()).link is LinkState.CONNECTED
        assert [link.is_connected for link in factory.links] == [False, True]
        assert factory.links[0].sent == []
        await driver.disconnect()

    asyncio.run(scenario())


def test_the_link_cant_be_let_go_during_a_brew(engine: Engine) -> None:
    seeded = seeded_hub(engine)
    hub, driver = seeded.hub, seeded.driver
    hub._driver = driver

    async def scenario() -> None:
        await hub.start_brew("r-1", "key-1", source=PI, ready=READY)
        await hub.disconnect_machine()
        assert driver.status().link is LinkState.CONNECTED

    asyncio.run(scenario())


def test_the_queue_passes_on_everything_the_machine_said(engine: Engine) -> None:
    seeded = seeded_hub(engine)
    seeded.machine.status = MachineStatus(
        connected=True, firmware="V12.0D.500", busy=False, water_low=True, link=LinkState.CONNECTED
    )
    assert asyncio.run(seeded.hub.machine_status()) == seeded.machine.status


def test_the_simulated_studio_is_free_for_another_link_after_disconnect() -> None:
    async def scenario() -> None:
        studio = SimulatedStudio()
        first = SimulatedDriver(studio, release_after_s=60)
        await first.connect()
        await first.release()
        await first.disconnect()
        assert (await SimulatedDriver(studio).connect()).link is LinkState.CONNECTED

    asyncio.run(scenario())
