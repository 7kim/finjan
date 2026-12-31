"""The low-water warning before a brew (NFR-23, #39).

When the tank's low-water switch trips, about :data:`LOW_WATER_LEFT_ML` is left
in it. The hub adds up a recipe's water (every pour and the bypass, see
:attr:`~finjan.core.recipes.Recipe.water_ml`) and, while the tank reads low,
warns before a brew that needs more than that. A person can still go ahead
for that one brew; the warning only makes sure they know first.

The rule lives here once, so every surface gets the same warning from the
brew action (NFR-24). See ``docs/decisions/0039-low-water-warning.md``.
"""

from finjan.core.recipes import Recipe
from finjan.driver.interface import LOW_WATER_LEFT_ML

__all__ = ["LOW_WATER_LEFT_ML", "low_water_warning", "warns_on_low_water"]


def warns_on_low_water(recipe: Recipe, water_low: bool | None, rinsed_ml: float = 0) -> bool:
    """True when the tank reads low and ``recipe`` needs more than is left in it.

    ``rinsed_ml`` is what a filter rinse just took from it (#160).
    A tank the hub has no reading for (``None``) gets no warning: the machine's
    own refusal still says so if it is short (stage 1, decision 0012).
    """
    return water_low is True and recipe.water_ml + rinsed_ml > LOW_WATER_LEFT_ML


def low_water_warning(water_needed_ml: float) -> str:
    """The plain warning a person sees, with the water the brew needs."""
    return (
        f"The water tank reads low, so it has about {LOW_WATER_LEFT_ML} ml left, and this "
        f"brew needs {_ml(water_needed_ml)} ml. Fill the tank and brew again, or brew it "
        "anyway: the machine may run out of water and end the brew part way."
    )


def _ml(value: float) -> str:
    return f"{round(value, 1):g}"
