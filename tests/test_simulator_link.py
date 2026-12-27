"""The real driver connects to the simulated machine over a simulated link."""

import asyncio

import pytest

from finjan.driver.interface import (
    EventKind,
    LinkState,
    MachineHeldError,
    MachineNotFoundError,
)
from finjan.driver.simulator import SimulatedDriver, SimulatedStudio, simulated_link_factory
from finjan.driver.xbloom_driver import XBloomDriver
from tests.sim_helpers import collect_until


def test_the_real_driver_reads_the_simulated_firmware() -> None:
    async def scenario() -> None:
        studio = SimulatedStudio(firmware_version="V12.0D.400")
        driver = XBloomDriver(simulated_link_factory(studio))
        status = await driver.connect()
        assert status.link is LinkState.CONNECTED
        assert status.firmware_version == "V12.0D.400"
        assert status.firmware_tested is False
        assert studio.link_open
        await driver.disconnect()
        assert not studio.link_open

    asyncio.run(scenario())


def test_a_machine_that_doesnt_answer_the_status_request_has_no_firmware() -> None:
    async def scenario() -> None:
        driver = XBloomDriver(simulated_link_factory(SimulatedStudio(firmware_version=None)))
        status = await driver.connect()
        assert status.firmware_version is None
        assert status.firmware_tested is None

    asyncio.run(scenario())


def test_the_real_driver_sees_a_held_link_on_the_simulator() -> None:
    async def scenario() -> None:
        studio = SimulatedStudio()
        studio.hold_link()
        driver = XBloomDriver(simulated_link_factory(studio))
        with pytest.raises(MachineHeldError):
            await driver.connect()
        assert driver.status().link is LinkState.HELD_ELSEWHERE

    asyncio.run(scenario())


def test_the_real_driver_finds_no_switched_off_simulator() -> None:
    async def scenario() -> None:
        studio = SimulatedStudio()
        studio.switch_off()
        driver = XBloomDriver(simulated_link_factory(studio))
        with pytest.raises(MachineNotFoundError):
            await driver.connect()

    asyncio.run(scenario())


def test_the_simulator_has_one_link_whichever_driver_holds_it() -> None:
    async def scenario() -> None:
        studio = SimulatedStudio()
        real = XBloomDriver(simulated_link_factory(studio))
        await real.connect()
        with pytest.raises(MachineHeldError):
            await SimulatedDriver(studio).connect()
        await real.disconnect()
        assert (await SimulatedDriver(studio).connect()).link is LinkState.CONNECTED

    asyncio.run(scenario())


def test_the_real_driver_hears_the_low_water_switch() -> None:
    async def scenario() -> None:
        studio = SimulatedStudio()
        driver = XBloomDriver(simulated_link_factory(studio))
        stream = driver.events()
        await driver.connect()
        studio.water_low = True
        events = await collect_until(stream, frozenset({EventKind.MACHINE_NOTICE}))
        assert events[-1].detail == {"cmd": 40522, "water_enough": 0}

    asyncio.run(scenario())


def test_the_real_driver_notices_a_dropped_simulated_link() -> None:
    async def scenario() -> None:
        studio = SimulatedStudio()
        driver = XBloomDriver(simulated_link_factory(studio))
        await driver.connect()
        studio.drop_link()
        status = driver.status()
        assert status.link is LinkState.DISCONNECTED
        assert status.detail is not None
        assert "dropped" in status.detail

    asyncio.run(scenario())
