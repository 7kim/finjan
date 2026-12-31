"""Keep the shared bean stock (#51): add bags, choose the one in use, count each dose.

Every brew the machine starts takes its recipe's dose from the bag in use, once
(:func:`take_dose`), so the grams left go down with each cup whoever brewed it.
A bag never goes below 0 g: a brew from a bag with less left than its dose
still brews, and the bag shows 0 g. Counting beans never stops a brew.

Bags list oldest roast first, each with where it stands in its resting range
today (#52), by the Pi's own local date.
"""

import logging
from collections.abc import Callable
from datetime import UTC, date, datetime

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from finjan.core.beans.model import (
    TAKES_BEANS,
    BagDraft,
    BeanBag,
    BeanBagNotFoundError,
    BeanStock,
    Roast,
    check_coffee,
    check_draft,
    check_low_level,
    check_rest,
)
from finjan.core.errors import UndoTooLateError
from finjan.core.idle import BeansLeft
from finjan.core.profiles import require_profile
from finjan.core.recipes import Recipe
from finjan.core.storage import BeanBagRow, BeanDrawRow, BeanStockRow

log = logging.getLogger(__name__)

STOCK_ID = 1
"""The stock's one row, written by migration 0029."""


def _now() -> datetime:
    return datetime.now(UTC)


def _local_day(clock: Callable[[], datetime]) -> date:
    """The household's date now: the Pi's own time zone, as its idle clock shows."""
    return clock().astimezone().date()


def _stock_row(session: Session) -> BeanStockRow:
    row = session.get(BeanStockRow, STOCK_ID)
    if row is None:  # the migration writes it; a hand-edited database may not have it
        msg = "the bean stock's row is missing: run the migrations"
        raise RuntimeError(msg)
    return row


def _bag(row: BeanBagRow, stock: BeanStockRow, brews: int, today: date) -> BeanBag:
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
        rest_from_days=row.rest_from_days,
        rest_to_days=row.rest_to_days,
        decaf=row.decaf,
        roast=None if row.roast is None else Roast(row.roast),
        today=today,
        variety=row.variety,
        process=row.process,
    )


def _brews(session: Session, bag_id: int | None = None) -> dict[int, int]:
    query = select(BeanDrawRow.bag_id, func.count()).group_by(BeanDrawRow.bag_id)
    if bag_id is not None:
        query = query.where(BeanDrawRow.bag_id == bag_id)
    return {bag: count for bag, count in session.execute(query).all()}  # noqa: C416 - rows


def _read_stock(session: Session, today: date) -> BeanStock:
    stock = _stock_row(session)
    brews = _brews(session)
    rows = session.scalars(
        select(BeanBagRow).order_by(
            BeanBagRow.roast_date.is_(None), BeanBagRow.roast_date, BeanBagRow.id
        )
    )
    return BeanStock(
        bags=tuple(_bag(row, stock, brews.get(row.id, 0), today) for row in rows),
        low_below_g=stock.low_below_g,
    )


def _own_bag(session: Session, bag_id: int) -> BeanBagRow:
    row = session.get(BeanBagRow, bag_id)
    if row is None:
        raise BeanBagNotFoundError(bag_id)
    return row


def bean_stock(engine: Engine, *, clock: Callable[[], datetime] = _now) -> BeanStock:
    """Every bag, the one in use and the low level, as they stand now."""
    with Session(engine) as session:
        return _read_stock(session, _local_day(clock))


def get_bag(engine: Engine, bag_id: int, *, clock: Callable[[], datetime] = _now) -> BeanBag:
    """One bag. Raises :class:`BeanBagNotFoundError`."""
    with Session(engine) as session:
        row = _own_bag(session, bag_id)
        brews = _brews(session, bag_id).get(bag_id, 0)
        return _bag(row, _stock_row(session), brews, _local_day(clock))


def set_rest(  # noqa: PLR0913 - the bag, its two ends and who set them
    engine: Engine,
    bag_id: int,
    from_days: int | None,
    to_days: int | None,
    profile_id: str,
    *,
    clock: Callable[[], datetime] = _now,
) -> BeanBag:
    """Set or clear (with two Nones) a bag's resting range. Nothing else about it changes."""
    require_profile(engine, profile_id)
    with Session(engine) as session, session.begin():
        row = _own_bag(session, bag_id)
        check_rest(from_days, to_days)
        row.rest_from_days, row.rest_to_days = from_days, to_days
    return get_bag(engine, bag_id, clock=clock)


def set_decaf(
    engine: Engine,
    bag_id: int,
    profile_id: str,
    *,
    decaf: bool,
    clock: Callable[[], datetime] = _now,
) -> BeanBag:
    """Mark a bag as decaf, or not (#78). Nothing else about it changes."""
    require_profile(engine, profile_id)
    with Session(engine) as session, session.begin():
        _own_bag(session, bag_id).decaf = decaf
    return get_bag(engine, bag_id, clock=clock)


def set_roast(
    engine: Engine,
    bag_id: int,
    roast: Roast | None,
    profile_id: str,
    *,
    clock: Callable[[], datetime] = _now,
) -> BeanBag:
    """Say how dark a bag was roasted, or None to clear it (#94)."""
    require_profile(engine, profile_id)
    with Session(engine) as session, session.begin():
        _own_bag(session, bag_id).roast = roast
    return get_bag(engine, bag_id, clock=clock)


def set_coffee(  # noqa: PLR0913 - the bag, its two texts and who set them
    engine: Engine,
    bag_id: int,
    variety: str | None,
    process: str | None,
    profile_id: str,
    *,
    clock: Callable[[], datetime] = _now,
) -> BeanBag:
    """Say a bag's variety and process, each optional. Nothing else about it changes."""
    require_profile(engine, profile_id)
    with Session(engine) as session, session.begin():
        row = _own_bag(session, bag_id)
        row.variety, row.process = check_coffee(variety, process)
    return get_bag(engine, bag_id, clock=clock)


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
            rest_from_days=checked.rest_from_days,
            rest_to_days=checked.rest_to_days,
            variety=checked.variety,
            process=checked.process,
            added_by=profile_id,
            added_at=now,
        )
        session.add(row)
        session.flush()
        stock = _stock_row(session)
        if stock.bag_in_use is None:
            stock.bag_in_use = row.id
            stock.chosen_by = profile_id
        return _bag(row, stock, 0, _local_day(clock))


def undo_new_bag(engine: Engine, bag_id: int) -> str:
    """Take back a bag that was only just added, and give its name (#71).

    Raises :class:`~finjan.core.errors.UndoTooLateError` once a brew took from it, or a
    person chose it over another bag.
    """
    with Session(engine) as session, session.begin():
        row = _own_bag(session, bag_id)
        stock = _stock_row(session)
        chosen = stock.bag_in_use == bag_id
        others = session.scalar(select(func.count()).where(BeanBagRow.id != bag_id))
        if _brews(session, bag_id) or (chosen and others):
            raise UndoTooLateError
        if chosen:
            stock.bag_in_use = None
            session.flush()
        name = row.name
        session.delete(row)
        return name


def choose_bag(
    engine: Engine, bag_id: int, profile_id: str, *, clock: Callable[[], datetime] = _now
) -> BeanStock:
    """Make ``bag_id`` the bag every brew takes its dose from."""
    require_profile(engine, profile_id)
    with Session(engine) as session, session.begin():
        _own_bag(session, bag_id)
        stock = _stock_row(session)
        stock.bag_in_use = bag_id
        stock.chosen_by = profile_id
        session.flush()
        return _read_stock(session, _local_day(clock))


def set_low_level(
    engine: Engine, grams: float, profile_id: str, *, clock: Callable[[], datetime] = _now
) -> BeanStock:
    """Change the grams below which a bag is low."""
    require_profile(engine, profile_id)
    level = check_low_level(grams)
    with Session(engine) as session, session.begin():
        stock = _stock_row(session)
        stock.low_below_g = level
        stock.chosen_by = profile_id
        session.flush()
        return _read_stock(session, _local_day(clock))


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
