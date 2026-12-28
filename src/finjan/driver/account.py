"""What the driver gives core about an xBloom account (FR-12, FR-13).

Plain Python only, under Finjan's own names: no xBloom field names or codes,
and no import of xbloom-py, so core can use these types. The real account is
:class:`finjan.driver.xbloom_account.XBloomAccount`; tests use a fake. It reads
recipes (:class:`RecipeAccount`) and writes the ones made in Finjan back
(:class:`RecipeWriter`, #44).
"""

from collections.abc import Hashable, Sequence
from dataclasses import dataclass
from typing import Protocol

# The temperature settings that aren't degrees. They are the values of core's
# SpecialTemperature, and a test keeps the two in step.
ROOM_TEMPERATURE = "room temperature"
BOILING_POINT = "boiling point"


class AccountError(Exception):
    """The account couldn't be read. ``str(error)`` is a message for a person."""


class AccountSignInError(AccountError):
    """xBloom refused the email and password."""


class AccountUnavailableError(AccountError):
    """xBloom couldn't be reached, or gave an answer Finjan can't read."""


Temperature = float | str
"""Degrees Celsius, or ``ROOM_TEMPERATURE`` or ``BOILING_POINT``."""


@dataclass(frozen=True)
class AccountPour:
    """One pour of a recipe, as the account has it."""

    water_ml: float
    temperature: Temperature
    pattern: str
    """``center``, ``spiral`` or ``ring``, or ``pattern N`` for a code Finjan doesn't know."""
    flow_ml_s: float
    pause_s: float
    agitate_before: bool
    agitate_after: bool


@dataclass(frozen=True)
class AccountRecipe:
    """One recipe from the account, under Finjan's names. Not yet checked."""

    account_id: str
    name: str
    dripper: str
    """``omni``, ``other``, ``xpod`` or ``tea``, or ``cup type N`` for an unknown code."""
    dose_g: float
    ratio: float
    """The N in 1:N."""
    grind: float
    """1 to 80, or 0 when the recipe skips the grinder."""
    grinder_speed_rpm: float
    pours: tuple[AccountPour, ...]
    bypass_water_ml: float | None = None
    bypass_temperature: Temperature | None = None
    problems: tuple[str, ...] = ()
    """What couldn't be read from the account. A recipe with any is not brewable."""


class RecipeAccount(Protocol):
    """Where the sync reads recipes from: the real account, or a fake in tests."""

    async def fetch_recipes(self, email: str, password: str) -> Sequence[AccountRecipe]:
        """Sign in and return every recipe in the account.

        Raises :class:`AccountSignInError`, :class:`AccountUnavailableError`, or
        :class:`AccountPartlyReadError` with the recipes it did read.
        """
        ...


class AccountPartlyReadError(AccountError):
    """Only part of the account could be read, so a recipe not in it may still be there (#120)."""

    def __init__(self, reason: str, recipes: Sequence[AccountRecipe]) -> None:
        super().__init__(reason)
        self.recipes = tuple(recipes)
        """What could be read."""


@dataclass(frozen=True)
class RecipeToWrite:
    """One recipe made in Finjan, to write to its maker's account (FR-13, #44)."""

    key: Hashable
    """What the caller knows the recipe by. It comes back on the :class:`WriteOutcome`."""
    recipe: AccountRecipe
    """The recipe under Finjan's names. Its ``account_id`` is ignored: see ``account_id``."""
    account_id: str | None = None
    """The recipe's id in the account to change, or ``None`` to add it as a new one."""


@dataclass(frozen=True)
class WriteOutcome:
    """What became of one :class:`RecipeToWrite`."""

    key: Hashable
    account_id: str | None
    """The recipe's id in the account once written. ``None`` when a new one failed."""
    error: str | None = None
    """Why it wasn't written, for a person. ``None`` when it was."""

    @property
    def ok(self) -> bool:
        """True when the recipe was written."""
        return self.error is None


class RecipeWriter(Protocol):
    """Where recipes made in Finjan are written to: the real account, or a fake in tests."""

    async def write_recipes(
        self, email: str, password: str, writes: Sequence[RecipeToWrite]
    ) -> Sequence[WriteOutcome]:
        """Sign in once, then add or change each recipe, one :class:`WriteOutcome` each.

        One recipe failing doesn't stop the others: its outcome says why.
        Raises :class:`AccountSignInError` or :class:`AccountUnavailableError`
        when nothing could be written, such as a refused sign-in.
        """
        ...
