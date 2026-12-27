"""What the hub knows about the machine right now, for every surface.

Core reads the machine's state through :class:`MachineStatusSource`. Until the
machine driver (#9) and the brew queue (#17) are wired in, the hub uses
:class:`NoMachineDriver`, which reports the machine as not connected and not
busy. See ``docs/decisions/0011-hub-api-v1.md``.
"""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class MachineStatus:
    """The machine as the hub sees it."""

    connected: bool
    """True while the hub holds the machine's Bluetooth link."""
    firmware: str | None
    """The firmware version read on the last connect, or ``None`` before the first."""
    busy: bool
    """True while a brew runs (FR-02)."""


class MachineStatusSource(Protocol):
    """Where core reads the machine's state: the driver and queue, or a fake in tests."""

    async def machine_status(self) -> MachineStatus:
        """The machine's state now. Never connects to the machine just to answer."""
        ...


class NoMachineDriver:
    """The machine status before the driver is wired in: not connected, not busy."""

    async def machine_status(self) -> MachineStatus:
        """Always not connected, with no firmware read and nothing brewing."""
        return MachineStatus(connected=False, firmware=None, busy=False)
