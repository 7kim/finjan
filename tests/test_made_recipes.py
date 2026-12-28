"""Recipes made in Finjan (#42, FR-13, NFR-01): made or changed on the iPhone.

Every save runs the limits check: a recipe at each edge of a limit saves, and
one just outside it is refused naming the field that failed, so the iPhone
can show the problem next to that field. A saved recipe belongs to the
profile that made it; no other profile can read or change it, and the guest
keeps none. Every value is fake, and nothing reaches a machine.
"""

import math
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import Engine, inspect

from finjan.api.app import API_PREFIX, create_app
from finjan.core.activity import ActivityAction, ActivitySource, AiName, Surface
from finjan.core.errors import ErrorCode, ProfileKeepsNothingError
from finjan.core.hub import Hub
from finjan.core.made_recipes import MadeRecipeNotFoundError
from finjan.core.recipes import (
    CheckPoint,
    DripperType,
    Pour,
    PourPattern,
    Recipe,
    RecipeRefusedError,
    RecipeSource,
)
from finjan.core.storage import current_revision
from finjan.core.storage.database import alembic_config
from tests.fake_hub import seeded_hub

FROM_IPHONE = {"Finjan-Surface": "iphone"}
IPHONE = ActivitySource(Surface.IPHONE)
MADE = f"{API_PREFIX}/profiles/{{profile}}/made-recipes"

GOOD: dict[str, Any] = {
    "name": "Morning omni",
    "dripper": "omni",
    "dose_g": 15,
    "ratio": 16,
    "grind": 60,
    "grinder_speed_rpm": 100,
    "pours": [
        {"water_ml": 40, "temperature": 93, "pattern": "spiral", "flow_ml_s": 3.0, "pause_s": 30},
        {"water_ml": 200, "temperature": 93, "pattern": "ring", "flow_ml_s": 3.2},
    ],
    "bypass": None,
}

RECIPE = Recipe(
    name="Morning omni",
    dripper=DripperType.OMNI,
    dose_g=15.0,
    ratio=16.0,
    grind=60,
    grinder_speed_rpm=100,
    pours=(Pour(water_ml=240.0, temperature=93, pattern=PourPattern.SPIRAL, flow_ml_s=3.0),),
)


@pytest.fixture
def hub(engine: Engine) -> Hub:
    return seeded_hub(engine).hub


@pytest.fixture
def client(hub: Hub) -> Iterator[TestClient]:
    with TestClient(create_app(hub, run_background=False), headers=FROM_IPHONE) as test_client:
        yield test_client


def _with(change: dict[str, Any]) -> dict[str, Any]:
    """GOOD with some settings changed. ``pours.0.water_ml`` style keys reach into a pour."""
    recipe: dict[str, Any] = {**GOOD, "pours": [dict(pour) for pour in GOOD["pours"]]}
    for key, value in change.items():
        if key.startswith("pours."):
            _, index, field = key.split(".")
            recipe["pours"][int(index)][field] = value
        else:
            recipe[key] = value
    return recipe


def _adding_up(recipe: dict[str, Any]) -> dict[str, Any]:
    """``recipe`` with a last pour, or pours, that bring the water to dose times ratio (#118)."""
    first = recipe["pours"][0]
    left = recipe["dose_g"] * recipe["ratio"] - first["water_ml"]
    parts = math.ceil(left / 240)
    rest = [{**recipe["pours"][1], "water_ml": left / parts} for _ in range(parts)]
    return {**recipe, "pours": [first, *rest]}


def _make(client: TestClient, recipe: dict[str, Any], profile: str = "hakim") -> Any:  # noqa: ANN401 - JSON
    return client.post(MADE.format(profile=profile), json=recipe)


# --- Each limit at its edges (the ticket's "How to test") --------------------

# Each setting at both edges, as the limits file has them (spec section 9).
AT_THE_EDGE: list[dict[str, Any]] = [
    {"dose_g": 5},
    {"dose_g": 18},
    {"dripper": "other", "dose_g": 25},
    {"dripper": "xpod", "dose_g": 15},
    {"dripper": "tea", "dose_g": 1, "pours.0.water_ml": 10},
    {"ratio": 5},
    {"ratio": 25},
    {"ratio": 16.5},
    {"grind": 1},
    {"grind": 80},
    {"grind": 0},
    {"grinder_speed_rpm": 60},
    {"grinder_speed_rpm": 120},
    {"pours.0.water_ml": 1},
    {"pours.0.water_ml": 240},
    {"pours.0.temperature": 40},
    {"pours.0.temperature": 95},
    {"pours.0.temperature": "room temperature"},
    {"pours.0.temperature": "boiling point"},
    {"pours.0.flow_ml_s": 3.5},
    {"pours.0.pause_s": 0},
    {"pours.0.pause_s": 59},
    {"pours.0.agitate_before": True, "pours.0.agitate_after": True},
    {"bypass": {"water_ml": 5, "temperature": 40}},
    {"bypass": {"water_ml": 100, "temperature": "room temperature"}},
]

# One step outside each edge, and the field the hub names for it.
JUST_OUTSIDE: list[tuple[dict[str, Any], str]] = [
    ({"dose_g": 4.5}, "dose_g"),
    ({"dose_g": 18.5}, "dose_g"),
    ({"dose_g": 15.2}, "dose_g"),
    ({"dripper": "xpod", "dose_g": 16}, "dose_g"),
    ({"ratio": 4.5}, "ratio"),
    ({"ratio": 25.5}, "ratio"),
    # Pours that don't add up to dose times ratio (#118).
    ({"ratio": 15}, "ratio"),
    ({"pours.0.water_ml": 41}, "ratio"),
    ({"grind": 81}, "grind"),
    ({"grind": 12.5}, "grind"),
    ({"grinder_speed_rpm": 50}, "grinder_speed_rpm"),
    ({"grinder_speed_rpm": 130}, "grinder_speed_rpm"),
    ({"grinder_speed_rpm": 105}, "grinder_speed_rpm"),
    ({"pours.0.water_ml": 0}, "pours.0.water_ml"),
    ({"pours.1.water_ml": 241}, "pours.1.water_ml"),
    ({"pours.0.temperature": 39}, "pours.0.temperature"),
    ({"pours.1.temperature": 96}, "pours.1.temperature"),
    ({"pours.0.temperature": 92.5}, "pours.0.temperature"),
    ({"pours.0.flow_ml_s": 2.9}, "pours.0.flow_ml_s"),
    ({"pours.1.flow_ml_s": 3.6}, "pours.1.flow_ml_s"),
    ({"pours.0.pause_s": 60}, "pours.0.pause_s"),
    ({"pours.0.pause_s": 1.5}, "pours.0.pause_s"),
    ({"pours.1.agitate_after": True}, "pours.1.agitate"),
    ({"pours": []}, "pours"),
    ({"pours": [GOOD["pours"][0]] * 10}, "pours"),
    ({"bypass": {"water_ml": 4, "temperature": 60}}, "bypass.water_ml"),
    ({"bypass": {"water_ml": 101, "temperature": 60}}, "bypass.water_ml"),
    ({"bypass": {"water_ml": 50, "temperature": 96}}, "bypass.temperature"),
]


@pytest.mark.parametrize("change", AT_THE_EDGE, ids=str)
def test_a_recipe_at_each_edge_saves(client: TestClient, change: dict[str, Any]) -> None:
    answer = _make(client, _adding_up(_with(change)))
    assert answer.status_code == 201, answer.text
    assert answer.json()["profile"] == "hakim"


@pytest.mark.parametrize(("change", "field"), JUST_OUTSIDE, ids=str)
def test_one_just_outside_a_limit_is_refused_with_its_field(
    client: TestClient, change: dict[str, Any], field: str
) -> None:
    answer = _make(client, _with(change))
    assert answer.status_code == 422, answer.text
    error = answer.json()["error"]
    assert error["code"] == "recipe_outside_limits"
    assert [found["field"] for found in error["fields"]] == [field]
    assert error["fields"][0]["message"] == error["details"][0]
    # Nothing was saved.
    assert client.get(MADE.format(profile="hakim")).json() == {"recipes": []}


def test_every_failing_field_is_named_at_once(client: TestClient) -> None:
    answer = _make(client, _with({"dose_g": 30, "grind": 99, "pours.1.flow_ml_s": 9}))
    error = answer.json()["error"]
    assert [found["field"] for found in error["fields"]] == ["dose_g", "grind", "pours.1.flow_ml_s"]
    assert "dose for the omni dripper is 30 g" in error["fields"][0]["message"]


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"name": ""}, "name"),
        ({"dose_g": "lots"}, "dose_g"),
        ({"dripper": "bucket"}, "dripper"),
        ({"pours.0.pattern": "zigzag"}, "pours.0.pattern"),
        ({"pours.0.temperature": "warm"}, "pours.0.temperature"),
        ({"pours.1.water_ml": None}, "pours.1.water_ml"),
    ],
    ids=str,
)
def test_a_value_that_isnt_a_setting_names_its_field(
    client: TestClient, change: dict[str, Any], field: str
) -> None:
    answer = _make(client, _with(change))
    assert answer.status_code == 422
    error = answer.json()["error"]
    assert error["code"] == "invalid_request"
    assert field in {found["field"] for found in error["fields"]}


def test_other_errors_keep_their_shape(client: TestClient) -> None:
    answer = client.get(f"{API_PREFIX}/profiles/cousin/made-recipes")
    assert answer.json()["error"].keys() == {"code", "message", "details"}


# --- Saving, reading and changing ------------------------------------------


def test_a_saved_recipe_reads_back_as_it_was_made(client: TestClient) -> None:
    made = _make(client, _with({"bypass": {"water_ml": 20, "temperature": "room temperature"}}))
    recipe_id = made.json()["id"]
    read = client.get(f"{MADE.format(profile='hakim')}/{recipe_id}").json()
    assert read == made.json()
    settings = read["settings"]
    assert settings["pours"][0] == {
        "water_ml": 40.0,
        "temperature": 93,
        "pattern": "spiral",
        "flow_ml_s": 3.0,
        "pause_s": 30,
        "agitate_before": False,
        "agitate_after": False,
    }
    assert settings["bypass"] == {"water_ml": 20.0, "temperature": "room temperature"}
    assert read["made_at"] == read["changed_at"]


def test_a_change_replaces_the_recipe(client: TestClient) -> None:
    recipe_id = _make(client, GOOD).json()["id"]
    changed = client.put(
        f"{MADE.format(profile='hakim')}/{recipe_id}",
        json=_with(
            {
                "name": "Morning omni, finer",
                "grind": 55,
                "pours": [{**GOOD["pours"][0], "water_ml": 240}],
            }
        ),
    )
    assert changed.status_code == 200, changed.text
    body = changed.json()
    assert (body["id"], body["name"], body["settings"]["grind"]) == (
        recipe_id,
        "Morning omni, finer",
        55,
    )
    assert len(body["settings"]["pours"]) == 1
    listed = client.get(MADE.format(profile="hakim")).json()["recipes"]
    assert [r["name"] for r in listed] == ["Morning omni, finer"]


def test_a_refused_change_leaves_the_recipe_as_it_was(client: TestClient) -> None:
    made = _make(client, GOOD).json()
    answer = client.put(f"{MADE.format(profile='hakim')}/{made['id']}", json=_with({"grind": 90}))
    assert answer.status_code == 422
    assert answer.json()["error"]["fields"][0]["field"] == "grind"
    assert client.get(f"{MADE.format(profile='hakim')}/{made['id']}").json() == made


def test_the_list_is_by_name(client: TestClient) -> None:
    for name in ("Zesty tea", "Afternoon omni", "Morning omni"):
        _make(client, _with({"name": name}))
    listed = client.get(MADE.format(profile="hakim")).json()["recipes"]
    assert [r["name"] for r in listed] == ["Afternoon omni", "Morning omni", "Zesty tea"]


def test_a_name_with_spaces_around_it_is_trimmed(client: TestClient) -> None:
    assert _make(client, _with({"name": "  Morning  "})).json()["name"] == "Morning"


# --- Each recipe belongs to the profile that made it -------------------------


def test_a_recipe_belongs_to_the_profile_that_made_it(client: TestClient) -> None:
    hakims = _make(client, GOOD).json()
    brothers = _make(client, _with({"name": "Brother's tea"}), profile="brother").json()
    assert hakims["profile"] == "hakim"
    assert brothers["profile"] == "brother"
    hakim_list = client.get(MADE.format(profile="hakim")).json()["recipes"]
    brother_list = client.get(MADE.format(profile="brother")).json()["recipes"]
    assert [r["id"] for r in hakim_list] == [hakims["id"]]
    assert [r["id"] for r in brother_list] == [brothers["id"]]


def test_no_profile_reads_or_changes_another_profiles_recipe(client: TestClient) -> None:
    hakims = _make(client, GOOD).json()
    as_brother = f"{MADE.format(profile='brother')}/{hakims['id']}"
    assert client.get(as_brother).json()["error"]["code"] == "recipe_not_found"
    changed = client.put(as_brother, json=_with({"name": "Taken"}))
    assert changed.status_code == 404
    assert changed.json()["error"]["code"] == "recipe_not_found"
    assert client.get(f"{MADE.format(profile='hakim')}/{hakims['id']}").json() == hakims


def test_the_guest_keeps_no_recipes(hub: Hub) -> None:
    with pytest.raises(ProfileKeepsNothingError):
        hub.make_recipe("guest", RECIPE, source=IPHONE)
    with pytest.raises(ProfileKeepsNothingError):
        hub.made_recipes("guest")


def test_the_guest_is_refused_before_the_limits_check(hub: Hub) -> None:
    bad = Recipe(**{**RECIPE.__dict__, "dose_g": 99.0})
    with pytest.raises(ProfileKeepsNothingError):
        hub.make_recipe("guest", bad, source=IPHONE)


def test_an_unknown_recipe_is_not_found(hub: Hub) -> None:
    with pytest.raises(MadeRecipeNotFoundError) as missing:
        hub.made_recipe("hakim", 99)
    assert missing.value.code is ErrorCode.RECIPE_NOT_FOUND


# --- The limits check runs on every save, from every source -----------------


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (ActivitySource(Surface.IPHONE), RecipeSource.BUTTON),
        (ActivitySource(Surface.PI), RecipeSource.BUTTON),
        (ActivitySource(Surface.GAHWAJI, AiName.GEMINI), RecipeSource.AI),
        (ActivitySource(Surface.MCP, AiName.CLAUDE), RecipeSource.MCP),
    ],
)
def test_the_check_runs_at_save_whatever_the_source(
    hub: Hub, source: ActivitySource, expected: RecipeSource
) -> None:
    bad = Recipe(**{**RECIPE.__dict__, "grind": 81})
    with pytest.raises(RecipeRefusedError) as refused:
        hub.make_recipe("hakim", bad, source=source)
    assert refused.value.checkpoint is CheckPoint.SAVE
    assert refused.value.source is expected
    assert [found.field for found in refused.value.fields] == ["grind"]
    assert hub.made_recipes("hakim") == []


# --- The activity log --------------------------------------------------------


def test_each_save_writes_one_log_entry(hub: Hub) -> None:
    made = hub.make_recipe("hakim", RECIPE, source=IPHONE)
    bad = Recipe(**{**RECIPE.__dict__, "ratio": 30.0})
    with pytest.raises(RecipeRefusedError):
        hub.change_recipe("hakim", made.id, bad, source=IPHONE)
    hub.change_recipe("hakim", made.id, Recipe(**{**RECIPE.__dict__, "name": "New"}), source=IPHONE)
    entries = hub.activity(profile="hakim", limit=3)
    assert [(e.action, e.outcome) for e in entries] == [
        (ActivityAction.RECIPE_CHANGED, "done"),
        (ActivityAction.RECIPE_CHANGED, "recipe_outside_limits"),
        (ActivityAction.RECIPE_MADE, "done"),
    ]
    assert entries[0].detail == f"#{made.id} New"
    assert entries[2].detail == f"#{made.id} Morning omni"
    assert {e.source.surface for e in entries} == {Surface.IPHONE}


def test_a_refused_new_recipe_is_logged_with_its_name(hub: Hub) -> None:
    with pytest.raises(RecipeRefusedError):
        hub.make_recipe("hakim", Recipe(**{**RECIPE.__dict__, "dose_g": 2.0}), source=IPHONE)
    entry = hub.activity(profile="hakim", limit=1)[0]
    assert (entry.action, entry.outcome, entry.detail) == (
        ActivityAction.RECIPE_MADE,
        "recipe_outside_limits",
        "Morning omni",
    )


def test_times_come_from_the_hubs_clock(engine: Engine) -> None:
    seeded = seeded_hub(engine)
    hub = Hub(
        engine=engine,
        sync=seeded.hub._sync,  # the same sync, with a fixed clock
        machine=seeded.machine,
        clock=lambda: datetime(2026, 12, 27, 7, 0, tzinfo=UTC),
    )
    made = hub.make_recipe("hakim", RECIPE, source=IPHONE)
    assert made.made_at.replace(tzinfo=UTC) == datetime(2026, 12, 27, 7, 0, tzinfo=UTC)


# --- Migration 0019 ------------------------------------------------------------


def test_migration_0019_adds_and_removes_the_table(engine: Engine) -> None:
    config = alembic_config(engine)
    command.upgrade(config, "0019")
    assert current_revision(engine) == "0019"
    assert "made_recipes" in inspect(engine).get_table_names()
    command.downgrade(config, "0014")
    assert "made_recipes" not in inspect(engine).get_table_names()
    command.upgrade(config, "head")
    assert "made_recipes" in inspect(engine).get_table_names()
