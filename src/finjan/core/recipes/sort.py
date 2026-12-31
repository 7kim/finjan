"""Sorting a profile's recipes by favourite, rating, most recent or most used (FR-15, #46).

Each sort reads only the profile's own data: its own favourites, its own brews
and its own cup ratings (decisions 0031 and 0034). Another profile's
favourites or brews, the guest's included, never move a recipe in this list.

:func:`sort_recipes` is a plain function of its inputs, so every surface gets
the same order for the same data. :func:`profile_recipe_stats` reads what it
needs from the database.

Every order ends the same way, so it is the same on every call: by name, then
by the recipe's id in the xBloom account.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from finjan.core.storage.brew_tables import IS_A_CUP, BrewRow
from finjan.core.sync.local import LocalRecipe


class RecipeSort(StrEnum):
    """How a recipe list is ordered."""

    NAME = "name"
    """By name. The order every list had before #46, and still the default."""
    FAVOURITE = "favourite"
    """The profile's favourites first, then the rest, each by name."""
    RATING = "rating"
    """Highest rated first, then recipes with no rating, by name."""
    RECENT = "recent"
    """Last brewed first, then recipes the profile never brewed, by name."""
    MOST_USED = "most_used"
    """Brewed most often first; a tie goes to the one brewed last, then by name."""


NO_RATINGS_NOTE = "No cup ratings yet, so this list is in name order."
"""What a rating sort says while the profile has rated none of these recipes' cups (#55)."""
NO_BREWS_NOTE = "No brews yet, so this list is in name order."
"""What a recent or most-used sort says while the profile has brewed none of these recipes."""
NO_FAVOURITES_NOTE = "No favourites yet, so this list is in name order."
"""What a favourite sort says while none of these recipes is a favourite."""


@dataclass(frozen=True)
class RecipeStats:
    """What one profile has of its own about one recipe."""

    favourite: bool = False
    brews: int = 0
    """How many of the profile's brews of this recipe started on the machine."""
    last_brewed_at: datetime | None = None
    """When the newest of those brews started (UTC). ``None`` if never."""
    rating: float | None = None
    """The profile's rating of the recipe: the mean score of its own rated cups of it, from
    1 to 5 (#55). ``None`` when it has rated none."""


NO_STATS = RecipeStats()


@dataclass(frozen=True)
class SortedRecipes:
    """A profile's recipes in the order asked for, with what the order was built from."""

    sort: RecipeSort
    recipes: list[LocalRecipe]
    stats: Mapping[str, RecipeStats]
    """By the recipe's id in the xBloom account. A recipe not in it has :data:`NO_STATS`."""
    note: str | None
    """A plain line when the profile has nothing yet for this sort, so the list fell back to
    name order. ``None`` otherwise."""


def _name_key(local: LocalRecipe) -> tuple[str, str]:
    # The same order as the database's ``ORDER BY name, account_recipe_id``.
    return (local.name, local.account_recipe_id)


_EPOCH = datetime.min.replace(tzinfo=UTC)


def sort_recipes(
    recipes: Iterable[LocalRecipe],
    sort: RecipeSort,
    stats: Mapping[str, RecipeStats],
) -> SortedRecipes:
    """``recipes`` in the order ``sort`` asks for, from one profile's ``stats``."""
    by_name = sorted(recipes, key=_name_key)

    def of(local: LocalRecipe) -> RecipeStats:
        return stats.get(local.account_recipe_id, NO_STATS)

    note: str | None = None
    ordered = by_name
    if sort is RecipeSort.FAVOURITE:
        ordered = sorted(by_name, key=lambda local: not of(local).favourite)
        if not any(of(local).favourite for local in by_name):
            note = NO_FAVOURITES_NOTE
    elif sort is RecipeSort.RATING:
        ordered = sorted(
            by_name,
            key=lambda local: (
                of(local).rating is None,
                -(of(local).rating or 0.0),
            ),
        )
        if all(of(local).rating is None for local in by_name):
            note = NO_RATINGS_NOTE
    elif sort is RecipeSort.RECENT:
        ordered = sorted(
            by_name,
            key=lambda local: of(local).last_brewed_at or _EPOCH,
            reverse=True,
        )
        # ``sorted`` is stable, and reverse keeps equal keys in their order too,
        # so never-brewed recipes stay in name order at the end.
        if not any(of(local).brews for local in by_name):
            note = NO_BREWS_NOTE
    elif sort is RecipeSort.MOST_USED:
        ordered = sorted(
            by_name,
            key=lambda local: (of(local).brews, of(local).last_brewed_at or _EPOCH),
            reverse=True,
        )
        if not any(of(local).brews for local in by_name):
            note = NO_BREWS_NOTE
    if not by_name:
        note = None
    return SortedRecipes(sort=sort, recipes=ordered, stats=dict(stats), note=note)


def _utc(moment: datetime) -> datetime:
    # SQLite gives naive datetimes back; they were stored in UTC.
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def profile_recipe_stats(
    engine: Engine,
    profile: str,
    favourites: Iterable[str],
    ratings: Mapping[str, float] | None = None,
) -> dict[str, RecipeStats]:
    """One profile's own favourites, brews and ratings, by recipe id.

    A brew counts once the machine acknowledged its start, however it ended:
    a brew that failed before reaching the machine wasn't a use. Only the
    profile's own brews count, so the guest's brews of a recipe never move it
    in Hakim's or his brother's list.
    """
    rated = dict(ratings or {})
    favourite_ids = set(favourites)
    with Session(engine) as session:
        rows = session.execute(
            select(
                BrewRow.account_recipe_id,
                func.count(BrewRow.id),
                func.max(BrewRow.started_at),
            )
            .where(BrewRow.profile == profile, BrewRow.started_at.is_not(None), IS_A_CUP)
            .group_by(BrewRow.account_recipe_id)
        ).all()
    used = {recipe_id: (count, last) for recipe_id, count, last in rows}
    stats: dict[str, RecipeStats] = {}
    for recipe_id in favourite_ids | used.keys() | rated.keys():
        count, last = used.get(recipe_id, (0, None))
        stats[recipe_id] = RecipeStats(
            favourite=recipe_id in favourite_ids,
            brews=count,
            last_brewed_at=None if last is None else _utc(last),
            rating=rated.get(recipe_id),
        )
    return stats
