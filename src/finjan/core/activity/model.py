"""What an activity log entry is, and where an action came from (FR-51, #27)."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from finjan.core.errors import InvalidActivitySourceError


class Surface(StrEnum):
    """Where a person asked for an action. Every request names its own; none is guessed."""

    PI = "pi"
    """The Pi touchscreen. Brewing by touch only, no AI or voice."""
    IPHONE = "iphone"
    """The iPhone web app's own buttons (stage 2)."""
    GAHWAJI = "gahwaji"
    """Gahwaji's chat or voice, inside the iPhone web app (stages 4 and 5)."""
    MCP = "mcp"
    """Claude or Codex, through Finjan's MCP server (stage 4)."""
    WIDGET = "widget"
    """The iPhone widget, through MCP (stage 5)."""
    ALEXA = "alexa"
    """The Alexa skill (stage 6)."""
    SCHEDULE = "schedule"
    """The morning schedule, run by the hub itself (stage 4)."""


class AiName(StrEnum):
    """The AI involved in an action, as the surface names it."""

    GEMINI = "gemini"
    OPENAI = "openai"
    CLAUDE = "claude"
    CODEX = "codex"


AI_REQUIRED = frozenset({Surface.GAHWAJI, Surface.MCP, Surface.WIDGET})
"""Surfaces that always act through an AI, so they must say which."""
NO_AI = frozenset({Surface.PI, Surface.IPHONE, Surface.SCHEDULE})
"""Surfaces with no AI in them, so naming one is a mistake."""


@dataclass(frozen=True)
class ActivitySource:
    """Where an action came from: the surface and, where one was involved, the AI.

    Raises :class:`~finjan.core.errors.InvalidActivitySourceError` when a
    surface that always uses an AI names none, or one with no AI names one.
    Alexa may name one or not.
    """

    surface: Surface
    ai: AiName | None = None

    def __post_init__(self) -> None:
        if self.ai is None and self.surface in AI_REQUIRED:
            raise InvalidActivitySourceError(
                f"Say which AI asked: {self.surface.value} always acts through one."
            )
        if self.ai is not None and self.surface in NO_AI:
            raise InvalidActivitySourceError(
                f"{self.surface.value} has no AI in it, so it can't name {self.ai.value}."
            )


class ActivityAction(StrEnum):
    """Every core action that writes an entry."""

    BREW_REQUESTED = "brew_requested"
    BREW_REQUEST_CANCELLED = "brew_request_cancelled"
    RECIPES_SYNCED = "recipes_synced"
    PROFILE_RENAMED = "profile_renamed"
    XBLOOM_ACCOUNT_SET = "xbloom_account_set"
    AI_KEY_SAVED = "ai_key_saved"
    """The owner saved an AI key, or tried one that failed its test (#67)."""
    AI_KEY_REMOVED = "ai_key_removed"
    """The owner took an AI key off the hub (#67)."""
    USUAL_SET = "usual_set"
    USUAL_CLEARED = "usual_cleared"
    FAVOURITE_ADDED = "favourite_added"
    FAVOURITE_REMOVED = "favourite_removed"
    LANGUAGE_SET = "language_set"
    CAFFEINE_CUT_OFF_SET = "caffeine_cut_off_set"
    """A person set or cleared the hour after which Finjan suggests decaf (#78)."""
    FILTER_RINSE_SET = "filter_rinse_set"
    """A person turned the filter rinse on or off, or changed its water (#160)."""
    READY_CHECK_ANSWERED = "ready_check_answered"
    """A person answered the ready check for one brew: all in place, or what is missing (#28)."""
    READY_CHECK_OVERRIDDEN = "ready_check_overridden"
    """A person skipped the ready check for one brew (#28, FR-03)."""
    PHONE_CODE_MADE = "phone_code_made"
    """The Pi made a one-time code for a phone to sign in to this profile (#30)."""
    PHONE_SIGNED_IN = "phone_signed_in"
    """A phone signed in to this profile with a code, or tried a wrong one (#30)."""
    PHONE_SIGNED_OUT = "phone_signed_out"
    """A phone signed itself out of this profile (#30)."""
    PHONE_REMOVED = "phone_removed"
    """The Pi signed one of this profile's phones out, as for a lost phone (#30)."""
    BREW_STOPPED = "brew_stopped"
    """The person whose brew was running stopped it from the Pi or their iPhone (#36)."""
    RECIPE_MADE = "recipe_made"
    """A person made a new recipe in Finjan, or tried one the limits check refused (#42)."""
    RECIPE_CHANGED = "recipe_changed"
    """A person changed a recipe they made in Finjan, or tried a change the check refused (#42)."""
    TASTE_NOTE_SAVED = "taste_note_saved"
    """Gahwaji saved a taste note a person confirmed (#74). The log never holds its words."""
    TASTE_NOTE_DELETED = "taste_note_deleted"
    RECIPE_UNDONE = "recipe_undone"
    """A person took back a new recipe Gahwaji had saved, before it reached xBloom (#71)."""
    BEAN_BAG_UNDONE = "bean_bag_undone"
    """A person took back a bag Gahwaji had added, before a brew used it (#71)."""
    BEAN_BAG_ADDED = "bean_bag_added"
    """A person typed in a new bag of beans, or tried one with a field that can't be right (#51)."""
    BEAN_BAG_CHOSEN = "bean_bag_chosen"
    """A person chose the bag every brew takes its dose from (#51)."""
    BEAN_BAG_RESTING_SET = "bean_bag_resting_set"
    """A person set or cleared a bag's resting range (#52)."""
    BEAN_BAG_DECAF_SET = "bean_bag_decaf_set"
    """A person marked a bag as decaf, or not (#78)."""
    BEAN_BAG_ROAST_SET = "bean_bag_roast_set"
    """A person said how dark a bag was roasted (#94)."""
    BEAN_BAG_COFFEE_SET = "bean_bag_coffee_set"
    """A person said a bag's variety and process, or cleared them."""
    SCREENSAVER_SET = "screensaver_set"
    """A person chose what the Pi's screensaver shows."""
    LOW_BEANS_LEVEL_SET = "low_beans_level_set"
    """A person changed the grams below which a bag is low (#51)."""
    WATER_ADDED = "water_added"
    """A person added a water to the shared list (#54)."""
    WATER_RENAMED = "water_renamed"
    """A person gave a water on the list another name (#54)."""
    WATER_REMOVED = "water_removed"
    """A person took a water off the list (#54)."""
    WATER_CHOSEN = "water_chosen"
    """A person chose the water every brew is noted with, or none (#54)."""
    TANK_FILLED = "tank_filled"
    """A person said how much water is in the tank (#166). Only in old entries: the hub counts
    it by itself since #252."""
    CARE_DONE = "care_done"
    """A person marked a care task done, or entered or corrected its date (#58)."""
    CARE_SNOOZED = "care_snoozed"
    """A person quieted a due care reminder for some days (#58)."""
    CARE_RULE_SET = "care_rule_set"
    """A person changed how often a care task comes round (#58)."""
    SUPPLY_CHANGED = "supply_changed"
    """A person changed a supply's count, low level or place on the shopping list (#169)."""
    DIAL_IN_STARTED = "dial_in_started"
    """A person started test cups of the bag in use (#93)."""
    DIAL_IN_STOPPED = "dial_in_stopped"
    BLIND_TEST_STARTED = "blind_test_started"
    """A person started a blind taste test of two recipes (#102)."""
    BLIND_TEST_STOPPED = "blind_test_stopped"
    RECIPE_SENT = "recipe_sent"
    """A person sent a recipe from their iPhone to wait on the Pi (#179). Nothing was brewed."""
    RECIPE_SEND_CANCELLED = "recipe_send_cancelled"
    RECIPE_SEND_EXPIRED = "recipe_send_expired"
    """Nobody brewed it on the Pi in time. The entry names the phone that sent it."""
    CUP_RATED = "cup_rated"
    """A person gave the cup from one of their brews a score from 1 to 5 (#55, FR-29).
    A skip writes nothing."""
    CUP_TASTE_SAVED = "cup_taste_saved"
    """A person scored how one of their cups tasted, or changed or removed that (#178).
    The log is for everyone at the Pi, so it never holds the scores."""
    RECIPE_VERSION_RESTORED = "recipe_version_restored"
    """A person made an earlier version of a recipe the newest again, or tried to (#43)."""
    RECIPE_ADDED_FROM_LINK = "recipe_added_from_link"
    """A person added a recipe from an xBloom share link or its QR code, after a preview, or
    tried one that couldn't be added (#45)."""
    GUEST_MENU_ADDED = "guest_menu_added"
    """The owner put one of his recipes on the guest menu (#38, FR-06)."""
    GUEST_MENU_REMOVED = "guest_menu_removed"
    """The owner took a recipe off the guest menu (#38, FR-06)."""


DONE = "done"
"""The outcome of an action that did what was asked. Otherwise it is the error code."""


@dataclass(frozen=True)
class ActivityEntry:
    """One entry in the activity log."""

    id: int
    at: datetime
    action: ActivityAction
    profile: str
    source: ActivitySource
    outcome: str
    """:data:`DONE`, or the stable error code the action failed with."""
    recipe_id: str | None = None
    request_id: int | None = None
    brew_id: int | None = None
    detail: str | None = None

    @property
    def ok(self) -> bool:
        return self.outcome == DONE
