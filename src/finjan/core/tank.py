"""An estimate of the water left in the tank (#166), from refills and brews.

The xBloom Studio has no water gauge, only a low-water switch. So a person says
how much is in the tank, and each brew started since takes its recipe's water
off. It is worked out on each read, so no brew can be counted twice.

The low-water warning (#39) doesn't use this: it goes by the switch alone.
See ``docs/decisions/0051-tank-water.md``.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from finjan.core import blind_test
from finjan.core.profiles import require_profile
from finjan.core.storage import BrewRow, TankRow
from finjan.core.sync.local import recipe_from_json
from finjan.driver.interface import LOW_WATER_LEFT_ML

TANK_ML = 946
"""What a full tank holds, from xBloom's own specifications (32 oz). Not yet measured
on the machine."""

_SURE = ("started", "finished")
"""A brew that is running or finished pours its whole recipe. Any other end may not have."""


@dataclass(frozen=True)
class Tank:
    """The water left, as an estimate."""

    left_ml: float | None = None
    """None until a person first says how much is in the tank. Never below 0."""
    uncertain: bool = False
    """True when a brew since then ended early, so it may have taken less than counted."""


def tank(engine: Engine) -> Tank:
    """The water left now."""
    with Session(engine) as session:
        return _tank(session)


def _tank(session: Session) -> Tank:
    row = session.get(TankRow, 1)
    if row is None:
        return Tank()
    brews = session.execute(
        select(BrewRow.recipe, BrewRow.status, BrewRow.account_recipe_id).where(
            BrewRow.started_at > row.at
        )
    ).all()
    used = sum(
        recipe_from_json(recipe).water_ml
        if recipe is not None
        # A blind test's cup counts as the larger one until its reveal (#102).
        else (
            blind_test.most_water(session, recipe_id).water_ml
            if blind_test.is_blind(recipe_id)
            else 0
        )
        for recipe, _, recipe_id in brews
    )
    return Tank(max(0.0, row.ml - used), any(status not in _SURE for _, status, _ in brews))


def _save(session: Session, ml: float, at: datetime) -> None:
    session.merge(TankRow(id=1, ml=min(max(ml, 0.0), TANK_ML), at=at))


def set_tank(
    engine: Engine, ml: float, profile_id: str, *, added: bool, clock: Callable[[], datetime]
) -> tuple[Tank, Tank]:
    """Save that the tank holds ``ml`` now, or with ``added`` that ``ml`` went in.

    It never holds more than :data:`TANK_ML`. Water added to a tank nobody has measured
    counts as all there is. Gives the estimate before and after.
    """
    require_profile(engine, profile_id)
    with Session(engine) as session, session.begin():
        before = _tank(session)
        _save(session, ml + ((before.left_ml or 0.0) if added else 0.0), clock())
        session.flush()
        return before, _tank(session)


def cap_low_tank(engine: Engine, *, clock: Callable[[], datetime]) -> None:
    """The low-water switch reads low, so no more than about 270 ml is left (#39).

    Saved, because the machine's reading is gone once the hub lets the link go. A tank
    nobody has measured stays unknown.
    """
    with Session(engine) as session, session.begin():
        left = _tank(session).left_ml
        if left is not None and left > LOW_WATER_LEFT_ML:
            _save(session, LOW_WATER_LEFT_ML, clock())
