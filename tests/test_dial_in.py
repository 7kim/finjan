"""Dial-in mode (#93): three test cups of a bean, and the best becomes its recipe.

The cups go through the real brew action, on the simulated xBloom Studio.
"""

import asyncio

import pytest
from alembic import command
from sqlalchemy import Engine, inspect

from finjan.core.activity import ActivitySource, Surface
from finjan.core.beans import BagDraft
from finjan.core.brewing import BrewRecord
from finjan.core.dial_in import DialIn, next_grind
from finjan.core.errors import BrewNotStartedError, DialInNotNowError
from finjan.core.profiles import BROTHER, HAKIM
from finjan.core.ratings import CupTaste
from finjan.core.recipes import Recipe
from finjan.core.storage import migrate
from finjan.core.storage.database import alembic_config
from finjan.core.sync import LocalRecipeNotFoundError, RecipeNotBrewableError
from tests.fake_hub import READY, SeededHub, seeded_hub

IPHONE = ActivitySource(Surface.IPHONE)


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    return seeded_hub(engine)


def start(seeded: SeededHub) -> None:
    seeded.hub.add_bean_bag(BagDraft("Ethiopia Guji", 250), source=IPHONE)
    seeded.hub.start_dial_in(HAKIM, "r-1", source=IPHONE)


def now(seeded: SeededHub) -> tuple[DialIn, Recipe | None]:
    state = seeded.hub.dial_in(HAKIM)
    assert state is not None
    return state


def brew(seeded: SeededHub, key: str) -> BrewRecord:
    async def run() -> None:
        await seeded.hub.brew_dial_in_cup(HAKIM, key, source=IPHONE, ready=READY)
        await seeded.studio.wait_until_idle()
        async with asyncio.timeout(5):
            while seeded.hub.brew_queue().busy:
                await asyncio.sleep(0.005)

    asyncio.run(run())
    return seeded.hub.brews(1)[0]


def cup(seeded: SeededHub, score: int) -> BrewRecord:
    done = brew(seeded, f"cup-{len(seeded.hub.brews())}")
    seeded.hub.rate_brew(done.id, score, source=IPHONE)
    return done


@pytest.mark.parametrize(
    ("grinds", "scores", "first", "expected"),
    [
        ([50], [3], None, 46),
        ([50], [3], CupTaste(acidity=5), 46),
        ([50], [3], CupTaste(bitterness=4, acidity=2), 54),
        ([50, 46], [3, 4], None, 42),
        ([50, 46], [3, 3], None, 54),
        ([50, 46], [4, 2], None, 54),
        ([50, 54], [3, 5], None, 58),
        # At the ends of the grinder, the other way.
        ([2], [3], None, 6),
        ([2, 6], [5, 1], None, 10),
        ([80, 76], [5, 1], None, 72),
    ],
)
def test_the_next_grind(
    grinds: list[int], scores: list[int], first: CupTaste | None, expected: int
) -> None:
    assert next_grind(grinds, scores, first) == expected


def test_a_full_dial_in_saves_the_best_as_the_beans_recipe(seeded: SeededHub) -> None:
    hub = seeded.hub
    saved = hub.recipe("r-1").recipe
    start(seeded)
    assert hub.brews() == []
    assert now(seeded)[1] == saved
    brewed = [cup(seeded, score) for score in (3, 5, 4)]
    sent = [record.recipe for record in brewed if record.recipe is not None]
    assert [settings["grind"] for settings in sent] == [50, 46, 42]
    for settings in sent:  # nothing but the grind differs
        assert {**settings, "grind": 50} == sent[0]
    found, recipe = now(seeded)
    assert (recipe, found.best, [one.score for one in found.cups]) == (None, 1, [3, 5, 4])
    with pytest.raises(DialInNotNowError):
        brew(seeded, "a-fourth")
    made = hub.save_dial_in(HAKIM, source=IPHONE)
    assert (made.recipe.name, made.recipe.grind) == ("Ethiopia Guji", 46)
    assert hub.made_recipes(HAKIM) == [hub.made_recipe(HAKIM, made.id)]
    assert hub.recipe("r-1").recipe == saved
    assert hub.dial_in(HAKIM) is None
    with pytest.raises(DialInNotNowError):
        hub.save_dial_in(HAKIM, source=IPHONE)
    assert len(hub.made_recipes(HAKIM)) == 1


def test_a_cup_with_no_ready_check_never_brews_and_is_still_next(seeded: SeededHub) -> None:
    start(seeded)

    async def unready() -> None:
        await seeded.hub.brew_dial_in_cup(HAKIM, "no-answer", source=IPHONE)

    with pytest.raises(BrewNotStartedError):
        asyncio.run(unready())
    assert now(seeded)[0].to_brew is not None


def test_a_cup_waits_for_the_last_ones_rating(seeded: SeededHub) -> None:
    hub = seeded.hub
    start(seeded)
    first = brew(seeded, "one")
    found, recipe = now(seeded)
    assert (found.cups[0].brew_id, found.to_brew, found.best, recipe) == (
        first.id,
        None,
        None,
        None,
    )
    with pytest.raises(DialInNotNowError):
        brew(seeded, "two")
    with pytest.raises(DialInNotNowError):
        hub.save_dial_in(HAKIM, source=IPHONE)


def test_a_cup_cant_be_asked_for_twice_at_once(seeded: SeededHub) -> None:
    start(seeded)

    async def twice() -> None:
        for _ in range(2):  # a retry with the same key gives the same brew back
            await seeded.hub.brew_dial_in_cup(HAKIM, "one", source=IPHONE, ready=READY)
        assert len(seeded.hub.brews()) == 1
        with pytest.raises(DialInNotNowError):
            await seeded.hub.brew_dial_in_cup(HAKIM, "two", source=IPHONE, ready=READY)

    asyncio.run(twice())


def test_a_rating_changed_later_never_moves_a_brewed_cup(seeded: SeededHub) -> None:
    start(seeded)
    first = cup(seeded, 3)
    cup(seeded, 4)
    seeded.hub.save_cup_taste(first.id, CupTaste(bitterness=5), source=IPHONE)
    assert [one.grind for one in now(seeded)[0].cups] == [50, 46, 42]


def test_only_this_bags_cups_count(seeded: SeededHub) -> None:
    hub = seeded.hub
    start(seeded)
    other = hub.add_bean_bag(BagDraft("Another", 250), source=IPHONE)
    hub.use_bean_bag(other.id, source=IPHONE)
    with pytest.raises(DialInNotNowError, match="Ethiopia Guji"):
        brew(seeded, "one")

    async def ordinary() -> None:
        await hub.start_brew("r-1", "ordinary", source=IPHONE, ready=READY)
        await seeded.studio.wait_until_idle()

    asyncio.run(ordinary())
    assert now(seeded)[0].cups[0].brew_id is None


def test_what_cant_be_dialled_in_is_refused_and_each_person_has_their_own(
    seeded: SeededHub,
) -> None:
    hub = seeded.hub
    with pytest.raises(DialInNotNowError):  # no bag in use
        hub.start_dial_in(HAKIM, "r-1", source=IPHONE)
    start(seeded)
    with pytest.raises(RecipeNotBrewableError):
        hub.start_dial_in(HAKIM, "r-2", source=IPHONE)
    with pytest.raises(LocalRecipeNotFoundError):
        hub.start_dial_in(BROTHER, "r-1", source=IPHONE)
    assert hub.dial_in(BROTHER) is None
    assert hub.dial_in(HAKIM) is not None
    hub.start_dial_in(HAKIM, "r-1", source=IPHONE)  # in place of the one still open
    hub.stop_dial_in(HAKIM, source=IPHONE)
    assert hub.dial_in(HAKIM) is None
    with pytest.raises(DialInNotNowError):
        hub.stop_dial_in(HAKIM, source=IPHONE)


def test_migration_0039_goes_up_and_down(engine: Engine) -> None:
    migrate(engine)
    config = alembic_config(engine)
    command.downgrade(config, "0038")
    assert "dial_ins" not in inspect(engine).get_table_names()
    command.upgrade(config, "head")
    assert "dial_ins" in inspect(engine).get_table_names()
