"""What the hub knows about the machine right now, for every surface.

Core reads the machine's state through :class:`MachineStatusSource`.
:class:`DriverMachineStatus` reads it from a machine driver (the xBloom
Studio or the simulator) without touching the machine. Until the hub's entry
point has a machine to drive, it uses :class:`NoMachineDriver`, which reports
not connected and not busy. See ``docs/decisions/0013-hub-api-v1.md``.
"""

from dataclasses import dataclass
from typing import Protocol

from finjan.driver.interface import LinkState, MachineDriver, MachineState


@dataclass(frozen=True)
class MachineStatus:
    """The machine as the hub sees it."""

    connected: bool
    """True while the hub holds the machine's Bluetooth link."""
    firmware: str | None
    """The firmware version read on the last connect, or ``None`` before the first."""
    busy: bool
    """True while the machine is brewing or busy with something started at the machine."""


class MachineStatusSource(Protocol):
    """Where core reads the machine's state: a driver, or a fake in tests."""

    async def machine_status(self) -> MachineStatus:
        """The machine's state now. Never connects to the machine just to answer."""
        ...


class DriverMachineStatus:
    """The machine status from a machine driver's last known state. Does no I/O."""

    def __init__(self, driver: MachineDriver) -> None:
        self._driver = driver

    async def machine_status(self) -> MachineStatus:
        """Connected while the link is up; busy while the machine says it is."""
        status = self._driver.status()
        return MachineStatus(
            connected=status.link == LinkState.CONNECTED,
            firmware=status.firmware_version,
            busy=status.machine_state == MachineState.BUSY,
        )


class NoMachineDriver:
    """The machine status when the hub has no machine to drive: not connected, not busy."""

    async def machine_status(self) -> MachineStatus:
        """Always not connected, with no firmware read and nothing brewing."""
        return MachineStatus(connected=False, firmware=None, busy=False)
