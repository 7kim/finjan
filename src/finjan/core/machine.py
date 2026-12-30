"""What the hub knows about the machine right now, for every surface.

Core reads the machine's state through :class:`MachineStatusSource`.
:class:`DriverMachineStatus` reads it from a machine driver (the xBloom
Studio or the simulator) without touching the machine. Until the hub's entry
point has a machine to drive, it uses :class:`NoMachineDriver`, which reports
not connected and not busy. See ``docs/decisions/0013-hub-api-v1.md``.
"""

from dataclasses import dataclass
from typing import Protocol

from finjan.driver.firmware import TESTED_FIRMWARE, is_tested_firmware
from finjan.driver.interface import LinkState as LinkState  # noqa: PLC0414 - the API reads it here
from finjan.driver.interface import MachineDriver, MachineState

LINK_KEPT_S = 15 * 60
"""How long the Bluetooth link stays after the last brew or touch, so the next brew
starts sooner. The machine takes one link, so the xBloom app waits until then."""


def firmware_warning(version: str | None) -> str | None:
    """A plain warning when ``version`` isn't the firmware Finjan was tested on (NFR-07).

    None for the tested firmware, and when the machine reported no version.
    Every surface shows this same sentence, so the rule lives here once.
    """
    if version is None or is_tested_firmware(version):
        return None
    return (
        f"The machine runs firmware {version.strip()}, but Finjan was tested on "
        f"{TESTED_FIRMWARE}. Brews may be refused or behave differently until the "
        f"machine is updated to {TESTED_FIRMWARE}."
    )


@dataclass(frozen=True)
class MachineStatus:
    """The machine as the hub sees it."""

    connected: bool
    """True while the hub holds the machine's Bluetooth link."""
    firmware: str | None
    """The firmware version read on the last connect, or ``None`` before the first."""
    busy: bool
    """True while the machine is brewing or busy with something started at the machine."""
    water_low: bool | None = None
    """True when the tank's low-water switch read low on the machine's last report,
    with about 270 ml left (NFR-23). None before the machine has said."""
    link: LinkState | None = None
    """Where the Bluetooth link stands, with why the last connect failed. None with no machine."""

    @property
    def firmware_warning(self) -> str | None:
        """The warning to show when the firmware isn't the tested one; None otherwise."""
        return firmware_warning(self.firmware)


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
            water_low=status.water_low,
            link=status.link,
        )


class NoMachineDriver:
    """The machine status when the hub has no machine to drive: not connected, not busy."""

    async def machine_status(self) -> MachineStatus:
        """Always not connected, with no firmware read and nothing brewing."""
        return MachineStatus(connected=False, firmware=None, busy=False)
