"""One set of errors for every surface (NFR-25).

Each core error carries a stable :class:`ErrorCode` and a plain message for a
person. The API (and later the MCP server) turns any :class:`CoreError` into
its one error format with that code and message, so the same problem reads
the same everywhere. See ``docs/decisions/0013-hub-api-v1.md``.

A code never changes once it is released: a surface or a script may act on
it. Add a new code rather than reuse one for something else.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum


class ErrorCode(StrEnum):
    """The stable code of every error the hub reports."""

    # From core actions.
    RECIPE_OUTSIDE_LIMITS = "recipe_outside_limits"
    """The recipe failed the machine limits check (NFR-01)."""
    RECIPE_NOT_BREWABLE = "recipe_not_brewable"
    """The local copy failed the limits check when it was synced (NFR-14)."""
    RECIPE_NOT_FOUND = "recipe_not_found"
    """There is no local copy of that recipe."""
    RECIPE_VERSION_NOT_FOUND = "recipe_version_not_found"
    """The recipe made in Finjan has no version with that number (#43)."""
    NOT_ON_STANDBY = "not_on_standby"
    """The machine refused because it isn't on its standby screen (NFR-22)."""
    MACHINE_HELD = "machine_held"
    """Another device, such as the xBloom app, holds the Bluetooth link (NFR-05)."""
    LOW_WATER = "low_water"
    """The machine refused because the tank's low-water switch tripped (NFR-23)."""
    LOW_WATER_WARNING = "low_water_warning"
    """The tank reads low and the brew needs more water than is left; ask again with
    ``brew_on_low_water`` to brew it anyway (NFR-23, #39)."""
    SYNC_FAILED = "sync_failed"
    """The recipe sync didn't work, or read only part of the account (FR-12).
    The local copies are kept."""
    BREW_REQUEST_NOT_FOUND = "brew_request_not_found"
    """No brew request in the queue has that id (FR-02)."""
    NOT_YOUR_BREW_REQUEST = "not_your_brew_request"
    """Only the profile that made a queued brew request may cancel it (FR-02)."""
    BREW_REQUEST_NOT_WAITING = "brew_request_not_waiting"
    """The brew request has started or left the queue, so it can't be cancelled (FR-02)."""
    MACHINE_UNAVAILABLE = "machine_unavailable"
    """The hub couldn't reach the machine: off, out of range, or none set up (#19)."""
    MACHINE_BUSY = "machine_busy"
    """The machine said it is busy with something started at the machine (#19)."""
    MACHINE_REFUSED = "machine_refused"
    """The machine refused the brew for a reason in ``details`` (#19)."""
    MACHINE_NO_REPLY = "machine_no_reply"
    """The machine didn't answer, so whether it took the command is unknown (#19)."""
    RECIPE_NOT_SUPPORTED = "recipe_not_supported"
    """The driver can't send this recipe to the machine yet (#19)."""
    NOT_READY = "not_ready"
    """The ready check stopped the brew (FR-03, stage 2) (#19)."""
    DRIVER_ERROR = "driver_error"
    """The machine driver reported another problem (#19)."""
    IDEMPOTENCY_KEY_REUSED = "idempotency_key_reused"
    """A brew request reused a key that already asked for another recipe (#19)."""
    BREW_NOT_FOUND = "brew_not_found"
    """Brew history has no brew with that id (#19)."""
    PROFILE_NOT_FOUND = "profile_not_found"
    """Finjan has no profile with that id (#26)."""
    PROFILE_KEEPS_NOTHING = "profile_keeps_nothing"
    """The guest profile keeps no favourites, usual, language or history (#26, Q-03)."""
    INVALID_ACTIVITY_SOURCE = "invalid_activity_source"
    """The request's surface and AI don't fit: one that acts through an AI named none,
    or one with no AI named one (#27, FR-51)."""
    NO_XBLOOM_ACCOUNT = "no_xbloom_account"
    """The profile has no xBloom account linked, so it has no recipes to sync (#41)."""
    READY_CHECK_NEEDS_A_PERSON = "ready_check_needs_a_person"
    """The ready check's answer or override wasn't a person's to give: an AI decided it
    alone, or an override came through an AI or the schedule (#28, FR-03)."""
    READY_CHECK_NOT_ASKED = "ready_check_not_asked"
    """The brew request isn't waiting for its ready check, so there is nothing to answer (#28)."""
    PHONE_NOT_SIGNED_IN = "phone_not_signed_in"
    """This phone isn't signed in to a profile, or was signed out (#30, Q-12)."""
    SIGN_IN_CODE_WRONG = "sign_in_code_wrong"
    """The phone sign-in code isn't one the Pi made, has run out, or was already used (#30)."""
    PHONE_NOT_FOUND = "phone_not_found"
    """No signed-in phone has that id (#30)."""
    PI_ONLY = "pi_only"
    """Only the Pi itself may do this, such as making a phone sign-in code (#30)."""
    NOT_OVER_TAILSCALE = "not_over_tailscale"
    """The phone reached the hub without Tailscale; the iPhone app works over the
    tailnet only (#30, NFR-08)."""
    NO_USUAL = "no_usual"
    """The profile hasn't picked a usual yet, so there is nothing for "brew my usual" to
    brew (#34, FR-49)."""
    BREW_NOT_RUNNING = "brew_not_running"
    """The brew isn't the one running on the machine now, so there is nothing to stop
    (#36, FR-04)."""
    NOT_YOUR_BREW_TO_STOP = "not_your_brew_to_stop"
    """Only the person whose brew is running may stop it (#36, FR-04)."""
    BREW_NOT_STOPPED = "brew_not_stopped"
    """Finjan sent the stop and the machine didn't take it: stop it at the machine (#36)."""
    BEAN_BAG_NOT_FOUND = "bean_bag_not_found"
    """Finjan has no bag of beans with that id (#51)."""
    BEAN_BAG_INVALID = "bean_bag_invalid"
    """A bag of beans, or the low level, has a field that can't be right, such as a
    weight of 0 g; ``fields`` names each one (#51)."""
    CARE_INVALID = "care_invalid"
    """A care task's done date, snooze or setting can't be right; ``fields`` names it (#58)."""
    SUPPLY_CHANGED = "supply_changed"
    """The supply's count isn't the one the person saw; nothing was saved (#169)."""
    WATER_NOT_FOUND = "water_not_found"
    """The list of waters has none with that id (#54)."""
    WATER_INVALID = "water_invalid"
    """A water's name is empty, too long or already on the list (#54)."""
    BREW_NOT_RATEABLE = "brew_not_rateable"
    """The brew can't be rated: it never started on the machine, or it hasn't ended yet
    (#55, FR-29)."""
    NOT_YOUR_BREW = "not_your_brew"
    """A phone can rate only its own profile's brews (#55, FR-49)."""
    RATING_OUT_OF_RANGE = "rating_out_of_range"
    """A cup's score is a whole number from 1 to 5 (#55, FR-29)."""
    SHARE_LINK_INVALID = "share_link_invalid"
    """The text isn't an xBloom share link, or the link names no recipe (#45, FR-14)."""
    SHARED_RECIPE_NOT_FOUND = "shared_recipe_not_found"
    """xBloom has no recipe at this share link: removed, or the link is cut short (#45)."""
    XBLOOM_UNAVAILABLE = "xbloom_unavailable"
    """xBloom couldn't be reached to read a share link, so nothing was added (#45)."""
    QR_CODE_UNREADABLE = "qr_code_unreadable"
    """No QR code could be read in the picture (#45)."""
    SHARED_RECIPE_UNREADABLE = "shared_recipe_unreadable"
    """xBloom's copy of a shared recipe has settings Finjan can't read, so it isn't added
    (#45)."""
    NOT_ON_GUEST_MENU = "not_on_guest_menu"
    """The guest asked for a recipe that isn't on the guest menu Hakim picked (#38, FR-06)."""
    GUEST_MENU_FULL = "guest_menu_full"
    """The guest menu already has as many recipes as a short menu holds (#38, FR-06)."""
    OWNER_ONLY = "owner_only"
    """Only the owner, Hakim, may do this, such as picking the guest menu (#38)."""
    OWNER_SETUP_INVALID = "owner_setup_invalid"
    """The name or xBloom login typed in Owner Setup couldn't be saved (#192)."""
    TASTE_NOTE_NOT_FOUND = "taste_note_not_found"
    """The person has no such taste note (#74)."""
    TASTE_NOTE_INVALID = "taste_note_invalid"
    """A taste note is too long, empty, or one too many (#74)."""
    CONFIRM_NEEDED = "confirm_needed"
    """An AI asked for a change that no person confirmed (#71, FR-40)."""
    CARD_CLOSED = "card_closed"
    """That card can't be confirmed or undone any more (#71)."""
    UNDO_TOO_LATE = "undo_too_late"
    DIAL_IN_NOT_NOW = "dial_in_not_now"
    RINSE_NOT_NOW = "rinse_not_now"
    """The filter rinse is off, or the machine isn't free for it (#160)."""
    BLIND_TEST_NOT_NOW = "blind_test_not_now"
    RECIPE_CHANGED = "recipe_changed"
    SENT_RECIPE_GONE = "sent_recipe_gone"
    """What a card saved was used, changed or written to xBloom since (#71)."""
    AI_NOT_CONNECTED = "ai_not_connected"
    """No AI has a key saved, so there is none to chat with (#69)."""
    AI_KEY_REFUSED = "ai_key_refused"
    """The AI doesn't accept the key (#67)."""
    AI_LIMIT_REACHED = "ai_limit_reached"
    """The AI accepts the key, but its limit or credit is used up (#67)."""
    AI_UNAVAILABLE = "ai_unavailable"
    """The AI gave no answer: it couldn't be reached, failed or declined (#67)."""

    # From the surface itself: the request, not a core action.
    INVALID_REQUEST = "invalid_request"
    """The request doesn't match the API's models."""
    NOT_FOUND = "not_found"
    """There is no such address in the API."""
    METHOD_NOT_ALLOWED = "method_not_allowed"
    """The address exists but doesn't take that method."""
    INTERNAL_ERROR = "internal_error"
    """Something unexpected went wrong in the hub. The details are in its log."""


@dataclass(frozen=True)
class FieldProblem:
    """One field of what a person sent that is wrong, so a screen can show it there (#42)."""

    field: str
    """Where the field is, such as ``dose_g`` or ``pours.0.water_ml`` (pours count from 0)."""
    message: str
    """What is wrong with it, in plain words."""


class CoreError(Exception):
    """A problem a core action reports to a person.

    ``str(error)`` and :attr:`message` are the plain message. :attr:`details`
    are extra lines, such as each limit a recipe failed. :attr:`fields` names
    the field each problem is in, where there is one (#42).
    """

    code: ErrorCode
    """Set on each subclass; :class:`BrewNotStartedError` sets it per error."""

    def __init__(
        self,
        message: str,
        details: tuple[str, ...] = (),
        fields: tuple[FieldProblem, ...] = (),
    ) -> None:
        self.message = message
        self.details = details
        self.fields = fields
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
    """A recipe sync someone asked for didn't work, or read only part of the account (#120).

    The local copies are kept."""

    code = ErrorCode.SYNC_FAILED

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(
            "The recipe sync didn't finish. Your recipes on the hub are kept and still brew.",
            details=(reason,),
        )


class BrewNotStartedError(CoreError):
    """A brew request whose brew failed before the machine started it (#19).

    Its code says why, from the brew's failure in history, and its message is
    the one the brew action saved there. :attr:`brew_id` names that brew.
    """

    code = ErrorCode.DRIVER_ERROR

    def __init__(
        self, code: ErrorCode, message: str, details: tuple[str, ...], brew_id: int
    ) -> None:
        super().__init__(message, details)
        self.code = code
        self.brew_id = brew_id


class NoMachineError(CoreError):
    """The hub has no machine to brew on yet (#19)."""

    code = ErrorCode.MACHINE_UNAVAILABLE

    def __init__(self) -> None:
        super().__init__(
            "Finjan isn't set up to reach a machine yet, so it can't brew. "
            "Start the hub with FINJAN_MACHINE=simulator to try brewing without one."
        )


class IdempotencyKeyReusedError(CoreError):
    """A brew request reused a key that already asked for another recipe (#19)."""

    code = ErrorCode.IDEMPOTENCY_KEY_REUSED

    def __init__(self, first_recipe_id: str) -> None:
        self.first_recipe_id = first_recipe_id
        super().__init__(
            "This idempotency key was already used to ask for another recipe. "
            "Send a new key for a new brew.",
            details=(f"The key first asked for recipe {first_recipe_id}.",),
        )


class BrewNotFoundError(CoreError):
    """Brew history has no brew with that id (#19)."""

    code = ErrorCode.BREW_NOT_FOUND

    def __init__(self, brew_id: int) -> None:
        self.brew_id = brew_id
        super().__init__(f"Finjan has no brew {brew_id} in its history.")


class ProfileNotFoundError(CoreError, LookupError):
    """Finjan has no profile with that id (#26)."""

    code = ErrorCode.PROFILE_NOT_FOUND

    def __init__(self, profile_id: str) -> None:
        self.profile_id = profile_id
        super().__init__(f"Finjan has no profile {profile_id!r}.")


class ProfileKeepsNothingError(CoreError):
    """The guest profile keeps nothing of its own (#26, Q-03)."""

    code = ErrorCode.PROFILE_KEEPS_NOTHING

    def __init__(self, name: str) -> None:
        self.name = name
        super().__init__(
            f"The {name} profile keeps no favourites, usual, language or history of its own."
        )


class InvalidActivitySourceError(CoreError):
    """A request's surface and AI don't fit together (#27, FR-51)."""

    code = ErrorCode.INVALID_ACTIVITY_SOURCE

    def __init__(self, reason: str) -> None:
        super().__init__(
            "The request's surface and AI don't fit together, so Finjan can't log it.",
            details=(reason,),
        )


class NoXBloomAccountError(CoreError):
    """The profile has no xBloom account linked, so there is nothing to sync (#41)."""

    code = ErrorCode.NO_XBLOOM_ACCOUNT

    def __init__(self, name: str) -> None:
        self.name = name
        super().__init__(
            f"The {name} profile has no xBloom account linked, so it has no recipes to sync."
        )


class ReadyCheckNeedsAPersonError(CoreError):
    """The ready check's answer wasn't a person's to give (#28, FR-03)."""

    code = ErrorCode.READY_CHECK_NEEDS_A_PERSON

    def __init__(self, reason: str) -> None:
        super().__init__(
            "Only a person can answer the ready check or skip it, so Finjan didn't take this "
            "answer.",
            details=(reason,),
        )


class ReadyCheckNotAskedError(CoreError):
    """The brew request isn't waiting for its ready check (#28)."""

    code = ErrorCode.READY_CHECK_NOT_ASKED

    def __init__(self, request_id: int) -> None:
        self.request_id = request_id
        super().__init__(
            f"Brew request {request_id} isn't waiting for its ready check, so there is "
            "nothing to answer."
        )


class NoUsualError(CoreError):
    """The profile has no usual for "brew my usual" to brew (#34, FR-49)."""

    code = ErrorCode.NO_USUAL

    def __init__(self, name: str) -> None:
        self.name = name
        super().__init__(
            f"{name} hasn't picked a usual yet. Pick one of your recipes as your usual, "
            "then brew it from here."
        )


class PhoneNotSignedInError(CoreError):
    """This phone isn't signed in to a profile, or was signed out (#30, Q-12)."""

    code = ErrorCode.PHONE_NOT_SIGNED_IN

    def __init__(self) -> None:
        super().__init__(
            "This phone isn't signed in to Finjan. On the Pi, open Phones, tap your name, "
            "and type the code here."
        )


class SignInCodeWrongError(CoreError):
    """The sign-in code isn't one the Pi made, has run out, or was already used (#30).

    :attr:`profile` is the profile of the code that was open when a wrong one
    was tried, so the activity log can show the try; ``None`` when no code was open.
    """

    code = ErrorCode.SIGN_IN_CODE_WRONG

    def __init__(self, profile: str | None = None) -> None:
        self.profile = profile
        super().__init__(
            "That code didn't work. It may be mistyped, more than 10 minutes old, or already "
            "used. Make a new one on the Pi under Phones, then try again."
        )


class PhoneNotFoundError(CoreError, LookupError):
    """No signed-in phone has that id (#30)."""

    code = ErrorCode.PHONE_NOT_FOUND

    def __init__(self, phone_id: int) -> None:
        self.phone_id = phone_id
        super().__init__(f"Finjan has no signed-in phone {phone_id}.")


class PiOnlyError(CoreError):
    """Only the Pi itself may do this (#30)."""

    code = ErrorCode.PI_ONLY

    def __init__(self) -> None:
        super().__init__(
            "Only the Pi itself can do this. Use the Phones page on the Pi's touchscreen."
        )


class NameTapOnlyOnThePiError(PiOnlyError):
    """A brew or cancel for a named profile came from somewhere other than the Pi's
    touchscreen (#32, FR-49). Only a person tapping their name there picks the profile."""

    def __init__(self) -> None:
        CoreError.__init__(
            self,
            "Only a person who taps their name on the Pi's touchscreen can brew or cancel "
            "for a profile this way.",
        )


class NotOverTailscaleError(CoreError):
    """The phone reached the hub without Tailscale (#30, NFR-08)."""

    code = ErrorCode.NOT_OVER_TAILSCALE

    def __init__(self) -> None:
        super().__init__(
            "Finjan on the iPhone works over Tailscale only. Turn on Tailscale on this phone, "
            "then open Finjan again from the Home Screen."
        )


class ShareLinkInvalidError(CoreError, ValueError):
    """The text isn't an xBloom share link, or the link names no recipe (#45)."""

    code = ErrorCode.SHARE_LINK_INVALID


class SharedRecipeNotFoundError(CoreError, LookupError):
    """xBloom has no recipe at the share link (#45). Nothing was added."""

    code = ErrorCode.SHARED_RECIPE_NOT_FOUND


class XBloomUnavailableError(CoreError):
    """xBloom couldn't be reached to read a share link (#45). Nothing was added."""

    code = ErrorCode.XBLOOM_UNAVAILABLE

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(
            "Finjan couldn't read the recipe from xBloom just now. Nothing was added. "
            "Try again in a moment.",
            details=(reason,),
        )


class QrCodeUnreadableError(CoreError, ValueError):
    """No QR code could be read in the picture (#45)."""

    code = ErrorCode.QR_CODE_UNREADABLE

    def __init__(self, reason: str | None = None) -> None:
        super().__init__(
            "Finjan couldn't find a QR code in the picture. Hold the phone steady, fill the "
            "picture with the code, then try again.",
            details=() if reason is None else (reason,),
        )


class SharedRecipeUnreadableError(CoreError, ValueError):
    """The shared recipe has settings Finjan can't read, so it wasn't added (#45)."""

    code = ErrorCode.SHARED_RECIPE_UNREADABLE

    def __init__(self, problems: tuple[str, ...]) -> None:
        super().__init__(
            "Finjan can't read every setting of this shared recipe, so it wasn't added.",
            details=problems,
        )


class BrewNotRateableError(CoreError):
    """The brew can't be rated yet, or ever: no cup came of it (#55, FR-29)."""

    code = ErrorCode.BREW_NOT_RATEABLE

    def __init__(self, brew_id: int, *, started: bool) -> None:
        self.brew_id = brew_id
        if started:
            message = f"Brew {brew_id} hasn't ended yet. Rate the cup once it has brewed."
        else:
            message = f"Brew {brew_id} never started on the machine, so there is no cup to rate."
        super().__init__(message)


class NotYourBrewError(CoreError):
    """A phone tried to rate a brew that belongs to another profile (#55, FR-49)."""

    code = ErrorCode.NOT_YOUR_BREW

    def __init__(self, brew_id: int) -> None:
        self.brew_id = brew_id
        super().__init__(f"Brew {brew_id} is someone else's, so it can't be rated from this phone.")


class RatingOutOfRangeError(CoreError):
    """A cup's score isn't a whole number from 1 to 5 (#55, FR-29)."""

    code = ErrorCode.RATING_OUT_OF_RANGE

    def __init__(self, score: object, lowest: int, highest: int) -> None:
        self.score = score
        super().__init__(f"A cup's score is a whole number from {lowest} to {highest}.")


class NotOnGuestMenuError(CoreError, LookupError):
    """The guest asked for a recipe that isn't on the guest menu (#38, FR-06)."""

    code = ErrorCode.NOT_ON_GUEST_MENU

    def __init__(self, recipe_id: str) -> None:
        self.recipe_id = recipe_id
        super().__init__(
            "That recipe isn't on the guest menu. Pick one of the coffees on the guest screen."
        )


class GuestMenuFullError(CoreError):
    """The guest menu is full (#38, FR-06)."""

    code = ErrorCode.GUEST_MENU_FULL

    def __init__(self, most: int) -> None:
        self.most = most
        super().__init__(
            f"The guest menu already has {most} recipes, the most it holds. Take one off "
            "before adding another."
        )


class OwnerOnlyError(CoreError):
    """Only the owner may do this (#38)."""

    code = ErrorCode.OWNER_ONLY

    def __init__(
        self, message: str = "Only Hakim, Finjan's owner, can pick the recipes on the guest menu."
    ) -> None:
        super().__init__(message)


class OwnerSetupInvalidError(CoreError):
    """The requested owner setting could not be saved."""

    code = ErrorCode.OWNER_SETUP_INVALID


class AiKeyRefusedError(CoreError):
    """The AI doesn't accept the key (#67)."""

    code = ErrorCode.AI_KEY_REFUSED

    def __init__(self) -> None:
        super().__init__("The AI didn't accept this key.")


class AiNotConnectedError(CoreError):
    """No AI has a key saved, so there is none to chat with (#69)."""

    code = ErrorCode.AI_NOT_CONNECTED

    def __init__(self) -> None:
        super().__init__("No AI is connected yet. The owner can save a key in Setup.")


class ConfirmNeededError(CoreError):
    """An AI asked for a change that no person confirmed (#71, FR-40). Nothing happened."""

    code = ErrorCode.CONFIRM_NEEDED

    def __init__(self) -> None:
        super().__init__("A person has to confirm this first. Nothing happened.")


class CardClosedError(CoreError):
    """The card is too old, already used, or about a recipe that changed since (#71)."""

    code = ErrorCode.CARD_CLOSED

    def __init__(self) -> None:
        super().__init__("This card can't be used any more. Ask Gahwaji again.")


class UndoTooLateError(CoreError):
    """What a card saved was used, changed or written to xBloom since (#71). It stays."""

    code = ErrorCode.UNDO_TOO_LATE

    def __init__(self) -> None:
        super().__init__(
            "It's too late to undo this: it was used, changed or written to xBloom since."
        )


class DialInNotNowError(CoreError):
    """A step of a dial-in whose turn it isn't, or that this bag or recipe can't take (#93)."""

    code = ErrorCode.DIAL_IN_NOT_NOW


class BlindTestNotNowError(CoreError):
    """A step of a blind taste test whose turn it isn't, or two recipes it can't compare (#102)."""

    code = ErrorCode.BLIND_TEST_NOT_NOW


class RecipeChangedError(CoreError):
    """The recipe changed since the phone read it, so it isn't the version on screen (#179)."""

    code = ErrorCode.RECIPE_CHANGED

    def __init__(self) -> None:
        super().__init__("This recipe changed since your phone read it. Check it, then send again.")


class SentRecipeGoneError(CoreError):
    """No recipe waits on the Pi, or not this one: brewed, cancelled, replaced or out of time."""

    code = ErrorCode.SENT_RECIPE_GONE

    def __init__(self) -> None:
        super().__init__("That recipe isn't waiting on the Pi any more. Send it again.")


class ToolInputInvalidError(CoreError, ValueError):
    """An AI asked for a tool Finjan doesn't have, or filled one in wrongly (#70). Nothing ran."""

    code = ErrorCode.INVALID_REQUEST

    def __init__(self, problems: Sequence[FieldProblem]) -> None:
        super().__init__(
            "The tool's input isn't right: "
            + "; ".join(f"{problem.field}: {problem.message}" for problem in problems),
            fields=tuple(problems),
        )


class AiLimitReachedError(CoreError):
    """The AI accepts the key, but its limit or credit is used up (#67)."""

    code = ErrorCode.AI_LIMIT_REACHED

    def __init__(self) -> None:
        super().__init__("This key has no use left for now: its limit or credit is used up.")


class AiUnavailableError(CoreError):
    """The AI gave no answer (#67)."""

    code = ErrorCode.AI_UNAVAILABLE

    def __init__(self) -> None:
        super().__init__("The AI didn't answer. Try again in a moment.")
