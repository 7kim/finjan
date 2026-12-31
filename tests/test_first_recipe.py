"""A starting recipe for a new bean (#94): from its origin, its roast and past ratings."""

import asyncio
from dataclasses import replace
from datetime import UTC, date, datetime
from itertools import product

import pytest
from alembic import command
from sqlalchemy import Engine, inspect

from finjan.core.activity import ActivityAction, ActivitySource, Surface
from finjan.core.beans import BagDraft, BeanBag, BeanBagNotFoundError, Roast
from finjan.core.errors import ProfileKeepsNothingError
from finjan.core.first_recipe import (
    PLACES,
    RatedCup,
    country_of,
    first_recipe,
)
from finjan.core.profiles import BROTHER, GUEST, HAKIM
from finjan.core.recipes import Recipe, check_recipe
from finjan.core.storage import migrate
from finjan.core.storage.database import alembic_config
from tests.fake_hub import READY, SeededHub, seeded_hub

IPHONE = ActivitySource(Surface.IPHONE)


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    return seeded_hub(engine)


def bag(name: str, roast: Roast | None = None, *, decaf: bool = False) -> BeanBag:
    return BeanBag(
        id=1,
        name=name,
        origin=None,
        roast_date=None,
        weight_g=250,
        grams_left=250,
        price=None,
        added_by=HAKIM,
        added_at=datetime(2026, 12, 31, tzinfo=UTC),
        in_use=True,
        low=False,
        brews=0,
        rest_from_days=None,
        rest_to_days=None,
        decaf=decaf,
        roast=roast,
        today=date(2026, 12, 31),
    )


def plain(name: str = "House", roast: Roast | None = None) -> Recipe:
    return first_recipe(bag(name, roast), []).recipe


def cup(
    name: str, score: int, roast: Roast | None = None, *, grind: int = 50, decaf: bool = False
) -> RatedCup:
    recipe = replace(plain(), name="Any", grind=grind)
    return RatedCup(recipe, score, name, country_of(name), roast, decaf)


@pytest.mark.parametrize(
    ("words", "country"),
    [
        (("Guji, Ethiopia", "Uraga"), "ethiopia"),
        ((None, "KENYA Nyeri AA"), "kenya"),
        (("إثيوبيا", None), "ethiopia"),
        (("البرازيل", "سانتوس"), "brazil"),
        (("Brazil and Ethiopia", "House blend"), None),
        ((None, "Morning"), None),
        ((None, None), None),
    ],
)
def test_the_country_is_read_from_what_was_typed(
    words: tuple[str | None, ...], country: str | None
) -> None:
    assert country_of(*words) == country


def test_every_starting_point_is_inside_the_limits_and_follows_the_roast() -> None:
    for country, roast in product([*PLACES, "nowhere"], [None, *Roast]):
        assert check_recipe(plain(country, roast)) == ()
    light, medium, dark = (plain(roast=roast) for roast in Roast)
    assert light.grind < medium.grind < dark.grind
    heats = [recipe.pours[0].temperature for recipe in (light, medium, dark)]
    assert heats == [94, 92, 88]
    assert plain() == medium, "an unknown roast counts as medium"


def test_the_origin_decides_the_water() -> None:
    assert [plain(name).water_ml for name in ("Kenya AA", "House", "Brazil Santos")] == [
        255,
        240,
        225,
    ]
    assert first_recipe(bag("Kenya AA"), []).for_origin
    assert not first_recipe(bag("Colombia Huila"), []).for_origin


def test_a_liked_cup_of_the_nearest_beans_comes_first() -> None:
    same = cup("Ethiopia Guji", 4, grind=41)
    country = cup("Ethiopia Sidama", 5, grind=42)
    better = cup("Ethiopia Harrar", 5, grind=43)
    roast = cup("Colombia Huila", 5, Roast.LIGHT, grind=44)
    other = cup("Brazil Santos", 5, Roast.DARK, grind=45)
    new = bag("ethiopia guji", Roast.LIGHT)
    for cups, grind in (
        ([other, roast, country, better, same], 41),
        ([country, better, roast, other], 43),  # of two as good, the later one
        ([better, country], 42),
        ([other, roast], 44),
    ):
        found = first_recipe(new, cups)
        assert (found.recipe.grind, found.recipe.name) == (grind, "ethiopia guji")
        assert found.cup is not None
        assert not found.for_origin
    assert first_recipe(new, [other]).cup is None, "nothing alike, so Finjan's own"
    assert first_recipe(new, [replace(same, decaf=True)]).cup is None


def test_a_cup_of_another_roast_is_moved_and_stays_inside_the_limits() -> None:
    liked = cup("Kenya AA", 5, Roast.LIGHT, grind=50)
    dark = first_recipe(bag("Kenya Nyeri", Roast.DARK), [liked])
    assert dark.changed_for_roast
    assert dark.recipe.grind == 58
    assert [pour.temperature for pour in dark.recipe.pours] == [86, 86, 86]
    assert not first_recipe(bag("Kenya Nyeri"), [liked]).changed_for_roast
    finest = cup("Kenya AA", 5, Roast.DARK, grind=2)
    hot = replace(finest.recipe.pours[0], temperature=95)
    edge = replace(finest, recipe=replace(finest.recipe, pours=(hot, *finest.recipe.pours[1:])))
    light = first_recipe(bag("Kenya Nyeri", Roast.LIGHT), [edge]).recipe
    assert (light.grind, light.pours[0].temperature) == (1, 95)
    assert check_recipe(light) == ()


def test_a_rated_brew_starts_the_next_bag_for_that_person_only(seeded: SeededHub) -> None:
    hub = seeded.hub
    first = hub.add_bean_bag(BagDraft("Guji", 250, origin="Ethiopia"), source=IPHONE)
    second = hub.add_bean_bag(BagDraft("Sidama", 250, origin="Ethiopia"), source=IPHONE)
    assert hub.first_recipe(HAKIM, second.id)[1].cup is None

    async def brew() -> None:
        await hub.start_brew("r-1", "a-cup", HAKIM, source=IPHONE, ready=READY)
        await seeded.studio.wait_until_idle()
        async with asyncio.timeout(5):
            while hub.brew_queue().busy:
                await asyncio.sleep(0.005)

    asyncio.run(brew())
    brewed = hub.brews(1)[0]
    hub.rate_brew(brewed.id, 3, source=IPHONE)
    assert hub.first_recipe(HAKIM, second.id)[1].cup is None, "not one worth starting from"
    hub.rate_brew(brewed.id, 5, source=IPHONE)
    found = hub.first_recipe(HAKIM, second.id)[1]
    assert found.recipe == replace(hub.recipe("r-1").recipe, name="Sidama")
    assert found.cup is not None
    assert (found.cup.bean, found.cup.score) == (first.name, 5)
    assert hub.first_recipe(BROTHER, second.id)[1].cup is None
    assert hub.made_recipes(HAKIM) == [], "a suggestion saves nothing"


def test_the_roast_is_kept_on_the_bag_and_logged(seeded: SeededHub) -> None:
    hub = seeded.hub
    added = hub.add_bean_bag(BagDraft("Guji", 250), source=IPHONE)
    assert added.roast is None
    assert hub.set_bag_roast(added.id, Roast.DARK, source=IPHONE).roast is Roast.DARK
    assert hub.first_recipe(HAKIM, added.id)[0].roast is Roast.DARK
    assert hub.set_bag_roast(added.id, None, source=IPHONE).roast is None
    logged = [(entry.action, entry.detail) for entry in hub.activity()]
    assert (ActivityAction.BEAN_BAG_ROAST_SET, f"#{added.id} dark") in logged
    with pytest.raises(BeanBagNotFoundError):
        hub.set_bag_roast(999, Roast.DARK, source=IPHONE)
    with pytest.raises(BeanBagNotFoundError):
        hub.first_recipe(HAKIM, 999)
    with pytest.raises(ProfileKeepsNothingError):
        hub.first_recipe(GUEST, added.id)


def test_migration_0040_goes_up_and_down(engine: Engine) -> None:
    def columns() -> set[str]:
        return {column["name"] for column in inspect(engine).get_columns("bean_bags")}

    migrate(engine)
    config = alembic_config(engine)
    command.downgrade(config, "0039")
    assert "roast" not in columns()
    command.upgrade(config, "head")
    assert "roast" in columns()
