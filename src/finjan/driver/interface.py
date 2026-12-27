"""The machine driver interface (NFR-05, NFR-07).

The real xBloom Studio driver and the simulator (#10) both implement
:class:`MachineDriver`, so core code never knows which one it talks to.

Nothing here touches Bluetooth. The types are plain Python so that core can
use them without importing xBloom code.
"""

from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol, runtime_checkable

RecipeData = Mapping[str, object]
"""A recipe as the driver receives it. Its exact shape comes with #11 and #12."""


class LinkState(StrEnum):
    """Where the one Bluetooth link to the machine stands."""

    DISCONNECTED = "disconnected"
    """No link. This is the normal resting state: the link is let go when idle."""
    CONNECTING = "connecting"
    CONNECTED = "connected"
    HELD_ELSEWHERE = "held_elsewhere"
    """The last connect failed because another device or program holds the link."""
    NOT_FOUND = "not_found"
    """The last connect found no machine: off, out of range, or held elsewhere."""
    FAILED = "failed"
    """The last connect failed for another reason."""


@dataclass(frozen=True)
class MachineStatus:
    """A snapshot of the driver's view of the machine. Reading it does no I/O."""

    link: LinkState
    firmware_version: str | None = None
    """The firmware the machine reported on the last connect, if it answered."""
    firmware_tested: bool | None = None
    """True when that firmware is the one Finjan was tested on, None if unknown."""
    detail: str | None = None
    """A plain sentence on the last problem, for the screens to show."""


class EventKind(StrEnum):
    """What a :class:`MachineEvent` reports. #11 adds the brew events."""

    CONNECTED = "connected"
    DISCONNECTED = "disconnected"
    LINK_LOST = "link_lost"
    """The link dropped without Finjan letting it go."""
    CONNECT_FAILED = "connect_failed"
    FIRMWARE = "firmware"
    MACHINE_NOTICE = "machine_notice"
    """A decoded notification from the machine, passed on as it came."""


@dataclass(frozen=True)
class MachineEvent:
    """One thing the driver saw happen."""

    kind: EventKind
    detail: Mapping[str, object] = field(default_factory=dict)


class DriverError(Exception):
    """Base class for every error the driver raises."""


class MachineUnavailableError(DriverError):
    """The driver could not open the link to the machine."""

    state: LinkState = LinkState.FAILED


class MachineHeldError(MachineUnavailableError):
    """Another device or program holds the machine's only Bluetooth link."""

    state = LinkState.HELD_ELSEWHERE

    def __init__(self, message: str | None = None) -> None:
        super().__init__(
            message
            or (
                "The xBloom Studio is held by another device, such as the xBloom app. "
                "Close the app or turn off that phone's Bluetooth, then try again."
            )
        )


class MachineNotFoundError(MachineUnavailableError):
    """No machine answered. A held link looks like this too, so the message says so."""

    state = LinkState.NOT_FOUND

    def __init__(self, message: str | None = None) -> None:
        super().__init__(
            message
            or (
                "Finjan couldn't find the xBloom Studio. It may be switched off or out of "
                "range, or another device, such as the xBloom app, may be holding its "
                "only Bluetooth connection."
            )
        )


class MachineConnectError(MachineUnavailableError):
    """The link failed to open for a reason other than being held or not found."""

    state = LinkState.FAILED


@runtime_checkable
class MachineDriver(Protocol):
    """What every machine driver offers: the real machine and the simulator.

    The driver opens the link only when something needs the machine and lets it
    go afterwards, so the phone app can still use the machine (NFR-05).
    ``connect`` holds the link open until ``disconnect``; the command methods
    open it themselves when it isn't open.
    """

    async def connect(self) -> MachineStatus:
        """Open the link, read the firmware, and hold the link until ``disconnect``.

        Raises :class:`MachineHeldError` when another device holds the link,
        :class:`MachineNotFoundError` when no machine answers, and
        :class:`MachineConnectError` for other failures.
        """
        ...

    async def disconnect(self) -> None:
        """Let the link go. Safe to call when it is already closed."""
        ...

    def status(self) -> MachineStatus:
        """The driver's current view of the machine, without any I/O."""
        ...

    async def load_recipe(self, recipe: RecipeData) -> None:
        """Send a recipe to the machine without starting it."""
        ...

    async def start(self) -> None:
        """Start the recipe that was loaded."""
        ...

    async def stop(self) -> None:
        """Stop the brew that is running."""
        ...

    def events(self) -> AsyncIterator[MachineEvent]:
        """A stream of what the driver sees, from the moment this is called."""
        ...
