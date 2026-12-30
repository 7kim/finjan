"""Estimated caffeine and cost of a cup, from its dose and its bag's price (#57, FR-30).

Worked out on each read and never stored, so a better figure corrects past cups
too. See ``docs/decisions/0049-caffeine-and-cost.md``.
"""

from collections.abc import Mapping
from typing import Any

from finjan.core.recipes import DripperType

CAFFEINE_MG_PER_G = 9.0
"""Caffeine in the cup for each gram of ground coffee, for a filter brew. One study
measured 134 to 165 mg per 8 oz cup at 15 g of water to 1 g of coffee (Lindsey and
others, Scientific Reports 14, 29126, 2024): roughly 7.5 to 10.5 mg/g. Arabica;
robusta has about twice as much."""
DECAF_SHARE = 0.03
"""What decaf keeps: about 97% is usually taken out (decision 0053)."""


def caffeine_mg(recipe: Mapping[str, Any] | None, *, decaf: bool = False) -> float | None:
    """A cup's caffeine in mg, from the recipe as it was sent. None for tea, whose leaves
    vary too much to guess, and when the recipe wasn't kept. ``decaf`` is true for a dose
    from a bag marked so (#78)."""
    if recipe is None or recipe["dripper"] == DripperType.TEA:
        return None
    return float(recipe["dose_g"]) * CAFFEINE_MG_PER_G * (DECAF_SHARE if decaf else 1)


def cost(grams: float | None, price: float | None, weight_g: float | None) -> float | None:
    """What a dose cost, in the household's currency: its share of the bag's price.
    None when the cup took no beans from a bag, or its bag has no price."""
    if grams is None or price is None or weight_g is None:
        return None
    return grams * price / weight_g
