"""An estimate of the water left in the tank, which the hub keeps by itself (#252).

The xBloom Studio has no water gauge, only a low-water switch. When the switch goes from
low to enough, someone filled the tank, so it counts as full. Each brew, filter rinse and
water test started since takes its water off. It is worked out on each read, so nothing
can be counted twice.

The low-water warning (#39) doesn't use this: it goes by the switch alone.
See ``docs/decisions/0087-water-counts-itself.md``.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from finjan.core import blind_test
from finjan.core.storage import BrewRow, TankRow
from finjan.core.sync.local import recipe_from_json
from finjan.driver.interface import LOW_WATER_LEFT_ML

TANK_ML = 946
"""What a full tank holds, from xBloom's own specifications (32 oz). Not yet measured
on the machine."""

CUP_ML = 240
"""A cup for someone with no usual, for the guest and for the Pi's first screen."""


@dataclass(frozen=True)
class Tank:
    """The water left, as an estimate."""

    low: bool = False
    """True when the machine's switch last read low. Never worked out from the estimate."""
    left_ml: float | None = None
    """None while it reads low, and until the first refill is seen. Never under what a tank
    has left when the switch trips: it would read low by then."""
    cup_ml: float = CUP_ML
    """The water in one cup of the person it is for."""

    @property
    def cups(self) -> int | None:
        """About how many whole cups are left: at least 1, or None with no estimate."""
        return None if self.left_ml is None else max(1, int(self.left_ml // self.cup_ml))


def tank(engine: Engine, cup_ml: float = CUP_ML) -> Tank:
    """The water left now, in cups of ``cup_ml``."""
    with Session(engine) as session:
        row = session.get(TankRow, 1)
        if row is None or row.low or row.ml is None or row.at is None:
            return Tank(low=row is not None and row.low is True, cup_ml=cup_ml)
        left = row.ml - _used(session, row.at)
        return Tank(left_ml=max(float(LOW_WATER_LEFT_ML), left), cup_ml=cup_ml)


def _used(session: Session, since: datetime) -> float:
    """The water of every brew started after ``since``, rinses and water tests included."""
    brews = session.execute(
        select(BrewRow.recipe, BrewRow.poured_ml, BrewRow.account_recipe_id).where(
            BrewRow.started_at > since
        )
    )
    used = 0.0
    for recipe, poured_ml, recipe_id in brews:
        if poured_ml is not None:  # it ended early, and the machine said how much it poured
            used += poured_ml
        elif recipe is not None:
            used += recipe_from_json(recipe).water_ml
        elif blind_test.is_blind(recipe_id):
            # A blind test's cup counts as the larger one until its reveal (#102).
            used += blind_test.most_water(session, recipe_id).water_ml
    return used


def note_switch(engine: Engine, low: bool, *, clock: Callable[[], datetime]) -> None:
    """Save what the low-water switch reads. From low to enough, the tank counts as full.

    The last reading is kept in the database, so a refill is noticed even when the hub
    restarted or let the link go in between.
    """
    with Session(engine) as session, session.begin():
        row = session.get(TankRow, 1)
        if row is None:
            session.add(TankRow(id=1, low=low))
            return
        if row.low is low:
            return
        if row.low:
            row.ml, row.at = TANK_ML, clock()
        row.low = low
