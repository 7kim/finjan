"""A simulated xBloom Studio, so every hub action can be tested without the machine.

The simulator stands in for the machine behind the driver interface (NFR-27),
and lets the restore test start a hub with no machine attached (NFR-12).

- :class:`SimulatedStudio`: the fake machine, with scriptable states and scenarios
- :class:`SimulatedDriver`: :class:`~finjan.driver.interface.MachineDriver` on it
- :func:`simulated_link_factory`: a link so the real driver can connect to it

Nothing here touches Bluetooth.
"""

from finjan.driver.simulator.driver import SimulatedDriver
from finjan.driver.simulator.sim_link import SimulatedLink, simulated_link_factory
from finjan.driver.simulator.studio import (
    BrewTiming,
    SimulatedPour,
    SimulatedRecipe,
    SimulatedStudio,
    parse_recipe,
)

__all__ = [
    "BrewTiming",
    "SimulatedDriver",
    "SimulatedLink",
    "SimulatedPour",
    "SimulatedRecipe",
    "SimulatedStudio",
    "parse_recipe",
    "simulated_link_factory",
]
