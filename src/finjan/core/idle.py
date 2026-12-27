"""What the Pi's idle screen shows besides the clock: the next brew and the beans left.

FR-05 (#37): when nobody is brewing, the Pi shows the clock, the next scheduled
brew and the grams of beans left. The clock is the Pi's own; this module holds
the other two, each read through a small source that core asks when the screen
does:

- :class:`NextBrewSource` gives the next scheduled brew. The morning schedule
  (#65, stage 4) plugs in here. Until then the hub uses :data:`NO_SCHEDULE`,
  and the screen says "Nothing scheduled".
- :class:`BeansLeftSource` gives the grams of beans left. Bean bags (#51,
  stage 3) plug in here. Until then the hub uses :data:`NO_BEAN_STOCK`, and the
  screen leaves the beans out, as the ticket asks.

A source is asked only to read; it never changes anything, so the idle screen
writes nothing to the activity log. See decision 0037.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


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
    """Grams left across the bags in use. Never below zero."""
    low: bool
    """True when bean bags say stock is low (#51 sets the line)."""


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
    """Before bean bags (#51): Finjan doesn't count beans yet."""

    def beans_left(self) -> BeansLeft | None:
        return None


NO_SCHEDULE: NextBrewSource = _NoSchedule()
"""The hub's schedule until #65: nothing scheduled."""

NO_BEAN_STOCK: BeansLeftSource = _NoBeanStock()
"""The hub's bean stock until #51: not counted, so the screen leaves it out."""


@dataclass(frozen=True)
class IdleScreen:
    """What the idle screen shows besides the clock."""

    next_brew: NextBrew | None
    """None when nothing is scheduled: the screen says so."""
    beans: BeansLeft | None
    """None while Finjan doesn't count beans: the screen leaves them out."""
