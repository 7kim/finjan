"""Dial-in mode (#93, FR-20): three test cups of a bean, and the best becomes its recipe.

The cups differ only in grind. The first is the chosen recipe as it is, and each rating
decides the next. The cups are ordinary brews, ratings and bean draws: this only finds
them and plans what is next. See ``docs/decisions/0066-dial-in-mode.md``.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from finjan.core.beans import TAKES_BEANS
from finjan.core.brewing import BrewStatus
from finjan.core.errors import DialInNotNowError
from finjan.core.ratings import CupTaste, cup_scores, cup_tastes
from finjan.core.recipes import Recipe, machine_limits
from finjan.core.recipes.model import NO_GRINDING
from finjan.core.storage import BeanBagRow, BeanDrawRow, BrewRow, DialInRow

CUPS = 3
# ponytail: a guess from general practice, wide enough to taste. Tune it on Hakim's machine.
GRIND_STEP = 4


@dataclass(frozen=True)
class DialInCup:
    grind: int
    brew_id: int | None = None
    """The newest finished brew of this cup, or None while it still has to be brewed."""
    score: int | None = None


@dataclass(frozen=True)
class DialIn:
    """Where one person's open dial-in stands."""

    id: int
    bag_id: int
    bean: str
    recipe_id: str
    dose_g: float
    ratio: float
    cups: tuple[DialInCup, ...]
    """The cups planned so far, in order. The next is planned once the last is rated."""

    @property
    def to_brew(self) -> DialInCup | None:
        """The cup to brew now. None while one waits for its rating, or when all are done."""
        return self.cups[-1] if self.cups[-1].brew_id is None else None

    @property
    def best(self) -> int | None:
        """Where the best cup is in ``cups``, once all are rated. The earlier one on a tie."""
        scores = [cup.score for cup in self.cups if cup.score is not None]
        return scores.index(max(scores)) if len(scores) == CUPS else None


def next_grind(grinds: Sequence[int], scores: Sequence[int], first: CupTaste | None) -> int:
    """The grind of the next cup, from the cups before it.

    The second goes finer, or coarser when the first tasted more bitter than acidic. The
    third goes on the same way if that was better, and else to the other side of the first.
    """
    base = grinds[0]
    if len(grinds) == 1:
        taste = first or CupTaste()
        bitter = (taste.bitterness or 0) > (taste.acidity or 0)
        step = GRIND_STEP if bitter else -GRIND_STEP
        choices = [base + step, base - step]
    else:
        step = grinds[1] - base
        choices = [grinds[1] + step, base - step]
        if scores[1] <= scores[0]:
            choices.reverse()
    allowed = machine_limits().grind
    return next(grind for grind in choices if allowed.allows(grind))


def start(  # noqa: PLR0913 - each is part of the dial-in
    engine: Engine, profile: str, recipe_id: str, recipe: Recipe, *, bag_id: int, now: datetime
) -> None:
    """Open a dial-in for the bag, in place of one still open.

    Raises :class:`DialInNotNowError` for a recipe whose grind can't be changed.
    """
    if recipe.dripper not in TAKES_BEANS or recipe.grind == NO_GRINDING:
        raise DialInNotNowError("This recipe doesn't grind beans, so choose another.")
    with Session(engine) as session:
        _close(session, profile)
        session.add(
            DialInRow(
                profile=profile,
                bag_id=bag_id,
                account_recipe_id=recipe_id,
                dose_g=recipe.dose_g,
                ratio=recipe.ratio,
                grinds=[recipe.grind],
                started_at=now,
                open=True,
            )
        )
        session.commit()


def current(engine: Engine, profile: str) -> DialIn | None:
    """The person's open dial-in, or None."""
    with Session(engine) as session:
        row = session.scalars(
            select(DialInRow).where(DialInRow.profile == profile, DialInRow.open)
        ).one_or_none()
        if row is None:
            return None
        brewed = _brewed(session, row)
        bean = session.get_one(BeanBagRow, row.bag_id).name
    scores = cup_scores(engine, profile)
    cups = []
    for grind in row.grinds:
        brew_id = brewed.get(grind)
        cups.append(DialInCup(grind, brew_id, None if brew_id is None else scores.get(brew_id)))
    rated = [cup.score for cup in cups if cup.score is not None]
    if len(rated) == len(cups) < CUPS:
        first = cup_tastes(engine, profile).get(cups[0].brew_id or 0)
        cups.append(DialInCup(next_grind(row.grinds, rated, first)))
    return DialIn(
        id=row.id,
        bag_id=row.bag_id,
        bean=bean,
        recipe_id=row.account_recipe_id,
        dose_g=row.dose_g,
        ratio=row.ratio,
        cups=tuple(cups),
    )


def _brewed(session: Session, row: DialInRow) -> dict[int, int]:
    """The newest finished brew at each grind, from this bag and as this dial-in sent it."""
    query = (
        select(BrewRow)
        .join(BeanDrawRow, BeanDrawRow.brew_id == BrewRow.id)
        .where(
            BrewRow.profile == row.profile,
            BrewRow.account_recipe_id == row.account_recipe_id,
            BrewRow.status == BrewStatus.FINISHED,
            BrewRow.requested_at >= row.started_at,
            BeanDrawRow.bag_id == row.bag_id,
        )
        .order_by(BrewRow.id)
    )
    return {
        brew.recipe["grind"]: brew.id
        for brew in session.scalars(query)
        if brew.recipe is not None
        and (brew.recipe["dose_g"], brew.recipe["ratio"]) == (row.dose_g, row.ratio)
    }


def keep_plan(engine: Engine, found: DialIn) -> None:
    """Fix the grinds asked for, so a rating changed later never moves a cup already brewed."""
    with Session(engine) as session:
        session.get_one(DialInRow, found.id).grinds = [cup.grind for cup in found.cups]
        session.commit()


def close(engine: Engine, profile: str, made_recipe_id: int | None = None) -> None:
    """End the person's open dial-in, with the recipe saved from it if there is one."""
    with Session(engine) as session:
        _close(session, profile, made_recipe_id)
        session.commit()


def _close(session: Session, profile: str, made_recipe_id: int | None = None) -> None:
    session.execute(
        update(DialInRow)
        .where(DialInRow.profile == profile, DialInRow.open)
        .values(open=False, made_recipe_id=made_recipe_id)
    )
