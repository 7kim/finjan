"""The machine driver interface (NFR-05, NFR-07).

The real xBloom Studio driver and the simulator (#10) both implement
:class:`MachineDriver`, so core code never knows which one it talks to.

Nothing here touches Bluetooth. The types are plain Python so that core can
use them without importing xBloom code.
"""

from collections.abc import AsyncIterator, Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol, runtime_checkable

RecipeData = Mapping[str, object]
"""A recipe as the driver receives it, in Finjan's field names from #12.

:mod:`finjan.driver.recipe` documents the shape and turns it into the machine's.
"""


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

    def without_link(self, link: LinkState, detail: str | None = None) -> "MachineStatus":
        """This status once the link isn't up: only the firmware is still known (#132)."""
        return MachineStatus(
            link=link,
            firmware_version=self.firmware_version,
            firmware_tested=self.firmware_tested,
            detail=detail,
        )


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
    """A pour started. Detail: ``pour`` (1-based), ``pours`` (how many in all) and
    ``target_temperature``: the recipe's target for the pour, in degrees Celsius or
    as ``"room temperature"`` or ``"boiling point"``. It is the target only: the
    machine never reports a measured temperature, so no event carries one."""
    WEIGHT = "weight"
    """A scale reading. Detail: ``grams``."""
    WATER = "water"
    """The water poured so far, as the machine measured it. Detail: ``ml`` and ``of_ml``, all
    the recipe's water."""
    TIME_LEFT = "time_left"
    """The brew time left. Detail: ``seconds``. The real driver works it out from
    the water the machine reports poured and the recipe's flow rates and pauses,
    and says so with ``estimated: True``."""
    BREW_FINISHED = "brew_finished"
    """The brew ended normally. Detail: ``grams`` and ``seconds``."""
    BREW_STOPPED = "brew_stopped"
    """The brew was stopped before it finished. Detail: ``pour`` it reached (0
    while grinding) and ``by``: ``"finjan"`` or ``"machine"`` (at its own knob)."""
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
    COMMAND_ERROR = "command_error"
    """It refused without a reason, so there is no code for it (#224)."""


class BrewErrorReason(StrEnum):
    """The machine's faults that end a brew (xbloom-py's machine statuses)."""

    NO_WATER = "no_water"
    NO_BEANS = "no_beans"
    DOSE_WATER_ERROR = "dose_water_error"
    GEAR_POSITION_ERROR = "gear_position_error"


class DriverError(Exception):
    """Base class for every error the driver raises."""


WaterListener = Callable[[bool], None]
"""Hears the low-water switch: true when the tank reads low."""

LOW_WATER_LEFT_ML = 270
"""About how much water is left in the tank when its low-water switch trips (NFR-23)."""


class MachineRefusedError(DriverError):
    """The machine answered a command with a refusal.

    Attributes:
        command: The command that was refused: "load_recipe", "start" or "stop".
        reason: Why, read from the code the way the machine's app reads it: the
            first known bit, in the app's order.
        code: The raw 24-bit refusal field from the machine's reply.
        reasons: Every reason the field carries, read bit by bit, ``reason`` first.
            The firmware ORs conditions together, so a machine short of water and
            off its standby screen sends both.
        water_needed_ml: For a refusal over water, what the recipe needs (NFR-23).
    """

    def __init__(
        self,
        command: str,
        reason: CommandRefusal,
        code: int,
        *,
        reasons: tuple[CommandRefusal, ...] | None = None,
        water_needed_ml: float | None = None,
    ) -> None:
        self.command = command
        self.reason = reason
        self.code = code
        self.reasons = reasons or (reason,)
        self.water_needed_ml = water_needed_ml
        super().__init__(refusal_message(self.reasons, water_needed_ml))


def refusal_message(
    reasons: tuple[CommandRefusal, ...], water_needed_ml: float | None = None
) -> str:
    """A plain message for a refusal, one sentence for each reason it carries."""
    parts: list[str] = []
    for reason in dict.fromkeys(reasons):
        if reason is CommandRefusal.NO_WATER and water_needed_ml is not None:
            parts.append(
                f"The xBloom Studio is short of water: this recipe needs "
                f"{water_needed_ml:g} ml, and a tank that reads low has about "
                f"{LOW_WATER_LEFT_ML} ml left. Fill the tank and try again."
            )
        else:
            parts.append(_REFUSAL_MESSAGES[reason])
    return " ".join(parts)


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
    CommandRefusal.COMMAND_ERROR: (
        "The xBloom Studio refused the brew without saying why. Check that the tank has water "
        "and sits well, and that the machine shows its home screen, then try again."
    ),
}


class MachineNoReplyError(DriverError):
    """The machine didn't answer a command, so whether it took it is unknown.

    The driver never sends a command twice by itself (NFR-04): a second copy
    of a start could start a second brew.

    Attributes:
        command: "load_recipe", "start" or "stop".
        step: The frame that got no answer, such as "recipe" or "execute".
    """

    def __init__(self, command: str, step: str) -> None:
        self.command = command
        self.step = step
        super().__init__(
            "The xBloom Studio didn't answer, so Finjan can't tell whether it took the "
            "command. Check the machine before trying again."
        )


class RecipeFormatError(DriverError):
    """The recipe is missing a field the driver needs, or has one of the wrong kind."""


class RecipeNotSupportedError(DriverError):
    """The recipe asks for something the driver can't send to the machine yet."""


class NothingLoadedError(DriverError):
    """``start`` was called with no recipe loaded through this driver."""

    def __init__(self) -> None:
        super().__init__("Load a recipe before starting a brew.")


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
    ``connect`` holds the link open until ``release`` or ``disconnect``; the
    command methods open it themselves when it isn't open.
    """

    async def connect(self) -> MachineStatus:
        """Open the link, read the firmware, and hold the link until ``release``.

        A link still open from earlier is used again, once the machine has
        answered on it.

        Raises :class:`MachineHeldError` when another device holds the link,
        :class:`MachineNotFoundError` when no machine answers, and
        :class:`MachineConnectError` for other failures.
        """
        ...

    async def release(self) -> None:
        """Stop holding the link. It goes once it has been idle for the driver's linger."""
        ...

    async def disconnect(self) -> None:
        """Let the link go now, unless a brew runs. Safe to call when it is already closed."""
        ...

    def status(self) -> MachineStatus:
        """The driver's current view of the machine, without any I/O."""
        ...

    async def load_recipe(self, recipe: RecipeData) -> None:
        """Send a recipe to the machine without starting it.

        Returns once the machine has acknowledged every frame of it. Raises
        :class:`MachineRefusedError` when the machine refuses it,
        :class:`MachineNoReplyError` when it doesn't answer, and
        :class:`RecipeFormatError` or :class:`RecipeNotSupportedError` before
        anything is sent. Nothing is ever re-sent (NFR-04).
        """
        ...

    async def start(self) -> None:
        """Start the recipe that was loaded, a separate step from loading it.

        Returns once the machine has acknowledged the start; the brew's events
        follow on :meth:`events`. Raises as :meth:`load_recipe` does.
        """
        ...

    async def stop(self) -> None:
        """Stop the brew that is running. Returns once the machine acknowledged it."""
        ...

    def events(self) -> AsyncIterator[MachineEvent]:
        """A stream of what the driver sees, from the moment this is called."""
        ...

    def hear_water(self, listener: WaterListener) -> None:
        """Call ``listener`` with every reading of the low-water switch: true when it is low.

        On each connect, and whenever the machine says so while the link is open, so a
        reading may repeat. There is one listener, and it must not raise.
        """
        ...
