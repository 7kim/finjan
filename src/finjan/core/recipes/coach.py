"""The recipe coach's maths (#92, FR-19): one complaint, one setting, one small step.

An AI hears the complaint and picks the setting. Which way it moves is decided here, so a
"too sour" can never be answered with something that makes it more sour. The result still
has to pass the limits check. See ``docs/decisions/0065-recipe-coach.md``.
"""

from dataclasses import dataclass, replace
from typing import Literal

from finjan.core.errors import FieldProblem, ToolInputInvalidError
from finjan.core.recipes.model import NO_GRINDING, Recipe
from finjan.core.recipes.scale import OneTimeChange, scale_recipe

Complaint = Literal["sour", "bitter", "weak", "strong"]
Setting = Literal["grind", "temperature", "ratio"]

# Sour and weak need more taken out of the coffee, bitter and strong less. General brewing
# practice, as in the chat's brewing notes. Strength goes with the water for each gram.
_WAY: dict[Complaint, dict[Setting, int]] = {
    "sour": {"grind": -1, "temperature": 1, "ratio": 1},
    "bitter": {"grind": 1, "temperature": -1, "ratio": -1},
    "weak": {"grind": -1, "temperature": 1, "ratio": -1},
    "strong": {"grind": 1, "temperature": -1, "ratio": 1},
}
# ponytail: guesses from general practice, to tune on Hakim's machine once cups are scored.
MOST: dict[Setting, int] = {"grind": 8, "temperature": 4, "ratio": 2}
"""The biggest step at a time, so the next cup is still the same coffee."""


@dataclass(frozen=True)
class Adjustment:
    """The one setting that changes, and by how much. Below 0 is finer, cooler or less water."""

    setting: Setting
    by: float


def coach(
    recipe: Recipe, complaint: Complaint, setting: Setting, step: float
) -> tuple[Recipe, Adjustment]:
    """``recipe`` with one setting a small step away from the complaint.

    A new ratio keeps the dose and scales every pour. A new temperature moves every pour
    that has one in degrees.
    """
    if not 0 < step <= MOST[setting]:
        raise _refused("step", f"must be above 0 and at most {MOST[setting]} for the {setting}")
    by = _WAY[complaint][setting] * step
    match setting:
        case "ratio":
            changed = scale_recipe(recipe, OneTimeChange(recipe.dose_g, recipe.ratio + by))
        case "grind":
            if recipe.grind == NO_GRINDING:
                raise _refused("setting", "this recipe skips the grinder, so choose another")
            if by != int(by):
                raise _refused("step", "must be a whole number for the grind")
            changed = replace(recipe, grind=recipe.grind + int(by))
            if changed.grind == NO_GRINDING:
                raise _refused("step", "the grind is already the finest, so choose another setting")
        case "temperature":
            pours = tuple(
                pour
                if isinstance(pour.temperature, str)
                else replace(pour, temperature=pour.temperature + by)
                for pour in recipe.pours
            )
            if pours == recipe.pours:
                raise _refused("setting", "no pour has a temperature in degrees, so choose another")
            changed = replace(recipe, pours=pours)
    return changed, Adjustment(setting, by)


def _refused(field: str, why: str) -> ToolInputInvalidError:
    return ToolInputInvalidError([FieldProblem(field, why)])
