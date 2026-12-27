"""Keep the shared bean stock (#51): add bags, choose the one in use, count each dose.

Every brew the machine starts takes its recipe's dose from the bag in use, once
(:func:`take_dose`), so the grams left go down with each cup whoever brewed it.
A bag never goes below 0 g: a brew from a bag with less left than its dose
still brews, and the bag shows 0 g. Counting beans never stops a brew.
"""

import logging
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from finjan.core.beans.model import (
    TAKES_BEANS,
    BagDraft,
    BeanBag,
    BeanBagNotFoundError,
    BeanStock,
    check_draft,
    check_low_level,
)
from finjan.core.idle import BeansLeft
from finjan.core.profiles import require_profile
from finjan.core.recipes import Recipe
from finjan.core.storage import BeanBagRow, BeanDrawRow, BeanStockRow

log = logging.getLogger(__name__)

STOCK_ID = 1
"""The stock's one row, written by migration 0029."""


def _stock_row(session: Session) -> BeanStockRow:
    row = session.get(BeanStockRow, STOCK_ID)
    if row is None:  # the migration writes it; a hand-edited database may not have it
        msg = "the bean stock's row is missing: run the migrations"
        raise RuntimeError(msg)
    return row


def _bag(row: BeanBagRow, stock: BeanStockRow, brews: int) -> BeanBag:
    return BeanBag(
        id=row.id,
        name=row.name,
        origin=row.origin,
        roast_date=row.roast_date,
        weight_g=row.weight_g,
        grams_left=max(0.0, row.grams_left),
        price=row.price,
        added_by=row.added_by,
        added_at=row.added_at,
        in_use=stock.bag_in_use == row.id,
        low=row.grams_left < stock.low_below_g,
        brews=brews,
    )


def _brews(session: Session, bag_id: int | None = None) -> dict[int, int]:
    query = select(BeanDrawRow.bag_id, func.count()).group_by(BeanDrawRow.bag_id)
    if bag_id is not None:
        query = query.where(BeanDrawRow.bag_id == bag_id)
    return {bag: count for bag, count in session.execute(query).all()}  # noqa: C416 - rows


def _read_stock(session: Session) -> BeanStock:
    stock = _stock_row(session)
    brews = _brews(session)
    rows = session.scalars(select(BeanBagRow).order_by(BeanBagRow.id))
    return BeanStock(
        bags=tuple(_bag(row, stock, brews.get(row.id, 0)) for row in rows),
        low_below_g=stock.low_below_g,
    )


def _own_bag(session: Session, bag_id: int) -> BeanBagRow:
    row = session.get(BeanBagRow, bag_id)
    if row is None:
        raise BeanBagNotFoundError(bag_id)
    return row


def bean_stock(engine: Engine) -> BeanStock:
    """Every bag, the one in use and the low level, as they stand now."""
    with Session(engine) as session:
        return _read_stock(session)


def get_bag(engine: Engine, bag_id: int) -> BeanBag:
    """One bag. Raises :class:`BeanBagNotFoundError`."""
    with Session(engine) as session:
        row = _own_bag(session, bag_id)
        return _bag(row, _stock_row(session), _brews(session, bag_id).get(bag_id, 0))


def add_bag(
    engine: Engine, draft: BagDraft, profile_id: str, *, clock: Callable[[], datetime]
) -> BeanBag:
    """Add a bag typed in by ``profile_id``, once every field passes.

    The first bag, or one added while no bag is in use, becomes the bag in use.
    Needs no internet: it only writes to the Pi's own database.
    """
    require_profile(engine, profile_id)
    now = clock()
    checked = check_draft(draft, now.date())
    with Session(engine) as session, session.begin():
        row = BeanBagRow(
            name=checked.name,
            origin=checked.origin,
            roast_date=checked.roast_date,
            weight_g=checked.weight_g,
            grams_left=checked.weight_g,
            price=checked.price,
            added_by=profile_id,
            added_at=now,
        )
        session.add(row)
        session.flush()
        stock = _stock_row(session)
        if stock.bag_in_use is None:
            stock.bag_in_use = row.id
            stock.chosen_by = profile_id
        return _bag(row, stock, 0)


def choose_bag(engine: Engine, bag_id: int, profile_id: str) -> BeanStock:
    """Make ``bag_id`` the bag every brew takes its dose from."""
    require_profile(engine, profile_id)
    with Session(engine) as session, session.begin():
        _own_bag(session, bag_id)
        stock = _stock_row(session)
        stock.bag_in_use = bag_id
        stock.chosen_by = profile_id
        session.flush()
        return _read_stock(session)


def set_low_level(engine: Engine, grams: float, profile_id: str) -> BeanStock:
    """Change the grams below which a bag is low."""
    require_profile(engine, profile_id)
    level = check_low_level(grams)
    with Session(engine) as session, session.begin():
        stock = _stock_row(session)
        stock.low_below_g = level
        stock.chosen_by = profile_id
        session.flush()
        return _read_stock(session)


def take_dose(
    engine: Engine, brew_id: int, recipe: Recipe, *, clock: Callable[[], datetime]
) -> float | None:
    """Take a started brew's dose from the bag in use, once. The grams taken, or None.

    Nothing is taken with no bag in use, for a recipe whose dripper brings its own
    coffee or tea (an xPod, tea), or a second time for the same brew.
    """
    if recipe.dripper not in TAKES_BEANS:
        return None
    with Session(engine) as session, session.begin():
        stock = _stock_row(session)
        if stock.bag_in_use is None or session.get(BeanDrawRow, brew_id) is not None:
            return None
        bag_id = stock.bag_in_use
        bag = _own_bag(session, bag_id)
        grams = float(recipe.dose_g)
        bag.grams_left = max(0.0, bag.grams_left - grams)
        session.add(BeanDrawRow(brew_id=brew_id, bag_id=bag_id, grams=grams, at=clock()))
    log.info("Brew %s took %.1f g from bag %s", brew_id, grams, bag_id)
    return grams


class BeanStockSource:
    """The beans left, for the Pi's idle screen (#37): the bag in use and whether it is low.

    Gives None before the first bag, so the screen leaves the beans out.
    """

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def beans_left(self) -> BeansLeft | None:
        stock = bean_stock(self._engine)
        grams = stock.grams_left
        return None if grams is None else BeansLeft(grams=grams, low=stock.low)
