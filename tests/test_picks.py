"""What should I brew? (#95): one to three of a person's own recipes for now. All fake."""

import asyncio
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine

from finjan.core.activity import ActivitySource, AiName, Surface
from finjan.core.ai.tools import TOOLS, NoInput, ToolCaller
from finjan.core.beans import BagDraft, BeanBag, BeanStock
from finjan.core.brewing.history import BrewStatus, add_brew, update_brew
from finjan.core.picks import NoPicks, PickReason, Picks, pick
from finjan.core.profiles import BROTHER, HAKIM
from finjan.core.recipes import DripperType
from finjan.core.recipes.sort import RecipeStats
from finjan.core.sync import LocalRecipe
from tests.fake_hub import PI, SeededHub, seeded_hub

NOW = datetime(2026, 12, 30, 8, 30).astimezone()


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    return seeded_hub(engine)


@pytest.fixture
def base(seeded: SeededHub) -> LocalRecipe:
    return seeded.hub.recipe("r-1")


def named(base: LocalRecipe, name: str, dripper: DripperType = DripperType.OMNI) -> LocalRecipe:
    recipe = replace(base.recipe, name=name, dripper=dripper, dose_g=15)
    return replace(base, account_recipe_id=name, recipe=recipe)


def bag(number: int, grams: float = 200, *, in_use: bool = False, decaf: bool = False) -> BeanBag:
    return BeanBag(
        id=number,
        name=f"Bag {number}",
        origin=None,
        roast_date=None,
        weight_g=250,
        grams_left=grams,
        price=None,
        added_by=HAKIM,
        added_at=NOW,
        in_use=in_use,
        low=False,
        brews=0,
        rest_from_days=None,
        rest_to_days=None,
        decaf=decaf,
        roast=None,
        today=date(2026, 12, 30),
    )


def picked(
    recipes: list[LocalRecipe],
    stats: Mapping[str, RecipeStats] | None = None,
    *bags: BeanBag,
    usual: str | None = None,
    around_now: Mapping[str, int] | None = None,
    late: bool = False,
) -> Picks:
    return pick(
        recipes,
        stats or {},
        usual=usual,
        around_now=around_now or {},
        stock=BeanStock(bags, low_below_g=50),
        late=late,
    )


def names(found: Picks) -> list[str]:
    return [one.recipe.name for one in found.picks]


def rated(rating: float, brews: int = 1) -> RecipeStats:
    return RecipeStats(brews=brews, rating=rating)


def test_the_best_rated_come_first_and_at_most_three(base: LocalRecipe) -> None:
    recipes = [named(base, name) for name in "ABCDE"]
    stats = {"A": rated(3.5), "B": rated(5), "C": rated(4), "D": rated(2), "E": rated(3)}
    assert names(picked(recipes, stats)) == ["B", "C", "A"]
    # One rated low is offered only when there is nothing better.
    assert names(picked(recipes[3:], stats)) == ["E"]
    assert names(picked([recipes[3]], stats)) == ["D"]


def test_the_time_of_day_and_the_usual_break_a_tie(base: LocalRecipe) -> None:
    recipes = [named(base, name) for name in "ABC"]
    stats = {name: rated(4) for name in "ABC"}
    found = picked(recipes, stats, usual="B", around_now={"C": 2, "A": 1})
    assert names(found) == ["C", "B", "A"]
    assert [one.reasons[1:] for one in found.picks] == [
        (PickReason.HABIT,),
        (PickReason.USUAL,),
        (),  # one cup is no habit
    ]


def test_only_beans_with_enough_left_count(base: LocalRecipe) -> None:
    recipes = [named(base, "A"), named(base, "Tea", DripperType.TEA)]
    in_use, other = bag(1, 14, in_use=True), bag(2)
    coffee = next(o for o in picked(recipes, None, in_use, other).picks if o.recipe.name == "A")
    assert coffee.bag == other
    assert names(picked(recipes, None, in_use)) == ["Tea"]
    assert picked(recipes[:1], None, in_use) == Picks((), NoPicks.NO_BEANS)
    # With no bag ever added, Finjan doesn't know, so it doesn't guess.
    assert names(picked(recipes[:1])) == ["A"]
    enough = bag(1, in_use=True)
    assert picked(recipes[:1], None, other, enough).picks[0].bag == enough


def test_past_the_cut_off_only_tea_and_decaf(base: LocalRecipe) -> None:
    coffee, tea = named(base, "A"), named(base, "Tea", DripperType.TEA)
    pod = named(base, "Pod", DripperType.XPOD)
    regular, decaf = bag(1, in_use=True), bag(2, decaf=True)
    assert names(picked([coffee, pod, tea], None, regular, late=True)) == ["Tea"]
    found = picked([coffee], None, regular, decaf, late=True).picks[0]
    assert (found.bag, found.reasons[0]) == (decaf, PickReason.DECAF)
    assert picked([coffee, pod], None, regular, late=True) == Picks((), NoPicks.TOO_LATE)
    assert picked([coffee], late=True) == Picks((), NoPicks.TOO_LATE)
    assert picked([]) == Picks((), NoPicks.NO_RECIPES)


def test_each_person_gets_their_own_from_their_own_cups(
    seeded: SeededHub, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    hub = seeded.hub
    monkeypatch.setattr(hub, "_clock", lambda: NOW)
    for days, hours in ((1, 0), (2, 2), (3, 6)):  # two around this hour, one that isn't
        at = (NOW - timedelta(days=days) + timedelta(hours=hours)).astimezone(UTC)
        brew = add_brew(engine, HAKIM, "r-1", at)
        update_brew(engine, brew.id, status=BrewStatus.FINISHED, started_at=at, ended_at=at)
        hub.rate_brew(brew.id, 5, source=PI)
    (mine,) = hub.picks(HAKIM).picks  # r-2 can't brew
    assert mine.recipe.account_recipe_id == "r-1"
    assert mine.reasons == (PickReason.RATED, PickReason.HABIT)
    assert hub.picks(BROTHER) == Picks((), NoPicks.NO_RECIPES)

    async def suggested() -> dict[str, Any]:
        caller = ToolCaller(HAKIM, ActivitySource(Surface.GAHWAJI, AiName.GEMINI), "k")
        return await TOOLS["suggest_brew"].run(hub, caller, NoInput())

    (told,) = asyncio.run(suggested())["picks_now"]
    assert (told["id"], told["why"]) == ("r-1", ["rated", "habit"])
    hub.add_bean_bag(BagDraft("Guji", 250), source=PI)
    hub.set_caffeine_cut_off(HAKIM, 7, source=PI)
    assert asyncio.run(suggested())["no_picks_because"] == "too_late"


def test_two_people_with_the_same_beans_get_different_picks(base: LocalRecipe) -> None:
    recipes, guji = [named(base, "A"), named(base, "B")], bag(1, in_use=True)
    hakim = picked(recipes, {"A": rated(5), "B": rated(3)}, guji)
    brother = picked(recipes, {"A": rated(2), "B": rated(4)}, guji)
    assert (names(hakim), names(brother)) == (["A", "B"], ["B"])
