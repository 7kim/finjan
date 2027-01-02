"""One-time recipe changes and scaling (#171, FR-10). Every value is fake.

The brews go through the real brew action, on the simulated xBloom Studio.
"""

import asyncio
from dataclasses import replace

import pytest
from alembic import command
from sqlalchemy import Engine

from finjan.api.models import OneTimeChange as ApiOneTimeChange
from finjan.core.activity import list_activity
from finjan.core.beans import BagDraft
from finjan.core.brewing import BrewRecord, BrewStatus
from finjan.core.errors import BrewNotStartedError, ProfileKeepsNothingError
from finjan.core.ratings.store import get_rating
from finjan.core.ready import ReadyAnswer
from finjan.core.recipes import (
    Bypass,
    DripperType,
    OneTimeChange,
    Pour,
    PourPattern,
    Recipe,
    check_recipe,
    dose_to_finish,
    scale_recipe,
)
from finjan.core.storage import migrate
from finjan.core.storage.database import alembic_config
from tests.fake_hub import PI, READY, SeededHub, hold_water, seeded_hub


def recipe(*water: float, dose: float = 15, ratio: float = 16) -> Recipe:
    return Recipe(
        name="Fake",
        dripper=DripperType.OMNI,
        dose_g=dose,
        ratio=ratio,
        grind=50,
        grinder_speed_rpm=90,
        pours=tuple(
            Pour(water_ml=ml, temperature=93, pattern=PourPattern.SPIRAL, flow_ml_s=3.0)
            for ml in water
        ),
        bypass=None,
    )


def water(scaled: Recipe) -> list[float]:
    return [pour.water_ml for pour in scaled.pours]


def test_every_pour_scales_by_the_same_factor() -> None:
    saved = recipe(40, 100, 100)
    assert water(scale_recipe(saved, OneTimeChange(12, 16))) == [32, 80, 80]
    stronger = scale_recipe(saved, OneTimeChange(15, 12))
    assert water(stronger) == [30, 75, 75]
    assert (stronger.dose_g, stronger.ratio, stronger.grind) == (15, 12, 50)
    assert water(saved) == [40, 100, 100]


def test_rounding_keeps_the_total_and_moves_no_pour_by_a_whole_ml() -> None:
    saved = recipe(45, 65, 65, 65)
    for dose in range(5, 19):
        for half in range(10, 51):
            change = OneTimeChange(dose, half / 2)
            scaled = scale_recipe(saved, change)
            assert sum(water(scaled)) == int(dose * half / 2)
            factor = int(dose * half / 2) / 240
            for before, after in zip(water(saved), water(scaled), strict=True):
                assert abs(after - before * factor) < 1
                assert after == int(after)
            # The rounded pours still make the ratio, so only real limits can refuse it.
            assert not [found for found in check_recipe(scaled) if found.field == "ratio"]


def test_no_change_is_the_recipe_as_saved_and_a_bypass_scales_too() -> None:
    odd = recipe(40.5, 199.5)
    assert scale_recipe(odd, OneTimeChange(15, 16)) is odd
    bypassed = replace(recipe(40, 200), bypass=Bypass(water_ml=50, temperature=93))
    scaled = scale_recipe(bypassed, OneTimeChange(12, 16)).bypass
    assert scaled is not None
    assert scaled.water_ml == 40


@pytest.mark.parametrize(
    ("left", "dose"),
    [(15, None), (20, None), (14.9, 14), (12, 12), (5, 5), (4.9, None), (0, None)],
)
def test_the_dose_that_finishes_a_bag(left: float, dose: float | None) -> None:
    assert dose_to_finish(recipe(40, 200), left) == dose


# --- Through the hub ----------------------------------------------------------


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    return seeded_hub(engine)


def brew(
    seeded: SeededHub, change: OneTimeChange | None, key: str = "k", ready: ReadyAnswer = READY
) -> BrewRecord:
    async def run() -> None:
        await seeded.hub.start_brew("r-1", key, source=PI, ready=ready, change=change)
        await seeded.studio.wait_until_idle()
        async with asyncio.timeout(5):
            while seeded.hub.brew_queue().busy:
                await asyncio.sleep(0.005)

    asyncio.run(run())
    return seeded.hub.brews(1)[0]


def test_a_changed_cup_is_brewed_and_kept_as_changed(seeded: SeededHub, engine: Engine) -> None:
    hub = seeded.hub
    before = hub.recipe("r-1")
    bag = hub.add_bean_bag(BagDraft(name="Guji", weight_g=250), source=PI)
    hub.use_bean_bag(bag.id, source=PI)
    hold_water(seeded, 946)

    made = brew(seeded, OneTimeChange(12, 15))
    assert (made.status, made.one_time) == (BrewStatus.FINISHED, True)
    assert made.recipe is not None
    assert (made.recipe["dose_g"], made.recipe["ratio"]) == (12, 15)
    assert sum(pour["water_ml"] for pour in made.recipe["pours"]) == 180
    # The dose and water really brewed come off, once.
    assert hub.bean_bag(bag.id).grams_left == 238
    assert hub.tank().left_ml == 946 - 204  # 180 ml of pours, and the 40 ml bypass scaled to 24
    assert hub.rate_brew(made.id, 5, source=PI).score == 5
    assert hub.recipe("r-1") == before
    detail = list_activity(engine)[1].detail
    assert detail is not None
    assert detail.startswith("one time: 12 g at 1:15; ")

    plain = brew(seeded, None, "k-2")
    assert plain.one_time is False
    assert plain.recipe is not None
    assert plain.recipe["dose_g"] == before.recipe.dose_g


def test_a_change_outside_the_limits_never_reaches_the_machine(seeded: SeededHub) -> None:
    with pytest.raises(BrewNotStartedError):
        brew(seeded, OneTimeChange(30, 16))
    refused = seeded.hub.brews(1)[0]
    assert (refused.failure, refused.recipe, refused.started_at) == ("limits", None, None)


def test_a_screen_is_told_only_a_change_it_could_ask_for() -> None:
    asked = ApiOneTimeChange.from_core(OneTimeChange(12, 15, ice_percent=40))
    assert asked == ApiOneTimeChange(dose_g=12, ratio=15, ice_percent=40)
    assert ApiOneTimeChange.from_core(OneTimeChange(12, 15, grind=40)) is None  # a dial-in's cup
    assert ApiOneTimeChange.from_core(None) is None


def test_a_change_waits_in_the_queue_with_its_request(seeded: SeededHub) -> None:
    async def run() -> None:
        hub = seeded.hub
        await hub.start_brew("r-1", "first", source=PI, ready=READY)
        change = OneTimeChange(10, 16)
        waiting = await hub.start_brew("r-1", "second", source=PI, change=change)
        request_id = waiting.view.request.request_id
        assert waiting.view.brew is None
        assert waiting.view.request.change == change
        async with asyncio.timeout(10):
            while hub.brew_request(request_id).ready_check_answer_by is None:
                await asyncio.sleep(0.005)
        await hub.answer_ready_check(request_id, READY, source=PI)
        async with asyncio.timeout(10):
            while hub.brew_queue().busy:
                await asyncio.sleep(0.005)

    asyncio.run(run())
    second, first = seeded.hub.brews(2)
    assert (first.one_time, second.one_time) == (False, True)
    assert second.recipe is not None
    assert second.recipe["dose_g"] == 10


def test_the_preview_offers_what_is_left_in_the_bag(seeded: SeededHub, engine: Engine) -> None:
    hub = seeded.hub
    assert hub.one_time_recipe("hakim", "r-1").bag_dose_g is None  # no bag at all
    bag = hub.add_bean_bag(BagDraft(name="Nearly empty", weight_g=11.5), source=PI)
    hub.use_bean_bag(bag.id, source=PI)
    logged = len(list_activity(engine))
    found = hub.one_time_recipe("hakim", "r-1")
    assert (found.recipe, found.problems, found.bag_dose_g) == (found.saved, (), 11)
    assert hub.one_time_recipe("hakim", "r-1", dose_g=40).problems
    assert len(list_activity(engine)) == logged
    with pytest.raises(ProfileKeepsNothingError):
        hub.one_time_recipe("guest", "r-1")


def test_the_migration_keeps_brews_that_ratings_and_draws_point_at(
    seeded: SeededHub, engine: Engine
) -> None:
    hub = seeded.hub
    bag = hub.add_bean_bag(BagDraft(name="Guji", weight_g=250), source=PI)
    hub.use_bean_bag(bag.id, source=PI)
    made = brew(seeded, None)
    hub.rate_brew(made.id, 4, source=PI)
    command.downgrade(alembic_config(engine), "0034")
    migrate(engine)
    assert hub.brews(1)[0] == made
    assert hub.bean_bag(bag.id).grams_left == 235
    rating = get_rating(engine, made.id)
    assert rating is not None
    assert rating.score == 4
