"""One profile's own coffee over a week, a month or 3 months (#56, FR-28), and its weekly
report (#96, FR-32).

Counts the brews themselves, by the rule the recipe sort uses (decision 0031):
a cup counts once the machine started it, however it ended. "Type" is the
recipe, and the bean by its name, so two bags of one coffee count together.

See ``docs/decisions/0048-insights.md`` and ``docs/decisions/0075-weekly-report.md``.
"""

from collections import defaultdict
from collections.abc import Hashable, Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from finjan.core.estimates import caffeine_mg, cost
from finjan.core.storage import (
    IS_A_CUP,
    BeanBagRow,
    BeanDrawRow,
    BrewRow,
    BrewWaterRow,
    CupRatingRow,
    WaterRow,
)


class InsightPeriod(StrEnum):
    """How far back to look, in whole days at home. Each ends today, but for the last week."""

    WEEK = "week"
    MONTH = "month"
    THREE_MONTHS = "three_months"
    LAST_WEEK = "last_week"
    """The weekly report's: the last full week, Monday to Sunday."""


DAYS = {InsightPeriod.WEEK: 7, InsightPeriod.MONTH: 30, InsightPeriod.THREE_MONTHS: 90}


@dataclass(frozen=True)
class CupGroup:
    """The cups of one recipe, or of one bean."""

    name: str | None
    """None for the cups that took no beans from a bag."""
    cups: int
    rating: float | None
    """The mean of the scores its cups got, to one decimal. None when none was rated."""


@dataclass(frozen=True)
class EstimateTotal:
    """An estimate added up over the cups that have one."""

    total: float | None
    """None when no cup has one."""
    cups: int
    """How many cups it covers, so a part isn't read as the whole."""


@dataclass(frozen=True)
class Insights:
    """One profile's cups in one period."""

    period: InsightPeriod
    first_day: date
    last_day: date
    cups: int
    rating: float | None
    """The mean score of its rated cups, to one decimal."""
    rated_cups: int
    by_recipe: tuple[CupGroup, ...]
    """Most cups first, then by name."""
    by_bean: tuple[CupGroup, ...]
    waters: tuple[tuple[int, str], ...]
    """Every water this profile ever brewed with, by id and name, to filter by."""
    caffeine_mg: EstimateTotal
    cost: EstimateTotal


@dataclass(frozen=True)
class _Cup:
    recipe_id: str
    recipe: str
    bean: str | None
    score: int | None
    caffeine_mg: float | None
    cost: float | None


def _total(estimates: Iterable[float | None]) -> EstimateTotal:
    known = [estimate for estimate in estimates if estimate is not None]
    return EstimateTotal(sum(known) if known else None, len(known))


def _mean(scores: Iterable[int | None]) -> tuple[float | None, int]:
    """The mean of the scores there are, to one decimal, and how many there are."""
    rated = [score for score in scores if score is not None]
    return (round(sum(rated) / len(rated), 1) if rated else None), len(rated)


def _days(period: InsightPeriod, today: date) -> tuple[date, date]:
    """The period's first and last day."""
    if period is InsightPeriod.LAST_WEEK:
        monday = today - timedelta(days=today.weekday())
        return monday - timedelta(days=7), monday - timedelta(days=1)
    return today - timedelta(days=DAYS[period] - 1), today


def _midnight(day: date) -> datetime:
    """When the day starts at home, in UTC as the database keeps it."""
    return datetime.combine(day, time.min).astimezone().astimezone(UTC)


def _groups(cups: Iterable[tuple[Hashable, str | None, int | None]]) -> tuple[CupGroup, ...]:
    """Cups by key, each group named as its newest cup is. ``cups`` come oldest first."""
    names: dict[Hashable, str | None] = {}
    scores: defaultdict[Hashable, list[int | None]] = defaultdict(list)
    for key, name, score in cups:
        names[key] = name
        scores[key].append(score)
    groups = [CupGroup(names[key], len(found), _mean(found)[0]) for key, found in scores.items()]
    return tuple(sorted(groups, key=lambda g: (-g.cups, g.name is None, (g.name or "").casefold())))


def insights(
    engine: Engine, profile: str, period: InsightPeriod, now: datetime, water_id: int | None = None
) -> Insights:
    """The profile's cups in the period up to now, with any water or one."""
    first_day, last_day = _days(period, now.astimezone().date())
    own = (BrewRow.profile == profile, BrewRow.started_at.is_not(None), IS_A_CUP)
    query = (
        select(
            BrewRow.account_recipe_id,
            BrewRow.recipe_name,
            BeanBagRow.name,
            CupRatingRow.score,
            BrewRow.recipe,
            BeanDrawRow.grams,
            BeanBagRow.price,
            BeanBagRow.weight_g,
            BeanBagRow.decaf,
        )
        .outerjoin(BeanDrawRow, BeanDrawRow.brew_id == BrewRow.id)
        .outerjoin(BeanBagRow, BeanBagRow.id == BeanDrawRow.bag_id)
        .outerjoin(CupRatingRow, CupRatingRow.brew_id == BrewRow.id)
        .where(
            *own,
            BrewRow.started_at >= _midnight(first_day),
            BrewRow.started_at < _midnight(last_day + timedelta(days=1)),
            BrewRow.started_at <= now.astimezone(UTC),
        )
        .order_by(BrewRow.id)
    )
    if water_id is not None:
        query = query.join(BrewWaterRow, BrewWaterRow.brew_id == BrewRow.id).where(
            BrewWaterRow.water_id == water_id
        )
    used = (
        select(WaterRow.id, WaterRow.name)
        .join(BrewWaterRow, BrewWaterRow.water_id == WaterRow.id)
        .join(BrewRow, BrewRow.id == BrewWaterRow.brew_id)
        .where(*own)
        .distinct()
        .order_by(WaterRow.id)
    )
    with Session(engine) as session:
        cups = [
            _Cup(
                recipe_id=row.account_recipe_id,
                recipe=row.recipe_name or row.account_recipe_id,
                bean=row.name,
                score=row.score,
                caffeine_mg=caffeine_mg(row.recipe, decaf=bool(row.decaf)),
                cost=cost(row.grams, row.price, row.weight_g),
            )
            for row in session.execute(query)
        ]
        waters = tuple((found, name) for found, name in session.execute(used))
    rating, rated_cups = _mean(cup.score for cup in cups)
    return Insights(
        period=period,
        first_day=first_day,
        last_day=last_day,
        cups=len(cups),
        rating=rating,
        rated_cups=rated_cups,
        by_recipe=_groups((cup.recipe_id, cup.recipe, cup.score) for cup in cups),
        by_bean=_groups((cup.bean and cup.bean.casefold(), cup.bean, cup.score) for cup in cups),
        waters=waters,
        caffeine_mg=_total(cup.caffeine_mg for cup in cups),
        cost=_total(cup.cost for cup in cups),
    )
