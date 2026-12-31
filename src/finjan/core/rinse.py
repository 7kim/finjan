"""The filter rinse (#160): a little hot water through the empty paper filter before a brew.

A rinse is its own short brew of a water-only recipe (grind 0), so it goes through the same
limits check, ready check, queue, live view and stop as any other. Nothing follows it by
itself: the coffee is another request, with its own ready check. Its row in ``brews`` counts
for the tank only; :data:`~finjan.core.storage.IS_A_CUP` keeps it out of everything else.

The water test is the same kind of brew: a little water, to see that the machine pours.

See ``docs/decisions/0077-filter-rinse.md`` and ``0081-easy-water-test.md``.
"""

from typing import Literal, get_args

from finjan.core.errors import CoreError, ErrorCode
from finjan.core.recipes import (
    NO_GRINDING,
    DripperType,
    Pour,
    PourPattern,
    Recipe,
    SpecialTemperature,
    Temperature,
)
from finjan.core.storage import RINSE_PREFIX

RinseMl = Literal[45, 60, 75]
"""How much water a rinse may take. 45 ml with grind 0 was poured on the real machine."""

PAPER_FILTERS = (DripperType.OMNI, DripperType.OTHER)
"""What brews through a paper filter. An xPod and tea don't."""

RINSE_C = 92
"""ponytail: one temperature for everyone; make it a setting if anyone asks."""

_DOSE_G = 5.0  # the machine's smallest; with grind 0 it only sets the ratio


class RinseNotNowError(CoreError):
    """The rinse is off, or the machine isn't free for it (#160)."""

    code = ErrorCode.RINSE_NOT_NOW


class WaterTestNotNowError(CoreError):
    """The machine isn't free for a water test."""

    code = ErrorCode.MACHINE_BUSY


def rinse_id(ml: int, dripper: DripperType) -> str:
    """The id a rinse is brewed and saved under."""
    return f"{RINSE_PREFIX}{ml}-{dripper}"


def _recipe(
    ml: RinseMl, dripper: DripperType, name: str = "Filter rinse", at: Temperature = RINSE_C
) -> Recipe:
    pour = Pour(float(ml), at, PourPattern.SPIRAL, flow_ml_s=3.0)
    return Recipe(
        name=name,
        dripper=dripper,
        dose_g=_DOSE_G,
        ratio=ml / _DOSE_G,
        grind=NO_GRINDING,
        grinder_speed_rpm=90,
        pours=(pour,),
    )


WATER_TEST = f"{RINSE_PREFIX}water-test"
"""The water test's id. A rinse's prefix, so it is no cup either."""

RINSES = {
    rinse_id(ml, dripper): _recipe(ml, dripper)
    for ml in get_args(RinseMl)
    for dripper in PAPER_FILTERS
} | {
    # As the water-only brews that finished on the real machine: 45 ml, room temperature.
    WATER_TEST: _recipe(45, DripperType.OMNI, "Water test", SpecialTemperature.ROOM)
}
"""Every rinse there is and the water test, by id."""


def is_rinse(recipe_id: str) -> bool:
    """True for a rinse's id."""
    return recipe_id.startswith(RINSE_PREFIX)
