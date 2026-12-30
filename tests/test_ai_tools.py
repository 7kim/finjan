"""The AI tools (#70), on the simulated xBloom Studio. Nothing here reaches an AI."""

import asyncio
import json
from collections.abc import Callable
from typing import Any

import pytest
from pydantic import TypeAdapter
from sqlalchemy import Engine

from finjan.core.activity import DONE, ActivityEntry, ActivitySource, AiName, Surface
from finjan.core.ai.tools import TOOLS, ToolCaller, run_tool
from finjan.core.beans import BagDraft, BeanBagInvalidError
from finjan.core.errors import (
    BrewNotStartedError,
    CoreError,
    ErrorCode,
    InvalidActivitySourceError,
    ProfileKeepsNothingError,
    ReadyCheckNeedsAPersonError,
    ToolInputInvalidError,
)
from finjan.core.profiles import BROTHER, GUEST, HAKIM
from finjan.core.ready import ReadyAnswer, SaidBy
from finjan.core.recipes import Recipe
from finjan.core.recipes.check import RecipeRefusedError
from tests.fake_hub import PI, READY, SeededHub, seeded_hub
from tests.test_cup_ratings import a_brew

GAHWAJI = ActivitySource(Surface.GAHWAJI, AiName.GEMINI)
CODEX = ActivitySource(Surface.MCP, AiName.CODEX)
BAG = {"name": "Ethiopia Guji", "weight_g": 250, "roast_date": "2026-12-01"}


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    return seeded_hub(engine)


def caller(
    source: ActivitySource = GAHWAJI,
    *,
    profile: str = HAKIM,
    key: str = "one",
    ready: ReadyAnswer | None = READY,
) -> ToolCaller:
    return ToolCaller(profile, source, key, ready, confirmed=True)


def use(seeded: SeededHub, name: str, given: dict[str, Any], who: ToolCaller) -> dict[str, Any]:
    return asyncio.run(run_tool(seeded.hub, who, name, given))


def recipe(seeded: SeededHub, **changed: Any) -> dict[str, Any]:  # noqa: ANN401
    """The brewable recipe as an AI would send it."""
    saved = seeded.hub.recipe("r-1").recipe
    return {**TypeAdapter(Recipe).dump_python(saved, mode="json"), **changed}


def newest(seeded: SeededHub) -> ActivityEntry:
    return seeded.hub.activity(limit=1)[0]


BUTTONS: dict[str, tuple[Callable[[SeededHub], Any], Callable[[SeededHub], dict[str, Any]]]] = {
    "brew": (
        lambda s: asyncio.run(s.hub.start_brew("r-1", "button", source=PI, ready=READY)),
        lambda _: {"recipe_id": "r-1"},
    ),
    "save_recipe": (
        lambda s: s.hub.make_recipe(HAKIM, s.hub.recipe("r-1").recipe, source=PI),
        lambda s: {"recipe": recipe(s)},
    ),
    "adjust_recipe": (
        lambda s: s.hub.make_recipe(HAKIM, s.hub.recipe("r-1").recipe, source=PI),
        lambda _: {"recipe_id": "r-1", "complaint": "sour", "setting": "grind", "step": 3},
    ),
    "add_beans": (
        lambda s: s.hub.add_bean_bag(BagDraft("Ethiopia Guji", 250), source=PI),
        lambda _: {"bag": BAG},
    ),
    "remember_taste": (
        lambda s: s.hub.add_taste_note(HAKIM, "Likes light coffee", source=PI),
        lambda _: {"note": "Likes light coffee"},
    ),
}


def test_every_tool_that_changes_something_is_checked_against_its_button() -> None:
    assert {name for name, tool in TOOLS.items() if tool.changes} == set(BUTTONS)


@pytest.mark.parametrize("source", [GAHWAJI, CODEX], ids=["gahwaji", "codex"])
@pytest.mark.parametrize("name", BUTTONS)
def test_a_tool_does_what_its_button_does_and_logs_the_ai(
    engine: Engine, name: str, source: ActivitySource
) -> None:
    press, given = BUTTONS[name]
    seeded = seeded_hub(engine)
    if name != "brew":  # one machine brews one cup at a time
        press(seeded)
        button = newest(seeded)
        before = len(seeded.hub.activity())
    else:
        button, before = None, len(seeded.hub.activity())
    use(seeded, name, given(seeded), caller(source))
    entry = newest(seeded)
    assert len(seeded.hub.activity()) == before + 1
    assert (entry.source, entry.profile, entry.outcome) == (source, HAKIM, DONE)
    if button is None:
        assert (str(entry.action), entry.recipe_id) == ("brew_requested", "r-1")
        assert entry.brew_id is not None
    else:
        assert entry.action == button.action


def test_a_repeated_brew_call_brews_once(seeded: SeededHub) -> None:
    async def twice() -> tuple[dict[str, Any], dict[str, Any]]:
        first = await run_tool(seeded.hub, caller(), "brew", {"recipe_id": "r-1"})
        return first, await run_tool(seeded.hub, caller(), "brew", {"recipe_id": "r-1"})

    first, second = asyncio.run(twice())
    assert first["request_id"] == second["request_id"]
    assert len(seeded.hub.brews()) == 1


def test_a_brew_needs_the_persons_own_ready_check(seeded: SeededHub) -> None:
    with pytest.raises(BrewNotStartedError) as unsaid:
        use(seeded, "brew", {"recipe_id": "r-1"}, caller(ready=None))
    assert unsaid.value.code == ErrorCode.NOT_READY
    for answer in (
        ReadyAnswer(SaidBy.PERSON, override=True),
        ReadyAnswer(SaidBy.AI, READY.in_place),
    ):
        with pytest.raises(ReadyCheckNeedsAPersonError):
            use(seeded, "brew", {"recipe_id": "r-1"}, caller(key="two", ready=answer))
    assert newest(seeded).source == GAHWAJI
    assert newest(seeded).outcome == ErrorCode.READY_CHECK_NEEDS_A_PERSON


def test_the_ai_cant_fill_in_who_it_is_or_what_is_ready(seeded: SeededHub) -> None:
    before = seeded.hub.activity()
    for extra in ("profile", "ready", "source", "key", "override"):
        with pytest.raises(ToolInputInvalidError):
            use(seeded, "brew", {"recipe_id": "r-1", extra: "brother"}, caller())
        assert extra not in json.dumps(TOOLS["brew"].schema["properties"])
    assert seeded.hub.activity() == before


def test_the_limits_and_the_buttons_checks_still_hold(seeded: SeededHub) -> None:
    refused: list[tuple[str, dict[str, Any], type[CoreError]]] = [
        ("save_recipe", {"recipe": recipe(seeded, dose_g=90)}, RecipeRefusedError),
        ("save_recipe", {"recipe": recipe(seeded, name=" ")}, ToolInputInvalidError),
        ("save_recipe", {"recipe": recipe(seeded, dose_g=float("nan"))}, ToolInputInvalidError),
        ("save_recipe", {"recipe": recipe(seeded, grind=12.5)}, ToolInputInvalidError),
        ("save_recipe", {"recipe": recipe(seeded, strength=9)}, ToolInputInvalidError),
        ("add_beans", {"bag": {**BAG, "weight_g": -1}}, BeanBagInvalidError),
        ("brew", {"recipe_id": "r-1", "dose_g": 15}, ToolInputInvalidError),
        ("brew", {}, ToolInputInvalidError),
        ("open_the_door", {}, ToolInputInvalidError),
    ]
    for name, given, error in refused:
        with pytest.raises(error):
            use(seeded, name, given, caller())
    assert seeded.hub.made_recipes(HAKIM) == []
    assert seeded.hub.bean_stock().bags == ()


def test_a_made_recipe_can_be_changed_only_by_its_maker(seeded: SeededHub) -> None:
    made = use(seeded, "save_recipe", {"recipe": recipe(seeded)}, caller())
    change = {"recipe": recipe(seeded, name="Softer"), "made_id": made["made_id"]}
    assert use(seeded, "save_recipe", change, caller()) == {**made, "name": "Softer", "version": 2}
    with pytest.raises(CoreError) as other:
        use(seeded, "save_recipe", change, caller(profile=BROTHER))
    assert other.value.code == ErrorCode.RECIPE_NOT_FOUND


def test_reads_give_one_persons_data_and_log_nothing(seeded: SeededHub, engine: Engine) -> None:
    a_brew(engine, HAKIM)
    use(seeded, "add_beans", {"bag": BAG}, caller())
    before = seeded.hub.activity()

    def read(name: str, profile: str) -> dict[str, Any]:
        found = use(seeded, name, {}, caller(profile=profile))
        json.dumps(found)  # plain JSON values
        return found

    assert "r-1" in [found["id"] for found in read("read_recipes", HAKIM)["recipes"]]
    assert read("read_recipes", BROTHER)["recipes"] == []
    assert len(read("read_history", HAKIM)["newest_brews"]) == 1
    assert read("read_history", BROTHER)["newest_brews"] == []
    assert read("read_beans", BROTHER)["shared_bean_bags"][0]["name"] == "Ethiopia Guji"
    entry = read("read_log", HAKIM)["entries"][0]
    assert (entry["action"], entry["from"], entry["ai"]) == ("bean_bag_added", "gahwaji", "gemini")
    assert read("read_log", BROTHER)["entries"] == []
    assert seeded.hub.activity() == before


def test_a_caller_names_its_ai_and_is_never_the_guest() -> None:
    with pytest.raises(InvalidActivitySourceError):
        caller(PI)
    with pytest.raises(ProfileKeepsNothingError):
        caller(profile=GUEST)


def test_each_schema_is_typed_closed_and_explains_itself() -> None:
    for name, tool in TOOLS.items():
        assert tool.name == name
        assert tool.description
        schema = tool.schema
        for part in (schema, *schema.get("$defs", {}).values()):
            if part["type"] == "object":
                assert part["additionalProperties"] is False, name
    brew = TOOLS["brew"].schema["properties"]
    assert "read_recipes" in brew["recipe_id"]["description"]
    pour = TOOLS["save_recipe"].schema["$defs"]["Pour"]["properties"]
    assert pour["water_ml"]["type"] == "number"
