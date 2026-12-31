"""What a cup tasted like, in up to four scores (#178, decision 0064).

The scores belong to one brew, and so to its profile, its bag of beans and the recipe
as it was sent. Only the scores a person chose are kept: one left out is None, never a
number.
"""

from collections.abc import Callable
from dataclasses import astuple, dataclass
from datetime import UTC, datetime

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from finjan.core.blind_test import is_blind
from finjan.core.profiles import require_profile_with_data
from finjan.core.ratings.store import check_score, rateable_brew
from finjan.core.storage import (
    IS_A_CUP,
    BeanBagRow,
    BeanDrawRow,
    BrewRow,
    BrewTraceRow,
    CupRatingRow,
    CupTasteRow,
)

RECENT_CUPS = 10
"""How many of a person's last cups can be looked back at."""


@dataclass(frozen=True)
class CupTaste:
    """How strong each taste was, from 1 (a little) to 5 (a lot). None is not scored."""

    sweetness: int | None = None
    acidity: int | None = None
    bitterness: int | None = None
    body: int | None = None

    @property
    def empty(self) -> bool:
        return not any(astuple(self))


@dataclass(frozen=True)
class Cup:
    """One of a person's last cups, with the scores they gave it."""

    brew_id: int
    recipe: str
    bean: str | None
    """The bag it was brewed from. None when it took no beans from one."""
    brewed_at: datetime
    score: int | None
    """The one-tap rating (#55)."""
    taste: CupTaste
    has_graph: bool = False
    """True when the machine's readings during it are kept (#172)."""


def save_cup_taste(
    engine: Engine, brew_id: int, taste: CupTaste, clock: Callable[[], datetime]
) -> CupTaste:
    """Keep these scores for the cup, in place of any before. With none, remove them.

    Raises what :func:`~finjan.core.ratings.rate_brew` raises, for the same reasons.
    """
    for score in astuple(taste):
        if score is not None:
            check_score(score)
    with Session(engine) as session:
        brew = rateable_brew(engine, session, brew_id)
        if not taste.empty:
            session.merge(
                CupTasteRow(
                    brew_id=brew_id,
                    profile=brew.profile,
                    sweetness=taste.sweetness,
                    acidity=taste.acidity,
                    bitterness=taste.bitterness,
                    body=taste.body,
                    saved_at=clock(),
                )
            )
        elif (row := session.get(CupTasteRow, brew_id)) is not None:
            session.delete(row)
        session.commit()
    return taste


def _taste(row: CupTasteRow) -> CupTaste:
    return CupTaste(row.sweetness, row.acidity, row.bitterness, row.body)


def cup_tastes(engine: Engine, profile: str) -> dict[int, CupTaste]:
    """How each cup the profile scored tasted, by brew id."""
    with Session(engine) as session:
        rows = session.scalars(select(CupTasteRow).where(CupTasteRow.profile == profile))
        return {row.brew_id: _taste(row) for row in rows}


def recent_cups(engine: Engine, profile: str) -> list[Cup]:
    """The person's own last cups that can be scored, newest first. The guest has none."""
    require_profile_with_data(engine, profile)
    query = (
        select(BrewRow, BeanBagRow.name, CupRatingRow.score, CupTasteRow, BrewTraceRow.brew_id)
        .outerjoin(BrewTraceRow, BrewTraceRow.brew_id == BrewRow.id)
        .outerjoin(BeanDrawRow, BeanDrawRow.brew_id == BrewRow.id)
        .outerjoin(BeanBagRow, BeanBagRow.id == BeanDrawRow.bag_id)
        .outerjoin(CupRatingRow, CupRatingRow.brew_id == BrewRow.id)
        .outerjoin(CupTasteRow, CupTasteRow.brew_id == BrewRow.id)
        .where(
            BrewRow.profile == profile,
            BrewRow.started_at.is_not(None),
            BrewRow.ended_at.is_not(None),
            IS_A_CUP,
        )
        .order_by(BrewRow.id.desc())
        .limit(RECENT_CUPS)
    )
    with Session(engine) as session:
        return [
            Cup(
                brew_id=brew.id,
                recipe=brew.recipe_name or brew.account_recipe_id,
                bean=bean,
                # SQLite keeps no time zone; every time Finjan writes is UTC.
                brewed_at=(brew.started_at or brew.requested_at).replace(tzinfo=UTC),
                score=score,
                taste=_taste(row) if row else CupTaste(),
                has_graph=traced is not None and not is_blind(brew.account_recipe_id),
            )
            for brew, bean, score, row, traced in session.execute(query)
        ]
