"""Recipes and the machine limits check (NFR-01).

Every recipe goes through ``check_before_save``, ``check_on_sync_import`` or
``check_before_send``, whatever its source. Code that saves a recipe or sends
one to the machine takes the ``CheckedRecipe`` they return, never a bare
``Recipe``.
"""

from finjan.core.recipes.check import (
    CheckedRecipe,
    CheckPoint,
    LimitViolation,
    RecipeRefusedError,
    RecipeSource,
    check_before_save,
    check_before_send,
    check_on_sync_import,
    check_recipe,
    require_within_limits,
)
from finjan.core.recipes.limits import Limit, MachineLimits, machine_limits, parse_limits
from finjan.core.recipes.model import (
    NO_GRINDING,
    Bypass,
    DripperType,
    Pour,
    PourPattern,
    Recipe,
    SpecialTemperature,
    Temperature,
)

__all__ = [
    "NO_GRINDING",
    "Bypass",
    "CheckPoint",
    "CheckedRecipe",
    "DripperType",
    "Limit",
    "LimitViolation",
    "MachineLimits",
    "Pour",
    "PourPattern",
    "Recipe",
    "RecipeRefusedError",
    "RecipeSource",
    "SpecialTemperature",
    "Temperature",
    "check_before_save",
    "check_before_send",
    "check_on_sync_import",
    "check_recipe",
    "machine_limits",
    "parse_limits",
    "require_within_limits",
]
