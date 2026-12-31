"""The one-tap water test (decision 0081), through the real brew action on the simulated Studio."""

import asyncio

import pytest
from sqlalchemy import Engine

from finjan.core.activity import ActivitySource, AiName, Surface
from finjan.core.brewing import BrewStatus
from finjan.core.errors import ReadyCheckNeedsAPersonError
from finjan.core.profiles import GUEST, HAKIM
from finjan.core.rinse import WATER_TEST, WaterTestNotNowError
from finjan.core.sync import LocalRecipeNotFoundError
from tests.fake_hub import PI, READY, SeededHub, seeded_hub
from tests.test_rinse import idle


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    return seeded_hub(engine)


def test_one_request_pours_water_only_and_is_no_cup(seeded: SeededHub) -> None:
    # The estimate says the tank is nearly empty, and the person says there is water.
    seeded.hub.set_tank(10, added=False, source=PI)

    async def run() -> None:
        started = await seeded.hub.test_water("one", source=PI)
        with pytest.raises(WaterTestNotNowError):
            await seeded.hub.test_water("two", source=PI)
        again = await seeded.hub.test_water("one", source=PI)
        assert again.replayed
        await idle(seeded)
        request = seeded.hub.brew_request(started.view.request.request_id)
        assert request.brew is not None
        assert (request.brew.status, request.brew.profile) == (BrewStatus.FINISHED, GUEST)
        assert request.brew.recipe_name == "Water test"

    asyncio.run(run())
    assert seeded.hub.brews() == []


def test_only_a_person_can_test_the_water(seeded: SeededHub) -> None:
    by_ai = ActivitySource(Surface.MCP, AiName.CLAUDE)
    with pytest.raises(ReadyCheckNeedsAPersonError):
        asyncio.run(seeded.hub.test_water("k", source=by_ai))
    with pytest.raises(LocalRecipeNotFoundError):
        asyncio.run(seeded.hub.start_brew(WATER_TEST, "k", HAKIM, source=PI, ready=READY))
