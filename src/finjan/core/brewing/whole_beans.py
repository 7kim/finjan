"""The whole-bean check (NFR-21, #16).

The xBloom Studio can start pouring before its grinder has run, so the first
water lands on whole beans, and it reports no error when it does. The hub
watches for it itself: for a recipe that grinds, water before the grinder
has run stops the brew at the first pour.

The check only reads the driver's brew events, so it works the same on the
real machine and on the simulator. It never sends the machine anything; the
brew action sends the one stop.
"""

from finjan.core.recipes import NO_GRINDING, Recipe
from finjan.driver.interface import EventKind, MachineEvent

WHOLE_BEANS_STOPPED = (
    "Water started before the grinder had run, so it was pouring onto whole beans. "
    "Finjan stopped the brew at the first pour. Empty the dripper and check the "
    "grinder and the beans before you brew again."
)
"""What the person sees when the check stopped the brew."""

_WATER = frozenset({EventKind.WATERING_STARTED, EventKind.POUR})


class WholeBeanCheck:
    """Watches one brew for water before the grinder has run.

    It is armed for every recipe that grinds (grind above 0) and never for one
    that doesn't. Once the grinder has run, or once it has tripped, it is done
    for the brew.

    Args:
        recipe: The recipe the brew runs, as checked and sent.
    """

    def __init__(self, recipe: Recipe) -> None:
        self._armed = recipe.grind > NO_GRINDING

    @property
    def armed(self) -> bool:
        """True while water before the grinder would still stop the brew."""
        return self._armed

    def tripped_by(self, event: MachineEvent) -> bool:
        """True when ``event`` is water before the grinder has run. True once at most."""
        if not self._armed:
            return False
        if event.kind is EventKind.GRINDER_RAN:
            self._armed = False
            return False
        if event.kind in _WATER:
            self._armed = False
            return True
        return False
