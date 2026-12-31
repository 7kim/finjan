"""What the Pi's idle screen shows besides the clock: the next brew and the beans left.

FR-05 (#37): when nobody is brewing, the Pi shows the clock, the next scheduled
brew and the grams of beans left. The clock is the Pi's own; this module holds
the other two, each read through a small source that core asks when the screen
does:

- :class:`NextBrewSource` gives the next scheduled brew. The morning schedule
  (#65, stage 4) plugs in here. Until then the hub uses :data:`NO_SCHEDULE`,
  and the screen says "Nothing scheduled".
- :class:`BeansLeftSource` gives the grams of beans left. Bean bags (#51)
  plug in here: the hub uses :class:`~finjan.core.beans.BeanStockSource`, the
  bag in use and whether it is low (decision 0043). Before the first bag it
  gives None, and the screen leaves the beans out.

A source is asked only to read; it never changes anything, so the idle screen
writes nothing to the activity log. See decision 0037.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:  # care reads beans, and beans reads this module
    from finjan.core.beans import BeanBag
    from finjan.core.care import CareTask
    from finjan.core.screensaver import ScreensaverMode
    from finjan.core.supplies import Supply
    from finjan.core.tank import Tank


@dataclass(frozen=True)
class ScheduledBrew:
    """One brew a schedule will start, as the schedule (#65) keeps it."""

    at: datetime
    """When it starts. Timezone-aware."""
    profile_id: str
    """Whose brew it is: the cup counts for this profile."""
    recipe_id: str
    recipe_name: str


@dataclass(frozen=True)
class NextBrew:
    """The next scheduled brew, with the name of the person it brews for."""

    at: datetime
    profile_id: str
    profile_name: str
    recipe_id: str
    recipe_name: str


@dataclass(frozen=True)
class BeansLeft:
    """The beans left in stock, as bean bags (#51) count them down."""

    grams: float
    """Grams left in the bag in use. Never below zero."""
    low: bool
    """True when the bag in use has fewer grams left than the low level (#51)."""


class NextBrewSource(Protocol):
    """Where core reads the next scheduled brew. The schedule (#65) is one."""

    def next_brew(self, now: datetime) -> ScheduledBrew | None:
        """The first brew due at or after ``now``, or None when nothing is scheduled."""
        ...


class BeansLeftSource(Protocol):
    """Where core reads the beans left. Bean bags (#51) are one."""

    def beans_left(self) -> BeansLeft | None:
        """The beans left now, or None while Finjan doesn't count beans."""
        ...


class _NoSchedule:
    """Before the morning schedule (#65): nothing is ever scheduled."""

    def next_brew(self, now: datetime) -> ScheduledBrew | None:
        return None


class _NoBeanStock:
    """Counts no beans: for a test, or a hub that keeps no stock."""

    def beans_left(self) -> BeansLeft | None:
        return None


NO_SCHEDULE: NextBrewSource = _NoSchedule()
"""The hub's schedule until #65: nothing scheduled."""

NO_BEAN_STOCK: BeansLeftSource = _NoBeanStock()
"""A bean stock that counts nothing, so the screen leaves the beans out. The hub
itself counts the bags since #51."""


@dataclass(frozen=True)
class IdleScreen:
    """What the idle screen shows besides the clock."""

    next_brew: NextBrew | None
    """None when nothing is scheduled: the screen says so."""
    beans: BeansLeft | None
    """None while Finjan doesn't count beans: the screen leaves them out."""
    care: "tuple[CareTask, ...]" = ()
    """The care tasks that are due and not snoozed (#58)."""
    supplies_low: "tuple[Supply, ...]" = ()
    """The supplies at their low level or below (#169)."""
    tank: "Tank | None" = None
    """The estimated water left in the tank (#166)."""
    screensaver: "ScreensaverMode | None" = None
    """What the screensaver shows. None means both."""
    bag: "BeanBag | None" = None
    """The bag in use, for the screensaver. None with no bag, or an empty one."""
