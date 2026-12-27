"""The hub's actions, as every surface calls them (FR-48, NFR-24).

:class:`Hub` is the one door from a surface into core. The API calls only
these methods, and the MCP server will call the same ones (stage 4), so each
rule stays in core and is written once. A method that fails raises a
:class:`~finjan.core.errors.CoreError` with a stable code.

The hub's entry point (``finjan.main``) builds a :class:`Hub` with the real
database, recipe sync and machine status; tests build one with fakes.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import NoReturn, Protocol

from sqlalchemy import Engine

from finjan.core.about import HubInfo, hub_info
from finjan.core.errors import SyncFailedError
from finjan.core.machine import MachineStatus, MachineStatusSource
from finjan.core.sync import (
    DEFAULT_PROFILE,
    LocalRecipe,
    SyncResult,
    SyncRun,
    get_local_recipe,
    last_sync_run,
    list_local_recipes,
)


class RecipeSync(Protocol):
    """The recipe sync, as the hub drives it: :class:`~finjan.core.sync.RecipeSyncer`."""

    async def sync_now(self) -> SyncResult:
        """Sync now, after any run already going. Never raises: a failure is returned."""
        ...

    async def run_on_timer(self) -> NoReturn:
        """Sync at once, then on the timer, until cancelled."""
        ...


@dataclass(frozen=True)
class RecipeList:
    """Every local recipe, and the newest sync run."""

    recipes: list[LocalRecipe]
    last_sync: SyncRun | None
    """``None`` before the first sync."""


class Hub:
    """The core actions every surface uses."""

    def __init__(
        self,
        engine: Engine,
        sync: RecipeSync,
        machine: MachineStatusSource,
        *,
        profile: str = DEFAULT_PROFILE,
        about: Callable[[], HubInfo] = hub_info,
    ) -> None:
        self._engine = engine
        self._sync = sync
        self._machine = machine
        self._profile = profile
        self._about = about

    def info(self) -> HubInfo:
        """The hub's version and the xbloom-py version it runs on."""
        return self._about()

    async def machine_status(self) -> MachineStatus:
        """Whether the machine is connected, its firmware, and whether it is busy."""
        return await self._machine.machine_status()

    def recipes(self) -> RecipeList:
        """Every local recipe, brewable or not, by name, with the newest sync run."""
        return RecipeList(
            recipes=list_local_recipes(self._engine, self._profile),
            last_sync=last_sync_run(self._engine, self._profile),
        )

    def recipe(self, recipe_id: str) -> LocalRecipe:
        """One local recipe. Raises :class:`~finjan.core.sync.LocalRecipeNotFoundError`."""
        return get_local_recipe(self._engine, recipe_id, self._profile)

    async def sync_now(self) -> SyncResult:
        """Sync the recipes now, for a person who asked.

        Raises :class:`~finjan.core.errors.SyncFailedError` with the reason when
        the run fails. The local copies are unchanged then, and still brew.
        """
        result = await self._sync.sync_now()
        if not result.ok:
            raise SyncFailedError(result.error or "The reason wasn't recorded.")
        return result

    async def run_background(self) -> NoReturn:
        """Run the hub's timed work until cancelled: the recipe sync timer (FR-12)."""
        await self._sync.run_on_timer()
