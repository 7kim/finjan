"""Turn a recipe from the xBloom account into Finjan's typed recipe."""

import math
from enum import StrEnum
from typing import cast

from finjan.core.recipes import (
    Bypass,
    DripperType,
    Pour,
    PourPattern,
    Recipe,
    SpecialTemperature,
    Temperature,
)
from finjan.driver.account import AccountPour, AccountRecipe


def known[E: StrEnum](kind: type[E], value: str) -> E:
    """The enum member for ``value``, or ``value`` itself if Finjan doesn't know it.

    An unknown value is kept, not dropped, so the limits check names it as the
    reason the recipe can't be brewed.
    """
    try:
        return kind(value)
    except ValueError:
        return cast("E", value)


def _whole(value: float) -> int:
    """A whole number as an int. Anything else is kept as it is, so the check refuses it."""
    if value.is_integer():
        return int(value)
    return cast("int", value)


def _temperature(value: float | str) -> Temperature:
    if isinstance(value, str):
        return known(SpecialTemperature, value)
    # The machine takes whole degrees C. One set in Fahrenheit isn't: 198 °F is 92.22 °C.
    return round(value) if math.isfinite(value) else _whole(value)


def _pour(pour: AccountPour) -> Pour:
    return Pour(
        water_ml=pour.water_ml,
        temperature=_temperature(pour.temperature),
        pattern=known(PourPattern, pour.pattern),
        flow_ml_s=pour.flow_ml_s,
        pause_s=_whole(pour.pause_s),
        agitate_before=pour.agitate_before,
        agitate_after=pour.agitate_after,
    )


def recipe_from_account(recipe: AccountRecipe) -> Recipe:
    """Finjan's recipe for one recipe from the account, before the limits check."""
    bypass = None
    if recipe.bypass_water_ml is not None and recipe.bypass_temperature is not None:
        bypass = Bypass(
            water_ml=recipe.bypass_water_ml,
            temperature=_temperature(recipe.bypass_temperature),
        )
    return Recipe(
        name=recipe.name,
        dripper=known(DripperType, recipe.dripper),
        dose_g=recipe.dose_g,
        ratio=recipe.ratio,
        grind=_whole(recipe.grind),
        grinder_speed_rpm=_whole(recipe.grinder_speed_rpm),
        pours=tuple(_pour(pour) for pour in recipe.pours),
        bypass=bypass,
    )


def _account_temperature(value: Temperature) -> float | str:
    if isinstance(value, SpecialTemperature):
        return value.value
    return float(value)


def account_recipe_from(recipe: Recipe) -> AccountRecipe:
    """The recipe under the account's names, to write it to xBloom (FR-13, #44).

    The opposite of :func:`recipe_from_account`. The ``account_id`` is left
    empty: the writer is told which recipe in the account to change.
    """
    bypass = recipe.bypass
    return AccountRecipe(
        account_id="",
        name=recipe.name,
        dripper=str(recipe.dripper),
        dose_g=float(recipe.dose_g),
        ratio=float(recipe.ratio),
        grind=float(recipe.grind),
        grinder_speed_rpm=float(recipe.grinder_speed_rpm),
        pours=tuple(
            AccountPour(
                water_ml=float(pour.water_ml),
                temperature=_account_temperature(pour.temperature),
                pattern=str(pour.pattern),
                flow_ml_s=float(pour.flow_ml_s),
                pause_s=float(pour.pause_s),
                agitate_before=pour.agitate_before,
                agitate_after=pour.agitate_after,
            )
            for pour in recipe.pours
        ),
        bypass_water_ml=None if bypass is None else float(bypass.water_ml),
        bypass_temperature=None if bypass is None else _account_temperature(bypass.temperature),
    )
