"""The filter rinse (#160): a little hot water through the empty paper filter before a brew.

A rinse is its own short brew of a water-only recipe (grind 0), so it goes through the same
limits check, ready check, queue, live view and stop as any other. Nothing follows it by
itself: the coffee is another request, with its own ready check. Its row in ``brews`` counts
for the tank only; :data:`~finjan.core.storage.IS_A_CUP` keeps it out of everything else.

See ``docs/decisions/0077-filter-rinse.md``.
"""

from typing import Literal, get_args

from finjan.core.errors import CoreError, ErrorCode
from finjan.core.recipes import NO_GRINDING, DripperType, Pour, PourPattern, Recipe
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


def rinse_id(ml: int, dripper: DripperType) -> str:
    """The id a rinse is brewed and saved under."""
    return f"{RINSE_PREFIX}{ml}-{dripper}"


def _recipe(ml: RinseMl, dripper: DripperType) -> Recipe:
    pour = Pour(float(ml), RINSE_C, PourPattern.SPIRAL, flow_ml_s=3.0)
    return Recipe(
        name="Filter rinse",
        dripper=dripper,
        dose_g=_DOSE_G,
        ratio=ml / _DOSE_G,
        grind=NO_GRINDING,
        grinder_speed_rpm=90,
        pours=(pour,),
    )


RINSES = {
    rinse_id(ml, dripper): _recipe(ml, dripper)
    for ml in get_args(RinseMl)
    for dripper in PAPER_FILTERS
}
"""Every rinse there is, by its id."""


def is_rinse(recipe_id: str) -> bool:
    """True for a rinse's id."""
    return recipe_id.startswith(RINSE_PREFIX)
