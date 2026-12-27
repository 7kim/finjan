"""One set of errors for every surface (NFR-25).

Each core error carries a stable :class:`ErrorCode` and a plain message for a
person. The API (and later the MCP server) turns any :class:`CoreError` into
its one error format with that code and message, so the same problem reads
the same everywhere. See ``docs/decisions/0013-hub-api-v1.md``.

A code never changes once it is released: a surface or a script may act on
it. Add a new code rather than reuse one for something else.
"""

from enum import StrEnum
from typing import ClassVar


class ErrorCode(StrEnum):
    """The stable code of every error the hub reports."""

    # From core actions.
    RECIPE_OUTSIDE_LIMITS = "recipe_outside_limits"
    """The recipe failed the machine limits check (NFR-01)."""
    RECIPE_NOT_BREWABLE = "recipe_not_brewable"
    """The local copy failed the limits check when it was synced (NFR-14)."""
    RECIPE_NOT_FOUND = "recipe_not_found"
    """There is no local copy of that recipe."""
    NOT_ON_STANDBY = "not_on_standby"
    """The machine refused because it isn't on its standby screen (NFR-22)."""
    MACHINE_HELD = "machine_held"
    """Another device, such as the xBloom app, holds the Bluetooth link (NFR-05)."""
    LOW_WATER = "low_water"
    """The machine refused because the tank's low-water switch tripped (NFR-23)."""
    SYNC_FAILED = "sync_failed"
    """The recipe sync didn't work; the local copies are unchanged (FR-12)."""
    BREW_REQUEST_NOT_FOUND = "brew_request_not_found"
    """No brew request in the queue has that id (FR-02)."""
    NOT_YOUR_BREW_REQUEST = "not_your_brew_request"
    """Only the profile that made a queued brew request may cancel it (FR-02)."""
    BREW_REQUEST_NOT_WAITING = "brew_request_not_waiting"
    """The brew request has started or left the queue, so it can't be cancelled (FR-02)."""

    # From the surface itself: the request, not a core action.
    INVALID_REQUEST = "invalid_request"
    """The request doesn't match the API's models."""
    NOT_FOUND = "not_found"
    """There is no such address in the API."""
    METHOD_NOT_ALLOWED = "method_not_allowed"
    """The address exists but doesn't take that method."""
    INTERNAL_ERROR = "internal_error"
    """Something unexpected went wrong in the hub. The details are in its log."""


class CoreError(Exception):
    """A problem a core action reports to a person.

    ``str(error)`` and :attr:`message` are the plain message. :attr:`details`
    are extra lines, such as each limit a recipe failed.
    """

    code: ClassVar[ErrorCode]

    def __init__(self, message: str, details: tuple[str, ...] = ()) -> None:
        self.message = message
        self.details = details
        super().__init__(message)


class NotOnStandbyError(CoreError):
    """The machine refused a command because it isn't on its standby screen (NFR-22)."""

    code = ErrorCode.NOT_ON_STANDBY

    def __init__(self) -> None:
        super().__init__(
            "The machine isn't on its home screen. "
            "Go back to the home screen on the machine, then try again."
        )


class MachineHeldError(CoreError):
    """Another device holds the machine's one Bluetooth link (NFR-05)."""

    code = ErrorCode.MACHINE_HELD

    def __init__(self) -> None:
        super().__init__(
            "Another device, probably the xBloom app, is connected to the machine. "
            "Close the xBloom app or turn off that phone's Bluetooth, then try again."
        )


class LowWaterError(CoreError):
    """The machine refused because its water tank is low (NFR-23)."""

    code = ErrorCode.LOW_WATER

    def __init__(self, water_needed_ml: float) -> None:
        self.water_needed_ml = water_needed_ml
        super().__init__(
            f"The water tank is low, and this brew needs {water_needed_ml:g} ml. "
            "Fill the tank, then try again."
        )


class SyncFailedError(CoreError):
    """A recipe sync someone asked for didn't work. The local copies are unchanged."""

    code = ErrorCode.SYNC_FAILED

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(
            "The recipe sync didn't work. Your recipes on the hub are unchanged and still brew.",
            details=(reason,),
        )
