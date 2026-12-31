"""What should I brew? One to three of a person's own recipes for now (#95, FR-34).

A plain function of what Finjan already knows, so it needs no AI. See
``docs/decisions/0068-what-should-i-brew.md``.
"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from finjan.core.beans import TAKES_BEANS, BeanBag, BeanStock, RestStatus
from finjan.core.brewing.history import utc
from finjan.core.recipes import DripperType
from finjan.core.recipes.sort import NO_STATS, RecipeStats
from finjan.core.storage import IS_A_CUP, BrewRow
from finjan.core.sync import LocalRecipe

MOST = 3
AROUND_H = 2
"""A cup counts for the time of day when it started this many hours from now, or nearer."""
A_HABIT = 2
"""This many cups around this hour make a habit."""
# ponytail: weights by judgement, in points of a 1 to 5 rating. Tune them with real ratings.
UNRATED = 3.0
HABIT = 0.5
LIKED = 0.25


class PickReason(StrEnum):
    RATED = "rated"
    HABIT = "habit"
    """The person often has it around this hour."""
    USUAL = "usual"
    FAVOURITE = "favourite"
    NEW = "new"
    """They never brewed it."""
    TEA = "tea"
    """It is past their caffeine cut-off."""
    DECAF = "decaf"
    """It is past their caffeine cut-off, and ``bag`` is decaf."""


class NoPicks(StrEnum):
    """Why there is nothing to pick."""

    NO_RECIPES = "no_recipes"
    NO_BEANS = "no_beans"
    """No bag has enough left for a cup."""
    TOO_LATE = "too_late"
    """It is past their cut-off, with no tea recipe and no decaf bag with enough left."""


@dataclass(frozen=True)
class Pick:
    recipe: LocalRecipe
    reasons: tuple[PickReason, ...]
    rating: float | None
    bag: BeanBag | None
    """The beans for it. None for tea and xPods, or when no bag was ever added."""


@dataclass(frozen=True)
class Picks:
    picks: tuple[Pick, ...]
    """The best first."""
    none_because: NoPicks | None = None


def cups_around(engine: Engine, profile: str, hour: int) -> Counter[str]:
    """How many of the person's own cups of each recipe started around ``hour``, at home."""
    query = select(BrewRow.account_recipe_id, BrewRow.started_at).where(
        BrewRow.profile == profile, BrewRow.started_at.is_not(None), IS_A_CUP
    )
    with Session(engine) as session:
        rows = session.execute(query).all()
    apart = ((recipe_id, abs(utc(at).astimezone().hour - hour)) for recipe_id, at in rows if at)
    return Counter(recipe_id for recipe_id, hours in apart if min(hours, 24 - hours) <= AROUND_H)


def _bag_for(stock: BeanStock, dose_g: float, *, late: bool) -> BeanBag | None:
    """The bag to use: the one in use if it will do, or the oldest that has rested."""
    enough = [b for b in stock.bags if b.grams_left >= dose_g and (b.decaf or not late)]
    return min(
        enough, key=lambda bag: (not bag.in_use, bag.status is RestStatus.RESTING), default=None
    )


def pick(  # noqa: PLR0913 - each is one thing the picks are made from
    recipes: Sequence[LocalRecipe],
    stats: Mapping[str, RecipeStats],
    *,
    usual: str | None,
    around_now: Mapping[str, int],
    stock: BeanStock,
    late: bool,
) -> Picks:
    """Up to three recipes, best first. ``late`` is past the person's caffeine cut-off."""
    brewable = [local for local in recipes if local.brewable]
    if not brewable:
        return Picks((), NoPicks.NO_RECIPES)
    found: list[tuple[float, int, Pick]] = []
    for local in brewable:
        dripper, bag = local.recipe.dripper, None
        if dripper in TAKES_BEANS:
            bag = _bag_for(stock, local.recipe.dose_g, late=late)
            if bag is None and (stock.bags or late):
                continue
        elif late and dripper is not DripperType.TEA:
            continue  # an xPod brings its own coffee, and Finjan can't tell a decaf one
        mine = stats.get(local.account_recipe_id, NO_STATS)
        is_usual = local.account_recipe_id == usual
        habit = around_now.get(local.account_recipe_id, 0) >= A_HABIT
        reasons = {
            PickReason.TEA: late and bag is None,
            PickReason.DECAF: late and bag is not None,
            PickReason.RATED: mine.rating is not None,
            PickReason.HABIT: habit,
            PickReason.USUAL: is_usual,
            PickReason.FAVOURITE: mine.favourite,
            PickReason.NEW: not mine.brews,
        }
        score = UNRATED if mine.rating is None else mine.rating
        score += HABIT * habit + LIKED * (is_usual or mine.favourite)
        why = tuple(reason for reason, holds in reasons.items() if holds)
        found.append((score, mine.brews, Pick(local, why, mine.rating, bag)))
    if not found:
        return Picks((), NoPicks.TOO_LATE if late else NoPicks.NO_BEANS)
    # One they rated low is offered only when there is nothing better.
    liked = [one for one in found if one[2].rating is None or one[2].rating >= UNRATED] or found
    liked.sort(key=lambda one: (-one[0], -one[1], one[2].recipe.name))
    return Picks(tuple(one for _, _, one in liked[:MOST]))
