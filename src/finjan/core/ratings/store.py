"""Saving and reading cup ratings (FR-29, #55, decision 0034)."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from finjan.core.brewing.history import UNFINISHED, BrewStatus
from finjan.core.errors import BrewNotFoundError, BrewNotRateableError, RatingOutOfRangeError
from finjan.core.profiles import require_profile_with_data
from finjan.core.rinse import is_rinse
from finjan.core.storage import BrewRow, CupRatingRow

LOWEST_SCORE = 1
"""The lowest score a cup can get: didn't like it."""
HIGHEST_SCORE = 5
"""The highest score a cup can get: loved it."""


@dataclass(frozen=True)
class CupRating:
    """One person's score for one cup they brewed."""

    brew_id: int
    profile: str
    """The brew's own profile: the person who brewed the cup."""
    account_recipe_id: str
    score: int
    """From :data:`LOWEST_SCORE` to :data:`HIGHEST_SCORE`."""
    rated_at: datetime
    """When the score was given, or last changed (UTC)."""


def _now() -> datetime:
    return datetime.now(UTC)


def _utc(moment: datetime) -> datetime:
    # SQLite keeps no time zone; every time Finjan writes is UTC.
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _rating(row: CupRatingRow) -> CupRating:
    return CupRating(
        brew_id=row.brew_id,
        profile=row.profile,
        account_recipe_id=row.account_recipe_id,
        score=row.score,
        rated_at=_utc(row.rated_at),
    )


def check_score(score: int) -> None:
    whole = isinstance(score, int) and not isinstance(score, bool)
    if not whole or not LOWEST_SCORE <= score <= HIGHEST_SCORE:
        raise RatingOutOfRangeError(score, LOWEST_SCORE, HIGHEST_SCORE)


def rateable_brew(engine: Engine, session: Session, brew_id: int) -> BrewRow:
    """The brew, once its cup can be scored. Raises as :func:`rate_brew` says."""
    brew = session.get(BrewRow, brew_id)
    if brew is None or is_rinse(brew.account_recipe_id):  # a rinse is no cup (#160)
        raise BrewNotFoundError(brew_id)
    require_profile_with_data(engine, brew.profile)
    if brew.started_at is None:
        raise BrewNotRateableError(brew_id, started=False)
    if BrewStatus(brew.status) in UNFINISHED or brew.ended_at is None:
        raise BrewNotRateableError(brew_id, started=True)
    return brew


def rate_brew(
    engine: Engine,
    brew_id: int,
    score: int,
    clock: Callable[[], datetime] = _now,
) -> CupRating:
    """Give the cup from ``brew_id`` a score, for the brew's own profile.

    A cup can be rated once the machine started its brew and the brew has
    ended, however it ended: a stopped or interrupted brew may still have left
    a cup. A second score for the same cup replaces the first.

    Raises:
        RatingOutOfRangeError: ``score`` isn't a whole number from 1 to 5.
        BrewNotFoundError: History has no such brew.
        ProfileKeepsNothingError: The brew is the guest's, which keeps no ratings.
        BrewNotRateableError: The brew never started, or hasn't ended yet.
    """
    check_score(score)
    with Session(engine) as session:
        brew = rateable_brew(engine, session, brew_id)
        row = session.scalars(
            select(CupRatingRow).where(CupRatingRow.brew_id == brew_id)
        ).one_or_none()
        if row is None:
            row = CupRatingRow(
                brew_id=brew_id,
                profile=brew.profile,
                account_recipe_id=brew.account_recipe_id,
                score=score,
                rated_at=clock(),
            )
            session.add(row)
        else:
            row.score = score
            row.rated_at = clock()
        session.commit()
        return _rating(row)


def get_rating(engine: Engine, brew_id: int) -> CupRating | None:
    """The rating of the cup from ``brew_id``, or ``None`` if it has none."""
    with Session(engine) as session:
        row = session.scalars(
            select(CupRatingRow).where(CupRatingRow.brew_id == brew_id)
        ).one_or_none()
        return None if row is None else _rating(row)


def profile_ratings(engine: Engine, profile: str) -> dict[str, float]:
    """One profile's own rating of each recipe it rated: the mean of its cups' scores.

    Rounded to one decimal place, so 4.33 reads as 4.3. Only this profile's own
    ratings count, so another profile's cups never move a recipe in its list.
    """
    with Session(engine) as session:
        rows = session.execute(
            select(CupRatingRow.account_recipe_id, func.avg(CupRatingRow.score))
            .where(CupRatingRow.profile == profile)
            .group_by(CupRatingRow.account_recipe_id)
        ).all()
    return {recipe_id: round(float(mean), 1) for recipe_id, mean in rows}


def cup_scores(engine: Engine, profile: str) -> dict[int, int]:
    """The score of each cup the profile rated, by brew id."""
    with Session(engine) as session:
        rows = session.execute(
            select(CupRatingRow.brew_id, CupRatingRow.score).where(CupRatingRow.profile == profile)
        ).all()
    return {brew_id: score for brew_id, score in rows}  # noqa: C416 - rows aren't plain tuples
