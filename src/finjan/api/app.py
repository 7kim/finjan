"""Hub API v1 (FR-48, NFR-25): one documented API that every surface uses.

Every route is under :data:`API_PREFIX`, takes and returns the typed models in
:mod:`finjan.api.models`, and calls only :class:`~finjan.core.hub.Hub`. The
OpenAPI document is kept in the repo at ``docs/api/openapi.json``; run
``make openapi`` after changing a route or a model, and the contract tests
check the running API against it.
"""

import asyncio
import contextlib
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, Path, Request

import finjan
from finjan.api.errors import documented, install_error_handlers
from finjan.api.models import (
    Health,
    MachineState,
    RecipeDetail,
    RecipeList,
    RecipeSummary,
    SyncOutcome,
    SyncRunSummary,
)
from finjan.core.errors import ErrorCode
from finjan.core.hub import Hub

API_PREFIX = "/api/v1"
OPENAPI_PATH = f"{API_PREFIX}/openapi.json"

_DESCRIPTION = """\
The Finjan hub's API, version 1. Every surface (the Pi touchscreen, the iPhone
web app and later the MCP server) uses it, and it calls only the hub's core
actions, never the machine driver.

Every error has the same shape: `{"error": {"code", "message", "details"}}`,
with a stable `code` and a plain `message`.
"""


def _hub(request: Request) -> Hub:
    hub: Hub = request.app.state.hub
    return hub


HubDep = Annotated[Hub, Depends(_hub)]
"""The running hub, for a route. It never shows in the OpenAPI document."""

router = APIRouter(prefix=API_PREFIX)


@router.get(
    "/health",
    operation_id="getHealth",
    tags=["hub"],
    summary="Check the hub is up",
    responses=documented(),
)
def get_health(hub: HubDep) -> Health:
    return Health.from_core(hub.info())


@router.get(
    "/machine",
    operation_id="getMachineStatus",
    tags=["machine"],
    summary="Machine status: connected, firmware and busy",
    responses=documented(),
)
async def get_machine_status(hub: HubDep) -> MachineState:
    return MachineState.from_core(await hub.machine_status())


@router.get(
    "/recipes",
    operation_id="listRecipes",
    tags=["recipes"],
    summary="List the local recipes",
    description="Every local copy of a synced recipe by name, brewable or not, "
    "and the newest sync run.",
    responses=documented(),
)
def list_recipes(hub: HubDep) -> RecipeList:
    found = hub.recipes()
    return RecipeList(
        recipes=[RecipeSummary.from_core(local) for local in found.recipes],
        last_sync=None if found.last_sync is None else SyncRunSummary.from_core(found.last_sync),
    )


@router.get(
    "/recipes/{recipe_id}",
    operation_id="getRecipe",
    tags=["recipes"],
    summary="Read one local recipe",
    responses=documented(ErrorCode.RECIPE_NOT_FOUND, ErrorCode.INVALID_REQUEST),
)
def get_recipe(
    hub: HubDep,
    recipe_id: Annotated[
        str,
        Path(min_length=1, max_length=64, description="The recipe's id in the xBloom account."),
    ],
) -> RecipeDetail:
    return RecipeDetail.from_core(hub.recipe(recipe_id))


@router.post(
    "/recipes/sync",
    operation_id="syncRecipesNow",
    tags=["recipes"],
    summary="Sync the recipes now",
    description="Waits for a timed sync already running, then syncs. When it fails, "
    "the local recipes are unchanged and still brew.",
    responses=documented(ErrorCode.SYNC_FAILED),
)
async def sync_recipes_now(hub: HubDep) -> SyncOutcome:
    return SyncOutcome.from_core(await hub.sync_now())


def _build(*, run_background: bool) -> FastAPI:
    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        hub: Hub = app.state.hub
        task = asyncio.create_task(hub.run_background()) if run_background else None
        try:
            yield
        finally:
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task

    app = FastAPI(
        title="Finjan hub API",
        version=finjan.__version__,
        description=_DESCRIPTION,
        openapi_url=OPENAPI_PATH,
        # The Pi may be offline, and the docs pages load scripts from the web.
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    install_error_handlers(app)
    app.include_router(router)
    return app


def create_app(hub: Hub, *, run_background: bool = True) -> FastAPI:
    """The API for ``hub``.

    While the app runs, it also runs the hub's timed work (the recipe sync
    timer), unless ``run_background`` is false.
    """
    app = _build(run_background=run_background)
    app.state.hub = hub
    return app


def openapi_document() -> dict[str, Any]:
    """The OpenAPI document of API v1, as the code describes it."""
    return _build(run_background=False).openapi()
