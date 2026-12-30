"""The recipe coach (#92): a taste complaint gets one valid change, saved only on Confirm."""

import asyncio
from dataclasses import replace
from typing import Any, get_args

import pytest
from pydantic import TypeAdapter
from sqlalchemy import Engine, update
from sqlalchemy.orm import Session

from finjan.core.ai import AiCall
from finjan.core.ai.gahwaji import Card, Gahwaji
from finjan.core.errors import ToolInputInvalidError
from finjan.core.profiles import BROTHER, HAKIM
from finjan.core.ratings import CupTaste
from finjan.core.recipes import Recipe, check_recipe
from finjan.core.recipes.check import RecipeRefusedError
from finjan.core.recipes.coach import Complaint, Setting, coach
from finjan.core.recipes.model import SpecialTemperature
from finjan.core.storage import MadeRecipeRow
from tests.fake_hub import PI, SeededHub
from tests.test_ai_tools import GAHWAJI
from tests.test_cards import IPHONE, gahwaji, offer, secret, seeded, state
from tests.test_chat import ask, secret_for, told
from tests.test_cup_ratings import a_brew
from tests.test_recipe_from_taste import GOOD, POUR

__all__ = ["gahwaji", "secret", "seeded"]  # the fixtures

STEP: dict[Setting, float] = {"grind": 3, "temperature": 2, "ratio": 1}


def settings(recipe: Recipe) -> dict[str, object]:
    """What the coach can change, each on its own."""
    return {
        "grind": recipe.grind,
        "temperature": [pour.temperature for pour in recipe.pours],
        "ratio": recipe.ratio,
        "the rest": (
            recipe.dose_g,
            recipe.dripper,
            recipe.grinder_speed_rpm,
            [replace(pour, water_ml=1, temperature=1) for pour in recipe.pours],
        ),
    }


@pytest.mark.parametrize("setting", get_args(Setting))
@pytest.mark.parametrize("complaint", get_args(Complaint))
def test_each_complaint_gets_one_valid_change(complaint: Complaint, setting: Setting) -> None:
    fixed, change = coach(GOOD, complaint, setting, STEP[setting])
    assert check_recipe(fixed) == ()
    before, after = settings(GOOD), settings(fixed)
    assert [name for name in before if before[name] != after[name]] == [setting]
    assert (change.setting, abs(change.by)) == (setting, STEP[setting])
    if setting != "ratio":
        assert fixed.water_ml == GOOD.water_ml


def test_the_change_goes_the_way_that_helps() -> None:
    assert coach(GOOD, "sour", "grind", 3)[0].grind == 47  # lower is finer
    assert coach(GOOD, "bitter", "grind", 3)[0].grind == 53
    assert coach(GOOD, "sour", "temperature", 2)[0].pours[0].temperature == 94
    assert coach(GOOD, "bitter", "temperature", 2)[0].pours[0].temperature == 90
    assert coach(GOOD, "weak", "ratio", 1)[0].ratio == 15
    assert coach(GOOD, "strong", "ratio", 1)[0].ratio == 17


ROOM = replace(POUR, temperature=SpecialTemperature.ROOM)


@pytest.mark.parametrize(
    ("recipe", "setting", "step"),
    [
        (GOOD, "grind", 9),
        (GOOD, "grind", 1.5),
        (GOOD, "temperature", 5),
        (GOOD, "ratio", 0),
        (replace(GOOD, grind=0), "grind", 3),
        (replace(GOOD, grind=3), "grind", 3),
        (replace(GOOD, pours=(ROOM, ROOM)), "temperature", 2),
    ],
)
def test_a_step_that_makes_no_sense_is_refused(
    recipe: Recipe, setting: Setting, step: float
) -> None:
    with pytest.raises(ToolInputInvalidError):
        coach(recipe, "sour", setting, step)


def test_a_room_temperature_pour_stays_as_it_is() -> None:
    fixed = coach(replace(GOOD, pours=(POUR, ROOM)), "sour", "temperature", 2)[0]
    assert [pour.temperature for pour in fixed.pours] == [94, SpecialTemperature.ROOM]


def propose(gahwaji: Gahwaji, given: dict[str, Any]) -> Card:
    return gahwaji._propose(HAKIM, GAHWAJI, AiCall("adjust_recipe", given))


def sour(**given: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"complaint": "sour", "setting": "grind", "step": 3, **given}


def test_a_recipe_made_in_finjan_gets_a_new_version_only_on_confirm(
    seeded: SeededHub, gahwaji: Gahwaji, secret: str
) -> None:
    hub = seeded.hub
    made = hub.made_recipe(HAKIM, hub.make_recipe(HAKIM, GOOD, source=PI).id)
    before = state(seeded)
    card = offer(gahwaji, secret, "adjust_recipe", sour(made_id=made.id))
    assert card.changes == made
    assert card.adjusts is not None
    assert (card.adjusts.setting, card.adjusts.by) == ("grind", -3)
    assert state(seeded) == before
    asyncio.run(gahwaji.confirm(secret, card.id, "tap"))
    now = hub.made_recipe(HAKIM, made.id)
    assert (now.recipe, now.version) == (replace(GOOD, grind=47), 2)
    asyncio.run(gahwaji.undo(secret, card.id, source=IPHONE))
    assert hub.made_recipe(HAKIM, made.id).recipe == GOOD


def test_an_xbloom_recipe_stays_and_the_change_is_a_new_recipe(
    seeded: SeededHub, gahwaji: Gahwaji, secret: str
) -> None:
    hub = seeded.hub
    saved = hub.recipe("r-1").recipe
    names = []
    for tap in ("one", "two"):
        card = offer(gahwaji, secret, "adjust_recipe", sour(recipe_id="r-1"))
        assert card.changes is None
        asyncio.run(gahwaji.confirm(secret, card.id, tap))
        assert card.recipe is not None
        names.append(card.recipe.name)
    assert names == [f"{saved.name} 2", f"{saved.name} 3"]
    assert hub.recipe("r-1").recipe == saved
    assert {made.recipe.grind for made in hub.made_recipes(HAKIM)} == {saved.grind - 3}


def test_the_card_never_shows_a_change_outside_the_limits(
    seeded: SeededHub, gahwaji: Gahwaji
) -> None:
    hot = replace(GOOD, pours=(replace(POUR, temperature=95), POUR, POUR))
    made = seeded.hub.make_recipe(HAKIM, hot, source=PI)
    with pytest.raises(RecipeRefusedError):
        propose(gahwaji, sour(made_id=made.id, setting="temperature"))


@pytest.mark.parametrize("which", [{}, {"recipe_id": "r-1", "made_id": 1}, {"recipe_id": "no"}])
def test_it_needs_one_recipe_of_the_persons_own(
    seeded: SeededHub, gahwaji: Gahwaji, which: dict[str, Any]
) -> None:
    his = seeded.hub.make_recipe(BROTHER, GOOD, source=PI)
    for wrong in (which, {"made_id": his.id}):
        with pytest.raises(ToolInputInvalidError):
            propose(gahwaji, sour(**wrong))


def test_a_recipe_changed_in_the_xbloom_app_is_coached_as_it_was_brewed(
    seeded: SeededHub, gahwaji: Gahwaji, engine: Engine
) -> None:
    hub = seeded.hub
    made = hub.make_recipe(HAKIM, GOOD, source=PI)
    in_xbloom = hub.recipe("r-1").recipe  # its copy there, with other settings
    with Session(engine) as session, session.begin():
        session.execute(update(MadeRecipeRow).values(xbloom_recipe_id="r-1", xbloom_written_save=1))
    for which in ({"recipe_id": "r-1"}, {"made_id": made.id}):
        card = propose(gahwaji, sour(**which))
        assert card.changes is not None
        assert card.changes.id == made.id
        assert card.recipe == replace(in_xbloom, grind=in_xbloom.grind - 3)


def test_the_ai_is_told_only_the_tastes_that_were_scored(seeded: SeededHub, engine: Engine) -> None:
    seeded.hub.save_cup_taste(a_brew(engine, HAKIM), CupTaste(acidity=5), source=PI)
    ask(seeded, secret_for(seeded, HAKIM))
    assert told()[1]["newest_brews"][0]["taste_of_5"] == {"acidity": 5}
    ask(seeded, secret_for(seeded, BROTHER))
    assert told()[1]["newest_brews"] == []


def test_the_recipe_goes_through_the_card_whole() -> None:
    assert TypeAdapter(Recipe).validate_python(TypeAdapter(Recipe).dump_python(GOOD)) == GOOD
