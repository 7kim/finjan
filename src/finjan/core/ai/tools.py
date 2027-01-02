"""What an AI can do through Finjan (#70, FR-38): one set of tools for the chat, voice and MCP.

Each tool calls the :class:`~finjan.core.hub.Hub` action its button calls, so the limits, the
ready check, the queue and the activity log work the same. Nothing here touches the database
or the machine itself.

What the AI fills in is only a tool's input. Whose data it is, which AI asked and the person's
ready check answer come from the surface, in :class:`ToolCaller`, so an AI can't give them.
"""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, replace
from itertools import count
from typing import Annotated, Any, ClassVar

from pydantic import ConfigDict, Field, TypeAdapter, ValidationError

from finjan.core.activity import ActivitySource, Surface
from finjan.core.ai.chat import told
from finjan.core.beans import BagDraft
from finjan.core.errors import (
    ConfirmNeededError,
    FieldProblem,
    InvalidActivitySourceError,
    ProfileKeepsNothingError,
    ToolInputInvalidError,
)
from finjan.core.hub import Hub
from finjan.core.made_recipes import XBloomState
from finjan.core.profiles import GUEST
from finjan.core.ready import ReadyAnswer
from finjan.core.recipes import Recipe
from finjan.core.recipes.coach import Adjustment, Complaint, Setting, coach
from finjan.core.recipes.scale import OneTimeChange

MAX_NAME = 200
"""The longest recipe name the iPhone's editor takes too."""


@dataclass(frozen=True)
class ToolCaller:
    """Who a tool acts for, filled in by the surface and never by the AI."""

    profile: str
    source: ActivitySource
    """The surface and the AI, for the activity log."""
    key: str
    """The idempotency key of this one action, so a repeated call never brews twice."""
    ready: ReadyAnswer | None = None
    """What the person themselves said is in place. With none, a brew doesn't start."""
    confirmed: bool = False
    """The person confirmed exactly this action (#71). Without it, nothing changes."""

    def __post_init__(self) -> None:
        # A command the Pi answers itself has no AI (#90), and only its person's Confirm runs it.
        own = self.confirmed and self.source.surface is Surface.IPHONE
        if self.source.ai is None and not own:
            raise InvalidActivitySourceError("Say which AI is using the tool.")
        if self.profile == GUEST:
            raise ProfileKeepsNothingError("Guest")


class _Input:
    """Pydantic reads these for the tools' inputs and every core type inside them."""

    __pydantic_config__: ClassVar[ConfigDict] = ConfigDict(
        extra="forbid", allow_inf_nan=False, use_attribute_docstrings=True
    )


@dataclass(frozen=True)
class NoInput(_Input):
    """Nothing to fill in."""


@dataclass(frozen=True)
class BrewInput(_Input):
    recipe_id: str
    """The ``id`` of one of the person's ``recipes``, from ``read_recipes``."""
    dose_g: Annotated[float, Field(gt=0, le=100)] | None = None
    """Another dose in grams for this one cup. Give it with ``ratio``, or neither."""
    ratio: Annotated[float, Field(gt=0, le=100)] | None = None
    """Another N in 1:N for this one cup. Give it with ``dose_g``, or neither."""


@dataclass(frozen=True)
class SaveRecipeInput(_Input):
    recipe: Recipe
    made_id: int | None = None
    """The ``made_id`` of a recipe the person made in Finjan, to change it. Leave it out to
    make a new one."""
    then_brew: bool = False
    """True only when the person asked to save it and brew it. Finjan then saves it, writes it
    to their xBloom account, asks the ready check and brews one cup, in that order."""


@dataclass(frozen=True)
class AdjustRecipeInput(_Input):
    complaint: Complaint
    """What was wrong with the cup. Thin, sharp or salty is sour; dry, harsh or burnt is
    bitter; watery is weak; heavy or too intense is strong."""
    setting: Setting
    """The one setting to change. Finjan knows which way to move it."""
    step: Annotated[float, Field(gt=0, le=8)]
    """How far, always above 0. A small step is 3 on the grind, 2 degrees, or 1 on the N of
    the ratio 1:N. At most 8, 4 and 2."""
    recipe_id: str | None = None
    """The ``id`` of one of the person's ``recipes``. Give this or ``made_id``, not both."""
    made_id: int | None = None
    """The ``made_id`` of a recipe the person made in Finjan."""


@dataclass(frozen=True)
class AddBeansInput(_Input):
    bag: BagDraft


@dataclass(frozen=True)
class RememberTasteInput(_Input):
    note: str
    """One short fact about how this person likes their coffee, in their own language, such as
    "Likes light, fruity coffee". Only taste: nothing about health, names or anyone else."""


Result = dict[str, Any]


@dataclass(frozen=True)
class Tool[T]:
    """One thing an AI can do."""

    name: str
    description: str
    input: type[T]
    run: Callable[[Hub, ToolCaller, T], Awaitable[Result]]
    changes: bool = False
    """True when it brews or saves something, so a person has to confirm it first (#71)."""

    @property
    def schema(self) -> dict[str, Any]:
        """The input's JSON Schema."""
        return TypeAdapter(self.input).json_schema()


async def _read_recipes(hub: Hub, caller: ToolCaller, _: NoInput) -> Result:
    return _part(hub, caller, "recipes", "recipes_made_in_finjan")


async def _read_history(hub: Hub, caller: ToolCaller, _: NoInput) -> Result:
    return _part(hub, caller, "newest_brews", "totals")


async def _read_beans(hub: Hub, caller: ToolCaller, _: NoInput) -> Result:
    return _part(hub, caller, "shared_bean_bags", "shared_waters", "shared_tank")


def _part(hub: Hub, caller: ToolCaller, *names: str) -> Result:
    data = told(hub.chat_facts(caller.profile))
    return {name: data[name] for name in ("now", *names)}


async def _suggest_brew(hub: Hub, caller: ToolCaller, _: NoInput) -> Result:
    data = told(hub.chat_facts(caller.profile))
    return {name: data[name] for name in ("now", "picks_now", "no_picks_because") if name in data}


async def _read_log(hub: Hub, caller: ToolCaller, _: NoInput) -> Result:
    return {
        "entries": [
            {
                "at": entry.at.isoformat(timespec="seconds"),
                "action": str(entry.action),
                "from": str(entry.source.surface),
                "ai": None if entry.source.ai is None else str(entry.source.ai),
                "outcome": entry.outcome,
                "detail": entry.detail,
            }
            for entry in hub.activity(profile=caller.profile)
        ]
    }


def one_time_change(given: BrewInput) -> OneTimeChange | None:
    """Another dose and ratio for this one cup, or None to brew the recipe as saved."""
    if given.dose_g is None or given.ratio is None:
        return None
    return OneTimeChange(given.dose_g, given.ratio)


async def _brew(hub: Hub, caller: ToolCaller, given: BrewInput) -> Result:
    started = await hub.start_brew(
        given.recipe_id,
        caller.key,
        caller.profile,
        source=caller.source,
        ready=caller.ready,
        change=one_time_change(given),
        confirmed=caller.confirmed,
    )
    brew = started.view.brew
    return {
        "request_id": started.view.request.request_id,
        "status": str(started.view.request.status),
        "brew_id": None if brew is None else brew.id,
    }


async def _save_recipe(hub: Hub, caller: ToolCaller, given: SaveRecipeInput) -> Result:
    made = (
        hub.make_recipe(caller.profile, given.recipe, source=caller.source)
        if given.made_id is None
        else hub.change_recipe(caller.profile, given.made_id, given.recipe, source=caller.source)
    )
    return {"made_id": made.id, "name": made.recipe.name, "version": made.version}


def coached(hub: Hub, profile: str, given: AdjustRecipeInput) -> tuple[SaveRecipeInput, Adjustment]:
    """The save that makes the coach's one change (#92).

    A recipe made in Finjan gets a new version. One that is only in the person's xBloom
    account stays as it is, and the change is saved as a new recipe beside it.
    """
    made = hub.made_recipes(profile)
    local = {one.account_recipe_id: one.recipe for one in hub.profile_recipes(profile).recipes}
    for one in made:
        if given.made_id == one.id or (
            given.recipe_id is not None and given.recipe_id == one.xbloom.account_recipe_id
        ):
            # What was brewed: the xBloom app may have changed its copy since (decision 0041).
            brewed = one.recipe
            if one.xbloom.state is XBloomState.WRITTEN:
                brewed = local.get(one.xbloom.account_recipe_id or "", brewed)
            recipe, change = coach(brewed, given.complaint, given.setting, given.step)
            return SaveRecipeInput(recipe, made_id=one.id), change
    saved = local.get(given.recipe_id or "")
    if saved is None:
        raise ToolInputInvalidError([FieldProblem("recipe_id", "the person has no such recipe")])
    recipe, change = coach(saved, given.complaint, given.setting, given.step)
    taken = {one.recipe.name for one in made} | {one.name for one in local.values()}
    names = (f"{saved.name[: MAX_NAME - 4]} {number}" for number in count(2))
    return SaveRecipeInput(replace(recipe, name=next(n for n in names if n not in taken))), change


async def _adjust_recipe(hub: Hub, caller: ToolCaller, given: AdjustRecipeInput) -> Result:
    return await _save_recipe(hub, caller, coached(hub, caller.profile, given)[0])


async def _add_beans(hub: Hub, caller: ToolCaller, given: AddBeansInput) -> Result:
    bag = hub.add_bean_bag(given.bag, caller.profile, source=caller.source)
    return {"bag_id": bag.id, "name": bag.name, "in_use": bag.in_use}


async def _remember_taste(hub: Hub, caller: ToolCaller, given: RememberTasteInput) -> Result:
    saved = hub.add_taste_note(caller.profile, given.note, source=caller.source)
    return {"note_id": saved.id, "note": saved.note}


_ALL: tuple[Tool[Any], ...] = (
    Tool(
        "read_recipes",
        "Read the person's own recipes with their settings, ratings and how often each was "
        "brewed. The usual is marked.",
        NoInput,
        _read_recipes,
    ),
    Tool(
        "read_history",
        "Read the person's own newest brews, and their totals for a week, a month, three "
        "months and the last full week by recipe and by bean.",
        NoInput,
        _read_history,
    ),
    Tool(
        "read_beans",
        "Read the household's shared bean bags and waters, and an estimate of the water left in "
        "the tank.",
        NoInput,
        _read_beans,
    ),
    Tool(
        "suggest_brew",
        "Get one to three of the person's own recipes to brew now, best first, with why. Finjan "
        "picks them from their ratings, the beans in stock, the time of day and their caffeine "
        "cut-off.",
        NoInput,
        _suggest_brew,
    ),
    Tool(
        "read_log",
        "Read the person's own newest activity log entries: what was done, when, and from where.",
        NoInput,
        _read_log,
    ),
    Tool(
        "brew",
        "Ask for a brew of one of the person's recipes. It waits its turn if another brew is "
        "running. It starts only when the person has said that the beans, filter, water and cup "
        "are in place. You can't say that for them.",
        BrewInput,
        _brew,
        changes=True,
    ),
    Tool(
        "save_recipe",
        "Save a new recipe for the person, or change one they made in Finjan. The hub refuses "
        "one outside the machine's limits and says which setting failed.",
        SaveRecipeInput,
        _save_recipe,
        changes=True,
    ),
    Tool(
        "adjust_recipe",
        "Fix how one of the person's recipes tastes, by one small change to its grind, "
        "temperature or ratio. Use it for a complaint such as too sour. A recipe made in "
        "Finjan gets a new version; any other is saved as a new recipe.",
        AdjustRecipeInput,
        _adjust_recipe,
        changes=True,
    ),
    Tool(
        "add_beans",
        "Add a new bag of beans to the household's shared stock.",
        AddBeansInput,
        _add_beans,
        changes=True,
    ),
    Tool(
        "remember_taste",
        "Remember one lasting thing about this person's own taste in coffee, for their later "
        "chats. Only they can see it or delete it.",
        RememberTasteInput,
        _remember_taste,
        changes=True,
    ),
)

TOOLS: Mapping[str, Tool[Any]] = {tool.name: tool for tool in _ALL}
"""Every tool, by name. The schedule joins them with #65."""


def check_input(name: str, given: Mapping[str, Any]) -> tuple[Tool[Any], Any]:
    """The tool and its typed input. Raises :class:`ToolInputInvalidError`."""
    tool = TOOLS.get(name)
    if tool is None:
        raise ToolInputInvalidError([FieldProblem("tool", "Finjan has no tool with that name")])
    try:
        checked = TypeAdapter(tool.input).validate_python(dict(given))
    except ValidationError as error:
        raise ToolInputInvalidError(
            [
                FieldProblem(".".join(map(str, found["loc"])) or name, found["msg"])
                for found in error.errors(include_url=False, include_input=False)
            ]
        ) from None
    if isinstance(checked, BrewInput) and (checked.dose_g is None) != (checked.ratio is None):
        raise ToolInputInvalidError([FieldProblem("ratio", "give dose_g and ratio, or neither")])
    if isinstance(checked, AdjustRecipeInput) and (checked.recipe_id is None) == (
        checked.made_id is None
    ):
        raise ToolInputInvalidError([FieldProblem("recipe_id", "give recipe_id or made_id")])
    if isinstance(checked, SaveRecipeInput) and not (
        1 <= len(checked.recipe.name.strip()) <= MAX_NAME
    ):
        raise ToolInputInvalidError(
            [FieldProblem("recipe.name", f"must be 1 to {MAX_NAME} characters")]
        )
    return tool, checked


async def run_tool(hub: Hub, caller: ToolCaller, name: str, given: Mapping[str, Any]) -> Result:
    """Check an AI's input and run the tool. The hub logs what it changes, with the AI.

    Raises:
        ToolInputInvalidError: There is no such tool, or its input doesn't fit. Nothing ran.
        ConfirmNeededError: It changes something, and no person confirmed it. Nothing ran.
        And everything the tool's hub action raises, as for its button.
    """
    tool, checked = check_input(name, given)
    if tool.changes and not caller.confirmed:
        raise ConfirmNeededError
    result: Result = await tool.run(hub, caller, checked)
    return result
