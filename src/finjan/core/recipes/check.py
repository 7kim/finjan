"""The limits check (NFR-01): every recipe, before it is saved or sent.

There is one check and three places that call it: saving a recipe, importing
one from a sync, and sending one to the machine. Each place calls it the same
way whatever the recipe's source (a button, a sync, an AI or the MCP server).

The check returns a ``CheckedRecipe``. Only this module can make one, so code
that saves or sends recipes takes a ``CheckedRecipe`` and a recipe that failed
can never reach the machine. A failed recipe raises ``RecipeRefusedError``,
which names each setting and the value that failed.
"""

from dataclasses import dataclass, field
from enum import StrEnum

from finjan.core.errors import CoreError, ErrorCode
from finjan.core.recipes.limits import Limit, MachineLimits, machine_limits
from finjan.core.recipes.model import (
    NO_GRINDING,
    Pour,
    PourPattern,
    Recipe,
    SpecialTemperature,
    Temperature,
)


class CheckPoint(StrEnum):
    """Where the check runs."""

    SAVE = "save"
    SYNC_IMPORT = "sync import"
    SEND = "send"


class RecipeSource(StrEnum):
    """Who or what the recipe came from."""

    BUTTON = "button"
    SYNC = "sync"
    AI = "AI"
    MCP = "MCP"


@dataclass(frozen=True)
class LimitViolation:
    """One setting that is outside the machine's limits."""

    setting: str
    """The setting in words, such as "dose" or "pour 2 water"."""
    value: str
    """The value that failed, with its unit."""
    allowed: str
    """What the machine allows, in words."""

    def __str__(self) -> str:
        return f"{self.setting} is {self.value}; allowed {self.allowed}"


class RecipeRefusedError(CoreError, ValueError):
    """A recipe failed the limits check, so it was not saved or sent."""

    code = ErrorCode.RECIPE_OUTSIDE_LIMITS

    def __init__(
        self,
        recipe: Recipe,
        violations: tuple[LimitViolation, ...],
        checkpoint: CheckPoint,
        source: RecipeSource,
    ) -> None:
        self.recipe = recipe
        self.violations = violations
        self.checkpoint = checkpoint
        self.source = source
        reasons = "; ".join(str(violation) for violation in violations)
        super().__init__(
            f"Recipe {recipe.name!r} from {source} was refused at {checkpoint}: {reasons}",
            details=tuple(str(violation) for violation in violations),
        )


# Only this module holds the token, so only this module can make a CheckedRecipe.
_PASSED = object()


@dataclass(frozen=True)
class CheckedRecipe:
    """A recipe that passed the limits check.

    Make one with ``check_before_save``, ``check_on_sync_import`` or
    ``check_before_send``, never directly.
    """

    recipe: Recipe
    checkpoint: CheckPoint
    source: RecipeSource
    _token: object = field(repr=False, compare=False)

    def __post_init__(self) -> None:
        if self._token is not _PASSED:
            msg = "a CheckedRecipe comes only from the limits check"
            raise TypeError(msg)


def _shown(value: object, unit: str = "") -> str:
    if isinstance(value, float):
        return f"{value:g}{unit}"
    if isinstance(value, int) and not isinstance(value, bool):
        return f"{value}{unit}"
    return repr(value)


def _within(setting: str, value: object, limit: Limit) -> list[LimitViolation]:
    if limit.allows(value):
        return []
    return [LimitViolation(setting, _shown(value, limit.unit), limit.describe())]


def _temperature(setting: str, value: Temperature, limit: Limit) -> list[LimitViolation]:
    if isinstance(value, SpecialTemperature):
        return []
    if limit.allows(value):
        return []
    allowed = f"{limit.describe()}, {SpecialTemperature.ROOM} or {SpecialTemperature.BOILING}"
    return [LimitViolation(setting, _shown(value, limit.unit), allowed)]


def _pour(number: int, pour: Pour, limits: MachineLimits) -> list[LimitViolation]:
    name = f"pour {number}"
    found = _within(f"{name} water", pour.water_ml, limits.pour_water)
    found += _temperature(f"{name} temperature", pour.temperature, limits.temperature)
    found += _within(f"{name} flow", pour.flow_ml_s, limits.flow)
    found += _within(f"{name} pause", pour.pause_s, limits.pause)
    # A recipe from a sync or an AI may carry a pattern Finjan doesn't know.
    pattern: object = pour.pattern
    if not isinstance(pattern, PourPattern):
        allowed = ", ".join(known.value for known in PourPattern)
        found.append(LimitViolation(f"{name} pattern", _shown(pattern), allowed))
    elif pour.agitates and pour.pattern is not PourPattern.SPIRAL:
        found.append(
            LimitViolation(
                f"{name} agitation",
                f"on with the {pour.pattern} pattern",
                f"only with the {PourPattern.SPIRAL} pattern",
            )
        )
    return found


def check_recipe(recipe: Recipe, limits: MachineLimits | None = None) -> tuple[LimitViolation, ...]:
    """Every setting in ``recipe`` that is outside the limits, or nothing if it passes.

    Uses the limits in ``limits.toml`` unless ``limits`` is given.
    """
    limits = limits if limits is not None else machine_limits()
    found: list[LimitViolation] = []

    dose_limit = limits.dose.get(recipe.dripper)
    if dose_limit is None:
        allowed = ", ".join(dripper.value for dripper in limits.dose)
        found.append(LimitViolation("dripper", _shown(recipe.dripper), allowed))
    else:
        found += _within(f"dose for the {recipe.dripper} dripper", recipe.dose_g, dose_limit)

    if not limits.ratio.allows(recipe.ratio):
        found.append(
            LimitViolation("ratio", f"1:{_shown(recipe.ratio)}", f"1:{limits.ratio.describe()}")
        )

    if recipe.grind != NO_GRINDING or isinstance(recipe.grind, bool):
        for violation in _within("grind", recipe.grind, limits.grind):
            found.append(
                LimitViolation(violation.setting, violation.value, f"{violation.allowed}, or 0")
            )

    found += _within("grinder speed", recipe.grinder_speed_rpm, limits.grinder_speed)
    found += _within("number of pours", len(recipe.pours), limits.pours)

    for number, pour in enumerate(recipe.pours, start=1):
        found += _pour(number, pour, limits)

    if recipe.bypass is not None:
        found += _within("bypass water", recipe.bypass.water_ml, limits.bypass_water)
        found += _temperature("bypass temperature", recipe.bypass.temperature, limits.temperature)

    return tuple(found)


def require_within_limits(
    recipe: Recipe,
    *,
    checkpoint: CheckPoint,
    source: RecipeSource,
    limits: MachineLimits | None = None,
) -> CheckedRecipe:
    """Return the recipe as checked, or raise ``RecipeRefusedError`` naming what failed."""
    violations = check_recipe(recipe, limits)
    if violations:
        raise RecipeRefusedError(recipe, violations, checkpoint, source)
    return CheckedRecipe(recipe, checkpoint, source, _PASSED)


def check_before_save(
    recipe: Recipe, source: RecipeSource, limits: MachineLimits | None = None
) -> CheckedRecipe:
    """Check a recipe before it is saved, from any source."""
    return require_within_limits(recipe, checkpoint=CheckPoint.SAVE, source=source, limits=limits)


def check_on_sync_import(recipe: Recipe, limits: MachineLimits | None = None) -> CheckedRecipe:
    """Check a recipe that a sync brought in from the xBloom account."""
    return require_within_limits(
        recipe, checkpoint=CheckPoint.SYNC_IMPORT, source=RecipeSource.SYNC, limits=limits
    )


def check_before_send(
    recipe: Recipe, source: RecipeSource, limits: MachineLimits | None = None
) -> CheckedRecipe:
    """Check a recipe right before it is sent to the machine, from any source.

    Runs again even if the recipe passed when it was saved, because the
    limits file may have changed since (for example after #7).
    """
    return require_within_limits(recipe, checkpoint=CheckPoint.SEND, source=source, limits=limits)
