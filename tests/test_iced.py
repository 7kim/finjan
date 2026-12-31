"""The iced version of a recipe (#174): ice in place of some of the water. Every value is fake."""

from dataclasses import replace

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from finjan.core.brewing import BrewStatus
from finjan.core.errors import BlindTestNotNowError
from finjan.core.profiles import HAKIM
from finjan.core.recipes import Bypass, OneTimeChange, check_recipe, scale_recipe
from finjan.core.storage import SyncedRecipeRow
from finjan.core.sync.local import recipe_from_json, recipe_to_json
from tests.fake_hub import PI, SeededHub
from tests.test_blind_test import hub_with_both
from tests.test_one_time import brew, recipe, seeded, water

__all__ = ["seeded"]  # the fixture

HOT = recipe(40, 100, 100)


def iced(percent: int, dose: float = 15, ratio: float = 16) -> OneTimeChange:
    return OneTimeChange(dose, ratio, ice_percent=percent)


def test_ice_takes_the_place_of_the_water_at_the_same_dose() -> None:
    cold = scale_recipe(HOT, iced(40))
    # 60% of 1:16 is 1:9.6, and the machine's nearest step is 1:9.5: 142 ml.
    assert (cold.dose_g, cold.ratio, sum(water(cold)), cold.ice_g) == (15, 9.5, 142, 98)
    assert water(cold) == [24, 59, 59]
    assert not check_recipe(cold)
    assert (HOT.ice_g, scale_recipe(HOT, iced(0))) == (0, HOT)


def test_every_share_keeps_the_cups_liquid_the_same() -> None:
    saved = replace(HOT, bypass=Bypass(30, 90))
    for dose in range(5, 19):
        hot = scale_recipe(saved, OneTimeChange(dose, 16))
        for percent in range(10, 61, 5):
            cold = scale_recipe(saved, iced(percent, dose))
            assert cold.water_ml + cold.ice_g == hot.water_ml
            assert cold.dose_g == dose


def test_too_little_water_is_refused_and_says_why() -> None:
    (problem, *_) = check_recipe(scale_recipe(HOT, iced(60, ratio=10)))
    assert "ratio" in str(problem)
    (problem,) = check_recipe(replace(HOT, ice_g=900.0))
    assert problem.field == "ice_g"
    assert check_recipe(replace(HOT, ice_g=float("nan")))


def test_a_saved_iced_recipe_keeps_its_ice_and_scales_it() -> None:
    cold = scale_recipe(HOT, iced(40))
    assert recipe_from_json(recipe_to_json(cold)) == cold
    assert "ice_g" not in recipe_to_json(HOT)
    smaller = scale_recipe(cold, OneTimeChange(10, cold.ratio))
    assert (smaller.ice_g, sum(water(smaller))) == (66, 95)


def test_an_iced_cup_brews_only_its_hot_water(seeded: SeededHub) -> None:
    done = brew(seeded, iced(40))
    assert done.status is BrewStatus.FINISHED
    assert done.recipe is not None
    sent = recipe_from_json(done.recipe)
    assert sent.ice_g > 0
    assert done.grams == pytest.approx(sum(water(sent)), abs=1)
    assert seeded.hub.one_time_recipe(HAKIM, "r-1").saved.ice_g == 0


def test_an_iced_recipe_would_give_a_blind_cup_away(engine: Engine) -> None:
    hub = hub_with_both(engine).hub
    with Session(engine) as session, session.begin():
        row = session.scalars(
            select(SyncedRecipeRow).where(SyncedRecipeRow.account_recipe_id == "w-88")
        ).one()
        row.recipe = {**row.recipe, "ice_g": 90.0}
    assert "Wombat" not in {one.name for one in hub.blind_test_choices(HAKIM)}
    with pytest.raises(BlindTestNotNowError, match="without ice"):
        hub.start_blind_test(HAKIM, ("q-77", "w-88"), source=PI)
