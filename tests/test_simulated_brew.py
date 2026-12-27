"""Integration: a whole brew against the simulated xBloom Studio, through the driver interface.

This is the test #10 asks for: the hub's side sees only ``MachineDriver``,
exactly as it will with the real machine.
"""

import asyncio

from finjan.driver.interface import EventKind, LinkState, MachineDriver, MachineState
from finjan.driver.simulator import SimulatedDriver, SimulatedStudio
from tests.sim_helpers import RECIPE, brew_kinds, collect_until


async def brew(driver: MachineDriver) -> None:
    """What the hub will do for one brew: check the machine, load, start, follow it."""
    stream = driver.events()
    status = await driver.connect()
    assert status.link is LinkState.CONNECTED
    assert status.firmware_tested is True
    assert status.machine_state is MachineState.STANDBY
    assert status.water_low is False

    await driver.load_recipe(RECIPE)
    await driver.start()
    assert driver.status().machine_state is MachineState.BUSY

    events = await collect_until(stream)
    await driver.disconnect()

    assert brew_kinds(events) == [
        EventKind.CONNECTED,
        EventKind.FIRMWARE,
        EventKind.GRINDER_STARTED,
        EventKind.GRINDER_RAN,
        EventKind.WATERING_STARTED,
        EventKind.POUR,
        EventKind.POUR,
        EventKind.POUR,
        EventKind.BREW_FINISHED,
    ]
    assert events[-1].detail == {"grams": 225.0, "seconds": 122.5}
    assert driver.status().link is LinkState.DISCONNECTED


def test_a_full_brew_runs_against_the_simulated_studio() -> None:
    studio = SimulatedStudio()
    asyncio.run(brew(SimulatedDriver(studio)))
    assert studio.accepted == ["load_recipe", "start"]
    assert studio.state is MachineState.STANDBY
    assert not studio.link_open
    assert studio.link_opens == 1
