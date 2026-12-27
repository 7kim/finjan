"""The typed models of every request and response in API v1 (NFR-25).

These are the API's own shapes, built from core's results. Each model
forbids extra fields, so the OpenAPI document says exactly what a response
holds and the contract tests catch anything more.
"""

import math
from datetime import UTC, datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field

from finjan.core.about import HubInfo
from finjan.core.errors import ErrorCode
from finjan.core.machine import MachineStatus
from finjan.core.recipes import (
    Bypass,
    DripperType,
    Pour,
    PourPattern,
    Recipe,
    SpecialTemperature,
    Temperature,
)
from finjan.core.sync import LocalRecipe, SyncResult, SyncRun, SyncTrigger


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
    firmware: str | None = Field(
        description="The firmware version read on the last connect; `null` before the first.",
        examples=["V12.0D.500"],
    )
    busy: bool = Field(description="True while a brew runs.")

    @classmethod
    def from_core(cls, status: MachineStatus) -> Self:
        return cls(connected=status.connected, firmware=status.firmware, busy=status.busy)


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
        "last_seen_at": _utc(local.last_seen_at),
        "changed_at": _utc(local.changed_at),
    }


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
    """Every local recipe by name, brewable or not, and the newest sync run."""

    recipes: list[RecipeSummary]
    last_sync: SyncRunSummary | None = Field(description="`null` before the first sync.")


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
        )


# --- Errors -----------------------------------------------------------------


class ErrorBody(ApiModel):
    """The one error format: a stable code and a plain message."""

    code: ErrorCode = Field(description="Stable: a code never changes meaning once released.")
    message: str = Field(description="A plain message for a person.")
    details: list[str] = Field(
        description="Extra lines, such as each limit a recipe failed. Often empty."
    )


class ErrorResponse(ApiModel):
    """Every error response from API v1."""

    error: ErrorBody
