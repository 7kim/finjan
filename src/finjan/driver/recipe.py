"""Read a recipe in Finjan's shape and turn it into what the machine takes.

Core sends the driver a recipe as a plain mapping in Finjan's own field names,
the names of ``finjan.core.recipes.Recipe`` (#12)::

    {
        "name": "Hakim's usual",
        "dripper": "omni",            # omni, other, xpod or tea
        "dose_g": 15.0,
        "ratio": 15.0,
        "grind": 30,                  # 0 skips the grinder
        "grinder_speed_rpm": 100,     # needed when the recipe grinds
        "pours": [
            {
                "water_ml": 45.0,
                "temperature": 93,    # degrees C, "room temperature" or "boiling point"
                "pattern": "spiral",  # spiral, ring or center
                "flow_ml_s": 3.0,
                "pause_s": 30,
                "agitate_before": False,
                "agitate_after": False,
            },
        ],
        "bypass": None,
    }

The machine limits are core's job (#12, NFR-01). This module only checks that
the recipe has the shape the driver needs, so a missing field fails here with
a plain message instead of as a refusal from the machine.

Nothing here imports xbloom-py: the machine's field names are plain strings,
and ``tests/test_driver_recipe.py`` checks the codes below against the pinned
xbloom-py.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from finjan.driver.interface import RecipeData, RecipeFormatError, RecipeNotSupportedError

ROOM_TEMPERATURE = "room temperature"
BOILING_POINT = "boiling point"

Target = float | str
"""A pour's target temperature: degrees Celsius, or one of the two settings."""

# From xbloom-py (https://github.com/Alshekhi/xbloom-py), release 0.8.0 on PyPI, xbloom/spec.py, changed  # noqa: E501
# The machine's temperature settings, in degrees on the wire (ROOM_TEMP_C, BOILING_POINT_C).
_SETTING_WIRE_C: dict[str, int] = {ROOM_TEMPERATURE: 20, BOILING_POINT: 98}
# Pour patterns as the xBloom recipe API numbers them (PATTERNS: 1 centered, 2 spiral, 3 circular).
_PATTERN_API: dict[str, int] = {"center": 1, "spiral": 2, "ring": 3}
# What the recipe brews into, as the API numbers it (CUP_TYPES: 1 xPod, 2 Omni, 3 other, 4 tea).
_CUP_TYPE: dict[str, int] = {"xpod": 1, "omni": 2, "other": 3, "tea": 4}
# The API's switch values: 1 on, 2 off.
_ON, _OFF = 1, 2

DEFAULT_PATTERN = "spiral"
DEFAULT_DRIPPER = "other"


@dataclass(frozen=True)
class PlannedPour:
    """One pour, as the driver reads it from the recipe."""

    water_ml: float
    flow_ml_s: float
    pause_s: int
    temperature: Target
    """The recipe's target. The machine never reports a measured temperature."""
    pattern: str = DEFAULT_PATTERN
    agitate_before: bool = False
    agitate_after: bool = False

    @property
    def pour_s(self) -> float:
        """How long the water takes to pour at the recipe's flow rate."""
        return self.water_ml / self.flow_ml_s


@dataclass(frozen=True)
class BrewPlan:
    """A recipe the driver has read and can send."""

    name: str
    dripper: str
    dose_g: float
    grind: int
    grinder_speed_rpm: int
    pours: tuple[PlannedPour, ...]

    @property
    def grinds(self) -> bool:
        return self.grind > 0

    @property
    def water_ml(self) -> float:
        """All the water the brew takes from the tank."""
        return sum(pour.water_ml for pour in self.pours)


def plan_recipe(recipe: RecipeData) -> BrewPlan:
    """Read ``recipe`` in Finjan's field names.

    Raises:
        RecipeFormatError: a field the driver needs is missing or the wrong kind.
        RecipeNotSupportedError: the recipe asks for something the driver can't
            send yet (bypass water).
    """
    if recipe.get("bypass") is not None:
        raise RecipeNotSupportedError(
            "Finjan can't send bypass water to the xBloom Studio yet, so this recipe "
            "would brew without it. Remove the bypass to brew it from Finjan."
        )
    # The dose command carries whole grams; xbloom-py would round a half gram silently (#119).
    dose = _whole(recipe, "dose_g", "the dose", minimum=1)
    grind = _whole(recipe, "grind", "the grind setting", minimum=0)
    speed = 0
    if grind > 0:
        speed = _whole(recipe, "grinder_speed_rpm", "the grinder speed", minimum=1)
    dripper = recipe.get("dripper", DEFAULT_DRIPPER)
    if dripper not in _CUP_TYPE:
        raise RecipeFormatError(f"The recipe's dripper {dripper!r} isn't one Finjan knows.")
    raw_pours = recipe.get("pours")
    if not isinstance(raw_pours, Sequence) or isinstance(raw_pours, str) or not raw_pours:
        raise RecipeFormatError("The recipe has no pours.")
    pours = tuple(_plan_pour(raw, number) for number, raw in enumerate(raw_pours, start=1))
    name = recipe.get("name")
    return BrewPlan(
        name=name if isinstance(name, str) else "",
        dripper=str(dripper),
        dose_g=dose,
        grind=grind,
        grinder_speed_rpm=speed,
        pours=pours,
    )


def to_xbloom_recipe(plan: BrewPlan) -> dict[str, object]:
    """The recipe in xbloom-py's field names, ready for its frame builder."""
    grinds = plan.grinds
    return {
        "name": plan.name,
        "dose_g": plan.dose_g,
        "grinder_size": plan.grind,
        "grinder_size_enabled": _ON if grinds else _OFF,
        "rpm": plan.grinder_speed_rpm if grinds else 0,
        "cup_type": _CUP_TYPE[plan.dripper],
        "pours": [
            {
                "volume_ml": pour.water_ml,
                "temperature_c": wire_temperature(pour.temperature),
                "pattern": _PATTERN_API[pour.pattern],
                "flow_rate": pour.flow_ml_s,
                "pause_s": pour.pause_s,
                "agitate_before": _ON if pour.agitate_before else _OFF,
                "agitate_after": _ON if pour.agitate_after else _OFF,
            }
            for pour in plan.pours
        ],
    }


def plan_as_recipe(plan: BrewPlan) -> dict[str, object]:
    """``plan`` back in Finjan's field names, as :func:`plan_recipe` reads them.

    The simulated link hands the simulated machine exactly what the driver sends.
    """
    return {
        "name": plan.name,
        "dripper": plan.dripper,
        "dose_g": plan.dose_g,
        "grind": plan.grind,
        "grinder_speed_rpm": plan.grinder_speed_rpm,
        "pours": [
            {
                "water_ml": pour.water_ml,
                "temperature": pour.temperature,
                "pattern": pour.pattern,
                "flow_ml_s": pour.flow_ml_s,
                "pause_s": pour.pause_s,
                "agitate_before": pour.agitate_before,
                "agitate_after": pour.agitate_after,
            }
            for pour in plan.pours
        ],
        "bypass": None,
    }


def wire_temperature(target: Target) -> int:
    """The degrees the machine takes for a target, settings included."""
    if isinstance(target, str):
        return _SETTING_WIRE_C[target]
    return round(target)


def _plan_pour(raw: object, number: int) -> PlannedPour:
    if not isinstance(raw, Mapping):
        raise RecipeFormatError(f"Pour {number} of the recipe isn't a pour.")
    where = f"pour {number}"
    water = _positive(raw, "water_ml", f"the water of {where}")
    flow = _positive(raw, "flow_ml_s", f"the flow rate of {where}")
    pause = _whole(raw, "pause_s", f"the pause after {where}", minimum=0, default=0)
    pattern = raw.get("pattern", DEFAULT_PATTERN)
    if pattern not in _PATTERN_API:
        raise RecipeFormatError(f"The pattern {pattern!r} of {where} isn't one Finjan knows.")
    return PlannedPour(
        water_ml=water,
        flow_ml_s=flow,
        pause_s=pause,
        temperature=_target(raw.get("temperature"), where),
        pattern=str(pattern),
        agitate_before=_flag(raw, "agitate_before", where),
        agitate_after=_flag(raw, "agitate_after", where),
    )


def _target(value: object, where: str) -> Target:
    if isinstance(value, str) and value in _SETTING_WIRE_C:
        return value
    number = _number(value)
    if number is None:
        raise RecipeFormatError(f"The recipe doesn't give a temperature for {where}.")
    return number


def _flag(raw: Mapping[str, object], key: str, where: str) -> bool:
    value = raw.get(key, False)
    if not isinstance(value, bool):
        raise RecipeFormatError(f"{key} of {where} should be true or false.")
    return value


def _positive(raw: Mapping[str, object], key: str, what: str) -> float:
    value = _number(raw.get(key))
    if value is None or value <= 0:
        raise RecipeFormatError(f"The recipe doesn't give {what} ({key}).")
    return value


def _whole(
    raw: Mapping[str, object],
    key: str,
    what: str,
    *,
    minimum: int,
    default: int | None = None,
) -> int:
    value = raw.get(key, default)
    number = _number(value)
    if number is None or number != int(number) or number < minimum:
        raise RecipeFormatError(f"The recipe doesn't give {what} as a whole number ({key}).")
    return int(number)


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    if math.isnan(value) or math.isinf(value):
        return None
    return float(value)
