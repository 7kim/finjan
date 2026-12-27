"""Hub API v1 (FR-48, NFR-25): one documented API that every surface uses.

Every route is under :data:`API_PREFIX`, takes and returns the typed models in
:mod:`finjan.api.models`, and calls only :class:`~finjan.core.hub.Hub`. The
OpenAPI document is kept in the repo at ``docs/api/openapi.json``; run
``make openapi`` after changing a route or a model, and the contract tests
check the running API against it.
"""

import asyncio
import contextlib
from collections.abc import AsyncIterable, AsyncIterator
from pathlib import Path as FilePath
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, Header, Path, Query, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.sse import EventSourceResponse
from fastapi.staticfiles import StaticFiles

import finjan
from finjan.api.errors import documented, install_error_handlers
from finjan.api.log_view import install_log_view
from finjan.api.models import (
    ActivityEntry,
    ActivityLog,
    BackupState,
    Brew,
    BrewHistory,
    BrewQueueState,
    BrewRequest,
    BrewStart,
    Health,
    LanguageChoice,
    LiveBrewStatus,
    MachineState,
    Profile,
    ProfileList,
    ReadyAnswer,
    RecipeDetail,
    RecipeList,
    RecipeSummary,
    SyncOutcome,
    SyncRunSummary,
    UsualChoice,
)
from finjan.core.activity import MAX_ENTRIES, ActivitySource, AiName, Surface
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

A brew request carries an `Idempotency-Key` header. A retry with the same key
gets the same request back and never brews twice.

The running brew's pour, weight and time left stream live from
`/live-brew/stream` as server-sent events.

Every request that changes something says where it came from: a
`Finjan-Surface` header, and a `Finjan-AI` header where an AI was involved.
Each such request writes one entry to the activity log, read at `/activity`.
"""

SCREEN_PATH = "/screen"
"""Where the hub serves the Pi touchscreen (#20). ``/`` sends the browser there."""
SCREEN_DIR = FilePath(__file__).with_name("pi_screen")
"""The touchscreen's files: one page, its style and its scripts. No build step."""

IDEMPOTENCY_KEY = "Idempotency-Key"
REPLAYED = "Idempotent-Replayed"
SURFACE_HEADER = "Finjan-Surface"
AI_HEADER = "Finjan-AI"


def _hub(request: Request) -> Hub:
    hub: Hub = request.app.state.hub
    return hub


HubDep = Annotated[Hub, Depends(_hub)]
"""The running hub, for a route. It never shows in the OpenAPI document."""


def _source(
    surface: Annotated[
        Surface,
        Header(
            alias=SURFACE_HEADER,
            description="Where the request comes from: `pi`, `iphone`, `gahwaji`, `mcp`, "
            "`widget`, `alexa` or `schedule`. Required, so the activity log never guesses.",
        ),
    ],
    ai: Annotated[
        AiName | None,
        Header(
            alias=AI_HEADER,
            description="The AI involved: `gemini`, `openai`, `claude` or `codex`. Required "
            "from `gahwaji`, `mcp` and `widget`; refused from `pi`, `iphone` and `schedule`; "
            "either from `alexa`.",
        ),
    ] = None,
) -> ActivitySource:
    return ActivitySource(surface=surface, ai=ai)


SourceDep = Annotated[ActivitySource, Depends(_source)]
"""Where a request that changes something comes from (#27). Raises
``invalid_activity_source`` when its surface and AI don't fit together."""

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
    responses=documented(
        ErrorCode.SYNC_FAILED, ErrorCode.INVALID_ACTIVITY_SOURCE, ErrorCode.INVALID_REQUEST
    ),
)
async def sync_recipes_now(hub: HubDep, source: SourceDep) -> SyncOutcome:
    return SyncOutcome.from_core(await hub.sync_now(source=source))


# --- Brews, the queue and history (#19) --------------------------------------

_START_ERRORS = (
    ErrorCode.RECIPE_NOT_FOUND,
    ErrorCode.RECIPE_NOT_BREWABLE,
    ErrorCode.NOT_ON_STANDBY,
    ErrorCode.MACHINE_HELD,
    ErrorCode.LOW_WATER,
    ErrorCode.MACHINE_BUSY,
    ErrorCode.MACHINE_REFUSED,
    ErrorCode.NOT_READY,
    ErrorCode.RECIPE_OUTSIDE_LIMITS,
    ErrorCode.RECIPE_NOT_SUPPORTED,
    ErrorCode.IDEMPOTENCY_KEY_REUSED,
    ErrorCode.INVALID_ACTIVITY_SOURCE,
    ErrorCode.READY_CHECK_NEEDS_A_PERSON,
    ErrorCode.INVALID_REQUEST,
    ErrorCode.DRIVER_ERROR,
    ErrorCode.MACHINE_UNAVAILABLE,
    ErrorCode.MACHINE_NO_REPLY,
)


def _start_responses() -> dict[int | str, dict[str, Any]]:
    responses = documented(*_START_ERRORS)
    responses[202] = {
        "description": "The request, new or as a retry with the same key found it.",
        "headers": {
            REPLAYED: {
                "description": "`true` when the key had already asked: this is that "
                "request, not a new one.",
                "schema": {"type": "string", "enum": ["true"]},
            }
        },
    }
    return responses


RequestId = Annotated[int, Path(ge=1, description="The queue's id for the brew request.")]


@router.post(
    "/brews",
    operation_id="startBrew",
    tags=["brews"],
    summary="Ask for a brew of a synced recipe",
    description="Runs at once when the machine is free, and otherwise waits in the queue, "
    "first come first. When its turn comes at once, the answer comes once the machine has "
    "started the brew. The hub's ready check runs at the brew's turn: the body's `ready` "
    "answer counts when the turn comes at once, and a queued brew asks again at its turn. "
    "A retry with the same `Idempotency-Key` gets the same request as it stands now, "
    "or the same error, and never brews twice. A key is kept for 24 hours.",
    status_code=202,
    responses=_start_responses(),
)
async def start_brew(
    hub: HubDep,
    source: SourceDep,
    body: BrewStart,
    response: Response,
    idempotency_key: Annotated[
        str,
        Header(
            alias=IDEMPOTENCY_KEY,
            min_length=1,
            max_length=128,
            pattern=r"^[!-~]+$",
            description="A key the client makes up for this brew, such as a UUID. Send "
            "the same key when retrying the same request.",
        ),
    ],
) -> BrewRequest:
    ready = None if body.ready is None else body.ready.to_core()
    started = await hub.start_brew(body.recipe_id, idempotency_key, source=source, ready=ready)
    if started.replayed:
        response.headers[REPLAYED] = "true"
    return BrewRequest.from_core(started.view)


@router.get(
    "/queue",
    operation_id="getBrewQueue",
    tags=["brews"],
    summary="The busy state and the brew queue",
    responses=documented(),
)
def get_brew_queue(hub: HubDep) -> BrewQueueState:
    return BrewQueueState.from_core(hub.brew_queue())


@router.get(
    "/queue/{request_id}",
    operation_id="getBrewRequest",
    tags=["brews"],
    summary="Read one brew request",
    description="Waiting, running, or gone from the queue, with its brew once its turn came.",
    responses=documented(ErrorCode.BREW_REQUEST_NOT_FOUND, ErrorCode.INVALID_REQUEST),
)
def get_brew_request(hub: HubDep, request_id: RequestId) -> BrewRequest:
    return BrewRequest.from_core(hub.brew_request(request_id))


@router.delete(
    "/queue/{request_id}",
    operation_id="cancelBrewRequest",
    tags=["brews"],
    summary="Cancel a waiting brew request",
    description="Only a request that is still waiting can be cancelled, by the profile that "
    "made it. A brew that has started is stopped at the machine, not here.",
    responses=documented(
        ErrorCode.BREW_REQUEST_NOT_FOUND,
        ErrorCode.BREW_REQUEST_NOT_WAITING,
        ErrorCode.INVALID_ACTIVITY_SOURCE,
        ErrorCode.INVALID_REQUEST,
    ),
)
def cancel_brew_request(hub: HubDep, source: SourceDep, request_id: RequestId) -> BrewRequest:
    return BrewRequest.from_core(hub.cancel_brew_request(request_id, source=source))


def _ready_responses() -> dict[int | str, dict[str, Any]]:
    codes = {
        ErrorCode.BREW_REQUEST_NOT_FOUND,
        ErrorCode.READY_CHECK_NOT_ASKED,
        *_START_ERRORS,
    } - {ErrorCode.IDEMPOTENCY_KEY_REUSED}
    return documented(*sorted(codes))


@router.post(
    "/queue/{request_id}/ready",
    operation_id="answerReadyCheck",
    tags=["brews"],
    summary="Answer the ready check of a queued brew whose turn has come",
    description="A queued brew asks again when its turn comes: its request shows "
    "`ready_check_answer_by`. A person says the beans, filter, water and cup are in place, "
    "or skips the check for this one brew with `override`. The answer comes once the "
    "machine has started the brew. An answer an AI decided alone, and an override from "
    "anywhere but the Pi or a person's iPhone, are refused.",
    responses=_ready_responses(),
)
async def answer_ready_check(
    hub: HubDep, source: SourceDep, request_id: RequestId, body: ReadyAnswer
) -> BrewRequest:
    view = await hub.answer_ready_check(request_id, body.to_core(), source=source)
    return BrewRequest.from_core(view)


@router.get(
    "/brews",
    operation_id="listBrews",
    tags=["brews"],
    summary="Brew history, newest first",
    description="Every brew Finjan was asked for, with its result or the reason it failed.",
    responses=documented(ErrorCode.INVALID_REQUEST),
)
def list_brews(
    hub: HubDep,
    limit: Annotated[int, Query(ge=1, le=200, description="How many brews to return.")] = 50,
) -> BrewHistory:
    return BrewHistory(brews=[Brew.from_core(record) for record in hub.brews(limit)])


@router.get(
    "/brews/{brew_id}",
    operation_id="getBrew",
    tags=["brews"],
    summary="Read one brew from history",
    responses=documented(ErrorCode.BREW_NOT_FOUND, ErrorCode.INVALID_REQUEST),
)
def get_brew(
    hub: HubDep,
    brew_id: Annotated[int, Path(ge=1, description="The brew's id in history.")],
) -> Brew:
    return Brew.from_core(hub.brew(brew_id))


# --- Profiles (#26) -----------------------------------------------------------

ProfileId = Annotated[
    str,
    Path(min_length=1, max_length=32, description="The profile's id, such as `hakim`."),
]
FavouriteRecipeId = Annotated[
    str,
    Path(min_length=1, max_length=64, description="The recipe's id in the xBloom account."),
]
_PROFILE_READ_ERRORS = (
    ErrorCode.PROFILE_NOT_FOUND,
    ErrorCode.PROFILE_KEEPS_NOTHING,
    ErrorCode.INVALID_REQUEST,
)
_PROFILE_WRITE_ERRORS = (*_PROFILE_READ_ERRORS, ErrorCode.INVALID_ACTIVITY_SOURCE)


@router.get(
    "/profiles",
    operation_id="listProfiles",
    tags=["profiles"],
    summary="List the profiles",
    description="Hakim, his brother and the guest, in the order the Pi shows them, each with "
    "what it keeps of its own.",
    responses=documented(),
)
def list_profiles(hub: HubDep) -> ProfileList:
    return ProfileList(profiles=[Profile.from_core(profile) for profile in hub.profiles()])


@router.get(
    "/profiles/{profile_id}",
    operation_id="getProfile",
    tags=["profiles"],
    summary="Read one profile",
    responses=documented(ErrorCode.PROFILE_NOT_FOUND, ErrorCode.INVALID_REQUEST),
)
def get_profile(hub: HubDep, profile_id: ProfileId) -> Profile:
    return Profile.from_core(hub.profile(profile_id))


@router.put(
    "/profiles/{profile_id}/usual",
    operation_id="setUsual",
    tags=["profiles"],
    summary="Set a profile's usual",
    description="The recipe must be one of this profile's own synced recipes, and brewable. "
    "The guest keeps no usual.",
    responses=documented(
        *_PROFILE_WRITE_ERRORS, ErrorCode.RECIPE_NOT_FOUND, ErrorCode.RECIPE_NOT_BREWABLE
    ),
)
def set_usual(hub: HubDep, source: SourceDep, profile_id: ProfileId, body: UsualChoice) -> Profile:
    return Profile.from_core(hub.set_usual(profile_id, body.recipe_id, source=source))


@router.delete(
    "/profiles/{profile_id}/usual",
    operation_id="clearUsual",
    tags=["profiles"],
    summary="Clear a profile's usual",
    responses=documented(*_PROFILE_WRITE_ERRORS),
)
def clear_usual(hub: HubDep, source: SourceDep, profile_id: ProfileId) -> Profile:
    return Profile.from_core(hub.clear_usual(profile_id, source=source))


@router.put(
    "/profiles/{profile_id}/favourites/{recipe_id}",
    operation_id="markFavourite",
    tags=["profiles"],
    summary="Mark a recipe as a favourite",
    description="The recipe must be one of this profile's own synced recipes. Marking it "
    "twice is harmless. The guest keeps no favourites.",
    responses=documented(*_PROFILE_WRITE_ERRORS, ErrorCode.RECIPE_NOT_FOUND),
)
def mark_favourite(
    hub: HubDep, source: SourceDep, profile_id: ProfileId, recipe_id: FavouriteRecipeId
) -> Profile:
    return Profile.from_core(hub.add_favourite(profile_id, recipe_id, source=source))


@router.delete(
    "/profiles/{profile_id}/favourites/{recipe_id}",
    operation_id="unmarkFavourite",
    tags=["profiles"],
    summary="Take a recipe off the favourites",
    description="Harmless when the recipe isn't a favourite.",
    responses=documented(*_PROFILE_WRITE_ERRORS),
)
def unmark_favourite(
    hub: HubDep, source: SourceDep, profile_id: ProfileId, recipe_id: FavouriteRecipeId
) -> Profile:
    return Profile.from_core(hub.remove_favourite(profile_id, recipe_id, source=source))


@router.put(
    "/profiles/{profile_id}/language",
    operation_id="setLanguage",
    tags=["profiles"],
    summary="Set a profile's language",
    description="`en` or `ar`, for the profile's screens and messages (NFR-16).",
    responses=documented(*_PROFILE_WRITE_ERRORS),
)
def set_language(
    hub: HubDep, source: SourceDep, profile_id: ProfileId, body: LanguageChoice
) -> Profile:
    return Profile.from_core(hub.set_language(profile_id, body.language, source=source))


@router.get(
    "/profiles/{profile_id}/brews",
    operation_id="listProfileBrews",
    tags=["profiles"],
    summary="One profile's brew history, newest first",
    description="Only the brews that belong to this profile. The guest keeps no history.",
    responses=documented(*_PROFILE_READ_ERRORS),
)
def list_profile_brews(
    hub: HubDep,
    profile_id: ProfileId,
    limit: Annotated[int, Query(ge=1, le=200, description="How many brews to return.")] = 50,
) -> BrewHistory:
    return BrewHistory(
        brews=[Brew.from_core(record) for record in hub.profile_brews(profile_id, limit)]
    )


@router.get(
    "/profiles/{profile_id}/recipes",
    operation_id="listProfileRecipes",
    tags=["profiles"],
    summary="One profile's own synced recipes",
    description="The local copies synced from this profile's own xBloom account, by name, "
    "brewable or not, and its newest sync run. The guest keeps none.",
    responses=documented(*_PROFILE_READ_ERRORS),
)
def list_profile_recipes(hub: HubDep, profile_id: ProfileId) -> RecipeList:
    found = hub.profile_recipes(profile_id)
    return RecipeList(
        recipes=[RecipeSummary.from_core(local) for local in found.recipes],
        last_sync=None if found.last_sync is None else SyncRunSummary.from_core(found.last_sync),
    )


@router.post(
    "/profiles/{profile_id}/recipes/sync",
    operation_id="syncProfileRecipesNow",
    tags=["profiles"],
    summary="Sync one profile's recipes now",
    description="Signs in to this profile's own xBloom account and syncs its recipes into its "
    "own list. Waits for a run of this profile's already going. When it fails, this "
    "profile's local recipes are unchanged and still brew, and no other profile's sync is "
    "touched.",
    responses=documented(
        *_PROFILE_WRITE_ERRORS, ErrorCode.NO_XBLOOM_ACCOUNT, ErrorCode.SYNC_FAILED
    ),
)
async def sync_profile_recipes_now(
    hub: HubDep, source: SourceDep, profile_id: ProfileId
) -> SyncOutcome:
    return SyncOutcome.from_core(await hub.sync_now(profile_id, source=source))


# --- The live brew (#35) ----------------------------------------------------


def _json_errors(responses: dict[int | str, dict[str, Any]]) -> dict[int | str, dict[str, Any]]:
    """Error responses for a route that streams: its errors are still JSON."""
    return {
        status: {
            "description": response["description"],
            "content": {
                "application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}
            },
        }
        for status, response in responses.items()
    }


LIVE_BREW = "/live-brew"


@router.get(
    LIVE_BREW,
    operation_id="getLiveBrew",
    tags=["brews"],
    summary="The running brew now: pour, weight, time left",
    description="The same status the stream sends, once. While the machine has stopped "
    "reporting, `stale` is true and the readings are `null`.",
    responses=documented(),
)
def get_live_brew(hub: HubDep) -> LiveBrewStatus:
    return LiveBrewStatus.from_core(hub.live_status())


@router.get(
    f"{LIVE_BREW}/stream",
    operation_id="streamLiveBrew",
    tags=["brews"],
    summary="Stream the running brew: pour, weight, time left, stale readings",
    description="Server-sent events (`text/event-stream`), for an `EventSource`. The first "
    "event is the status now; each later one is a newer status, sent when it changes: a "
    "new pour, weight or time left, the brew's start and end, and when the machine stops "
    "or starts reporting again (`stale`). A client that falls behind gets the newest "
    "status, not a backlog. The stream stays open across brews; a comment line keeps it "
    "alive when nothing changes. After a reconnect the first event is the status now.",
    response_class=EventSourceResponse,
    responses=_json_errors(documented()),
)
async def stream_live_brew(hub: HubDep) -> AsyncIterable[LiveBrewStatus]:
    async for status in hub.watch_live_status():
        yield LiveBrewStatus.from_core(status)


# --- The activity log (#27) ---------------------------------------------------


@router.get(
    "/activity",
    operation_id="listActivity",
    tags=["activity"],
    summary="The activity log, newest first",
    description="Every action that changed something: what, when, for which profile, from "
    "which surface and which AI, and whether it worked or the code it failed with. Filter "
    "by profile, by surface, or both. The guest's actions are here too.",
    responses=documented(ErrorCode.PROFILE_NOT_FOUND, ErrorCode.INVALID_REQUEST),
)
def list_activity(
    hub: HubDep,
    profile: Annotated[
        str | None,
        Query(min_length=1, max_length=32, description="Only this profile's entries."),
    ] = None,
    surface: Annotated[Surface | None, Query(description="Only this surface's entries.")] = None,
    limit: Annotated[
        int, Query(ge=1, le=MAX_ENTRIES, description="How many entries to return.")
    ] = 50,
) -> ActivityLog:
    entries = hub.activity(profile=profile, surface=surface, limit=limit)
    return ActivityLog(entries=[ActivityEntry.from_core(entry) for entry in entries])


@router.get(
    "/backup",
    operation_id="getBackupStatus",
    tags=["hub"],
    summary="The daily backup: failing or not, last good backup, newest runs",
    description="The hub backs up its data once a day to the private backup repo (#48). "
    "`failing` is true when the newest run failed; each run says why, as a stable code "
    "and a message for a person.",
    responses=documented(),
)
def get_backup_status(hub: HubDep) -> BackupState:
    return BackupState.from_core(hub.backup_status())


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
    _serve_screen(app)
    install_log_view(app)
    return app


def _serve_screen(app: FastAPI) -> None:
    """Serve the Pi touchscreen at :data:`SCREEN_PATH`, and send ``/`` there (#20).

    The screen is a plain page that calls this API like any other surface. It
    is no part of the API, so it stays out of the OpenAPI document.
    """

    @app.get("/", include_in_schema=False)
    def open_screen() -> RedirectResponse:
        return RedirectResponse(f"{SCREEN_PATH}/", status_code=307)

    app.mount(SCREEN_PATH, StaticFiles(directory=SCREEN_DIR, html=True), name="screen")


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
