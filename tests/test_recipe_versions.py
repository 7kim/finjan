"""Recipe versions (#43, FR-16): every save is kept, and any earlier one can come back.

Making a recipe is version 1, and each change or restore adds the next one,
with who saved it, from where and when. Restoring a version saves its settings
as a new version, so it becomes the newest and every version stays. A restore
runs the limits check like any save (NFR-01). Every value is fake, and nothing
reaches a machine.
"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import Engine, inspect, select, text, update
from sqlalchemy.orm import Session

from finjan.api.app import API_PREFIX, create_app
from finjan.core.activity import ActivityAction, ActivitySource, AiName, Surface
from finjan.core.errors import ErrorCode, ProfileKeepsNothingError
from finjan.core.hub import Hub
from finjan.core.made_recipes import MadeRecipeNotFoundError, MadeRecipeVersionNotFoundError
from finjan.core.recipes import (
    CheckPoint,
    DripperType,
    Pour,
    PourPattern,
    Recipe,
    RecipeRefusedError,
)
from finjan.core.storage import MadeRecipeVersionRow, current_revision
from finjan.core.storage.database import alembic_config
from tests.fake_hub import seeded_hub

IPHONE = ActivitySource(Surface.IPHONE)
PI = ActivitySource(Surface.PI)
GAHWAJI = ActivitySource(Surface.GAHWAJI, AiName.GEMINI)
FROM_IPHONE = {"Finjan-Surface": "iphone"}
MADE = f"{API_PREFIX}/profiles/{{profile}}/made-recipes"
START = datetime(2026, 12, 27, 7, 0, tzinfo=UTC)

RECIPE = Recipe(
    name="Morning omni",
    dripper=DripperType.OMNI,
    dose_g=15.0,
    ratio=16.0,
    grind=60,
    grinder_speed_rpm=100,
    pours=(Pour(water_ml=240.0, temperature=93, pattern=PourPattern.SPIRAL, flow_ml_s=3.0),),
)


def _with(**changes: Any) -> Recipe:  # noqa: ANN401 - any of the recipe's settings
    return Recipe(**{**RECIPE.__dict__, **changes})


class Clock:
    """The hub's clock, which a test moves on by hand."""

    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now

    def minutes_later(self, minutes: int) -> None:
        self.now = START + timedelta(minutes=minutes)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def hub(engine: Engine, clock: Clock) -> Hub:
    seeded = seeded_hub(engine)
    return Hub(engine=engine, sync=seeded.hub._sync, machine=seeded.machine, clock=clock)


@pytest.fixture
def client(hub: Hub) -> Iterator[TestClient]:
    with TestClient(create_app(hub, run_background=False), headers=FROM_IPHONE) as test_client:
        yield test_client


def _utc(moment: datetime) -> datetime:
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment


# --- The ticket's own test ---------------------------------------------------------


def test_three_edits_then_restoring_the_first_makes_it_newest_and_keeps_the_rest(
    hub: Hub,
) -> None:
    made = hub.make_recipe("hakim", RECIPE, source=IPHONE)
    for grind in (58, 56, 54):
        hub.change_recipe("hakim", made.id, _with(grind=grind), source=IPHONE)
    assert hub.made_recipe("hakim", made.id).version == 4

    restored = hub.restore_recipe_version("hakim", made.id, 1, source=IPHONE)

    assert restored.version == 5
    assert restored.recipe == RECIPE
    now = hub.made_recipe("hakim", made.id)
    assert (now.version, now.recipe) == (5, RECIPE)
    versions = hub.recipe_versions("hakim", made.id)
    assert [v.number for v in versions] == [5, 4, 3, 2, 1]
    assert [v.recipe.grind for v in versions] == [60, 54, 56, 58, 60]
    assert [v.restored_from for v in versions] == [1, None, None, None, None]


# --- Every change saves a new version ----------------------------------------------


def test_making_a_recipe_saves_version_1(hub: Hub) -> None:
    made = hub.make_recipe("hakim", RECIPE, source=IPHONE)
    assert made.version == 1
    [first] = hub.recipe_versions("hakim", made.id)
    assert (first.recipe_id, first.number, first.recipe, first.restored_from) == (
        made.id,
        1,
        RECIPE,
        None,
    )


def test_each_change_adds_the_next_version(hub: Hub) -> None:
    made = hub.make_recipe("hakim", RECIPE, source=IPHONE)
    changed = hub.change_recipe("hakim", made.id, _with(name="Finer", grind=55), source=IPHONE)
    assert changed.version == 2
    newest, first = hub.recipe_versions("hakim", made.id)
    assert (newest.number, newest.name, newest.recipe.grind) == (2, "Finer", 55)
    assert (first.number, first.name, first.recipe.grind) == (1, "Morning omni", 60)


def test_a_refused_change_adds_no_version(hub: Hub) -> None:
    made = hub.make_recipe("hakim", RECIPE, source=IPHONE)
    with pytest.raises(RecipeRefusedError):
        hub.change_recipe("hakim", made.id, _with(grind=81), source=IPHONE)
    assert [v.number for v in hub.recipe_versions("hakim", made.id)] == [1]
    assert hub.made_recipe("hakim", made.id).version == 1


def test_each_recipe_counts_its_own_versions(hub: Hub) -> None:
    one = hub.make_recipe("hakim", RECIPE, source=IPHONE)
    two = hub.make_recipe("hakim", _with(name="Second"), source=IPHONE)
    hub.change_recipe("hakim", one.id, _with(grind=58), source=IPHONE)
    assert [v.number for v in hub.recipe_versions("hakim", one.id)] == [2, 1]
    assert [v.number for v in hub.recipe_versions("hakim", two.id)] == [1]


# --- History shows who changed it and when -----------------------------------------


def test_each_version_says_who_saved_it_from_where_and_when(hub: Hub, clock: Clock) -> None:
    made = hub.make_recipe("hakim", RECIPE, source=IPHONE)
    clock.minutes_later(1)
    hub.change_recipe("hakim", made.id, _with(grind=58), source=PI)
    clock.minutes_later(2)
    hub.change_recipe("hakim", made.id, _with(grind=56), source=GAHWAJI)
    versions = hub.recipe_versions("hakim", made.id)
    assert [(v.saved_by, v.surface, v.ai) for v in versions] == [
        ("hakim", Surface.GAHWAJI, AiName.GEMINI),
        ("hakim", Surface.PI, None),
        ("hakim", Surface.IPHONE, None),
    ]
    assert [_utc(v.saved_at) for v in versions] == [
        START + timedelta(minutes=2),
        START + timedelta(minutes=1),
        START,
    ]


def test_the_brother_s_versions_are_his(hub: Hub) -> None:
    made = hub.make_recipe("brother", RECIPE, source=IPHONE)
    hub.change_recipe("brother", made.id, _with(grind=58), source=IPHONE)
    assert {v.saved_by for v in hub.recipe_versions("brother", made.id)} == {"brother"}


# --- Restoring a version ---------------------------------------------------------


def test_restoring_keeps_every_version_and_names_the_one_it_restored(hub: Hub) -> None:
    made = hub.make_recipe("hakim", RECIPE, source=IPHONE)
    hub.change_recipe("hakim", made.id, _with(name="Finer", grind=55), source=IPHONE)
    restored = hub.restore_recipe_version("hakim", made.id, 1, source=PI)
    assert (restored.name, restored.version) == ("Morning omni", 3)
    newest = hub.recipe_version("hakim", made.id, 3)
    assert (newest.restored_from, newest.surface, newest.recipe) == (1, Surface.PI, RECIPE)
    assert hub.recipe_version("hakim", made.id, 2).name == "Finer"


def test_a_restored_recipe_can_be_changed_and_restored_again(hub: Hub) -> None:
    made = hub.make_recipe("hakim", RECIPE, source=IPHONE)
    hub.change_recipe("hakim", made.id, _with(grind=55), source=IPHONE)
    hub.restore_recipe_version("hakim", made.id, 1, source=IPHONE)
    hub.change_recipe("hakim", made.id, _with(grind=50), source=IPHONE)
    again = hub.restore_recipe_version("hakim", made.id, 2, source=IPHONE)
    assert (again.version, again.recipe.grind) == (5, 55)


def test_restoring_the_newest_saves_it_again(hub: Hub) -> None:
    made = hub.make_recipe("hakim", RECIPE, source=IPHONE)
    again = hub.restore_recipe_version("hakim", made.id, 1, source=IPHONE)
    assert (again.version, again.recipe) == (2, RECIPE)


def test_restoring_moves_the_last_change_time(hub: Hub, clock: Clock) -> None:
    made = hub.make_recipe("hakim", RECIPE, source=IPHONE)
    clock.minutes_later(1)
    hub.change_recipe("hakim", made.id, _with(grind=55), source=IPHONE)
    clock.minutes_later(2)
    restored = hub.restore_recipe_version("hakim", made.id, 1, source=IPHONE)
    assert _utc(restored.made_at) == START
    assert _utc(restored.changed_at) == START + timedelta(minutes=2)


def test_a_version_outside_todays_limits_is_refused_and_nothing_changes(
    hub: Hub, engine: Engine
) -> None:
    # A version saved when the limits were wider (#7 may change them): its grind
    # is now outside them.
    made = hub.make_recipe("hakim", RECIPE, source=IPHONE)
    hub.change_recipe("hakim", made.id, _with(grind=58), source=IPHONE)
    with Session(engine) as session, session.begin():
        row = session.scalar(
            select(MadeRecipeVersionRow).where(
                MadeRecipeVersionRow.recipe_id == made.id, MadeRecipeVersionRow.number == 1
            )
        )
        assert row is not None
        session.execute(
            update(MadeRecipeVersionRow)
            .where(MadeRecipeVersionRow.id == row.id)
            .values(recipe={**row.recipe, "grind": 81})
        )

    with pytest.raises(RecipeRefusedError) as refused:
        hub.restore_recipe_version("hakim", made.id, 1, source=IPHONE)

    assert refused.value.checkpoint is CheckPoint.SAVE
    assert [found.field for found in refused.value.fields] == ["grind"]
    assert hub.made_recipe("hakim", made.id).version == 2
    assert hub.made_recipe("hakim", made.id).recipe.grind == 58
    assert [v.number for v in hub.recipe_versions("hakim", made.id)] == [2, 1]


# --- Whose versions ---------------------------------------------------------------


def test_no_other_profile_reads_or_restores_the_versions(hub: Hub) -> None:
    made = hub.make_recipe("hakim", RECIPE, source=IPHONE)
    with pytest.raises(MadeRecipeNotFoundError):
        hub.recipe_versions("brother", made.id)
    with pytest.raises(MadeRecipeNotFoundError):
        hub.recipe_version("brother", made.id, 1)
    with pytest.raises(MadeRecipeNotFoundError):
        hub.restore_recipe_version("brother", made.id, 1, source=IPHONE)
    assert hub.made_recipe("hakim", made.id).version == 1


def test_the_guest_has_no_versions(hub: Hub) -> None:
    with pytest.raises(ProfileKeepsNothingError):
        hub.recipe_versions("guest", 1)
    with pytest.raises(ProfileKeepsNothingError):
        hub.restore_recipe_version("guest", 1, 1, source=PI)


def test_a_version_the_recipe_doesnt_have_is_not_found(hub: Hub) -> None:
    made = hub.make_recipe("hakim", RECIPE, source=IPHONE)
    with pytest.raises(MadeRecipeVersionNotFoundError) as missing:
        hub.recipe_version("hakim", made.id, 2)
    assert missing.value.code is ErrorCode.RECIPE_VERSION_NOT_FOUND
    with pytest.raises(MadeRecipeVersionNotFoundError):
        hub.restore_recipe_version("hakim", made.id, 2, source=IPHONE)
    assert hub.made_recipe("hakim", made.id).version == 1


# --- The activity log --------------------------------------------------------------


def test_each_restore_writes_one_log_entry(hub: Hub) -> None:
    made = hub.make_recipe("hakim", RECIPE, source=IPHONE)
    hub.change_recipe("hakim", made.id, _with(grind=55), source=IPHONE)
    with pytest.raises(MadeRecipeVersionNotFoundError):
        hub.restore_recipe_version("hakim", made.id, 7, source=IPHONE)
    hub.restore_recipe_version("hakim", made.id, 1, source=IPHONE)
    done, missing = hub.activity(profile="hakim", limit=2)
    assert (done.action, done.outcome, done.detail) == (
        ActivityAction.RECIPE_VERSION_RESTORED,
        "done",
        f"#{made.id} Morning omni, version 1 as version 3",
    )
    assert (missing.action, missing.outcome, missing.detail) == (
        ActivityAction.RECIPE_VERSION_RESTORED,
        "recipe_version_not_found",
        f"#{made.id} version 7",
    )
    assert done.source.surface is Surface.IPHONE


# --- The API ------------------------------------------------------------------------


def test_the_iphone_sees_the_history_and_restores_the_first(client: TestClient) -> None:
    hakims = MADE.format(profile="hakim")
    made = client.post(hakims, json=_body(RECIPE)).json()
    one = f"{hakims}/{made['id']}"
    for grind in (58, 56, 54):
        assert client.put(one, json=_body(_with(grind=grind))).status_code == 200

    restored = client.post(f"{one}/versions/1/restore")
    assert restored.status_code == 200
    assert restored.json()["version"] == 5
    assert restored.json()["settings"]["grind"] == 60
    assert client.get(one).json()["version"] == 5

    history = client.get(f"{one}/versions").json()["versions"]
    assert [v["number"] for v in history] == [5, 4, 3, 2, 1]
    assert history[0]["restored_from"] == 1
    assert {(v["saved_by"], v["surface"]) for v in history} == {("hakim", "iphone")}
    assert client.get(f"{one}/versions/2").json()["settings"]["grind"] == 58


def test_a_restore_carries_the_surface_header(hub: Hub) -> None:
    made = hub.make_recipe("hakim", RECIPE, source=IPHONE)
    with TestClient(create_app(hub, run_background=False)) as plain:
        url = f"{MADE.format(profile='hakim')}/{made.id}/versions/1/restore"
        answer = plain.post(url)
    assert answer.status_code == 422
    assert hub.made_recipe("hakim", made.id).version == 1


def _body(recipe: Recipe) -> dict[str, Any]:
    return {
        "name": recipe.name,
        "dripper": str(recipe.dripper),
        "dose_g": recipe.dose_g,
        "ratio": recipe.ratio,
        "grind": recipe.grind,
        "grinder_speed_rpm": recipe.grinder_speed_rpm,
        "pours": [
            {
                "water_ml": pour.water_ml,
                "temperature": pour.temperature,
                "pattern": str(pour.pattern),
                "flow_ml_s": pour.flow_ml_s,
            }
            for pour in recipe.pours
        ],
        "bypass": None,
    }


# --- Migration 0026 ---------------------------------------------------------------


def test_migration_0026_gives_each_recipe_already_made_its_version_1(engine: Engine) -> None:
    config = alembic_config(engine)
    command.upgrade(config, "0020")
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO made_recipes (profile, name, recipe, made_at, changed_at) "
                "VALUES ('hakim', 'Old one', '{\"name\": \"Old one\"}', "
                "'2026-12-26 07:00:00', '2026-12-26 08:00:00')"
            )
        )
    command.upgrade(config, "0026")
    assert current_revision(engine) == "0026"
    with engine.connect() as connection:
        version = connection.execute(text("SELECT version FROM made_recipes")).scalar_one()
        rows = connection.execute(
            text(
                "SELECT number, name, saved_by, surface, restored_from, saved_at "
                "FROM made_recipe_versions"
            )
        ).all()
    assert version == 1
    assert [tuple(row) for row in rows] == [
        (1, "Old one", "hakim", None, None, "2026-12-26 08:00:00")
    ]

    command.downgrade(config, "0020")
    assert "made_recipe_versions" not in inspect(engine).get_table_names()
    assert "version" not in {c["name"] for c in inspect(engine).get_columns("made_recipes")}
    command.upgrade(config, "head")
    assert "made_recipe_versions" in inspect(engine).get_table_names()
