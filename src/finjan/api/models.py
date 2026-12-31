"""The typed models of every request and response in API v1 (NFR-25).

These are the API's own shapes, built from core's results. Each model
forbids extra fields, so the OpenAPI document says exactly what a response
holds and the contract tests catch anything more.
"""

import math
from datetime import UTC, date, datetime
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, SecretStr, field_validator

from finjan.core.about import HubInfo
from finjan.core.activity import ActivityAction, AiName, Surface
from finjan.core.activity import ActivityEntry as CoreActivityEntry
from finjan.core.ai import AiConnection as CoreAiConnection
from finjan.core.ai import AiMessage, ConnectableAi
from finjan.core.ai.gahwaji import Card as CoreCard
from finjan.core.ai.gahwaji import ChatReply, Confirmed
from finjan.core.backup import (
    BackupErrorCode,
    BackupRun,
    BackupStatus,
    BackupTrigger,
    RestoreErrorCode,
    RestoreRun,
    RestoreStatus,
    RestoreTrigger,
    TableCount,
)
from finjan.core.beans import BagDraft, RestStatus, Roast
from finjan.core.beans import BeanBag as CoreBeanBag
from finjan.core.beans import BeanStock as CoreBeanStock
from finjan.core.blind_test import BlindResult as CoreBlindResult
from finjan.core.blind_test import BlindTest as CoreBlindTest
from finjan.core.brewing import LOW_WATER_LEFT_ML, BrewFailure, BrewRecord, BrewStatus, StopReason
from finjan.core.brewing.live import LivePhase, LiveStatus
from finjan.core.brewing.queue import RequestStatus
from finjan.core.brewing.trace import BrewGraph as CoreBrewGraph
from finjan.core.brewing.trace import GraphPoint as CoreGraphPoint
from finjan.core.care import CareState, CareStatus, CareTask, CountUnit, IntervalUnit
from finjan.core.decaf import DAY_STARTS
from finjan.core.decaf import DecafAdvice as CoreDecafAdvice
from finjan.core.dial_in import CUPS
from finjan.core.dial_in import DialIn as CoreDialIn
from finjan.core.errors import ErrorCode
from finjan.core.first_recipe import FirstRecipe as CoreFirstRecipe
from finjan.core.hub import BrewRequestView, QueueView
from finjan.core.hub import OneTimeRecipe as CoreOneTimeRecipe
from finjan.core.hub import QueuePerson as CoreQueuePerson
from finjan.core.hub import SetupProfile as CoreSetupProfile
from finjan.core.idle import BeansLeft as CoreBeansLeft
from finjan.core.idle import IdleScreen as CoreIdleScreen
from finjan.core.idle import NextBrew as CoreNextBrew
from finjan.core.insights import CupGroup as CoreCupGroup
from finjan.core.insights import InsightPeriod
from finjan.core.insights import Insights as CoreInsights
from finjan.core.machine import LinkState, MachineStatus, firmware_warning
from finjan.core.made_recipes import MadeRecipe as CoreMadeRecipe
from finjan.core.made_recipes import MadeRecipeVersion as CoreMadeRecipeVersion
from finjan.core.made_recipes import XBloomCopy as CoreXBloomCopy
from finjan.core.made_recipes import XBloomState
from finjan.core.phones import CODE_DIGITS
from finjan.core.phones import Phone as CorePhone
from finjan.core.phones import SignInCode as CoreSignInCode
from finjan.core.picks import NoPicks, PickReason
from finjan.core.picks import Picks as CorePicks
from finjan.core.profiles import Language, ProfileRole
from finjan.core.profiles import Profile as CoreProfile
from finjan.core.ratings import HIGHEST_SCORE, LOWEST_SCORE
from finjan.core.ratings import Cup as CoreCup
from finjan.core.ratings import CupRating as CoreCupRating
from finjan.core.ratings import CupTaste as CoreCupTaste
from finjan.core.ready import ReadyAnswer as CoreReadyAnswer
from finjan.core.ready import ReadyItem, SaidBy
from finjan.core.recipes import (
    Bypass,
    DripperType,
    Pour,
    PourPattern,
    Recipe,
    SpecialTemperature,
    Temperature,
)
from finjan.core.recipes import OneTimeChange as CoreOneTimeChange
from finjan.core.recipes import Recipe as CoreRecipe
from finjan.core.recipes.sort import NO_STATS, RecipeSort, RecipeStats
from finjan.core.rinse import RinseMl
from finjan.core.screensaver import ScreensaverMode
from finjan.core.sent_recipe import SentRecipe as CoreSentRecipe
from finjan.core.shared_recipes import SharedRecipePreview as CoreSharedPreview
from finjan.core.supplies import MAX_SUPPLY, Supply, SupplyStatus
from finjan.core.sync import LocalRecipe, SyncResult, SyncRun, SyncTrigger
from finjan.core.sync.local import recipe_from_json
from finjan.core.tank import TANK_ML, Tank
from finjan.core.taste import TasteNote as CoreTasteNote
from finjan.core.waters import Water as CoreWater


class ApiModel(BaseModel):
    """Base for every API model: no extra fields, and read-only once made."""

    model_config = ConfigDict(extra="forbid", frozen=True)


def _number(value: float) -> float | None:
    """A finite number as it is; `None` for a value the account gave that isn't one."""
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return value


def _temperature(value: Temperature) -> float | str | None:
    if isinstance(value, str):
        return str(value)
    return _number(value)


def _utc(value: datetime) -> datetime:
    # The database stores UTC; SQLite gives it back without the zone.
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


_UNREADABLE = "`null` when the xBloom account's value couldn't be read."

# --- Health and machine -----------------------------------------------------


class Health(ApiModel):
    """The hub is up and answering."""

    status: Literal["ok"] = Field(description="Always `ok` when the hub answers.")
    hub_version: str = Field(description="The hub's version.", examples=["0.1.0"])
    xbloom_py_version: str = Field(
        description="The pinned xbloom-py version the hub runs on.", examples=["0.8.0"]
    )

    @classmethod
    def from_core(cls, info: HubInfo) -> Self:
        return cls(
            status="ok",
            hub_version=info.hub_version,
            xbloom_py_version=info.xbloom_py_version,
        )


class MachineState(ApiModel):
    """The machine as the hub sees it now. Asking never connects to the machine."""

    connected: bool = Field(description="True while the hub holds the machine's Bluetooth link.")
    link: LinkState | None = Field(
        description="Where the Bluetooth link stands. `held_elsewhere`, `not_found` and "
        "`failed` say how the last connect failed. `null` when the hub has no machine."
    )
    firmware: str | None = Field(
        description="The firmware version read on the last connect; `null` before the first.",
        examples=["V12.0D.500"],
    )
    firmware_warning: str | None = Field(
        description="A plain warning when the firmware isn't V12.0D.500, the version Finjan "
        "was tested on; `null` for that version and before the first connect (NFR-07)."
    )
    busy: bool = Field(description="True while a brew runs.")
    water_low: bool | None = Field(
        description="True when the tank's low-water switch read low on the machine's last "
        "report; `null` before the machine has said. A brew reads the switch again when it "
        "starts (NFR-23)."
    )
    water_left_when_low_ml: float = Field(
        description="About how much water is left in the tank once it reads low. A brew "
        "that needs more gets the `low_water_warning` first (NFR-23, #39).",
        examples=[LOW_WATER_LEFT_ML],
    )

    @classmethod
    def from_core(cls, status: MachineStatus) -> Self:
        return cls(
            connected=status.connected,
            link=status.link,
            firmware=status.firmware,
            firmware_warning=status.firmware_warning,
            busy=status.busy,
            water_low=status.water_low,
            water_left_when_low_ml=LOW_WATER_LEFT_ML,
        )


# --- Recipes ----------------------------------------------------------------

TemperatureValue = float | SpecialTemperature | str | None


class RecipePour(ApiModel):
    """One pour of water."""

    water_ml: float | None = Field(description=f"Water in ml. {_UNREADABLE}")
    temperature: TemperatureValue = Field(
        description=(
            "Degrees Celsius, or `room temperature` or `boiling point`. "
            f"Any other text is a setting Finjan can't read. {_UNREADABLE}"
        )
    )
    pattern: PourPattern | str = Field(
        description="`center`, `spiral` or `ring`. Any other text is a pattern "
        "Finjan can't read, and the recipe isn't brewable."
    )
    flow_ml_s: float | None = Field(description=f"Flow rate in ml per second. {_UNREADABLE}")
    pause_s: float | None = Field(description=f"Pause after the pour, in seconds. {_UNREADABLE}")
    agitate_before: bool
    agitate_after: bool

    @classmethod
    def from_core(cls, pour: Pour) -> Self:
        return cls(
            water_ml=_number(pour.water_ml),
            temperature=_temperature(pour.temperature),
            pattern=str(pour.pattern),
            flow_ml_s=_number(pour.flow_ml_s),
            pause_s=_number(pour.pause_s),
            agitate_before=pour.agitate_before,
            agitate_after=pour.agitate_after,
        )


class RecipeBypass(ApiModel):
    """Water added straight to the cup, not through the coffee."""

    water_ml: float | None = Field(description=f"Water in ml. {_UNREADABLE}")
    temperature: TemperatureValue = Field(
        description=f"Degrees Celsius, or `room temperature` or `boiling point`. {_UNREADABLE}"
    )

    @classmethod
    def from_core(cls, bypass: Bypass) -> Self:
        return cls(water_ml=_number(bypass.water_ml), temperature=_temperature(bypass.temperature))


_ICE = "Grams of ice a person puts in the cup before the brew (#174); 0 for none."


class RecipeSettings(ApiModel):
    """A recipe's settings, as the hub keeps them."""

    dripper: DripperType | str = Field(
        description="`omni`, `other`, `xpod` or `tea`. Any other text is a cup type "
        "Finjan can't read, and the recipe isn't brewable."
    )
    dose_g: float | None = Field(description=f"Coffee or tea in grams. {_UNREADABLE}")
    ratio: float | None = Field(description=f"The N in 1:N, water to coffee. {_UNREADABLE}")
    grind: float | None = Field(
        description=f"Grind setting, 1 (finest) to 80, or 0 to skip the grinder. {_UNREADABLE}"
    )
    grinder_speed_rpm: float | None = Field(description=f"Grinder speed. {_UNREADABLE}")
    pours: list[RecipePour]
    bypass: RecipeBypass | None = Field(description="`null` when the recipe has no bypass.")
    ice_g: float = Field(description=_ICE)

    @classmethod
    def from_core(cls, recipe: Recipe) -> Self:
        return cls(
            dripper=str(recipe.dripper),
            dose_g=_number(recipe.dose_g),
            ratio=_number(recipe.ratio),
            grind=_number(recipe.grind),
            grinder_speed_rpm=_number(recipe.grinder_speed_rpm),
            pours=[RecipePour.from_core(pour) for pour in recipe.pours],
            bypass=None if recipe.bypass is None else RecipeBypass.from_core(recipe.bypass),
            ice_g=recipe.ice_g,
        )


class RecipeSummary(ApiModel):
    """One local recipe, without its settings."""

    id: str = Field(description="The recipe's id in the xBloom account.")
    name: str
    dripper: DripperType | str = Field(
        description="`omni`, `other`, `xpod` or `tea`, or a cup type Finjan can't read."
    )
    brewable: bool = Field(description="False when the recipe failed the limits check at sync.")
    not_brewable_reason: str | None = Field(
        description="Which settings failed the limits check, and why; `null` when brewable."
    )
    in_account: bool = Field(
        description="False once the recipe has left the xBloom account. The copy still brews."
    )
    water_ml: float | None = Field(
        description="All the water a brew of it takes from the tank, every pour and the "
        "bypass, in ml (NFR-23). `null` when the xBloom account's values couldn't be read."
    )
    ice_g: float = Field(description=_ICE)
    last_seen_at: datetime = Field(description="The last sync that found it in the account (UTC).")
    changed_at: datetime = Field(description="The last sync that changed the local copy (UTC).")

    @classmethod
    def from_core(cls, local: LocalRecipe) -> Self:
        return cls.model_validate(_summary_fields(local))


def _summary_fields(local: LocalRecipe) -> dict[str, object]:
    return {
        "id": local.account_recipe_id,
        "name": local.name,
        "dripper": str(local.recipe.dripper),
        "brewable": local.brewable,
        "not_brewable_reason": local.not_brewable_reason,
        "in_account": local.in_account,
        "water_ml": _water_ml(local),
        "ice_g": local.recipe.ice_g,
        "last_seen_at": _utc(local.last_seen_at),
        "changed_at": _utc(local.changed_at),
    }


def _water_ml(local: LocalRecipe) -> float | None:
    try:
        total = local.recipe.water_ml
    except TypeError:  # an account value that isn't a number
        return None
    return _number(total)


class ListedRecipe(RecipeSummary):
    """One recipe in a list, with what the list's profile has of its own about it (#46)."""

    favourite: bool = Field(description="True when this list's profile marked it a favourite.")
    brews: int = Field(
        description="How many of this profile's own brews of it started on the machine."
    )
    last_brewed_at: datetime | None = Field(
        description="When the newest of those brews started (UTC); `null` if never."
    )
    rating: float | None = Field(
        description="This profile's rating of it: the mean score, from 1 to 5 to one decimal "
        "place, of the cups of it this profile rated; `null` when it has rated none."
    )

    @classmethod
    def from_listed(cls, local: LocalRecipe, stats: RecipeStats = NO_STATS) -> Self:
        return cls.model_validate(
            {
                **_summary_fields(local),
                "favourite": stats.favourite,
                "brews": stats.brews,
                "last_brewed_at": None
                if stats.last_brewed_at is None
                else _utc(stats.last_brewed_at),
                "rating": stats.rating,
            }
        )


class RecipeDetail(RecipeSummary):
    """One local recipe with its settings."""

    settings: RecipeSettings

    @classmethod
    def from_core(cls, local: LocalRecipe) -> Self:
        fields = _summary_fields(local)
        fields["settings"] = RecipeSettings.from_core(local.recipe)
        return cls.model_validate(fields)


class SyncRunSummary(ApiModel):
    """One past run of the recipe sync."""

    trigger: SyncTrigger = Field(description="`timer` or `on demand`.")
    started_at: datetime = Field(description="UTC.")
    finished_at: datetime = Field(description="UTC.")
    ok: bool
    error: str | None = Field(description="Why the run failed; `null` when it worked.")
    fetched: int
    added: int
    updated: int
    unchanged: int
    not_brewable: int
    gone_from_account: int

    @classmethod
    def from_core(cls, run: SyncRun) -> Self:
        return cls(
            trigger=SyncTrigger(run.trigger),
            started_at=_utc(run.started_at),
            finished_at=_utc(run.finished_at),
            ok=run.ok,
            error=run.error,
            fetched=run.fetched,
            added=run.added,
            updated=run.updated,
            unchanged=run.unchanged,
            not_brewable=run.not_brewable,
            gone_from_account=run.gone_from_account,
        )


class RecipeList(ApiModel):
    """One profile's local recipes, brewable or not, in the order asked for, and the
    newest sync run."""

    recipes: list[ListedRecipe]
    last_sync: SyncRunSummary | None = Field(description="`null` before the first sync.")
    sort: RecipeSort = Field(description="The order the recipes are in.")
    sort_note: str | None = Field(
        description="A plain line to show when the profile has nothing yet for this sort "
        "(no favourites, brews or ratings), so the list is in name order; `null` otherwise."
    )


class SyncOutcome(ApiModel):
    """What a sync that worked did."""

    trigger: SyncTrigger = Field(description="`on demand` for a sync someone asked for.")
    fetched: int = Field(description="Recipes read from the account.")
    added: int
    updated: int
    unchanged: int
    not_brewable: int = Field(description="Recipes from this run that failed the limits check.")
    gone_from_account: int = Field(
        description="Local copies whose recipe is no longer in the account. They are kept."
    )
    written: int = Field(
        default=0, description="Recipes made in Finjan this run wrote to the account (#44)."
    )
    write_failed: int = Field(
        default=0,
        description="Recipes made in Finjan this run couldn't write. They stay in Finjan and "
        "are tried again at the next sync.",
    )

    @classmethod
    def from_core(cls, result: SyncResult) -> Self:
        return cls(
            trigger=result.trigger,
            fetched=result.fetched,
            added=result.added,
            updated=result.updated,
            unchanged=result.unchanged,
            not_brewable=result.not_brewable,
            gone_from_account=result.gone_from_account,
            written=result.written,
            write_failed=result.write_failed,
        )


# --- Brews, the queue and history (#19) --------------------------------------

RECIPE_ID_FIELD = Field(
    min_length=1, max_length=64, description="The recipe's id in the xBloom account."
)


class ReadyAnswer(ApiModel):
    """A person's answer to the ready check for one brew (FR-03, #28)."""

    said_by: SaidBy = Field(
        description="Who decided this answer: `person`, also when an AI passes on a "
        "person's words, or `ai` when an AI decided it alone. An answer an AI decided "
        "alone is always refused."
    )
    in_place: list[ReadyItem] = Field(
        default_factory=list,
        max_length=4,
        description="What the person says is in place: `beans`, `filter`, `water` and "
        "`cup`. The brew goes on only when all four are listed, or with `override`.",
    )
    override: bool = Field(
        default=False,
        description="True to skip the ready check for this one brew. Taken only from a "
        "person on the Pi (`Finjan-Surface: pi`) or their iPhone (`iphone`) with no "
        "`Finjan-AI`; from anywhere else it is refused with `ready_check_needs_a_person`.",
    )
    brew_on_low_water: bool = Field(
        default=False,
        description="True when the person saw the `low_water_warning` and wants this one "
        "brew anyway: the tank reads low and the recipe needs more water than is left, so "
        "the machine may run out part way (NFR-23, #39). It doesn't skip the ready check.",
    )

    def to_core(self) -> CoreReadyAnswer:
        return CoreReadyAnswer(
            said_by=self.said_by,
            in_place=frozenset(self.in_place),
            override=self.override,
            brew_on_low_water=self.brew_on_low_water,
        )


MOST_ICE_PERCENT = 60


class OneTimeChange(ApiModel):
    """Another dose and ratio for one cup (#171). Every pour scales by the same factor, and
    the saved recipe never changes. The hub checks the result against the machine's limits."""

    dose_g: float = Field(
        gt=0, le=100, allow_inf_nan=False, description="Coffee or tea in grams, whole."
    )
    ratio: float = Field(
        gt=0,
        le=100,
        allow_inf_nan=False,
        description="The N in 1:N, water to coffee, with any ice counted as water.",
    )
    ice_percent: int = Field(
        default=0,
        ge=0,
        le=MOST_ICE_PERCENT,
        description="How much of that water a person puts in the cup as ice instead (#174).",
    )

    def to_core(self) -> CoreOneTimeChange:
        return CoreOneTimeChange(self.dose_g, self.ratio, ice_percent=self.ice_percent)


class OneTimePour(ApiModel):
    """One pour of a changed recipe, and what rounding did to it."""

    saved_ml: float = Field(description="The pour in the saved recipe.")
    exact_ml: float = Field(description="Its share of the new water, before rounding.")
    water_ml: float = Field(description="What the machine would pour, in whole ml.")


class OneTimeRecipe(ApiModel):
    """A recipe with another dose or ratio, to look at first. Nothing is saved or brewed."""

    name: str = Field(description="The saved recipe's name.")
    settings: RecipeSettings = Field(description="The changed settings, as they would be sent.")
    water_ml: float = Field(description="All the water a cup of it takes from the tank.")
    pours: list[OneTimePour]
    problems: list[str] = Field(
        description="Each setting outside the machine's limits. It can be brewed or saved only "
        "when this is empty."
    )
    bag_dose_g: float | None = Field(
        description="The dose that uses up the bag in use, when it has fewer grams left than "
        "the saved recipe needs; `null` when it has enough, or when the recipe scaled to it "
        "would be outside the limits."
    )

    @classmethod
    def from_core(cls, found: CoreOneTimeRecipe) -> Self:
        saved, recipe = found.saved, found.recipe
        factor = recipe.dose_g * recipe.ratio / (saved.dose_g * saved.ratio)
        return cls(
            name=saved.name,
            settings=RecipeSettings.from_core(recipe),
            water_ml=recipe.water_ml,
            pours=[
                OneTimePour(
                    saved_ml=before.water_ml,
                    exact_ml=round(before.water_ml * factor, 1),
                    water_ml=after.water_ml,
                )
                for before, after in zip(saved.pours, recipe.pours, strict=True)
            ],
            problems=list(found.problems),
            bag_dose_g=found.bag_dose_g,
        )


class BrewStart(ApiModel):
    """A brew to ask for: which synced recipe, and the person's ready check answer."""

    recipe_id: str = RECIPE_ID_FIELD
    ready: ReadyAnswer | None = Field(
        default=None,
        description="The ready check answer. It counts when the brew's turn comes at once; "
        "with none, that brew doesn't start (`not_ready`). A brew that waits in the queue "
        "is asked again when its turn comes, at `POST /queue/{request_id}/ready`.",
    )
    one_time: OneTimeChange | None = Field(
        default=None,
        description="Another dose and ratio for this cup only (#171); `null` brews the recipe "
        "as saved.",
    )

    def change(self) -> CoreOneTimeChange | None:
        return None if self.one_time is None else self.one_time.to_core()


class Water(ApiModel):
    """One water, such as a bottled brand or the filter jug. Shared by every profile."""

    id: int = Field(description="The water's id in Finjan.")
    name: str


class Brew(ApiModel):
    """One brew in history: what was asked for, how far it got, and its result or reason."""

    id: int = Field(description="The brew's id in history.")
    profile: str = Field(description="Who asked for it.")
    recipe_id: str = Field(description="The recipe's id in the xBloom account.")
    recipe_name: str | None = Field(
        description="`null` when there was no local copy to read the name from."
    )
    status: BrewStatus = Field(
        description="`requested`, `started` (running), `finished`, `stopped`, `failed`, or "
        "`interrupted`: the hub restarted, as after a power cut, before the brew ended, so "
        "how it ended is unknown. An interrupted brew is never resumed or retried."
    )
    ok: bool = Field(description="True for a brew that started or finished.")
    failure: BrewFailure | None = Field(description="Why it failed; `null` unless `failed`.")
    message: str | None = Field(
        description="What the person was shown for a failure, a stop or an interruption; "
        "`null` for a good brew."
    )
    stop_reason: StopReason | None = Field(
        description="Why Finjan itself stopped the brew, or tried to: `whole_beans` when water "
        "started before the grinder had run, `person` when the person whose brew it is "
        "tapped Stop. `null` when Finjan didn't stop it."
    )
    machine_reasons: list[str] = Field(
        description="The machine's own reasons: its refusal reasons, or the fault that "
        "ended the brew. Often empty."
    )
    water_needed_ml: float | None = Field(
        description="The water the machine said it needed, when it refused for low water."
    )
    grams: float | None = Field(description="The weight at the end, as the machine reported it.")
    seconds: float | None = Field(description="How long it ran, as the machine reported it.")
    firmware: str | None = Field(description="The firmware the machine reported on connect.")
    firmware_warning: str | None = Field(
        description="A plain warning when that firmware isn't V12.0D.500, the version Finjan "
        "was tested on; `null` for that version and when none was reported (NFR-07)."
    )
    requested_at: datetime = Field(description="UTC.")
    started_at: datetime | None = Field(
        description="When the machine acknowledged the start (UTC); `null` if it never started."
    )
    ended_at: datetime | None = Field(
        description="When it finished, stopped or failed, or when the hub found it "
        "interrupted on its next start (UTC); `null` while it runs."
    )
    water: Water | None = Field(
        description="The water in use when it started (#54); `null` when none was, and for a "
        "brew that never started."
    )
    estimated_caffeine_mg: int | None = Field(
        description="An estimate from the dose, for the whole cup; `null` for tea and for a "
        "brew that never started."
    )
    estimated_cost: float | None = Field(
        description="An estimate: the dose's share of the bag's price, in the household's own "
        "currency. `null` when it took no beans from a bag, or the bag has no price."
    )
    one_time: bool = Field(
        description="True when the dose or ratio was changed for this one cup (#171)."
    )
    settings: RecipeSettings | None = Field(
        description="The settings it was brewed with; `null` when nothing was sent."
    )

    @classmethod
    def from_core(cls, record: BrewRecord) -> Self:
        return cls(
            id=record.id,
            profile=record.profile,
            recipe_id=record.account_recipe_id,
            recipe_name=record.recipe_name,
            status=record.status,
            ok=record.ok,
            failure=record.failure,
            message=record.message,
            stop_reason=record.stop_reason,
            machine_reasons=list(record.machine_reasons),
            water_needed_ml=_optional_number(record.water_needed_ml),
            grams=_optional_number(record.grams),
            seconds=_optional_number(record.seconds),
            firmware=record.firmware_version,
            firmware_warning=firmware_warning(record.firmware_version),
            requested_at=_utc(record.requested_at),
            started_at=None if record.started_at is None else _utc(record.started_at),
            ended_at=None if record.ended_at is None else _utc(record.ended_at),
            water=None
            if record.water_id is None or record.water_name is None
            else Water(id=record.water_id, name=record.water_name),
            estimated_caffeine_mg=None if record.caffeine_mg is None else round(record.caffeine_mg),
            estimated_cost=None if record.cost is None else round(record.cost, 2),
            one_time=record.one_time,
            settings=None
            if record.recipe is None
            else RecipeSettings.from_core(recipe_from_json(record.recipe)),
        )


def _optional_number(value: float | None) -> float | None:
    return None if value is None else _number(value)


class CupScore(ApiModel):
    """A score for the cup a brew made (#55, FR-29)."""

    score: int = Field(
        ge=LOWEST_SCORE,
        le=HIGHEST_SCORE,
        description=f"From {LOWEST_SCORE} (didn't like it) to {HIGHEST_SCORE} (loved it).",
    )


class CupRating(ApiModel):
    """One person's score for the cup one of their brews made (#55, FR-29)."""

    brew_id: int = Field(description="The brew's id in history.")
    profile: str = Field(description="The brew's own profile: the person who brewed the cup.")
    recipe_id: str = Field(description="The brew's recipe, by its id in the xBloom account.")
    score: int = Field(description=f"From {LOWEST_SCORE} to {HIGHEST_SCORE}.")
    rated_at: datetime = Field(description="When the score was given, or last changed (UTC).")

    @classmethod
    def from_core(cls, rating: CoreCupRating) -> Self:
        return cls(
            brew_id=rating.brew_id,
            profile=rating.profile,
            recipe_id=rating.account_recipe_id,
            score=rating.score,
            rated_at=_utc(rating.rated_at),
        )


TasteScore = Annotated[
    int | None,
    Field(
        ge=LOWEST_SCORE,
        le=HIGHEST_SCORE,
        description=f"From {LOWEST_SCORE} (a little) to {HIGHEST_SCORE} (a lot). `null` when "
        "it isn't scored, which is never the same as a low score.",
    ),
]


class CupTaste(ApiModel):
    """How a cup tasted to the person who brewed it (#178). All four are always named."""

    sweetness: TasteScore
    acidity: TasteScore
    bitterness: TasteScore
    body: TasteScore

    @classmethod
    def from_core(cls, taste: CoreCupTaste) -> Self:
        return cls(
            sweetness=taste.sweetness,
            acidity=taste.acidity,
            bitterness=taste.bitterness,
            body=taste.body,
        )

    def to_core(self) -> CoreCupTaste:
        return CoreCupTaste(self.sweetness, self.acidity, self.bitterness, self.body)


class Cup(ApiModel):
    """One of a person's last cups, with their own scores (#178)."""

    brew_id: int = Field(description="The brew's id in history.")
    recipe: str = Field(description="The recipe's name.")
    bean: str | None = Field(description="The bag's name; `null` when it took no beans from one.")
    brewed_at: datetime = Field(description="When the machine started it (UTC).")
    score: int | None = Field(description="The one-tap rating, 1 to 5; `null` when not rated.")
    taste: CupTaste
    has_graph: bool = Field(description="True when its `/graph` can be read (#172).")


class Cups(ApiModel):
    cups: list[Cup] = Field(description="This person's own last 10, newest first.")

    @classmethod
    def from_core(cls, cups: list[CoreCup]) -> Self:
        return cls(
            cups=[
                Cup(
                    brew_id=cup.brew_id,
                    recipe=cup.recipe,
                    bean=cup.bean,
                    brewed_at=cup.brewed_at,
                    score=cup.score,
                    taste=CupTaste.from_core(cup.taste),
                    has_graph=cup.has_graph,
                )
                for cup in cups
            ]
        )


class GraphPoint(ApiModel):
    seconds: float = Field(description="Since the first pour started.")
    grams: float | None = Field(description="`null` where the machine went silent: a gap.")


class BrewGraph(ApiModel):
    """What the machine reported during one brew, beside what its recipe asked for (#172)."""

    brew_id: int
    status: BrewStatus = Field(
        description="`finished`, or how it ended early: then the readings are only a part."
    )
    dose_g: float | None = Field(description="The recipe's, as it was brewed, like the next two.")
    ratio: float | None
    grind: int | None = Field(description="0 when nothing was ground.")
    score: int | None = Field(description="The one-tap rating, 1 to 5; `null` when not rated.")
    weights: list[GraphPoint] = Field(
        description="Measured: the weight on the machine's scale, about once a second."
    )
    pours: list[float] = Field(description="When the machine said each pour started, in seconds.")
    planned: list[GraphPoint] = Field(
        description="Not measured: the water the recipe's pours ask for over time, 1 ml as 1 g, "
        "without a bypass."
    )

    @classmethod
    def from_core(cls, graph: CoreBrewGraph) -> Self:
        recipe = graph.recipe

        def points(given: tuple[CoreGraphPoint, ...]) -> list[GraphPoint]:
            return [GraphPoint(seconds=one.seconds, grams=one.grams) for one in given]

        return cls(
            brew_id=graph.brew_id,
            status=graph.status,
            dose_g=None if recipe is None else recipe.dose_g,
            ratio=None if recipe is None else recipe.ratio,
            grind=None if recipe is None else recipe.grind,
            score=graph.score,
            weights=points(graph.weights),
            pours=list(graph.pours),
            planned=points(graph.planned),
        )


class CupGroup(ApiModel):
    """The cups of one recipe, or of one bean."""

    name: str | None = Field(description="`null` for the cups that took no beans from a bag.")
    cups: int = Field(ge=1)
    rating: float | None = Field(
        description="The mean of its cups' scores, 1 to 5; `null` when none was rated."
    )

    @classmethod
    def from_core(cls, group: CoreCupGroup) -> Self:
        return cls(name=group.name, cups=group.cups, rating=group.rating)


class ProfileInsights(ApiModel):
    """One profile's own cups in one period."""

    period: InsightPeriod
    first_day: date = Field(description="The first day counted, in the Pi's time zone.")
    last_day: date = Field(
        description="Today, in the Pi's time zone; for `last_week`, the Sunday that ended it."
    )
    cups: int = Field(ge=0, description="Brews the machine started, however they ended.")
    rating: float | None = Field(
        description="The mean of the cups' scores, 1 to 5; `null` when none was rated."
    )
    rated_cups: int = Field(ge=0, description="How many of the cups were rated.")
    by_recipe: list[CupGroup] = Field(description="Most cups first.")
    by_bean: list[CupGroup] = Field(
        description="By the bean's name, so two bags of one coffee count together."
    )
    waters: list[Water] = Field(
        description="Every water this profile ever brewed with, in any period, to filter by."
    )
    estimated_caffeine_mg: int | None = Field(
        description="An estimate from the doses; `null` when no cup has one."
    )
    caffeine_cups: int = Field(ge=0, description="How many of the cups the caffeine covers.")
    estimated_cost: float | None = Field(
        description="An estimate from the bags' prices, in the household's own currency; `null` "
        "when no cup has one."
    )
    cost_cups: int = Field(ge=0, description="How many of the cups the cost covers.")

    @classmethod
    def from_core(cls, found: CoreInsights) -> Self:
        caffeine, cost = found.caffeine_mg, found.cost
        return cls(
            period=found.period,
            first_day=found.first_day,
            last_day=found.last_day,
            cups=found.cups,
            rating=found.rating,
            rated_cups=found.rated_cups,
            by_recipe=[CupGroup.from_core(group) for group in found.by_recipe],
            by_bean=[CupGroup.from_core(group) for group in found.by_bean],
            waters=[Water(id=water_id, name=name) for water_id, name in found.waters],
            estimated_caffeine_mg=None if caffeine.total is None else round(caffeine.total),
            caffeine_cups=caffeine.cups,
            estimated_cost=None if cost.total is None else round(cost.total, 2),
            cost_cups=cost.cups,
        )


class BrewHistory(ApiModel):
    """Brew history, newest first."""

    brews: list[Brew]


class QueuePerson(ApiModel):
    """Who a brew request is for, as every surface shows it in the queue (#33, FR-02)."""

    profile: str = Field(description="The profile's id.")
    name: str = Field(
        description="The profile's name, or `Guest` for the guest: a guest's brew never "
        "shows a person's name."
    )
    guest: bool = Field(
        description="True for the guest, so a screen can say Guest in its own language."
    )

    @classmethod
    def from_core(cls, person: CoreQueuePerson) -> Self:
        return cls(profile=person.profile_id, name=person.name, guest=person.guest)


class BrewRequest(ApiModel):
    """One brew request in the queue, and its brew once its turn came."""

    request_id: int = Field(description="The queue's id for the request.")
    profile: str = Field(description="Who asked: the profile that may cancel it.")
    recipe_id: str = Field(description="The recipe's id in the xBloom account.")
    requested_at: datetime = Field(description="UTC.")
    status: RequestStatus = Field(
        description="`waiting` in the queue, `running` (its turn: checks, start and brew), "
        "`done` (its brew in history says how it ended), `cancelled`, or `not_started` "
        "(held back after a machine problem, or lost in a hub restart)."
    )
    position: int | None = Field(
        description="0 for the running brew, 1 for the next to run, and so on; `null` "
        "once the request has left the queue."
    )
    message: str | None = Field(
        description="Why the request left the queue without running; `null` otherwise."
    )
    brew: Brew | None = Field(
        description="Its brew in history, once its turn came; `null` before, and for a "
        "request that never ran."
    )
    ready_check_answer_by: datetime | None = Field(
        description="Set while the request's turn has come and it asks for its ready "
        "check: answer at `POST /queue/{request_id}/ready` before this time (UTC), or the "
        "brew doesn't start. `null` otherwise."
    )
    who: QueuePerson = Field(description="Who asked, as the queue shows them (#33).")
    brewing_now: QueuePerson | None = Field(
        description="While the request waits: whose brew has the machine now (#33). `null` "
        "otherwise, and while the machine is busy with a brew started at the machine."
    )

    @classmethod
    def from_core(cls, view: BrewRequestView) -> Self:
        request = view.request
        return cls(
            request_id=request.request_id,
            profile=request.profile,
            recipe_id=request.account_recipe_id,
            requested_at=_utc(request.requested_at),
            status=request.status,
            position=request.position,
            message=request.message,
            brew=None if view.brew is None else Brew.from_core(view.brew),
            ready_check_answer_by=(
                None if view.ready_check_answer_by is None else _utc(view.ready_check_answer_by)
            ),
            who=QueuePerson.from_core(view.who),
            brewing_now=(
                None if view.brewing_now is None else QueuePerson.from_core(view.brewing_now)
            ),
        )


class BrewQueueState(ApiModel):
    """The machine's busy state and the brew queue."""

    busy: bool = Field(description="True while a brew has the machine, its checks included.")
    running: BrewRequest | None = Field(
        description="The request whose turn it is, with `who` it is for (#33)."
    )
    waiting: list[BrewRequest] = Field(
        description="The requests behind it, first come first, each with its `position` "
        "(1 is next) and `who` it is for (#33)."
    )

    @classmethod
    def from_core(cls, view: QueueView) -> Self:
        return cls(
            busy=view.busy,
            running=None if view.running is None else BrewRequest.from_core(view.running),
            waiting=[BrewRequest.from_core(request) for request in view.waiting],
        )


# --- The live brew (#35) ----------------------------------------------------


class LiveBrewStatus(ApiModel):
    """The running brew as the machine reports it, for the live brew screens.

    The pour, weight, time left and target temperature are `null` until the
    machine has reported them, and while `stale` is true: the hub never repeats
    old numbers. After the brew ends they hold its last report.
    """

    sequence: int = Field(
        description="Goes up by one with every change, so a newer status is easy to tell."
    )
    phase: LivePhase = Field(
        description="`idle` (no brew since the hub started), `brewing`, `finished`, "
        "`stopped` or `failed`. History holds the details of a brew that ended."
    )
    brew_id: int | None = Field(
        description="The brew in history. `null` while idle, and for a moment at the start "
        "when the machine reports before the hub has saved the start."
    )
    profile: str | None = Field(description="Who asked for the brew.")
    recipe_id: str | None = Field(description="The recipe's id in the xBloom account.")
    recipe_name: str | None = Field(description="The recipe's name.")
    pour: int | None = Field(description="The current pour, from 1. `null` before the first.")
    pours: int | None = Field(description="How many pours the recipe has.")
    pours_ml: list[float] | None = Field(
        description="The water of each of the recipe's pours in ml, as sent."
    )
    grinding: bool | None = Field(
        description="True until the grinder has run or the first water pours."
    )
    target_temperature: float | str | None = Field(
        description="The recipe's **target** for the current pour, in degrees Celsius or "
        '`"room temperature"` or `"boiling point"`. The machine never reports a measured '
        "temperature, so this is never one.",
        examples=[93.0, "boiling point"],
    )
    grams: float | None = Field(description="The weight on the scale, as the machine reported it.")
    water_ml: float | None = Field(
        description="The water poured so far in ml, as the machine reported it. More than "
        "`grams`, because the coffee grounds keep some."
    )
    water_of_ml: float | None = Field(description="All the water the recipe pours, in ml.")
    seconds_left: float | None = Field(description="The brew time left.")
    seconds_left_estimated: bool = Field(
        description="True when the time left was worked out from the water poured and the "
        "recipe, rather than reported by the machine."
    )
    stale: bool = Field(
        description="True while a brew runs and the machine has sent nothing for a few "
        "seconds. The readings are `null` then; show that the machine stopped reporting."
    )
    last_report_at: datetime | None = Field(
        description="When the machine last reported during this brew (UTC), as of the "
        "last change, or as the status went stale."
    )
    message: str | None = Field(
        description="For a brew that stopped or failed, what the person was shown."
    )

    @classmethod
    def from_core(cls, status: LiveStatus) -> Self:
        return cls(
            sequence=status.sequence,
            phase=status.phase,
            brew_id=status.brew_id,
            profile=status.profile,
            recipe_id=status.recipe_id,
            recipe_name=status.recipe_name,
            pour=status.pour,
            pours=status.pours,
            pours_ml=None if status.pours_ml is None else list(status.pours_ml),
            grinding=status.grinding,
            target_temperature=None
            if status.target_temperature is None
            else _live_temperature(status.target_temperature),
            grams=_optional_number(status.grams),
            water_ml=_optional_number(status.water_ml),
            water_of_ml=_optional_number(status.water_of_ml),
            seconds_left=_optional_number(status.seconds_left),
            seconds_left_estimated=status.seconds_left_estimated,
            stale=status.stale,
            last_report_at=None if status.last_report_at is None else _utc(status.last_report_at),
            message=status.message,
        )


def _live_temperature(value: float | str) -> float | str | None:
    return str(value) if isinstance(value, str) else _number(value)


# --- The Pi's idle screen (#37) ----------------------------------------------


class TankWater(ApiModel):
    """The water in the machine's tank, as an estimate: the machine has no gauge (#166)."""

    left_ml: int | None = Field(
        description="About how much is left. `null` until a person says how much is in the tank."
    )
    uncertain: bool = Field(
        description="True when a brew ended early since, so it may have taken less than counted."
    )
    full_ml: int = Field(description="What a full tank holds.", examples=[TANK_ML])

    @classmethod
    def from_core(cls, tank: Tank) -> Self:
        left = None if tank.left_ml is None else int(tank.left_ml)
        return cls(left_ml=left, uncertain=tank.uncertain, full_ml=TANK_ML)


class TankChange(ApiModel):
    """A refill, or a correction."""

    ml: float = Field(ge=0, le=TANK_ML, allow_inf_nan=False, description="The amount of water.")
    added: bool = Field(
        description="True when this much was poured in; false when the tank holds this much now, "
        "as after filling it to the top."
    )
    profile_id: str | None = Field(default=None, max_length=32, description="Who says so.")


class NextBrew(ApiModel):
    """The next brew a schedule will start."""

    at: datetime = Field(description="When it starts, with its time zone.")
    profile_id: str = Field(description="Whose brew it is: the cup counts for this profile.")
    profile_name: str = Field(description="That profile's name, as the screens show it.")
    recipe_id: str = Field(description="The recipe's id in the xBloom account.")
    recipe_name: str = Field(description="The recipe's name.")

    @classmethod
    def from_core(cls, brew: CoreNextBrew) -> Self:
        return cls(
            at=brew.at,
            profile_id=brew.profile_id,
            profile_name=brew.profile_name,
            recipe_id=brew.recipe_id,
            recipe_name=brew.recipe_name,
        )


class BeansLeft(ApiModel):
    """The beans left in the bag in use (#51)."""

    grams: float = Field(description="Grams of beans left, never below zero.", ge=0)
    low: bool = Field(
        description="True when the bag in use has fewer grams left than the low level."
    )

    @classmethod
    def from_core(cls, beans: CoreBeansLeft) -> Self:
        return cls(grams=max(0.0, float(beans.grams)), low=beans.low)


class ScreensaverBag(ApiModel):
    """The bag in use, as the screensaver names it."""

    name: str
    origin: str | None
    variety: str | None
    process: str | None


class Screensaver(ApiModel):
    """What the Pi's screensaver shows under the machine."""

    mode: ScreensaverMode = Field(
        description="`both` (where it starts) turns between the bag in use and example coffees; "
        "`bag` and `examples` show only those."
    )
    bag: ScreensaverBag | None = Field(
        description="The bag in use; `null` with no bag, or one with nothing left."
    )


class ScreensaverChoice(ApiModel):
    """What the Pi's screensaver should show, for everyone."""

    mode: ScreensaverMode
    profile_id: str | None = Field(default=None, max_length=32, description="Who says so.")


class IdleScreenState(ApiModel):
    """What the Pi's idle screen shows besides its own clock (FR-05)."""

    next_brew: NextBrew | None = Field(
        description="The next scheduled brew; `null` when nothing is scheduled. Always "
        "`null` until the morning schedule (#65) arrives."
    )
    beans: BeansLeft | None = Field(
        description="The beans left in the bag in use (#51); `null` before the first bag "
        "is added, and the screen then leaves them out."
    )
    care: list[CareTask] = Field(description="The care tasks due now and not snoozed (#58).")
    supplies_low: list[Supply] = Field(
        description="The supplies at their low level or below (#169)."
    )
    tank: TankWater = Field(description="The estimated water left in the tank (#166).")
    screensaver: Screensaver

    @classmethod
    def from_core(cls, idle: CoreIdleScreen) -> Self:
        return cls(
            next_brew=None if idle.next_brew is None else NextBrew.from_core(idle.next_brew),
            beans=None if idle.beans is None else BeansLeft.from_core(idle.beans),
            care=list(idle.care),
            supplies_low=list(idle.supplies_low),
            tank=TankWater.from_core(idle.tank or Tank()),
            screensaver=Screensaver(
                mode=idle.screensaver or ScreensaverMode.BOTH,
                bag=None
                if idle.bag is None
                else ScreensaverBag(
                    name=idle.bag.name,
                    origin=idle.bag.origin,
                    variety=idle.bag.variety,
                    process=idle.bag.process,
                ),
            ),
        )


# --- Bean bags (#51) ----------------------------------------------------------


class BeanBag(ApiModel):
    """One bag of beans in the shared stock. Every profile sees the same bags."""

    id: int = Field(description="The bag's id in Finjan.")
    name: str
    origin: str | None = Field(description="Where the beans are from; `null` if not typed in.")
    roast_date: date | None = Field(description="When they were roasted; `null` if not typed in.")
    weight_g: float = Field(description="What the bag held when it was added, in grams.")
    grams_left: float = Field(
        description="Grams left, counted down by each brew's dose. Never below zero.", ge=0
    )
    price: float | None = Field(
        description="What the bag cost, in the household's own currency; `null` if not typed in."
    )
    added_by: str = Field(description="The profile that typed it in. The bag is still everyone's.")
    added_at: datetime = Field(description="UTC.")
    in_use: bool = Field(description="True for the bag every brew takes its dose from.")
    low: bool = Field(description="True when it has fewer grams left than the low level.")
    brews: int = Field(description="How many brews took their dose from it.", ge=0)
    rest_from_days: int | None = Field(
        description="Days after roast when it is ready; `null` with no resting range."
    )
    rest_to_days: int | None = Field(
        description="Days after roast when its range ends; `null` with no resting range."
    )
    status: RestStatus = Field(
        description="Where it stands today, by the Pi's local date: `resting`, `ready`, `past` "
        "its range, or `unknown` with no roast date or no range. Advice only: any bag can be used."
    )
    ready_from: date | None = Field(description="The first day in its range; `null` if unknown.")
    ready_until: date | None = Field(description="The last day in its range; `null` if unknown.")
    decaf: bool = Field(description="True once a person marked it as decaf (#78).")
    roast: Roast | None = Field(
        description="`light`, `medium` or `dark`; `null` until a person says (#94)."
    )
    variety: str | None = Field(description="Such as Geisha; `null` if not typed in.")
    process: str | None = Field(description="Such as Washed; `null` if not typed in.")

    @classmethod
    def from_core(cls, bag: CoreBeanBag) -> Self:
        return cls(
            id=bag.id,
            name=bag.name,
            origin=bag.origin,
            roast_date=bag.roast_date,
            weight_g=bag.weight_g,
            grams_left=max(0.0, bag.grams_left),
            price=bag.price,
            added_by=bag.added_by,
            added_at=_utc(bag.added_at),
            in_use=bag.in_use,
            low=bag.low,
            brews=bag.brews,
            rest_from_days=bag.rest_from_days,
            rest_to_days=bag.rest_to_days,
            status=bag.status,
            ready_from=bag.ready_from,
            ready_until=bag.ready_until,
            decaf=bag.decaf,
            roast=bag.roast,
            variety=bag.variety,
            process=bag.process,
        )


class BeanStockState(ApiModel):
    """The shared bean stock: every bag, the one in use and the low level."""

    bags: list[BeanBag] = Field(
        description="Every bag, oldest roast date first, then the ones with no roast date."
    )
    in_use_bag_id: int | None = Field(
        description="The bag every brew takes its dose from; `null` before the first bag."
    )
    offered_bag_id: int | None = Field(
        description="The bag to use next: the oldest one with beans left that has finished "
        "resting; `null` when none has."
    )
    grams_left: float | None = Field(
        description="Grams left in the bag in use; `null` with no bag.", ge=0
    )
    low: bool = Field(description="True when the bag in use is low.")
    low_below_g: float = Field(description="A bag with fewer grams left than this is low.")

    @classmethod
    def from_core(cls, stock: CoreBeanStock) -> Self:
        in_use = stock.in_use
        return cls(
            bags=[BeanBag.from_core(bag) for bag in stock.bags],
            in_use_bag_id=None if in_use is None else in_use.id,
            offered_bag_id=None if stock.offered is None else stock.offered.id,
            grams_left=None if stock.grams_left is None else max(0.0, stock.grams_left),
            low=stock.low,
            low_below_g=stock.low_below_g,
        )


class WaterList(ApiModel):
    """The shared list of waters, in the order they were added."""

    waters: list[Water]
    in_use_water_id: int | None = Field(
        description="The water every brew is noted with; `null` for none."
    )

    @classmethod
    def from_core(cls, waters: list[CoreWater]) -> Self:
        return cls(
            waters=[Water(id=water.id, name=water.name) for water in waters],
            in_use_water_id=next((water.id for water in waters if water.in_use), None),
        )


_WHO = (
    "The profile doing it, for the activity log, such as `hakim` (the default). Beans are "
    "shared, so the bag is everyone's whoever adds it."
)


_REST_FROM = (
    "Days after roast when the beans are ready, 0 to 365. Give both ends of the range, or neither."
)
_REST_TO = "Days after roast when their range ends, from `rest_from_days` to 365."


class BeanBagDraft(ApiModel):
    """A bag of beans as a person typed it in. The hub checks each field; one that can't
    be right is refused with `bean_bag_invalid`, naming the field in `fields`."""

    name: str = Field(max_length=400, description="What the beans are called.")
    weight_g: float = Field(description="What the bag holds, in grams: more than 0, at most 5000.")
    origin: str | None = Field(default=None, max_length=400, description="Where they are from.")
    roast_date: date | None = Field(default=None, description="When they were roasted.")
    price: float | None = Field(
        default=None, description="What the bag cost, in the household's own currency."
    )
    rest_from_days: int | None = Field(default=None, description=_REST_FROM)
    rest_to_days: int | None = Field(default=None, description=_REST_TO)
    variety: str | None = Field(default=None, max_length=400, description="Such as Geisha.")
    process: str | None = Field(default=None, max_length=400, description="Such as Washed.")
    profile_id: str | None = Field(default=None, max_length=32, description=_WHO)

    def to_core(self) -> BagDraft:
        return BagDraft(
            name=self.name,
            weight_g=self.weight_g,
            origin=self.origin,
            roast_date=self.roast_date,
            price=self.price,
            rest_from_days=self.rest_from_days,
            rest_to_days=self.rest_to_days,
            variety=self.variety,
            process=self.process,
        )


class BeanBagChoice(ApiModel):
    """The bag every brew should take its dose from."""

    bag_id: int = Field(ge=1, description="The bag's id in Finjan.")
    profile_id: str | None = Field(default=None, max_length=32, description=_WHO)


class BeanBagResting(ApiModel):
    """A bag's resting range, in days after roast. Both `null` clears it."""

    rest_from_days: int | None = Field(description=_REST_FROM)
    rest_to_days: int | None = Field(description=_REST_TO)
    profile_id: str | None = Field(default=None, max_length=32, description=_WHO)


class BeanBagDecaf(ApiModel):
    """Whether a bag is decaf."""

    decaf: bool
    profile_id: str | None = Field(default=None, max_length=32, description=_WHO)


class BeanBagCoffee(ApiModel):
    """A bag's variety and process, as typed. `null` clears one."""

    variety: str | None = Field(max_length=400, description="Such as Geisha.")
    process: str | None = Field(max_length=400, description="Such as Washed.")
    profile_id: str | None = Field(default=None, max_length=32, description=_WHO)


class BeanBagRoast(ApiModel):
    """How dark a bag was roasted."""

    roast: Roast | None = Field(description="`light`, `medium` or `dark`, or `null` to clear it.")
    profile_id: str | None = Field(default=None, max_length=32, description=_WHO)


class LikedCup(ApiModel):
    """The person's own cup a starting recipe comes from."""

    bean: str
    score: int = Field(description="Their rating of it, 4 or 5.")


class FirstRecipe(ApiModel):
    """A recipe to start a bag of beans with, and why (#94). Nothing is saved yet."""

    name: str = Field(description="The beans' name.")
    settings: RecipeSettings
    water_ml: float
    roast: Roast | None = Field(description="The bag's roast. `null` counts as medium.")
    for_origin: bool = Field(
        description="True when the water was chosen for where the beans are from."
    )
    from_cup: LikedCup | None = Field(
        description="The cup it starts from; `null` when it is Finjan's own starting point."
    )
    changed_for_roast: bool = Field(
        description="True when that cup's grind and heat were moved, for beans of another roast."
    )

    @classmethod
    def from_core(cls, found: tuple[CoreBeanBag, CoreFirstRecipe]) -> Self:
        bag, first = found
        cup = first.cup
        return cls(
            name=first.recipe.name,
            settings=RecipeSettings.from_core(first.recipe),
            water_ml=first.recipe.water_ml,
            roast=bag.roast,
            for_origin=first.for_origin,
            from_cup=None if cup is None else LikedCup(bean=cup.bean, score=cup.score),
            changed_for_roast=first.changed_for_roast,
        )


class CaffeineCutOff(ApiModel):
    """The hour at home after which a person would rather have decaf."""

    hour: int | None = Field(
        ge=DAY_STARTS, le=23, description="On the 24-hour clock, or `null` for no suggestion."
    )


class FilterRinse(ApiModel):
    """The water of the filter rinse offered before each brew (#160)."""

    ml: RinseMl | None = Field(description="In ml, or `null` for no rinse.")


class RinseStart(ApiModel):
    """A person says the paper filter is empty, with water in the tank and a cup under it."""

    filter_empty: Literal[True]
    dripper: DripperType = Field(
        default=DripperType.OMNI, description="The dripper in the machine: `omni` or `other`."
    )


class WaterTestStart(ApiModel):
    """A person says there is water in the tank and an empty cup under the dripper."""

    cup_in_place: Literal[True]


class DecafAdvice(ApiModel):
    """Whether to suggest decaf before a brew. Advice only: it never stops one."""

    suggest: bool
    cut_off_hour: int | None = Field(description="The person's cut-off; `null` when not set.")
    bag_id: int | None = Field(
        description="The decaf bag to use instead; `null` when there is none or the recipe "
        "takes no beans from a bag."
    )
    bag_name: str | None

    @classmethod
    def from_core(cls, advice: CoreDecafAdvice) -> Self:
        bag = advice.bag
        return cls(
            suggest=advice.suggest,
            cut_off_hour=advice.cut_off_hour,
            bag_id=None if bag is None else bag.id,
            bag_name=None if bag is None else bag.name,
        )


class Pick(ApiModel):
    """One of the person's own recipes to brew now, and why."""

    recipe_id: str
    name: str
    water_ml: float
    ice_g: float = Field(description=_ICE)
    reasons: list[PickReason] = Field(description="Why it was picked. It can be empty.")
    rating: float | None = Field(description="The person's mean rating of it, 1 to 5, if any.")
    bag: BeanBag | None = Field(
        description="The beans for it, which may not be the bag in use. `null` for tea and "
        "xPods, or when no bag was ever added."
    )


class Picks(ApiModel):
    """What this person could brew now, best first (#95)."""

    picks: list[Pick] = Field(description="At most three.")
    none_because: NoPicks | None = Field(description="Why `picks` is empty; `null` otherwise.")

    @classmethod
    def from_core(cls, found: CorePicks) -> Self:
        return cls(
            picks=[
                Pick(
                    recipe_id=one.recipe.account_recipe_id,
                    name=one.recipe.name,
                    water_ml=one.recipe.recipe.water_ml,
                    ice_g=one.recipe.recipe.ice_g,
                    reasons=list(one.reasons),
                    rating=one.rating,
                    bag=None if one.bag is None else BeanBag.from_core(one.bag),
                )
                for one in found.picks
            ],
            none_because=found.none_because,
        )


class WaterName(ApiModel):
    """A water as a person typed it in."""

    name: str = Field(max_length=400, description="1 to 100 characters, and not on the list yet.")
    profile_id: str | None = Field(default=None, max_length=32, description=_WHO)


class WaterChoice(ApiModel):
    """The water every brew should be noted with."""

    water_id: int | None = Field(ge=1, description="The water's id, or `null` for none.")
    profile_id: str | None = Field(default=None, max_length=32, description=_WHO)


class CareTaskState(ApiModel):
    """One job that keeps the machine healthy, as it stands today. A reminder only."""

    task: CareTask
    state: CareState = Field(
        description="`up_to_date`, `due`, `overdue` (due for a week or more), or `unknown` while "
        "nobody has said when it was last done and its count isn't reached."
    )
    reminds: bool = Field(description="True when it is due and not snoozed.")
    done_on: date | None = Field(description="When it was last done; `null` if unknown.")
    next_due: date | None = Field(
        description="The day it is or became due; `null` while it waits only on its count, on "
        "the grinder running, or on its first done date."
    )
    snoozed_until: date | None = Field(description="The day a snoozed reminder is back.")
    counted: int | None = Field(
        description="Brews or grams since it was last done, or since Finjan's first brew when "
        "that is unknown; `null` for a task with no count."
    )
    count: int | None = Field(description="Due again at this many; `null` with no count.")
    count_unit: CountUnit | None
    interval: int | None = Field(description="Due again after this long; `null` with none.")
    interval_unit: IntervalUnit | None
    uses: Supply | None = Field(
        description="The supply it can take one of; `null` when it uses none, or none is left."
    )

    @classmethod
    def from_core(cls, status: CareStatus) -> Self:
        return cls(
            task=status.task,
            state=status.state,
            reminds=status.reminds,
            done_on=status.done_on,
            next_due=status.next_due,
            snoozed_until=status.snoozed_until,
            counted=status.counted,
            count=status.rule.count,
            count_unit=status.rule.count_unit,
            interval=status.rule.interval,
            interval_unit=status.rule.interval_unit,
            uses=status.uses,
        )


class CareList(ApiModel):
    """Every care task, shared by every profile."""

    tasks: list[CareTaskState]

    @classmethod
    def from_core(cls, tasks: list[CareStatus]) -> Self:
        return cls(tasks=[CareTaskState.from_core(status) for status in tasks])


class CareDone(ApiModel):
    """When a care task was last done."""

    done_on: date | None = Field(
        default=None, description="Today or earlier. Left out or `null`: done just now."
    )
    use_supply: bool = Field(
        default=False,
        description="Also take one of the supply it `uses`, when there is one. Never twice for "
        "the same day.",
    )
    profile_id: str | None = Field(default=None, max_length=32, description=_WHO)


class CareSnooze(ApiModel):
    """How long to quiet a due reminder."""

    days: int = Field(description="From 1 to 30.")
    profile_id: str | None = Field(default=None, max_length=32, description=_WHO)


class CareRuleChange(ApiModel):
    """How often a care task comes round. A number left out or `null` stays as it is."""

    count: int | None = Field(default=None, description="Brews or grams, from 1 to 100000.")
    interval: int | None = Field(
        default=None, description="1 to 365 for a task in days, 1 to 24 for one in months."
    )
    profile_id: str | None = Field(default=None, max_length=32, description=_WHO)


class SupplyState(ApiModel):
    """One supply: paper filters, or tablets or descaler counted in cleanings."""

    item: Supply
    count: int | None = Field(description="How many are left; `null` until a person counts them.")
    low_level: int = Field(description="Low at this many or fewer.")
    low: bool
    on_list: bool = Field(
        description="On the shopping list: while it is low, unless a person changed that."
    )


class SupplyList(ApiModel):
    """Every supply, shared by every profile."""

    supplies: list[SupplyState]

    @classmethod
    def from_core(cls, found: list[SupplyStatus]) -> Self:
        return cls(
            supplies=[
                SupplyState(
                    item=one.item,
                    count=one.count,
                    low_level=one.low_level,
                    low=one.low,
                    on_list=one.on_list,
                )
                for one in found
            ]
        )


class SupplyChange(ApiModel):
    """What to change. A field left out or `null` stays as it is."""

    count: int | None = Field(
        default=None, ge=0, le=MAX_SUPPLY, description="How many are left now."
    )
    was: int | None = Field(
        default=None,
        description="With `count`: the count the person saw, `null` when there was none. If it "
        "has changed, nothing is saved.",
    )
    low_level: int | None = Field(default=None, ge=0, le=MAX_SUPPLY)
    on_list: bool | None = Field(
        default=None,
        description="Put it on the shopping list, or take it off, until it is restocked.",
    )
    profile_id: str | None = Field(default=None, max_length=32, description=_WHO)


class LowBeansLevel(ApiModel):
    """The grams below which a bag is low."""

    grams: float = Field(description="From 0 to 5000. 0 means a bag is never low.")
    profile_id: str | None = Field(default=None, max_length=32, description=_WHO)


# --- Errors -----------------------------------------------------------------


class ErrorField(ApiModel):
    """One field of the request that is wrong, so a screen can show the problem next to it."""

    field: str = Field(
        description="Where it is in the request body, such as `dose_g`, `pours` (how many), "
        "`pours.0.water_ml` (pours count from 0) or `bypass.temperature`.",
        examples=["pours.0.water_ml"],
    )
    message: str = Field(description="What is wrong with it, in plain words.")


class ErrorBody(ApiModel):
    """The one error format: a stable code and a plain message."""

    code: ErrorCode = Field(description="Stable: a code never changes meaning once released.")
    message: str = Field(description="A plain message for a person.")
    details: list[str] = Field(
        description="Extra lines, such as each limit a recipe failed. Often empty."
    )
    fields: list[ErrorField] = Field(
        default_factory=list,
        description="The field each problem is in, where there is one: each limit a recipe "
        "failed, or each part of a request that doesn't match the models (#42). Often empty.",
    )


class ErrorResponse(ApiModel):
    """Every error response from API v1."""

    error: ErrorBody


# --- Profiles (#26) -----------------------------------------------------------


class Profile(ApiModel):
    """One profile and what it keeps of its own. Beans, the machine and the schedule
    are shared, so they aren't here."""

    id: str = Field(description="The profile's id, such as `hakim`.")
    name: str = Field(description="The name a person taps on the Pi.")
    role: ProfileRole = Field(
        description="`owner` (Hakim, the admin), `member` (his brother) or `guest`."
    )
    admin: bool = Field(description="True for the owner, who sets up the Pi.")
    keeps_data: bool = Field(
        description="False for the guest, who keeps no favourites, usual, language or history."
    )
    language: Language = Field(description="`en` or `ar` (right to left).")
    usual_recipe_id: str | None = Field(
        description='The recipe "brew my usual" brews, from this profile\'s own synced '
        "recipes; `null` until one is picked."
    )
    favourite_recipe_ids: list[str] = Field(description="First marked first.")
    has_xbloom_account: bool = Field(
        description="True once the profile has its own xBloom account linked. The login "
        "itself stays in the Pi-only secrets file."
    )
    caffeine_cut_off_hour: int | None = Field(
        description="The hour at home after which Finjan suggests decaf (#78); `null` for never."
    )
    rinse_ml: int | None = Field(
        description="The water of the filter rinse offered before each brew (#160); `null` for "
        "no rinse."
    )

    @classmethod
    def from_core(cls, profile: CoreProfile) -> Self:
        return cls(
            id=profile.id,
            name=profile.name,
            role=profile.role,
            admin=profile.is_admin,
            keeps_data=profile.keeps_data,
            language=profile.language,
            usual_recipe_id=profile.usual_recipe_id,
            favourite_recipe_ids=list(profile.favourite_recipe_ids),
            has_xbloom_account=profile.has_xbloom_account,
            caffeine_cut_off_hour=profile.caffeine_cut_off_hour,
            rinse_ml=profile.rinse_ml,
        )


class ProfileList(ApiModel):
    """Every profile, as the Pi lists them: Hakim, his brother, the guest."""

    profiles: list[Profile]


class SetupProfile(ApiModel):
    """Status that never contains an xBloom email or password."""

    id: str
    name: str
    connected: bool = Field(description="An xBloom login is saved for this profile.")
    last_success_at: datetime | None = Field(description="Latest successful sync, in UTC.")
    sync_error: str | None = Field(description="Error reported by the latest sync.")

    @classmethod
    def from_core(cls, profile: CoreSetupProfile) -> Self:
        return cls(
            id=profile.id,
            name=profile.name,
            connected=profile.connected,
            last_success_at=None
            if profile.last_success_at is None
            else _utc(profile.last_success_at),
            sync_error=profile.sync_error,
        )


class OwnerSetup(ApiModel):
    profiles: list[SetupProfile]


class SetupName(ApiModel):
    name: str = Field(min_length=1, max_length=64)


class SetupAccount(ApiModel):
    email: SecretStr = Field(min_length=3, max_length=254)
    password: SecretStr = Field(min_length=1, max_length=1024)


class AiConnection(ApiModel):
    """One AI a key can be saved for. Never says the key."""

    ai: ConnectableAi = Field(description="`gemini`, the default, or `claude`.")
    connected: bool = Field(description="A key is saved for this AI.")
    in_use: bool = Field(
        description="This is the AI that answers. With both connected, it is Gemini."
    )


class AiSetup(ApiModel):
    """The hub's AI keys: one set for every profile."""

    connections: list[AiConnection]

    @classmethod
    def from_core(cls, connections: list[CoreAiConnection]) -> Self:
        return cls(
            connections=[
                AiConnection(ai=found.ai, connected=found.connected, in_use=found.in_use)
                for found in connections
            ]
        )


class AiKey(ApiModel):
    key: SecretStr = Field(
        min_length=1, max_length=512, description="An API key. Never a subscription sign-in."
    )


class ChatTurn(ApiModel):
    role: Literal["user", "assistant"] = Field(
        description="`user` for the person, `assistant` for Gahwaji."
    )
    text: str = Field(min_length=1, max_length=20_000)


class Chat(ApiModel):
    """A conversation with Gahwaji, oldest first. The last turn is the question to answer."""

    messages: list[ChatTurn] = Field(
        min_length=1,
        max_length=21,
        description="The person and Gahwaji in turn. The person has the first and last.",
    )

    @field_validator("messages")
    @classmethod
    def _in_turn(cls, messages: list[ChatTurn]) -> list[ChatTurn]:
        roles = [turn.role for turn in messages]
        if len(roles) % 2 == 0 or roles != (["user", "assistant"] * len(roles))[: len(roles)]:
            raise ValueError("The person and Gahwaji must take turns, the person first and last.")
        return messages

    def to_core(self) -> list[AiMessage]:
        return [AiMessage(turn.role, turn.text) for turn in self.messages]


class UsualChoice(ApiModel):
    """The recipe to make a profile's usual."""

    recipe_id: str = RECIPE_ID_FIELD


class LanguageChoice(ApiModel):
    """The language for a profile's screens and messages."""

    language: Language = Field(description="`en` or `ar`.")


# --- Guest mode (#38) -----------------------------------------------------------


class GuestMenu(ApiModel):
    """The guest menu: the short list of Hakim's recipes a guest brews from (FR-06)."""

    recipes: list[RecipeSummary] = Field(
        description="In the order Hakim added them, brewable or not. Each is Hakim's own "
        "synced recipe; the guest screen shows only the brewable ones."
    )
    most: int = Field(description="The most recipes the guest menu holds.")

    @classmethod
    def from_core(cls, recipes: list[LocalRecipe], most: int) -> Self:
        return cls(recipes=[RecipeSummary.from_core(local) for local in recipes], most=most)


# --- The activity log (#27) ---------------------------------------------------


class ActivityEntry(ApiModel):
    """One core action: what was done, when, for which profile, from which surface and,
    where an AI was involved, which AI."""

    id: int = Field(description="The entry's id. Newer entries have higher ids.")
    at: datetime = Field(description="When the action ended, in UTC.")
    action: ActivityAction = Field(description="What was asked for.")
    profile: str = Field(description="The profile the action was for, such as `hakim`.")
    surface: Surface = Field(description="Where it was asked for, as the request said.")
    ai: AiName | None = Field(
        description="The AI involved, as the request said; `null` where none was."
    )
    ok: bool = Field(description="True when the action did what was asked.")
    outcome: str = Field(
        description="`done`, or the stable error code the action failed with, such as "
        "`not_on_standby`."
    )
    recipe_id: str | None = Field(description="The recipe the action was about, if any.")
    request_id: int | None = Field(
        description="The brew queue's id for a brew request the action made or cancelled."
    )
    brew_id: int | None = Field(
        description="The brew in history, once the request has one. A request that "
        "waited in the queue gets it when its turn comes."
    )
    detail: str | None = Field(description="One short value more, such as the language set.")

    @classmethod
    def from_core(cls, entry: CoreActivityEntry) -> Self:
        return cls(
            id=entry.id,
            at=_utc(entry.at),
            action=entry.action,
            profile=entry.profile,
            surface=entry.source.surface,
            ai=entry.source.ai,
            ok=entry.ok,
            outcome=entry.outcome,
            recipe_id=entry.recipe_id,
            request_id=entry.request_id,
            brew_id=entry.brew_id,
            detail=entry.detail,
        )


class ActivityLog(ApiModel):
    """The activity log, newest first."""

    entries: list[ActivityEntry]


# --- Phones (#30) -------------------------------------------------------------


class SignInCodeAsk(ApiModel):
    """Which profile the next phone signs in to."""

    profile: str = Field(
        min_length=1, max_length=32, description="The profile's id, such as `hakim`."
    )


class SignInCode(ApiModel):
    """A one-time code for one phone to sign in, shown once on the Pi."""

    code: str = Field(description=f"{CODE_DIGITS} digits, typed once on the phone.")
    profile: str = Field(description="The profile the phone signs in to.")
    expires_at: datetime = Field(description="When the code stops working, in UTC.")

    @classmethod
    def from_core(cls, made: CoreSignInCode) -> Self:
        return cls(code=made.code, profile=made.profile, expires_at=_utc(made.expires_at))


class PhoneSignInAsk(ApiModel):
    """The code from the Pi, typed on the phone."""

    code: str = Field(
        pattern=rf"^[0-9]{{{CODE_DIGITS}}}$",
        description=f"The {CODE_DIGITS}-digit code the Pi showed.",
    )


class Phone(ApiModel):
    """One phone signed in to a profile. Its secret is never shown."""

    id: int = Field(description="The hub's id for the phone.")
    profile: str = Field(description="The profile the phone belongs to.")
    signed_in_at: datetime = Field(description="When the phone signed in, in UTC.")
    last_seen_at: datetime = Field(description="When the phone last opened Finjan, in UTC.")
    ai: AiName | None = Field(
        description="The AI this link is for, on a computer; `null` for a phone."
    )

    @classmethod
    def from_core(cls, phone: CorePhone) -> Self:
        return cls(
            id=phone.id,
            profile=phone.profile,
            signed_in_at=_utc(phone.signed_in_at),
            last_seen_at=_utc(phone.last_seen_at),
            ai=phone.ai,
        )


class ThisPhone(ApiModel):
    """The phone asking, the profile it belongs to, and that profile's usual."""

    phone: Phone
    profile: Profile
    usual: RecipeSummary | None = Field(
        description="The profile's usual, which `POST /phone/usual/brews` brews (#34); "
        "`null` until the profile picks one."
    )


class UsualBrewStart(ApiModel):
    """A brew of this phone's usual: only the person's ready check answer. The recipe
    is the profile's usual, and the profile is the phone's own."""

    ready: ReadyAnswer | None = Field(
        default=None,
        description="The ready check answer. It counts when the brew's turn comes at once; "
        "with none, that brew doesn't start (`not_ready`). A brew that waits in the queue "
        "is asked again when its turn comes, at `POST /queue/{request_id}/ready`.",
    )


class PhoneList(ApiModel):
    """Every signed-in phone, in the Pi's profile order."""

    phones: list[Phone]


class BackupRunSummary(ApiModel):
    """One run of the daily backup to the backup repo (#48)."""

    trigger: BackupTrigger = Field(description="`daily`, or `by hand` from `finjan-backup`.")
    started_at: datetime = Field(description="UTC.")
    finished_at: datetime = Field(description="UTC.")
    ok: bool
    error_code: BackupErrorCode | None = Field(
        description="Why the run failed, as a stable code; `null` when it worked."
    )
    error: str | None = Field(
        description="Why the run failed, for a person; `null` when it worked."
    )
    commit: str | None = Field(description="The commit pushed to the backup repo, when it worked.")
    size_bytes: int | None = Field(description="How big the exported data was.")

    @classmethod
    def from_core(cls, run: BackupRun) -> Self:
        return cls(
            trigger=run.trigger,
            started_at=_utc(run.started_at),
            finished_at=_utc(run.finished_at),
            ok=run.ok,
            error_code=run.error_code,
            error=run.error,
            commit=run.commit,
            size_bytes=run.size_bytes,
        )


class BackupState(ApiModel):
    """The daily backup: whether it is failing, when it last worked, and its newest runs."""

    failing: bool = Field(description="True when the newest run failed.")
    last_ok_at: datetime | None = Field(description="UTC. `null` before the first good backup.")
    runs: list[BackupRunSummary] = Field(description="Newest first, up to 30.")

    @classmethod
    def from_core(cls, status: BackupStatus) -> Self:
        return cls(
            failing=status.failing,
            last_ok_at=None if status.last_ok_at is None else _utc(status.last_ok_at),
            runs=[BackupRunSummary.from_core(run) for run in status.runs],
        )


# --- Recipes made in Finjan (#42) ---------------------------------------------

_WHOLE = "A whole number; anything else is refused by the limits check."


class PourDraft(ApiModel):
    """One pour of a recipe being made or changed."""

    water_ml: float = Field(description="Water in ml.")
    temperature: float | SpecialTemperature = Field(
        description="Whole degrees Celsius, or `room temperature` or `boiling point`."
    )
    pattern: PourPattern = Field(description="`center`, `spiral` or `ring`.")
    flow_ml_s: float = Field(description="Flow rate in ml per second.")
    pause_s: float = Field(default=0, description=f"Pause after the pour, in seconds. {_WHOLE}")
    agitate_before: bool = False
    agitate_after: bool = Field(
        default=False, description="Agitation works only with the `spiral` pattern."
    )

    def to_core(self) -> Pour:
        return Pour(
            water_ml=self.water_ml,
            temperature=_degrees(self.temperature),
            pattern=self.pattern,
            flow_ml_s=self.flow_ml_s,
            pause_s=_whole(self.pause_s),
            agitate_before=self.agitate_before,
            agitate_after=self.agitate_after,
        )


class BypassDraft(ApiModel):
    """Water added straight to the cup, not through the coffee."""

    water_ml: float = Field(description="Water in ml.")
    temperature: float | SpecialTemperature = Field(
        description="Whole degrees Celsius, or `room temperature` or `boiling point`."
    )

    def to_core(self) -> Bypass:
        return Bypass(water_ml=self.water_ml, temperature=_degrees(self.temperature))


class RecipeDraft(ApiModel):
    """A recipe to make or change in Finjan. The hub checks it against the machine's
    limits before it saves it (NFR-01); one outside them is refused with
    `recipe_outside_limits`, naming each field that failed in `fields`."""

    name: str = Field(min_length=1, max_length=200, description="What the recipe is called.")
    dripper: DripperType = Field(description="`omni`, `other`, `xpod` or `tea`.")
    dose_g: float = Field(description="Coffee or tea in grams.")
    ratio: float = Field(description="The N in 1:N, water to coffee.")
    grind: float = Field(description=f"1 (finest) to 80, or 0 to skip the grinder. {_WHOLE}")
    grinder_speed_rpm: float = Field(description=f"Grinder speed in RPM. {_WHOLE}")
    pours: list[PourDraft] = Field(
        max_length=20, description="In order. The limits check says how many the machine takes."
    )
    bypass: BypassDraft | None = Field(default=None, description="`null` for no bypass.")
    ice_g: float = Field(default=0, allow_inf_nan=False, description=_ICE)

    def to_core(self) -> Recipe:
        return Recipe(
            name=self.name.strip() or self.name,
            dripper=self.dripper,
            dose_g=self.dose_g,
            ratio=self.ratio,
            grind=_whole(self.grind),
            grinder_speed_rpm=_whole(self.grinder_speed_rpm),
            pours=tuple(pour.to_core() for pour in self.pours),
            bypass=None if self.bypass is None else self.bypass.to_core(),
            ice_g=self.ice_g,
        )


def _whole(value: float) -> int:
    """A whole number as an int. Anything else is kept, so the limits check refuses it."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value  # type: ignore[return-value]  # the check names the value that failed


def _degrees(value: float | SpecialTemperature) -> Temperature:
    if isinstance(value, SpecialTemperature):
        return value
    return _whole(value)


class MadeRecipeInXBloom(ApiModel):
    """How a recipe made in Finjan stands in its maker's own xBloom account (#44)."""

    state: XBloomState = Field(
        description="`written`: the newest save is in the account and shows in the maker's "
        "xBloom app. `waiting`: it goes there at this profile's next sync, which a save starts "
        "at once. `failed`: the last try failed; the recipe stays in Finjan and is tried again "
        "at the next sync. `no_account`: the profile has no xBloom account linked yet."
    )
    account_recipe_id: str | None = Field(
        description="The recipe's id in the account once written, as the brew list knows it."
    )
    written_at: datetime | None = Field(description="UTC. When the last write worked.")
    error: str | None = Field(description="Why the last try failed, for a person, when `failed`.")
    failed_at: datetime | None = Field(description="UTC. When that try failed.")

    @classmethod
    def from_core(cls, copy: CoreXBloomCopy) -> Self:
        return cls(
            state=copy.state,
            account_recipe_id=copy.account_recipe_id,
            written_at=None if copy.written_at is None else _utc(copy.written_at),
            error=copy.error,
            failed_at=None if copy.failed_at is None else _utc(copy.failed_at),
        )


class MadeRecipe(ApiModel):
    """A recipe a person made in Finjan. It belongs to the profile that made it."""

    id: int = Field(description="The recipe's id in Finjan.")
    profile: str = Field(description="The profile that made it. Only it can change the recipe.")
    name: str
    settings: RecipeSettings
    made_at: datetime = Field(description="UTC.")
    changed_at: datetime = Field(description="UTC. The last save.")
    version: int = Field(
        ge=1,
        description="The number of the newest version, which is what this holds (#43). "
        "1 when the recipe is made, then one more for each change or restore.",
    )
    xbloom: MadeRecipeInXBloom = Field(
        description="How the recipe stands in the maker's own xBloom account (FR-13)."
    )

    @classmethod
    def from_core(cls, made: CoreMadeRecipe) -> Self:
        return cls(
            id=made.id,
            profile=made.profile,
            name=made.name,
            settings=RecipeSettings.from_core(made.recipe),
            made_at=_utc(made.made_at),
            changed_at=_utc(made.changed_at),
            version=made.version,
            xbloom=MadeRecipeInXBloom.from_core(made.xbloom),
        )


class MadeRecipeVersion(ApiModel):
    """One saved version of a recipe made in Finjan (#43, FR-16). A version never changes."""

    recipe_id: int = Field(description="The recipe's id in Finjan.")
    number: int = Field(
        ge=1, description="1 for the recipe as it was made, then one more for each save."
    )
    name: str = Field(description="The recipe's name in this version.")
    settings: RecipeSettings
    saved_at: datetime = Field(description="UTC.")
    saved_by: str = Field(description="The profile that saved it.")
    surface: Surface | None = Field(
        description="Where it was saved from, as the request said. None for a recipe made "
        "before Finjan kept versions."
    )
    ai: AiName | None = Field(description="The AI involved, where one was.")
    restored_from: int | None = Field(
        description="The earlier version this one restored, or none when it was made or changed."
    )

    @classmethod
    def from_core(cls, version: CoreMadeRecipeVersion) -> Self:
        return cls(
            recipe_id=version.recipe_id,
            number=version.number,
            name=version.name,
            settings=RecipeSettings.from_core(version.recipe),
            saved_at=_utc(version.saved_at),
            saved_by=version.saved_by,
            surface=version.surface,
            ai=version.ai,
            restored_from=version.restored_from,
        )


class MadeRecipeVersionList(ApiModel):
    """Every version of one recipe made in Finjan, newest first. The first is the recipe now."""

    versions: list[MadeRecipeVersion]


class MadeRecipeList(ApiModel):
    """Every recipe one profile made in Finjan, by name."""

    recipes: list[MadeRecipe]


# --- Recipes from a share link or its QR code (#45) --------------------------


class SharedLink(ApiModel):
    """What a person pasted, or what a QR code held: an xBloom share link or a share message."""

    link: str = Field(
        min_length=1,
        max_length=2000,
        description="An xBloom share link, a share message with one in it, or a bare share id.",
        examples=["https://share-h5.xbloom.com/?id=7G6KCNhtht2+zWbf9U7Vnw=="],
    )


class SharedRecipePreview(ApiModel):
    """A shared recipe as saving would add it. Nothing is saved yet."""

    share_id: str = Field(description="The recipe's id in its share link.")
    name: str
    settings: RecipeSettings
    can_save: bool = Field(
        description="True when saving would add it as it is. False while a setting is outside "
        "the machine's limits or can't be read: saving refuses it then."
    )
    problems: list[ErrorField] = Field(
        description="Each setting outside the machine's limits, named by field as an error's "
        "`fields` are. Empty when it is inside them."
    )
    unreadable: list[str] = Field(
        description="What Finjan couldn't read in xBloom's copy, in plain words. Usually empty."
    )

    @classmethod
    def from_core(cls, preview: CoreSharedPreview) -> Self:
        return cls(
            share_id=preview.share_id,
            name=preview.recipe.name,
            settings=RecipeSettings.from_core(preview.recipe),
            can_save=preview.can_save,
            problems=[ErrorField(field=v.field, message=str(v)) for v in preview.violations],
            unreadable=list(preview.unreadable),
        )


class QrCodeText(ApiModel):
    """What a picture's QR code holds."""

    link: str = Field(
        description="The code's text. Preview it as a share link: the hub doesn't check it here."
    )


class RestoreTableCount(ApiModel):
    """One table's rows, as the restore test compared them (#49)."""

    table: str
    backup: int | None = Field(
        description="Rows in the backup's manifest; `null` when the backup has no such table."
    )
    restored: int | None = Field(
        description="Rows in the restored copy, brought up to this hub's migrations."
    )
    live: int | None = Field(
        description="Rows in the live database now; `null` when it has no such table."
    )

    @classmethod
    def from_core(cls, count: TableCount) -> Self:
        return cls(table=count.table, backup=count.backup, restored=count.restored, live=count.live)


class RestoreRunSummary(ApiModel):
    """One run of the weekly restore test (#49)."""

    trigger: RestoreTrigger = Field(
        description="`weekly`, or `by hand` from `finjan-restore-test`."
    )
    started_at: datetime = Field(description="UTC.")
    finished_at: datetime = Field(description="UTC.")
    ok: bool = Field(description="True when the backup rebuilt a working hub.")
    error_code: RestoreErrorCode | None = Field(
        description="Why the run failed, as a stable code; `null` when it passed."
    )
    error: str | None = Field(
        description="Why the run failed, for a person; `null` when it passed."
    )
    commit: str | None = Field(description="The backup commit it restored, once it had one.")
    exported_at: datetime | None = Field(description="UTC. When that backup was made.")
    tables: list[RestoreTableCount] = Field(
        description="The record counts it compared, by table; empty when it stopped before."
    )

    @classmethod
    def from_core(cls, run: RestoreRun) -> Self:
        return cls(
            trigger=run.trigger,
            started_at=_utc(run.started_at),
            finished_at=_utc(run.finished_at),
            ok=run.ok,
            error_code=run.error_code,
            error=run.error,
            commit=run.commit,
            exported_at=None if run.exported_at is None else _utc(run.exported_at),
            tables=[RestoreTableCount.from_core(count) for count in run.tables],
        )


class RestoreTestState(ApiModel):
    """The weekly restore test: whether it is failing, when it last passed, its newest runs."""

    failing: bool = Field(description="True when the newest run failed.")
    last_ok_at: datetime | None = Field(description="UTC. `null` before the first pass.")
    runs: list[RestoreRunSummary] = Field(description="Newest first, up to 30.")

    @classmethod
    def from_core(cls, status: RestoreStatus) -> Self:
        return cls(
            failing=status.failing,
            last_ok_at=None if status.last_ok_at is None else _utc(status.last_ok_at),
            runs=[RestoreRunSummary.from_core(run) for run in status.runs],
        )


# --- Gahwaji's cards (#71) --------------------------------------------------------


class CardBag(ApiModel):
    """The bag a card would add."""

    name: str
    weight_g: float
    origin: str | None
    roast_date: date | None
    price: float | None
    rest_from_days: int | None
    rest_to_days: int | None


class CardAdjustment(ApiModel):
    """The one change a taste complaint gets. `recipe` already has it."""

    setting: Literal["grind", "temperature", "ratio"]
    by: float = Field(
        description="Grind steps, degrees Celsius for every pour, or the N in 1:N. Below 0 is "
        "finer, cooler or less water."
    )


class Card(ApiModel):
    """What Gahwaji would do. Nothing happens until its person confirms it."""

    id: str
    action: Literal["brew", "save_recipe", "add_beans", "remember_taste"]
    name: str = Field(description="The recipe's or the beans' name, or the taste note.")
    recipe_id: str | None = Field(description="The recipe to brew; `null` for the others.")
    recipe: RecipeSettings | None = Field(
        description="Everything that would be brewed or saved; `null` for beans."
    )
    water_ml: float | None = Field(description="All the water a cup of `recipe` takes.")
    one_time: OneTimeChange | None = Field(
        description="Set when the brew has another dose and ratio, for this one cup only."
    )
    changes: str | None = Field(
        description="The saved recipe this would change, by its name now; `null` otherwise."
    )
    adjusts: CardAdjustment | None = Field(
        description="The one setting the recipe coach would change (#92); `null` otherwise."
    )
    bag: CardBag | None
    then_brew: bool = Field(
        description="True when Confirm saves the recipe, writes it to the person's xBloom "
        "account and then gives the brew's own card, in that order."
    )

    @classmethod
    def from_core(cls, card: CoreCard) -> Self:
        recipe, bag = card.recipe, card.bag
        named = recipe or bag
        return cls(
            id=card.id,
            action=card.tool,
            name=(card.note or "") if named is None else named.name,
            recipe_id=card.recipe_id,
            recipe=None if recipe is None else RecipeSettings.from_core(recipe),
            water_ml=None if recipe is None else recipe.water_ml,
            one_time=None
            if card.change is None
            else OneTimeChange(dose_g=card.change.dose_g, ratio=card.change.ratio),
            changes=None if card.changes is None else card.changes.recipe.name,
            adjusts=None
            if card.adjusts is None
            else CardAdjustment(setting=card.adjusts.setting, by=card.adjusts.by),
            then_brew=card.then_brew,
            bag=None
            if bag is None
            else CardBag(
                name=bag.name,
                weight_g=bag.weight_g,
                origin=bag.origin,
                roast_date=bag.roast_date,
                price=bag.price,
                rest_from_days=bag.rest_from_days,
                rest_to_days=bag.rest_to_days,
            ),
        )


class DialInStart(ApiModel):
    recipe_id: str = RECIPE_ID_FIELD


class DialInCup(ApiModel):
    grind: int
    brew_id: int | None = Field(description="Its brew; `null` while it still has to be brewed.")
    score: int | None = Field(description="Its rating, 1 to 5; `null` while it isn't rated.")


class DialInNext(ApiModel):
    """The test cup to brew now, with everything that would be brewed."""

    recipe_id: str
    name: str
    recipe: RecipeSettings
    water_ml: float
    by: int = Field(description="Its grind against the first cup's. Below 0 is finer.")


class DialIn(ApiModel):
    """Three test cups of one bean that differ only in grind (#93)."""

    bean: str
    bag_id: int
    of: int = Field(description="How many cups there are in all.")
    cups: list[DialInCup] = Field(
        description="The cups planned so far. The next is planned once the last is rated."
    )
    next: DialInNext | None = Field(
        description="`null` while a cup waits for its rating, and once all are rated."
    )
    best: int | None = Field(description="The best cup's place in `cups`, once all are rated.")


class DialInState(ApiModel):
    dial_in: DialIn | None = Field(description="`null` when this person has none open.")

    @classmethod
    def from_core(cls, state: tuple[CoreDialIn, CoreRecipe | None] | None) -> Self:
        if state is None:
            return cls(dial_in=None)
        found, recipe = state
        cups = [DialInCup(grind=c.grind, brew_id=c.brew_id, score=c.score) for c in found.cups]
        return cls(
            dial_in=DialIn(
                bean=found.bean,
                bag_id=found.bag_id,
                of=CUPS,
                cups=cups,
                next=None
                if recipe is None
                else DialInNext(
                    recipe_id=found.recipe_id,
                    name=recipe.name,
                    recipe=RecipeSettings.from_core(recipe),
                    water_ml=recipe.water_ml,
                    by=recipe.grind - found.cups[0].grind,
                ),
                best=found.best,
            )
        )


class BlindTestStart(ApiModel):
    recipe_ids: tuple[str, str] = Field(
        description="Two of this person's recipes, with the same dripper and dose."
    )


class BlindChoice(ApiModel):
    id: str
    name: str
    dripper: str
    dose_g: float


class BlindCup(ApiModel):
    brew_id: int | None = Field(description="Its brew; `null` while it still has to be brewed.")
    score: int | None = Field(description="Its rating, 1 to 5; `null` while it isn't rated.")


class BlindTest(ApiModel):
    """An open blind taste test (#102). It never says which cup is which."""

    recipes: list[str] = Field(description="The two recipes, by name: not in the cups' order.")
    cups: list[BlindCup] = Field(description="Cup A, then cup B.")
    next: int | None = Field(description="The place in `cups` to brew next, or `null`.")
    recipe_id: str | None = Field(description="The stand-in the next cup is brewed under.")
    water_ml: float = Field(description="The most water either cup takes.")


class BlindResult(ApiModel):
    """A finished test, revealed: cup A first."""

    started_at: datetime
    recipes: list[str]
    scores: list[int]


class BlindTestState(ApiModel):
    test: BlindTest | None = Field(description="`null` when this person has none open.")
    choices: list[BlindChoice] = Field(
        description="The recipes that can be compared: each has at least one other with the "
        "same dripper and dose."
    )
    results: list[BlindResult] = Field(description="Finished tests, newest first.")

    @classmethod
    def from_core(
        cls,
        state: tuple[CoreBlindTest | None, list[CoreBlindResult]],
        choices: list[LocalRecipe],
    ) -> Self:
        found, results = state
        test = None
        if found is not None:
            cup = found.to_brew
            test = BlindTest(
                recipes=list(found.recipes),
                cups=[BlindCup(brew_id=one.brew_id, score=one.score) for one in found.cups],
                next=None if cup is None else found.cups.index(cup),
                recipe_id=None if cup is None else cup.stand_in,
                water_ml=found.water_ml,
            )
        return cls(
            test=test,
            choices=[
                BlindChoice(
                    id=one.account_recipe_id,
                    name=one.name,
                    dripper=str(one.recipe.dripper),
                    dose_g=one.recipe.dose_g,
                )
                for one in choices
            ],
            results=[
                BlindResult(
                    started_at=one.started_at,
                    recipes=list(one.recipes),
                    scores=list(one.scores),
                )
                for one in results
            ],
        )


class RecipeSend(ApiModel):
    recipe_id: str = RECIPE_ID_FIELD
    version: AwareDatetime = Field(
        description="The recipe's `changed_at` as this phone shows it. A recipe changed since "
        "is refused with `recipe_changed`."
    )


class SentRecipe(ApiModel):
    """A recipe waiting on the Pi, exactly as it was sent (#179)."""

    id: int = Field(description="New for each send. The Pi names it to brew.")
    recipe_id: str
    name: str
    recipe: RecipeSettings
    water_ml: float = Field(description="All the water a cup of it takes from the tank.")
    version: datetime = Field(description="When this version was last changed (UTC).")
    newer_version: bool = Field(description="True when the saved recipe changed after the send.")
    expires_at: datetime = Field(description="When it leaves the Pi by itself (UTC).")


class SentRecipeState(ApiModel):
    sent: SentRecipe | None = Field(description="`null` when nothing waits for this person.")

    @classmethod
    def from_core(cls, state: tuple[CoreSentRecipe, bool] | None) -> Self:
        if state is None:
            return cls(sent=None)
        found, newer = state
        return cls(
            sent=SentRecipe(
                id=found.id,
                recipe_id=found.recipe_id,
                name=found.recipe.name,
                recipe=RecipeSettings.from_core(found.recipe),
                water_ml=found.recipe.water_ml,
                version=found.version,
                newer_version=newer,
                expires_at=found.expires_at,
            )
        )


class SentRecipeBrew(ApiModel):
    """A tap of Brew on the Pi, for the recipe waiting there."""

    sent_id: int = Field(ge=1, description="The `id` of the sent recipe on the Pi's screen.")
    ready: ReadyAnswer | None = Field(
        default=None, description="The ready check answer, as for `POST /brews`."
    )


class ChatAnswer(ApiModel):
    text: str = Field(description="Gahwaji's answer, as plain text. Can be empty with a card.")
    card: Card | None = Field(description="What it would do, for the person to confirm.")
    did: Literal["stopped", "nothing_to_stop", "next"] | None = Field(
        description="What the hub answered by itself, with no AI (#90): it stopped this person's "
        "running brew, they had none, or `queue` says what is next. `text` is empty then."
    )
    queue: BrewQueueState | None = Field(description="With `next`: the brew queue now.")

    @classmethod
    def from_core(cls, reply: ChatReply) -> Self:
        return cls(
            text=reply.text,
            card=None if reply.card is None else Card.from_core(reply.card),
            did=reply.did,
            queue=None if reply.queue is None else BrewQueueState.from_core(reply.queue),
        )


class CardConfirm(ApiModel):
    """The person's tap on Confirm."""

    ready: ReadyAnswer | None = Field(
        default=None, description="For a brew: what the person says is in place."
    )


class CardResult(ApiModel):
    """What became of a card."""

    brew: BrewRequest | None = Field(description="The brew it asked for; `null` for the others.")
    can_undo: bool
    next: Card | None = Field(
        description="After a `then_brew` card: the brew to confirm with the ready check. "
        "`null` means the recipe is saved but isn't in xBloom, so nothing brews."
    )

    @classmethod
    def from_core(cls, done: Confirmed) -> Self:
        return cls(
            brew=None if done.brew is None else BrewRequest.from_core(done.brew),
            can_undo=done.can_undo,
            next=None if done.next is None else Card.from_core(done.next),
        )


class TasteNote(ApiModel):
    """One thing Gahwaji remembers about this person's taste (#74)."""

    id: int
    note: str
    saved_at: datetime


class TasteNotes(ApiModel):
    notes: list[TasteNote] = Field(description="This person's own, oldest first.")

    @classmethod
    def from_core(cls, notes: list[CoreTasteNote]) -> Self:
        return cls(
            notes=[TasteNote(id=n.id, note=n.note, saved_at=_utc(n.saved_at)) for n in notes]
        )
