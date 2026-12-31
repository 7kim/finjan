"""The filter rinse (#160): water through an empty filter, and never a coffee by itself.

The rinses go through the real brew action, on the simulated xBloom Studio.
"""

import asyncio
from dataclasses import replace

import pytest
from alembic import command
from sqlalchemy import Engine, inspect

from finjan.core.activity import ActivitySource, AiName, Surface
from finjan.core.beans import BagDraft
from finjan.core.brewing import LOW_WATER_LEFT_ML, BrewStatus
from finjan.core.errors import (
    BrewNotFoundError,
    BrewNotStartedError,
    ProfileKeepsNothingError,
    ReadyCheckNeedsAPersonError,
)
from finjan.core.insights import InsightPeriod
from finjan.core.profiles import BROTHER, GUEST, HAKIM
from finjan.core.recipes import DripperType, RecipeSource, check_before_send
from finjan.core.rinse import RINSES, RinseNotNowError
from finjan.core.storage import migrate
from finjan.core.storage.database import alembic_config
from finjan.core.sync import LocalRecipeNotFoundError
from finjan.core.sync.local import recipe_to_json
from tests.fake_hub import BREWABLE, PI, POUR, READY, SeededHub, seeded_hub

IPHONE = ActivitySource(Surface.IPHONE)
BY_AI = ActivitySource(Surface.MCP, AiName.CLAUDE)
OMNI = DripperType.OMNI


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    seeded = seeded_hub(engine)
    seeded.hub.add_bean_bag(BagDraft("Ethiopia Guji", 250), source=IPHONE)
    seeded.hub.set_tank(500, added=False, source=IPHONE)
    seeded.hub.set_rinse(HAKIM, 60, source=IPHONE)
    return seeded


async def idle(seeded: SeededHub) -> None:
    await seeded.studio.wait_until_idle()
    async with asyncio.timeout(5):
        while seeded.hub.brew_queue().busy:
            await asyncio.sleep(0.005)


def rinse(seeded: SeededHub, key: str = "one") -> int:
    """Rinse to the end, and give the brew's id."""

    async def run() -> int:
        started = await seeded.hub.rinse(HAKIM, key, OMNI, source=IPHONE)
        await idle(seeded)
        brew = seeded.hub.brew_request(started.view.request.request_id).brew
        assert brew is not None
        return brew.id

    return asyncio.run(run())


def coffee(seeded: SeededHub) -> None:
    async def run() -> None:
        await seeded.hub.start_brew("r-1", "coffee", HAKIM, source=IPHONE, ready=READY)
        await idle(seeded)

    asyncio.run(run())


@pytest.mark.parametrize("recipe_id", RINSES)
def test_every_rinse_is_water_only_and_inside_the_limits(recipe_id: str) -> None:
    recipe = check_before_send(RINSES[recipe_id], RecipeSource.BUTTON).recipe
    assert recipe.grind == 0
    assert recipe.water_ml == recipe.dose_g * recipe.ratio


def test_a_rinse_pours_and_no_coffee_follows(seeded: SeededHub) -> None:
    rinse(seeded)
    assert not seeded.hub.brew_queue().busy
    assert seeded.hub.brew_queue().waiting == ()


def test_only_the_tank_counts_a_rinse(seeded: SeededHub) -> None:
    hub = seeded.hub
    care = hub.care()
    brew_id = rinse(seeded)
    tank = hub.tank()
    assert tank.left_ml == 440
    assert hub.brews() == []
    assert hub.recent_cups(HAKIM) == []
    assert hub.insights(HAKIM, InsightPeriod.WEEK).cups == 0
    assert hub.profile_recipes(HAKIM).stats == {}
    assert hub.bean_stock().bags[0].grams_left == 250
    assert hub.care() == care
    with pytest.raises(BrewNotFoundError):
        hub.rate_brew(brew_id, 5, source=IPHONE)


def test_the_coffee_after_it_is_unchanged(seeded: SeededHub) -> None:
    rinse(seeded)
    coffee(seeded)
    (cup,) = seeded.hub.brews()
    assert (cup.account_recipe_id, cup.status) == ("r-1", BrewStatus.FINISHED)
    assert cup.recipe == recipe_to_json(seeded.hub.recipe("r-1").recipe)


def test_off_unless_turned_on_and_only_for_a_paper_filter(seeded: SeededHub) -> None:
    assert seeded.hub.profile(BROTHER).rinse_ml is None
    for profile, dripper in ((BROTHER, OMNI), (HAKIM, DripperType.TEA), (HAKIM, DripperType.XPOD)):
        with pytest.raises(RinseNotNowError):
            asyncio.run(seeded.hub.rinse(profile, "k", dripper, source=IPHONE))
    with pytest.raises(ProfileKeepsNothingError):
        seeded.hub.set_rinse(GUEST, 45, source=IPHONE)
    assert seeded.hub.set_rinse(HAKIM, None, source=IPHONE).rinse_ml is None
    assert [one.detail for one in seeded.hub.activity(limit=1)] == ["off"]


def test_only_a_person_can_rinse(seeded: SeededHub) -> None:
    with pytest.raises(ReadyCheckNeedsAPersonError):
        asyncio.run(seeded.hub.rinse(HAKIM, "k", OMNI, source=BY_AI))
    with pytest.raises(LocalRecipeNotFoundError):  # nor as an ordinary recipe
        asyncio.run(seeded.hub.start_brew("rinse-60-omni", "k", HAKIM, source=IPHONE, ready=READY))


def test_it_never_waits_in_the_queue_and_a_retry_never_rinses_twice(seeded: SeededHub) -> None:
    async def run() -> None:
        first = await seeded.hub.rinse(HAKIM, "one", OMNI, source=IPHONE)
        with pytest.raises(RinseNotNowError):
            await seeded.hub.rinse(HAKIM, "two", OMNI, source=IPHONE)
        again = await seeded.hub.rinse(HAKIM, "one", OMNI, source=IPHONE)
        assert again.replayed
        assert again.view.request.request_id == first.view.request.request_id
        await idle(seeded)

    asyncio.run(run())
    assert seeded.hub.tank().left_ml == 440


def test_a_stopped_rinse_starts_no_coffee(seeded: SeededHub) -> None:
    async def run() -> BrewStatus:
        started = await seeded.hub.rinse(HAKIM, "one", OMNI, source=IPHONE)
        assert started.view.brew is not None
        await seeded.hub.stop_brew_at_the_pi(started.view.brew.id, HAKIM, source=PI)
        await idle(seeded)
        brew = seeded.hub.brew_request(started.view.request.request_id).brew
        assert brew is not None
        return brew.status

    assert asyncio.run(run()) is not BrewStatus.FINISHED
    assert not seeded.hub.brew_queue().busy
    assert seeded.hub.brews() == []


@pytest.mark.parametrize("water_ml", [210, 225])
def test_the_low_water_warning_counts_the_rinse(engine: Engine, water_ml: float) -> None:
    seeded = seeded_hub(engine)
    pours = (replace(POUR, water_ml=water_ml),)
    dose = BREWABLE.dose_g
    recipe = replace(
        BREWABLE, pours=pours, ratio=water_ml / dose, bypass_water_ml=None, bypass_temperature=None
    )
    seeded.account.recipes = (recipe,)
    assert asyncio.run(seeded.hub.sync_now(source=IPHONE)).ok
    seeded.hub.set_rinse(HAKIM, 60, source=IPHONE)
    seeded.studio.tank_reads_low()
    rinse(seeded)
    if water_ml + 60 <= LOW_WATER_LEFT_ML:
        coffee(seeded)
        return
    with pytest.raises(BrewNotStartedError):
        coffee(seeded)
    assert seeded.hub.brews()[0].water_needed_ml == 285


def test_migration_0043_goes_up_and_down(engine: Engine) -> None:
    migrate(engine)
    config = alembic_config(engine)
    command.downgrade(config, "0042")
    assert "rinse_ml" not in {one["name"] for one in inspect(engine).get_columns("profiles")}
    command.upgrade(config, "head")
    assert "rinse_ml" in {one["name"] for one in inspect(engine).get_columns("profiles")}
