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


class MachineState(StrEnum):
    """What the machine itself is doing, as far as the driver knows."""

    STANDBY = "standby"
    """On the standby (home) screen and free: the only state that takes a brew."""
    BUSY = "busy"
    """Brewing, or busy with something started at the machine."""
    NOT_ON_STANDBY = "not_on_standby"
    """Free, but showing another screen, so it refuses a brew until it is back on standby."""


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
    machine_state: MachineState | None = None
    """What the machine is doing, while the link is up. None when not known."""
    water_low: bool | None = None
    """True when the machine's low-water switch reads low. None when not known."""


class EventKind(StrEnum):
    """What a :class:`MachineEvent` reports.

    The brew events are the same for the simulator and the real machine; the
    real driver maps the machine's notifications onto them in #11.
    """

    CONNECTED = "connected"
    DISCONNECTED = "disconnected"
    LINK_LOST = "link_lost"
    """The link dropped without Finjan letting it go."""
    CONNECT_FAILED = "connect_failed"
    FIRMWARE = "firmware"
    MACHINE_NOTICE = "machine_notice"
    """A decoded notification from the machine, passed on as it came."""
    WATER_LEVEL = "water_level"
    """The low-water switch changed. Detail: ``low`` (bool)."""

    # Brew events
    GRINDER_STARTED = "grinder_started"
    GRINDER_RAN = "grinder_ran"
    """The grinder finished. Detail: ``seconds`` it ran."""
    WATERING_STARTED = "watering_started"
    """The first water of the brew started to pour."""
    POUR = "pour"
    """A pour started. Detail: ``pour`` (1-based) and ``pours`` (how many in all)."""
    WEIGHT = "weight"
    """A scale reading. Detail: ``grams``."""
    TIME_LEFT = "time_left"
    """The machine's estimate of the brew time left. Detail: ``seconds``."""
    BREW_FINISHED = "brew_finished"
    """The brew ended normally. Detail: ``grams`` and ``seconds``."""
    BREW_STOPPED = "brew_stopped"
    """The brew was stopped before it finished."""
    BREW_ERROR = "brew_error"
    """The machine ended the brew with a fault. Detail: ``reason`` (a
    :class:`BrewErrorReason` value) and ``pour`` (0 while grinding)."""


@dataclass(frozen=True)
class MachineEvent:
    """One thing the driver saw happen."""

    kind: EventKind
    detail: Mapping[str, object] = field(default_factory=dict)


class CommandRefusal(StrEnum):
    """Why the machine refused a command, as its reply says.

    These are xbloom-py's reasons for the machine's refusal codes; see
    :mod:`finjan.driver.refusals` for the codes themselves.
    """

    NO_WATER = "no_water"
    NOT_ON_HOME_SCREEN = "not_on_home_screen"
    NOT_READY = "not_ready"
    RESTORE_INCOMPLETE = "restore_incomplete"
    RECIPE_REJECTED = "recipe_rejected"
    MACHINE_BUSY = "machine_busy"


class BrewErrorReason(StrEnum):
    """The machine's faults that end a brew (xbloom-py's machine statuses)."""

    NO_WATER = "no_water"
    NO_BEANS = "no_beans"
    DOSE_WATER_ERROR = "dose_water_error"
    GEAR_POSITION_ERROR = "gear_position_error"


class DriverError(Exception):
    """Base class for every error the driver raises."""


class MachineRefusedError(DriverError):
    """The machine answered a command with a refusal.

    Attributes:
        command: The command that was refused: "load_recipe", "start" or "stop".
        reason: Why, read from the code the way the machine's app reads it.
        code: The raw 24-bit refusal field from the machine's reply.
    """

    def __init__(self, command: str, reason: CommandRefusal, code: int) -> None:
        self.command = command
        self.reason = reason
        self.code = code
        super().__init__(_REFUSAL_MESSAGES[reason])


_REFUSAL_MESSAGES: dict[CommandRefusal, str] = {
    CommandRefusal.NO_WATER: "The xBloom Studio is short of water. Fill the tank and try again.",
    CommandRefusal.NOT_ON_HOME_SCREEN: (
        "The xBloom Studio isn't on its standby screen. Go back to standby and try again."
    ),
    CommandRefusal.NOT_READY: (
        "The xBloom Studio isn't ready yet. Wait for its standby screen and try again."
    ),
    CommandRefusal.RESTORE_INCOMPLETE: (
        "The xBloom Studio hasn't finished starting up after a power cut. "
        "Wait for its standby screen and try again."
    ),
    CommandRefusal.RECIPE_REJECTED: (
        "The xBloom Studio refused the recipe. Check its water amounts and pour settings."
    ),
    CommandRefusal.MACHINE_BUSY: (
        "The xBloom Studio is busy. Wait until it has finished and try again."
    ),
}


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
