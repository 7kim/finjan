"""A recipe with another dose or ratio, every pour scaled by the same factor (#171, FR-10),
and its iced version, where ice takes the place of some of the water (#174).

This only does the maths. The result still has to pass the limits check before
it is saved or sent. See ``docs/decisions/0052-one-time-changes.md`` and
``0079-iced-recipes.md``.
"""

from dataclasses import dataclass, replace
from math import floor

from finjan.core.recipes.check import check_recipe
from finjan.core.recipes.model import Recipe

_FLOAT_SLACK = 1e-6


@dataclass(frozen=True)
class OneTimeChange:
    """Another dose and ratio for one cup. The saved recipe never changes."""

    dose_g: float
    ratio: float
    grind: int | None = None
    """Another grind too, for a dial-in's test cup (#93). No screen or AI can ask for one."""
    recipe: Recipe | None = None
    """The exact version to brew in place of the saved copy, for one sent to the Pi (#179)."""
    ice_percent: int = 0
    """How much of the cup's water a person adds as ice instead (#174). ``ratio`` still
    counts it."""

    def __str__(self) -> str:
        if self.recipe is not None:
            return "sent from the iPhone"
        grind = "" if self.grind is None else f", grind {self.grind}"
        ice = f", {self.ice_percent}% of it ice" if self.ice_percent else ""
        return f"one time: {self.dose_g:g} g at 1:{self.ratio:g}{ice}{grind}"


def scale_recipe(recipe: Recipe, change: OneTimeChange) -> Recipe:
    """``recipe`` with the changed dose and ratio, in whole ml of water.

    The machine counts whole ml, so the total is dose times ratio cut to whole ml.
    Each pour is cut too, and the ml left over go to the pours that lost most, so no
    pour is more than 1 ml from its exact share. With nothing changed, it is the
    recipe as it was.
    """
    if change.recipe is not None:
        recipe = change.recipe
    if change.grind is not None:
        recipe = replace(recipe, grind=change.grind)
    if change.ice_percent:
        return _iced(scale_recipe(recipe, replace(change, ice_percent=0, recipe=None)), change)
    if (change.dose_g, change.ratio) == (recipe.dose_g, recipe.ratio):
        return recipe
    total = floor(change.dose_g * change.ratio + _FLOAT_SLACK)
    factor = total / sum(pour.water_ml for pour in recipe.pours)
    exact = [pour.water_ml * factor for pour in recipe.pours]
    water = [floor(ml + _FLOAT_SLACK) for ml in exact]
    most_lost = sorted(range(len(exact)), key=lambda at: water[at] - exact[at])
    for at in most_lost[: total - sum(water)]:
        water[at] += 1
    bypass = recipe.bypass
    return replace(
        recipe,
        dose_g=change.dose_g,
        ratio=change.ratio,
        pours=tuple(
            replace(pour, water_ml=float(ml)) for pour, ml in zip(recipe.pours, water, strict=True)
        ),
        bypass=None
        if bypass is None
        else replace(bypass, water_ml=float(round(bypass.water_ml * factor))),
        ice_g=float(round(recipe.ice_g * factor)),
    )


def _iced(hot: Recipe, change: OneTimeChange) -> Recipe:
    """``hot`` at the same dose, with ice for the water it no longer pours.

    The machine's ratio moves in steps of 0.5, so the share is the nearest it can make, and
    the ice is what is really missing: the cup ends with as much liquid as the hot one.
    """
    ratio = round(hot.ratio * (1 - change.ice_percent / 100) * 2) / 2
    poured = scale_recipe(hot, OneTimeChange(hot.dose_g, ratio))
    return replace(poured, ice_g=poured.ice_g + round(hot.water_ml - poured.water_ml))


def dose_to_finish(recipe: Recipe, grams_left: float) -> float | None:
    """The dose that uses up a bag with less left than ``recipe`` needs, at its own ratio.

    Whole grams, as the machine takes them (#119). None when the bag has enough, or when
    the scaled recipe would be outside the limits.
    """
    dose = float(floor(grams_left))
    if grams_left >= recipe.dose_g or dose <= 0:
        return None
    scaled = scale_recipe(recipe, OneTimeChange(dose, recipe.ratio))
    return None if check_recipe(scaled) else dose
