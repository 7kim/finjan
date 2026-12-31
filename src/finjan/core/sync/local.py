"""The local copies of synced recipes: the source of truth for brewing (NFR-14).

Brewing reads a recipe from here, never from the xBloom account, so an xBloom
outage or a failed sync doesn't stop a brew.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from finjan.core.errors import CoreError, ErrorCode
from finjan.core.recipes import (
    Bypass,
    CheckedRecipe,
    DripperType,
    OneTimeChange,
    Pour,
    PourPattern,
    Recipe,
    RecipeSource,
    SpecialTemperature,
    Temperature,
    check_before_send,
    scale_recipe,
)
from finjan.core.storage import RecipeSyncRunRow, SyncedRecipeRow
from finjan.core.sync.convert import known

DEFAULT_PROFILE = "hakim"
"""Hakim's profile: the one stage 1 synced, and the default for the stage 1 calls.

Every profile with its own xBloom account syncs into its own list (#41,
``finjan.core.profiles.ProfileSyncs``)."""


class LocalRecipeNotFoundError(CoreError, LookupError):
    """There is no local copy of that recipe."""

    code = ErrorCode.RECIPE_NOT_FOUND


class RecipeNotBrewableError(CoreError, ValueError):
    """The local copy failed the limits check when it was synced, so it can't be brewed."""

    code = ErrorCode.RECIPE_NOT_BREWABLE

    def __init__(self, name: str, reason: str) -> None:
        self.name = name
        self.reason = reason
        super().__init__(f"Recipe {name!r} can't be brewed: {reason}", details=(reason,))


@dataclass(frozen=True)
class LocalRecipe:
    """One synced recipe as the Pi keeps it."""

    profile: str
    account_recipe_id: str
    recipe: Recipe
    brewable: bool
    not_brewable_reason: str | None
    """Which settings failed the limits check, and why. ``None`` when brewable."""
    in_account: bool
    """False once the recipe has left the xBloom account. The copy stays brewable."""
    last_seen_at: datetime
    changed_at: datetime

    @property
    def name(self) -> str:
        """The recipe's name."""
        return self.recipe.name


@dataclass(frozen=True)
class SyncRun:
    """One past run of the recipe sync."""

    profile: str
    trigger: str
    started_at: datetime
    finished_at: datetime
    ok: bool
    error: str | None
    fetched: int
    added: int
    updated: int
    unchanged: int
    not_brewable: int
    gone_from_account: int


# --- Finjan's recipe as JSON ------------------------------------------------


def _temperature_to_json(value: Temperature) -> object:
    return value.value if isinstance(value, SpecialTemperature) else value


def _temperature_from_json(value: Any) -> Temperature:  # noqa: ANN401 - JSON
    if isinstance(value, str):
        return known(SpecialTemperature, value)
    number: int | float = value
    return number


def recipe_to_json(recipe: Recipe) -> dict[str, Any]:
    """The recipe as plain JSON values, for the database."""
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
                "temperature": _temperature_to_json(pour.temperature),
                "pattern": str(pour.pattern),
                "flow_ml_s": pour.flow_ml_s,
                "pause_s": pour.pause_s,
                "agitate_before": pour.agitate_before,
                "agitate_after": pour.agitate_after,
            }
            for pour in recipe.pours
        ],
        "bypass": None
        if recipe.bypass is None
        else {
            "water_ml": recipe.bypass.water_ml,
            "temperature": _temperature_to_json(recipe.bypass.temperature),
        },
        # Left out when there is none, so the copies from before #174 stay the same.
        **({"ice_g": recipe.ice_g} if recipe.ice_g else {}),
    }


def recipe_from_json(data: Mapping[str, Any]) -> Recipe:
    """The recipe that :func:`recipe_to_json` wrote."""
    bypass = data.get("bypass")
    return Recipe(
        name=data["name"],
        dripper=known(DripperType, data["dripper"]),
        dose_g=data["dose_g"],
        ratio=data["ratio"],
        grind=data["grind"],
        grinder_speed_rpm=data["grinder_speed_rpm"],
        pours=tuple(
            Pour(
                water_ml=pour["water_ml"],
                temperature=_temperature_from_json(pour["temperature"]),
                pattern=known(PourPattern, pour["pattern"]),
                flow_ml_s=pour["flow_ml_s"],
                pause_s=pour["pause_s"],
                agitate_before=pour["agitate_before"],
                agitate_after=pour["agitate_after"],
            )
            for pour in data["pours"]
        ),
        bypass=None
        if bypass is None
        else Bypass(
            water_ml=bypass["water_ml"],
            temperature=_temperature_from_json(bypass["temperature"]),
        ),
        ice_g=data.get("ice_g", 0.0),
    )


# --- Reading the local copies -----------------------------------------------


def _local(row: SyncedRecipeRow) -> LocalRecipe:
    return LocalRecipe(
        profile=row.profile,
        account_recipe_id=row.account_recipe_id,
        recipe=recipe_from_json(row.recipe),
        brewable=row.brewable,
        not_brewable_reason=row.not_brewable_reason,
        in_account=row.in_account,
        last_seen_at=row.last_seen_at,
        changed_at=row.changed_at,
    )


def list_local_recipes(engine: Engine, profile: str = DEFAULT_PROFILE) -> list[LocalRecipe]:
    """Every local copy for ``profile``, by name, brewable or not."""
    with Session(engine) as session:
        rows = session.scalars(
            select(SyncedRecipeRow)
            .where(SyncedRecipeRow.profile == profile)
            .order_by(SyncedRecipeRow.name, SyncedRecipeRow.account_recipe_id)
        )
        return [_local(row) for row in rows]


def get_local_recipe(
    engine: Engine, account_recipe_id: str, profile: str = DEFAULT_PROFILE
) -> LocalRecipe:
    """The local copy of one recipe. Raises :class:`LocalRecipeNotFoundError`."""
    with Session(engine) as session:
        row = session.scalars(
            select(SyncedRecipeRow).where(
                SyncedRecipeRow.profile == profile,
                SyncedRecipeRow.account_recipe_id == account_recipe_id,
            )
        ).one_or_none()
        if row is None:
            msg = f"There is no local copy of recipe {account_recipe_id!r} for {profile}."
            raise LocalRecipeNotFoundError(msg)
        return _local(row)


def recipe_for_brewing(
    engine: Engine,
    account_recipe_id: str,
    profile: str = DEFAULT_PROFILE,
    change: OneTimeChange | None = None,
) -> CheckedRecipe:
    """The local copy of a recipe, checked again and ready to send to the machine.

    ``change`` scales it for this one cup (#171), before the check. The copy stays as it is.

    Never asks the xBloom account. Raises :class:`RecipeNotBrewableError` for a
    copy that failed the check at sync, and ``RecipeRefusedError`` if it fails
    the check now (for example after a change to the limits file).
    """
    local = get_local_recipe(engine, account_recipe_id, profile)
    if not local.brewable:
        raise RecipeNotBrewableError(local.name, local.not_brewable_reason or "unknown")
    recipe = local.recipe if change is None else scale_recipe(local.recipe, change)
    return check_before_send(recipe, RecipeSource.SYNC)


def last_sync_run(
    engine: Engine,
    profile: str = DEFAULT_PROFILE,
    *,
    successful: bool = False,
    after_id: int | None = None,
) -> SyncRun | None:
    """The newest sync run for ``profile``, or ``None`` before the first."""
    query = select(RecipeSyncRunRow).where(RecipeSyncRunRow.profile == profile)
    if successful:
        query = query.where(RecipeSyncRunRow.ok.is_(True))
    if after_id is not None:
        query = query.where(RecipeSyncRunRow.id > after_id)
    with Session(engine) as session:
        row = session.scalars(query.order_by(RecipeSyncRunRow.id.desc()).limit(1)).one_or_none()
        if row is None:
            return None
        return SyncRun(
            profile=row.profile,
            trigger=row.trigger,
            started_at=row.started_at,
            finished_at=row.finished_at,
            ok=row.ok,
            error=row.error,
            fetched=row.fetched,
            added=row.added,
            updated=row.updated,
            unchanged=row.unchanged,
            not_brewable=row.not_brewable,
            gone_from_account=row.gone_from_account,
        )
