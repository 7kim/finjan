"""Hub API v1 (FR-48, NFR-25): one documented API that every surface uses.

Every route is under :data:`API_PREFIX`, takes and returns the typed models in
:mod:`finjan.api.models`, and calls only :class:`~finjan.core.hub.Hub`. The
OpenAPI document is kept in the repo at ``docs/api/openapi.json``; run
``make openapi`` after changing a route or a model, and the contract tests
check the running API against it.
"""

import asyncio
import contextlib
import mimetypes
from collections.abc import AsyncIterable, AsyncIterator
from pathlib import Path as FilePath
from typing import Annotated, Any

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Cookie,
    Depends,
    FastAPI,
    Header,
    Path,
    Query,
    Request,
    Response,
)
from fastapi.responses import RedirectResponse
from fastapi.sse import EventSourceResponse
from fastapi.staticfiles import StaticFiles
from starlette.types import Scope

import finjan
from finjan.api.connect import install_connect_script
from finjan.api.errors import documented, install_error_handlers
from finjan.api.log_view import install_log_view
from finjan.api.models import (
    MOST_ICE_PERCENT,
    ActivityEntry,
    ActivityLog,
    AiKey,
    AiSetup,
    BackupState,
    BeanBag,
    BeanBagChoice,
    BeanBagCoffee,
    BeanBagDecaf,
    BeanBagDraft,
    BeanBagResting,
    BeanBagRoast,
    BeanStockState,
    BlindTestStart,
    BlindTestState,
    Brew,
    BrewGraph,
    BrewHistory,
    BrewQueueState,
    BrewRequest,
    BrewStart,
    CaffeineCutOff,
    CardConfirm,
    CardResult,
    CareDone,
    CareList,
    CareRuleChange,
    CareSnooze,
    Chat,
    ChatAnswer,
    CupRating,
    Cups,
    CupScore,
    CupTaste,
    DecafAdvice,
    DialInStart,
    DialInState,
    FilterRinse,
    FirstRecipe,
    GuestMenu,
    Health,
    IdleScreenState,
    LanguageChoice,
    ListedRecipe,
    LiveBrewStatus,
    LowBeansLevel,
    MachineState,
    MadeRecipe,
    MadeRecipeList,
    MadeRecipeVersion,
    MadeRecipeVersionList,
    OneTimeRecipe,
    OwnerSetup,
    Phone,
    PhoneList,
    PhoneSignInAsk,
    Picks,
    Profile,
    ProfileInsights,
    ProfileList,
    QrCodeText,
    ReadyAnswer,
    RecipeDetail,
    RecipeDraft,
    RecipeList,
    RecipeSend,
    RecipeSummary,
    RestoreTestState,
    RinseStart,
    ScreensaverChoice,
    SentRecipeBrew,
    SentRecipeState,
    SetupAccount,
    SetupName,
    SetupProfile,
    SharedLink,
    SharedRecipePreview,
    SignInCode,
    SignInCodeAsk,
    SupplyChange,
    SupplyList,
    SyncOutcome,
    SyncRunSummary,
    TankChange,
    TankWater,
    TasteNotes,
    ThisPhone,
    UsualBrewStart,
    UsualChoice,
    WaterChoice,
    WaterList,
    WaterName,
    WaterTestStart,
)
from finjan.api.phone_view import install_phone_view
from finjan.core.activity import MAX_ENTRIES, ActivitySource, AiName, Surface
from finjan.core.ai import ConnectableAi
from finjan.core.ai.gahwaji import Gahwaji
from finjan.core.care import CareTask
from finjan.core.errors import ErrorCode, QrCodeUnreadableError
from finjan.core.guest import GUEST_MENU_SIZE
from finjan.core.hub import Hub
from finjan.core.hub import RecipeList as CoreRecipeList
from finjan.core.insights import InsightPeriod
from finjan.core.phones import Phone as CorePhone
from finjan.core.phones import require_phone_network, require_the_pi
from finjan.core.profiles import Profile as CoreProfile
from finjan.core.recipes.sort import NO_STATS, RecipeSort
from finjan.core.shared_recipes import MAX_SIDE as QR_MAX_SIDE
from finjan.core.supplies import Supply, SupplyEdit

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

An iPhone signs in once, with a code made on the Pi, and from then on sends the
`finjan_phone` cookie, so `/phone` says whose phone it is. The phone routes
answer only over the tailnet; the routes that make codes and list or remove
phones answer only the Pi itself.
"""

SCREEN_PATH = "/screen"
"""Where the hub serves the Pi touchscreen (#20). ``/`` sends the browser there."""
SCREEN_DIR = FilePath(__file__).with_name("pi_screen")
"""The touchscreen's files: one page, its style and its scripts. No build step."""
IPHONE_APP_PATH = "/app"
"""Where the hub serves the iPhone web app (#30), to add to the Home Screen from Safari."""
IPHONE_APP_DIR = FilePath(__file__).with_name("iphone_app")
"""The web app's files: one page, its style, its scripts, its manifest and icons."""
PHONE_APP_PATH = "/next"
"""Where the hub serves the new phone app (#255), until it replaces the one at ``/app``."""
PHONE_APP_DIR = FilePath(__file__).with_name("phone_app")
"""The new app's built files. Its source is in ``web/``; ``make web`` builds it."""
STRINGS_PATH = "/i18n"
"""Where the hub serves the words of the touchscreen and the iPhone app (#31)."""
STRINGS_DIR = FilePath(__file__).with_name("i18n")
"""``strings.js``: every word both surfaces show, in English and Arabic."""

# Python before 3.13 may not know the web app manifest's type, and Safari reads the
# manifest only with it.
mimetypes.add_type("application/manifest+json", ".webmanifest")

IDEMPOTENCY_KEY = "Idempotency-Key"
REPLAYED = "Idempotent-Replayed"
SURFACE_HEADER = "Finjan-Surface"
AI_HEADER = "Finjan-AI"


def _hub(request: Request) -> Hub:
    hub: Hub = request.app.state.hub
    return hub


HubDep = Annotated[Hub, Depends(_hub)]


def _gahwaji(request: Request) -> Gahwaji:
    gahwaji: Gahwaji = request.app.state.gahwaji
    return gahwaji


GahwajiDep = Annotated[Gahwaji, Depends(_gahwaji)]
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
    "/idle",
    operation_id="getIdleScreen",
    tags=["hub"],
    summary="The Pi's idle screen: the next scheduled brew and the beans left",
    description="What the Pi shows when nobody is brewing, besides its own clock (FR-05, "
    "#37). `next_brew` is `null` when nothing is scheduled; until the morning schedule "
    "(#65) arrives it always is. `beans` is the bag in use (#51), and `null` before the "
    "first bag is added. Reading it changes nothing and isn't logged.",
    responses=documented(),
)
def get_idle_screen(hub: HubDep) -> IdleScreenState:
    return IdleScreenState.from_core(hub.idle_screen())


SortDep = Annotated[
    RecipeSort,
    Query(
        description="How to order the list (#46): `name` (the default), `favourite` "
        "(favourites first), `rating` (highest rated first), `recent` (last brewed first) "
        "or `most_used` (brewed most often first). Each uses only this list's profile's own "
        "favourites, brews and ratings; ties and recipes with none go by name."
    ),
]


def _recipe_list(found: CoreRecipeList) -> RecipeList:
    return RecipeList(
        recipes=[
            ListedRecipe.from_listed(local, found.stats.get(local.account_recipe_id, NO_STATS))
            for local in found.recipes
        ],
        last_sync=None if found.last_sync is None else SyncRunSummary.from_core(found.last_sync),
        sort=found.sort,
        sort_note=found.sort_note,
    )


@router.get(
    "/recipes",
    operation_id="listRecipes",
    tags=["recipes"],
    summary="List the local recipes",
    description="Every local copy of a synced recipe, brewable or not, in the order asked "
    "for (by name unless `sort` says otherwise), and the newest sync run. This is the hub's "
    "own list, Hakim's: each sort uses his favourites and brews.",
    responses=documented(ErrorCode.INVALID_REQUEST),
)
def list_recipes(hub: HubDep, sort: SortDep = RecipeSort.NAME) -> RecipeList:
    return _recipe_list(hub.recipes(sort))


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
    "or reads only part of the account, the local recipes are kept and still brew.",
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
    ErrorCode.LOW_WATER_WARNING,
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
    started = await hub.start_brew(
        body.recipe_id, idempotency_key, source=source, ready=ready, change=body.change()
    )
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
    description="Every brew Finjan was asked for, with its result or the reason it failed. "
    "`water_id` keeps only the brews noted with one water.",
    responses=documented(ErrorCode.INVALID_REQUEST),
)
def list_brews(
    hub: HubDep,
    limit: Annotated[int, Query(ge=1, le=200, description="How many brews to return.")] = 50,
    water_id: Annotated[
        int | None, Query(ge=1, description="Only the brews noted with this water (#54).")
    ] = None,
) -> BrewHistory:
    return BrewHistory(brews=[Brew.from_core(record) for record in hub.brews(limit, water_id)])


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


# --- Cup ratings (#55) ------------------------------------------------------

BrewId = Annotated[int, Path(ge=1, description="The brew's id in history.")]
_RATE_ERRORS = (
    ErrorCode.BREW_NOT_FOUND,
    ErrorCode.BREW_NOT_RATEABLE,
    ErrorCode.PROFILE_KEEPS_NOTHING,
    ErrorCode.INVALID_ACTIVITY_SOURCE,
    ErrorCode.INVALID_REQUEST,
)


@router.put(
    "/brews/{brew_id}/rating",
    operation_id="rateBrew",
    tags=["brews"],
    summary="Rate the cup a brew made",
    description="A score from 1 to 5 for the cup, in one tap after the brew. It counts for "
    "the brew's own profile, the person who brewed it, and feeds that profile's rating "
    "sort. A cup can be rated once the machine started the brew and the brew has ended; a "
    "second score replaces the first. Skipping is no call at all, so nothing waits on a "
    "rating. The guest keeps no ratings.",
    responses=documented(*_RATE_ERRORS),
)
def rate_brew(hub: HubDep, source: SourceDep, brew_id: BrewId, body: CupScore) -> CupRating:
    return CupRating.from_core(hub.rate_brew(brew_id, body.score, source=source))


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


@router.put(
    "/profiles/{profile_id}/caffeine-cut-off",
    operation_id="setCaffeineCutOff",
    tags=["profiles"],
    summary="Set the hour after which Finjan suggests decaf",
    description="On the Pi's own clock, from 5 to 23, or `null` for never. It holds past "
    "midnight, until 5:00. It is a suggestion only: no brew is ever refused for it.",
    responses=documented(*_PROFILE_WRITE_ERRORS),
)
def set_caffeine_cut_off(
    hub: HubDep, source: SourceDep, profile_id: ProfileId, body: CaffeineCutOff
) -> Profile:
    return Profile.from_core(hub.set_caffeine_cut_off(profile_id, body.hour, source=source))


@router.put(
    "/profiles/{profile_id}/filter-rinse",
    operation_id="setFilterRinse",
    tags=["profiles"],
    summary="Offer a filter rinse before each brew, or not",
    description="45, 60 or 75 ml, or `null` for no rinse. It is only offered: a brew never "
    "waits for it.",
    responses=documented(*_PROFILE_WRITE_ERRORS),
)
def set_filter_rinse(
    hub: HubDep, source: SourceDep, profile_id: ProfileId, body: FilterRinse
) -> Profile:
    return Profile.from_core(hub.set_rinse(profile_id, body.ml, source=source))


@router.get(
    "/profiles/{profile_id}/decaf",
    operation_id="getDecafAdvice",
    tags=["profiles"],
    summary="Whether to suggest decaf before a brew",
    description="For one of this profile's synced recipes, now. Never for tea, or when the bag "
    "in use is already decaf.",
    responses=documented(*_PROFILE_READ_ERRORS, ErrorCode.RECIPE_NOT_FOUND),
)
def get_decaf_advice(
    hub: HubDep,
    profile_id: ProfileId,
    recipe_id: Annotated[
        str,
        Query(min_length=1, max_length=64, description="The recipe's id in the xBloom account."),
    ],
) -> DecafAdvice:
    return DecafAdvice.from_core(hub.decaf_advice(profile_id, recipe_id))


@router.get(
    "/profiles/{profile_id}/picks",
    operation_id="getPicks",
    tags=["profiles"],
    summary="What should I brew?",
    description="One to three of this profile's own recipes for now, best first, from its own "
    "ratings, the beans in stock and what it usually has around this hour (#95). After its "
    "caffeine cut-off, only tea and recipes with a decaf bag. It needs no AI and brews nothing.",
    responses=documented(*_PROFILE_READ_ERRORS),
)
def get_picks(hub: HubDep, profile_id: ProfileId) -> Picks:
    return Picks.from_core(hub.picks(profile_id))


@router.get(
    "/profiles/{profile_id}/brews",
    operation_id="listProfileBrews",
    tags=["profiles"],
    summary="One profile's brew history, newest first",
    description="Only the brews that belong to this profile. The guest keeps no history. "
    "`water_id` keeps only the brews noted with one water.",
    responses=documented(*_PROFILE_READ_ERRORS),
)
def list_profile_brews(
    hub: HubDep,
    profile_id: ProfileId,
    limit: Annotated[int, Query(ge=1, le=200, description="How many brews to return.")] = 50,
    water_id: Annotated[
        int | None, Query(ge=1, description="Only the brews noted with this water (#54).")
    ] = None,
) -> BrewHistory:
    return BrewHistory(
        brews=[Brew.from_core(record) for record in hub.profile_brews(profile_id, limit, water_id)]
    )


@router.get(
    "/profiles/{profile_id}/insights",
    operation_id="getProfileInsights",
    tags=["profiles"],
    summary="One profile's coffee by recipe and by bean",
    description="The cups this profile brewed in the last 7 days, 30 days or 90 days, today "
    "included, or in the last full week, Monday to Sunday (`last_week`, the weekly report). A cup "
    "counts once the machine started it. `water_id` keeps only the cups noted "
    "with one water. The guest keeps none.",
    responses=documented(*_PROFILE_READ_ERRORS),
)
def get_profile_insights(
    hub: HubDep,
    profile_id: ProfileId,
    period: Annotated[InsightPeriod, Query(description="How far back.")] = InsightPeriod.WEEK,
    water_id: Annotated[
        int | None, Query(ge=1, description="Only the cups noted with this water.")
    ] = None,
) -> ProfileInsights:
    return ProfileInsights.from_core(hub.insights(profile_id, period, water_id))


@router.get(
    "/profiles/{profile_id}/recipes",
    operation_id="listProfileRecipes",
    tags=["profiles"],
    summary="One profile's own synced recipes",
    description="The local copies synced from this profile's own xBloom account, brewable or "
    "not, in the order asked for (by name unless `sort` says otherwise), and its newest sync "
    "run. Each sort uses only this profile's own favourites, brews and ratings. The guest "
    "keeps none.",
    responses=documented(*_PROFILE_READ_ERRORS),
)
def list_profile_recipes(
    hub: HubDep, profile_id: ProfileId, sort: SortDep = RecipeSort.NAME
) -> RecipeList:
    return _recipe_list(hub.profile_recipes(profile_id, sort))


@router.post(
    "/profiles/{profile_id}/recipes/sync",
    operation_id="syncProfileRecipesNow",
    tags=["profiles"],
    summary="Sync one profile's recipes now",
    description="Signs in to this profile's own xBloom account and syncs its recipes into its "
    "own list. Waits for a run of this profile's already going. When it fails, this "
    "profile's local recipes are kept and still brew, and no other profile's sync is "
    "touched.",
    responses=documented(
        *_PROFILE_WRITE_ERRORS, ErrorCode.NO_XBLOOM_ACCOUNT, ErrorCode.SYNC_FAILED
    ),
)
async def sync_profile_recipes_now(
    hub: HubDep, source: SourceDep, profile_id: ProfileId
) -> SyncOutcome:
    return SyncOutcome.from_core(await hub.sync_now(profile_id, source=source))


# --- Recipes made in Finjan (#42) -------------------------------------------

MadeRecipeId = Annotated[int, Path(ge=1, description="The recipe's id in Finjan.")]
_MADE_RECIPE_SAVE_ERRORS = (*_PROFILE_WRITE_ERRORS, ErrorCode.RECIPE_OUTSIDE_LIMITS)


_ChangedNumber = Query(gt=0, le=100, allow_inf_nan=False)


@router.get(
    "/profiles/{profile_id}/recipes/{recipe_id}/one-time",
    operation_id="previewOneTimeRecipe",
    tags=["recipes"],
    summary="Look at a recipe with another dose or ratio, or iced",
    description="Works out one of this profile's synced recipes with another dose or ratio "
    "(#171): each pour, the water and what is outside the limits. A number left out is the "
    "recipe's own. Nothing is saved, brewed or logged. To brew it once, send the same numbers "
    "as `one_time` when starting the brew; to keep it, send `settings` as a new made recipe.",
    responses=documented(
        *_PROFILE_READ_ERRORS, ErrorCode.RECIPE_NOT_FOUND, ErrorCode.RECIPE_NOT_BREWABLE
    ),
)
def preview_one_time_recipe(  # noqa: PLR0913, PLR0917 - each is one query value
    hub: HubDep,
    profile_id: ProfileId,
    recipe_id: Annotated[
        str,
        Path(min_length=1, max_length=64, description="The recipe's id in the xBloom account."),
    ],
    dose_g: Annotated[float | None, _ChangedNumber] = None,
    ratio: Annotated[float | None, _ChangedNumber] = None,
    ice_percent: Annotated[
        int,
        Query(ge=0, le=MOST_ICE_PERCENT, description="How much of the water becomes ice (#174)."),
    ] = 0,
) -> OneTimeRecipe:
    return OneTimeRecipe.from_core(
        hub.one_time_recipe(profile_id, recipe_id, dose_g, ratio, ice_percent)
    )


@router.get(
    "/profiles/{profile_id}/made-recipes",
    operation_id="listMadeRecipes",
    tags=["recipes"],
    summary="One profile's recipes made in Finjan",
    description="Every recipe this profile made in Finjan, by name. Each belongs to the "
    "profile that made it. The guest keeps none.",
    responses=documented(*_PROFILE_READ_ERRORS),
)
def list_made_recipes(hub: HubDep, profile_id: ProfileId) -> MadeRecipeList:
    return MadeRecipeList(
        recipes=[MadeRecipe.from_core(made) for made in hub.made_recipes(profile_id)]
    )


@router.post(
    "/profiles/{profile_id}/made-recipes",
    operation_id="makeRecipe",
    tags=["recipes"],
    summary="Make a recipe in Finjan",
    description="Checks the recipe against the machine's limits, then saves it for this "
    "profile (NFR-01). One outside the limits is refused with `recipe_outside_limits`, "
    "and `fields` names each field that failed, so the screen can show it there. Nothing "
    "is saved then. The guest keeps no recipes. Once saved, the recipe is written to this "
    "profile's own xBloom account by a sync that starts after the answer (#44); `xbloom` "
    "says how that stands.",
    status_code=201,
    responses=documented(*_MADE_RECIPE_SAVE_ERRORS),
)
def make_recipe(
    hub: HubDep,
    source: SourceDep,
    profile_id: ProfileId,
    body: RecipeDraft,
    background: BackgroundTasks,
) -> MadeRecipe:
    made = hub.make_recipe(profile_id, body.to_core(), source=source)
    background.add_task(hub.write_to_xbloom, profile_id)
    return MadeRecipe.from_core(made)


@router.get(
    "/profiles/{profile_id}/made-recipes/{recipe_id}",
    operation_id="getMadeRecipe",
    tags=["recipes"],
    summary="Read one recipe made in Finjan",
    description="Only a recipe this profile made: another profile's is `recipe_not_found`.",
    responses=documented(*_PROFILE_READ_ERRORS, ErrorCode.RECIPE_NOT_FOUND),
)
def get_made_recipe(hub: HubDep, profile_id: ProfileId, recipe_id: MadeRecipeId) -> MadeRecipe:
    return MadeRecipe.from_core(hub.made_recipe(profile_id, recipe_id))


@router.put(
    "/profiles/{profile_id}/made-recipes/{recipe_id}",
    operation_id="changeMadeRecipe",
    tags=["recipes"],
    summary="Change a recipe made in Finjan",
    description="Replaces the whole recipe, after the same limits check as making one. "
    "One outside the limits is refused, naming each field in `fields`, and the saved "
    "recipe is unchanged. Only the profile that made it can change it: another "
    "profile's is `recipe_not_found`. Once saved, the change is written over the same "
    "recipe in this profile's own xBloom account by a sync that starts after the answer "
    "(#44).",
    responses=documented(*_MADE_RECIPE_SAVE_ERRORS, ErrorCode.RECIPE_NOT_FOUND),
)
def change_made_recipe(  # noqa: PLR0913, PLR0917 - each is a separate input FastAPI reads
    hub: HubDep,
    source: SourceDep,
    profile_id: ProfileId,
    recipe_id: MadeRecipeId,
    body: RecipeDraft,
    background: BackgroundTasks,
) -> MadeRecipe:
    made = hub.change_recipe(profile_id, recipe_id, body.to_core(), source=source)
    background.add_task(hub.write_to_xbloom, profile_id)
    return MadeRecipe.from_core(made)


# --- Bean bags (#51) ---------------------------------------------------------

BeanBagId = Annotated[int, Path(ge=1, description="The bag's id in Finjan.")]
_BEAN_WRITE_ERRORS = (
    ErrorCode.PROFILE_NOT_FOUND,
    ErrorCode.INVALID_ACTIVITY_SOURCE,
    ErrorCode.INVALID_REQUEST,
)


@router.get(
    "/beans",
    operation_id="getBeanStock",
    tags=["beans"],
    summary="The shared bean stock: every bag, the one in use and the low level",
    description="Beans are shared between the profiles. Each brew the machine starts takes "
    "its recipe's dose from the bag in use (an xPod or tea recipe takes none), so its "
    "`grams_left` goes down with each cup. A bag with fewer grams left than `low_below_g` "
    "is `low`. Bags come oldest roast first, each with where it stands in its resting "
    "range, and `offered_bag_id` is the one to use next. "
    "Reading it changes nothing and isn't logged.",
    responses=documented(),
)
def get_bean_stock(hub: HubDep) -> BeanStockState:
    return BeanStockState.from_core(hub.bean_stock())


@router.post(
    "/beans/bags",
    operation_id="addBeanBag",
    tags=["beans"],
    summary="Add a bag of beans by typing it in",
    description="Name and weight are needed; origin, roast date, price and resting range may be "
    "left out. "
    "The first bag becomes the bag in use. A field that can't be right is refused with "
    "`bean_bag_invalid`, and `fields` names each one; nothing is saved then. Needs no "
    "internet.",
    status_code=201,
    responses=documented(*_BEAN_WRITE_ERRORS, ErrorCode.BEAN_BAG_INVALID),
)
def add_bean_bag(hub: HubDep, source: SourceDep, body: BeanBagDraft) -> BeanBag:
    return BeanBag.from_core(hub.add_bean_bag(body.to_core(), body.profile_id, source=source))


@router.get(
    "/beans/bags/{bag_id}",
    operation_id="getBeanBag",
    tags=["beans"],
    summary="Read one bag of beans",
    responses=documented(ErrorCode.BEAN_BAG_NOT_FOUND, ErrorCode.INVALID_REQUEST),
)
def get_bean_bag(hub: HubDep, bag_id: BeanBagId) -> BeanBag:
    return BeanBag.from_core(hub.bean_bag(bag_id))


@router.put(
    "/beans/bags/{bag_id}/resting",
    operation_id="setBeanBagResting",
    tags=["beans"],
    summary="Set or clear a bag's resting range",
    description="From and to, in days after roast, or both `null` for none. It only changes the "
    "bag's `status`, which is advice: a resting bag can still be used. An end that can't be "
    "right is `bean_bag_invalid`, named in `fields`.",
    responses=documented(
        *_BEAN_WRITE_ERRORS, ErrorCode.BEAN_BAG_NOT_FOUND, ErrorCode.BEAN_BAG_INVALID
    ),
)
def set_bean_bag_resting(
    hub: HubDep, source: SourceDep, bag_id: BeanBagId, body: BeanBagResting
) -> BeanBag:
    return BeanBag.from_core(
        hub.set_bag_resting(
            bag_id, body.rest_from_days, body.rest_to_days, body.profile_id, source=source
        )
    )


@router.put(
    "/beans/bags/{bag_id}/decaf",
    operation_id="setBeanBagDecaf",
    tags=["beans"],
    summary="Mark a bag as decaf, or not",
    description="A decaf bag is suggested after a person's caffeine cut-off, and its cups, past "
    "ones too, count about 3% of the usual caffeine.",
    responses=documented(*_BEAN_WRITE_ERRORS, ErrorCode.BEAN_BAG_NOT_FOUND),
)
def set_bean_bag_decaf(
    hub: HubDep, source: SourceDep, bag_id: BeanBagId, body: BeanBagDecaf
) -> BeanBag:
    return BeanBag.from_core(
        hub.set_bag_decaf(bag_id, body.profile_id, decaf=body.decaf, source=source)
    )


@router.put(
    "/beans/bags/{bag_id}/roast",
    operation_id="setBeanBagRoast",
    tags=["beans"],
    summary="Say how dark a bag was roasted",
    description="It decides the grind and the heat of the bag's starting recipe (#94).",
    responses=documented(*_BEAN_WRITE_ERRORS, ErrorCode.BEAN_BAG_NOT_FOUND),
)
def set_bean_bag_roast(
    hub: HubDep, source: SourceDep, bag_id: BeanBagId, body: BeanBagRoast
) -> BeanBag:
    return BeanBag.from_core(hub.set_bag_roast(bag_id, body.roast, body.profile_id, source=source))


@router.put(
    "/beans/bags/{bag_id}/coffee",
    operation_id="setBeanBagCoffee",
    tags=["beans"],
    summary="Say a bag's variety and process",
    description="The Pi's screensaver shows them with the bag's name.",
    responses=documented(
        *_BEAN_WRITE_ERRORS, ErrorCode.BEAN_BAG_NOT_FOUND, ErrorCode.BEAN_BAG_INVALID
    ),
)
def set_bean_bag_coffee(
    hub: HubDep, source: SourceDep, bag_id: BeanBagId, body: BeanBagCoffee
) -> BeanBag:
    return BeanBag.from_core(
        hub.set_bag_coffee(bag_id, body.variety, body.process, body.profile_id, source=source)
    )


@router.get(
    "/profiles/{profile_id}/first-recipe/{bag_id}",
    operation_id="getFirstRecipe",
    tags=["beans"],
    summary="A starting recipe for a bag of beans",
    description="From this profile's best rated cup of the same beans, or else of the same "
    "country or roast, or else Finjan's own starting point for them. It is always inside the "
    "machine's limits, needs no AI and saves nothing (#94).",
    responses=documented(*_PROFILE_READ_ERRORS, ErrorCode.BEAN_BAG_NOT_FOUND),
)
def get_first_recipe(hub: HubDep, profile_id: ProfileId, bag_id: BeanBagId) -> FirstRecipe:
    return FirstRecipe.from_core(hub.first_recipe(profile_id, bag_id))


@router.put(
    "/beans/in-use",
    operation_id="chooseBeanBag",
    tags=["beans"],
    summary="Choose the bag every brew takes its dose from",
    responses=documented(*_BEAN_WRITE_ERRORS, ErrorCode.BEAN_BAG_NOT_FOUND),
)
def choose_bean_bag(hub: HubDep, source: SourceDep, body: BeanBagChoice) -> BeanStockState:
    return BeanStockState.from_core(hub.use_bean_bag(body.bag_id, body.profile_id, source=source))


@router.put(
    "/beans/low-level",
    operation_id="setLowBeansLevel",
    tags=["beans"],
    summary="Change the grams below which a bag is low",
    description="From 0 to 5000 g; it starts at 50 g. Outside that is `bean_bag_invalid`, "
    "with `fields` naming `grams`.",
    responses=documented(*_BEAN_WRITE_ERRORS, ErrorCode.BEAN_BAG_INVALID),
)
def set_low_beans_level(hub: HubDep, source: SourceDep, body: LowBeansLevel) -> BeanStockState:
    return BeanStockState.from_core(
        hub.set_low_beans_level(body.grams, body.profile_id, source=source)
    )


# --- The water in the tank (#166) ---------------------------------------------


@router.get(
    "/tank",
    operation_id="getTank",
    tags=["machine"],
    summary="About how much water is left in the tank",
    description="An estimate: the last amount a person gave, less the water of each brew "
    "started since. Once the low-water switch reads low it is at most about 270 ml.",
    responses=documented(),
)
def get_tank(hub: HubDep) -> TankWater:
    return TankWater.from_core(hub.tank())


@router.put(
    "/tank",
    operation_id="setTank",
    tags=["machine"],
    summary="Record a refill, or correct how much the tank holds",
    description="It never counts more than a full tank.",
    responses=documented(*_BEAN_WRITE_ERRORS),
)
def set_tank(hub: HubDep, source: SourceDep, body: TankChange) -> TankWater:
    return TankWater.from_core(
        hub.set_tank(body.ml, body.profile_id, added=body.added, source=source)
    )


@router.put(
    "/screensaver",
    operation_id="setScreensaver",
    tags=["machine"],
    summary="Choose what the Pi's screensaver shows",
    description="One choice for everyone. `GET /idle` has it, and the Pi follows within a minute.",
    responses=documented(*_BEAN_WRITE_ERRORS),
)
def set_screensaver(hub: HubDep, source: SourceDep, body: ScreensaverChoice) -> ScreensaverChoice:
    mode = hub.set_screensaver(body.mode, body.profile_id, source=source)
    return ScreensaverChoice(mode=mode, profile_id=body.profile_id)


# --- Machine care (#58) -------------------------------------------------------

CareTaskName = Annotated[CareTask, Path(description="The care task.")]
_CARE_ERRORS = (*_BEAN_WRITE_ERRORS, ErrorCode.CARE_INVALID)


@router.get(
    "/care",
    operation_id="listCare",
    tags=["care"],
    summary="The machine's care tasks: last done, next due and state",
    description="Brushing the grinder, cleaning tablets, descaling and cleaning the water tank. "
    "Counts come from the brews Finjan started, for everyone. These are reminders: nothing "
    "here starts anything on the machine.",
    responses=documented(),
)
def list_care(hub: HubDep) -> CareList:
    return CareList.from_core(hub.care())


@router.put(
    "/care/{task}/done",
    operation_id="markCareDone",
    tags=["care"],
    summary="Mark a care task done, or enter or correct when it was",
    description="Its count starts again and a snooze ends. A date in the future is "
    "`care_invalid`. The log keeps the date it replaced.",
    responses=documented(*_CARE_ERRORS),
)
def mark_care_done(hub: HubDep, source: SourceDep, task: CareTaskName, body: CareDone) -> CareList:
    return CareList.from_core(
        hub.care_done(
            task, body.done_on, body.profile_id, use_supply=body.use_supply, source=source
        )
    )


@router.put(
    "/care/{task}/snooze",
    operation_id="snoozeCare",
    tags=["care"],
    summary="Quiet a due care reminder for some days",
    description="The task stays due. One that isn't due is `care_invalid`.",
    responses=documented(*_CARE_ERRORS),
)
def snooze_care(hub: HubDep, source: SourceDep, task: CareTaskName, body: CareSnooze) -> CareList:
    return CareList.from_core(hub.snooze_care(task, body.days, body.profile_id, source=source))


@router.put(
    "/care/{task}/rule",
    operation_id="setCareRule",
    tags=["care"],
    summary="Change how often a care task comes round",
    description="A number the task doesn't use, or one out of range, is `care_invalid`.",
    responses=documented(*_CARE_ERRORS),
)
def set_care_rule(
    hub: HubDep, source: SourceDep, task: CareTaskName, body: CareRuleChange
) -> CareList:
    return CareList.from_core(
        hub.set_care_rule(task, body.count, body.interval, body.profile_id, source=source)
    )


# --- Supplies (#169) ----------------------------------------------------------


@router.get(
    "/supplies",
    operation_id="listSupplies",
    tags=["care"],
    summary="How many paper filters, grinder tablets and descaler are left",
    description="Shared by everyone. A low or missing supply never stops a brew.",
    responses=documented(),
)
def list_supplies(hub: HubDep) -> SupplyList:
    return SupplyList.from_core(hub.supplies())


@router.put(
    "/supplies/{item}",
    operation_id="changeSupply",
    tags=["care"],
    summary="Change a supply's count, low level or place on the shopping list",
    description="A new `count` is saved only while the old one is still `was`; otherwise it is "
    "`supply_changed`. So one use sent twice takes one.",
    responses=documented(*_BEAN_WRITE_ERRORS, ErrorCode.SUPPLY_CHANGED),
)
def change_supply(
    hub: HubDep,
    source: SourceDep,
    item: Annotated[Supply, Path(description="The supply.")],
    body: SupplyChange,
) -> SupplyList:
    edit = SupplyEdit(body.was, body.count, body.low_level, body.on_list)
    return SupplyList.from_core(hub.change_supply(item, edit, body.profile_id, source=source))


# --- Waters (#54) ------------------------------------------------------------

WaterId = Annotated[int, Path(ge=1, description="The water's id in Finjan.")]


@router.get(
    "/waters",
    operation_id="listWaters",
    tags=["waters"],
    summary="The shared list of waters, and the one in use",
    description="Each brew is noted with the water in use when the machine starts it. "
    "With none in use, brews are saved without one.",
    responses=documented(),
)
def list_waters(hub: HubDep) -> WaterList:
    return WaterList.from_core(hub.waters())


@router.post(
    "/waters",
    operation_id="addWater",
    tags=["waters"],
    summary="Add a water to the list",
    description="The first water on the list becomes the one in use. A name that was on the list "
    "before comes back as the same water, with its past brews. An empty or too long name, or "
    "one already on the list, is `water_invalid`.",
    status_code=201,
    responses=documented(*_BEAN_WRITE_ERRORS, ErrorCode.WATER_INVALID),
)
def add_water(hub: HubDep, source: SourceDep, body: WaterName) -> WaterList:
    return WaterList.from_core(hub.add_water(body.name, body.profile_id, source=source))


@router.put(
    "/waters/in-use",
    operation_id="chooseWater",
    tags=["waters"],
    summary="Choose the water every brew is noted with, or none",
    responses=documented(*_BEAN_WRITE_ERRORS, ErrorCode.WATER_NOT_FOUND),
)
def choose_water(hub: HubDep, source: SourceDep, body: WaterChoice) -> WaterList:
    return WaterList.from_core(hub.use_water(body.water_id, body.profile_id, source=source))


@router.put(
    "/waters/{water_id}",
    operation_id="renameWater",
    tags=["waters"],
    summary="Rename a water",
    description="It stays the same water, so past brews show the new name.",
    responses=documented(*_BEAN_WRITE_ERRORS, ErrorCode.WATER_NOT_FOUND, ErrorCode.WATER_INVALID),
)
def rename_water(hub: HubDep, source: SourceDep, water_id: WaterId, body: WaterName) -> WaterList:
    return WaterList.from_core(
        hub.rename_water(water_id, body.name, body.profile_id, source=source)
    )


@router.delete(
    "/waters/{water_id}",
    operation_id="removeWater",
    tags=["waters"],
    summary="Take a water off the list",
    description="Past brews keep it, and `water_id` still finds them. If it was in use, "
    "none is afterwards.",
    responses=documented(*_BEAN_WRITE_ERRORS, ErrorCode.WATER_NOT_FOUND),
)
def remove_water(
    hub: HubDep,
    source: SourceDep,
    water_id: WaterId,
    profile_id: Annotated[
        str | None, Query(max_length=32, description="The profile doing it, for the activity log.")
    ] = None,
) -> WaterList:
    return WaterList.from_core(hub.remove_water(water_id, profile_id, source=source))


# --- Recipe versions (#43) --------------------------------------------------

VersionNumber = Annotated[int, Path(ge=1, description="The version's number: 1 is the first.")]


@router.get(
    "/profiles/{profile_id}/made-recipes/{recipe_id}/versions",
    operation_id="listMadeRecipeVersions",
    tags=["recipes"],
    summary="Every version of a recipe made in Finjan",
    description="Every save of the recipe, newest first: its number, its settings, when, "
    "by which profile and from which surface, and the version it restored if it was a "
    "restore. The first is the recipe as it is now. Only the profile that made the recipe "
    "can read them.",
    responses=documented(*_PROFILE_READ_ERRORS, ErrorCode.RECIPE_NOT_FOUND),
)
def list_made_recipe_versions(
    hub: HubDep, profile_id: ProfileId, recipe_id: MadeRecipeId
) -> MadeRecipeVersionList:
    return MadeRecipeVersionList(
        versions=[
            MadeRecipeVersion.from_core(version)
            for version in hub.recipe_versions(profile_id, recipe_id)
        ]
    )


@router.get(
    "/profiles/{profile_id}/made-recipes/{recipe_id}/versions/{number}",
    operation_id="getMadeRecipeVersion",
    tags=["recipes"],
    summary="Read one version of a recipe made in Finjan",
    description="A number the recipe doesn't have is `recipe_version_not_found`.",
    responses=documented(
        *_PROFILE_READ_ERRORS, ErrorCode.RECIPE_NOT_FOUND, ErrorCode.RECIPE_VERSION_NOT_FOUND
    ),
)
def get_made_recipe_version(
    hub: HubDep, profile_id: ProfileId, recipe_id: MadeRecipeId, number: VersionNumber
) -> MadeRecipeVersion:
    return MadeRecipeVersion.from_core(hub.recipe_version(profile_id, recipe_id, number))


@router.post(
    "/profiles/{profile_id}/made-recipes/{recipe_id}/versions/{number}/restore",
    operation_id="restoreMadeRecipeVersion",
    tags=["recipes"],
    summary="Restore an earlier version of a recipe made in Finjan",
    description="Makes that version the newest again: it is saved as a new version with "
    "the same settings, which names the one it restored. Every version stays. The restore "
    "is checked against the machine's limits like any save, so a version saved before the "
    "limits changed may be refused with `recipe_outside_limits`; the recipe is unchanged "
    "then. Restoring the newest version saves it again as a new one. Like any save, the "
    "restored recipe is written to this profile's own xBloom account by a sync that "
    "starts after the answer (#44).",
    responses=documented(
        *_MADE_RECIPE_SAVE_ERRORS,
        ErrorCode.RECIPE_NOT_FOUND,
        ErrorCode.RECIPE_VERSION_NOT_FOUND,
    ),
)
def restore_made_recipe_version(  # noqa: PLR0913, PLR0917 - each part of the request
    hub: HubDep,
    source: SourceDep,
    profile_id: ProfileId,
    recipe_id: MadeRecipeId,
    number: VersionNumber,
    background: BackgroundTasks,
) -> MadeRecipe:
    made = hub.restore_recipe_version(profile_id, recipe_id, number, source=source)
    background.add_task(hub.write_to_xbloom, profile_id)
    return MadeRecipe.from_core(made)


# --- Recipes from a share link or its QR code (#45) -------------------------

_SHARE_ERRORS = (
    ErrorCode.SHARE_LINK_INVALID,
    ErrorCode.SHARED_RECIPE_NOT_FOUND,
    ErrorCode.XBLOOM_UNAVAILABLE,
)
QR_MEDIA_TYPE = "application/octet-stream"


@router.post(
    "/profiles/{profile_id}/shared-recipes/preview",
    operation_id="previewSharedRecipe",
    tags=["recipes"],
    summary="Show the recipe an xBloom share link names, before adding it",
    description="Reads the recipe from xBloom's share page and checks it against the machine's "
    "limits. Nothing is saved, and nothing is logged. `can_save` says whether saving would add "
    "it as it is; `problems` names each setting outside the limits. A text that isn't a share "
    "link is `share_link_invalid`, a link xBloom has no recipe for is "
    "`shared_recipe_not_found`, and xBloom out of reach is `xbloom_unavailable`. The guest "
    "keeps no recipes.",
    responses=documented(*_PROFILE_READ_ERRORS, *_SHARE_ERRORS),
)
async def preview_shared_recipe(
    hub: HubDep, profile_id: ProfileId, body: SharedLink
) -> SharedRecipePreview:
    return SharedRecipePreview.from_core(await hub.preview_shared_recipe(profile_id, body.link))


@router.post(
    "/profiles/{profile_id}/shared-recipes",
    operation_id="addSharedRecipe",
    tags=["recipes"],
    summary="Add the recipe an xBloom share link names to this profile's recipes",
    description="Reads the link again, checks the recipe against the machine's limits, then "
    "saves it as one of this profile's recipes made in Finjan (NFR-01). One outside the limits "
    "is `recipe_outside_limits`, naming each field in `fields`; one with settings Finjan can't "
    "read is `shared_recipe_unreadable`. Nothing is saved then. The guest keeps no recipes. "
    "Once saved, the recipe is written to this profile's own xBloom account by a sync that "
    "starts after the answer, like any recipe made in Finjan (#44).",
    status_code=201,
    responses=documented(
        *_MADE_RECIPE_SAVE_ERRORS, *_SHARE_ERRORS, ErrorCode.SHARED_RECIPE_UNREADABLE
    ),
)
async def add_shared_recipe(
    hub: HubDep,
    source: SourceDep,
    profile_id: ProfileId,
    body: SharedLink,
    background: BackgroundTasks,
) -> MadeRecipe:
    made = await hub.add_shared_recipe(profile_id, body.link, source=source)
    background.add_task(hub.write_to_xbloom, profile_id)
    return MadeRecipe.from_core(made)


PictureSide = Annotated[
    int, Query(ge=1, le=QR_MAX_SIDE, description="The picture's size in pixels.")
]


@router.post(
    "/shared-recipes/read-qr",
    operation_id="readQrCode",
    tags=["recipes"],
    summary="Read the share link in a picture of a QR code",
    description="The body is the picture as one grey level per pixel (0 to 255), row by row, "
    f"`width` times `height` bytes, sent as `{QR_MEDIA_TYPE}`. The iPhone makes it from a "
    "photo, so the hub needs no image library. Nothing is saved. A picture with no code Finjan "
    "can read, or whose size doesn't match its bytes, is `qr_code_unreadable`.",
    responses=documented(ErrorCode.QR_CODE_UNREADABLE, ErrorCode.INVALID_REQUEST),
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {QR_MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def read_qr_code(
    hub: HubDep, request: Request, width: PictureSide, height: PictureSide
) -> QrCodeText:
    # Read no more than the picture's size says, so a wrong or huge body stops early.
    pixels = bytearray()
    async for chunk in request.stream():
        pixels += chunk
        if len(pixels) > width * height:
            msg = f"The picture is {width} by {height} pixels, but more bytes were sent."
            raise QrCodeUnreadableError(msg)
    return QrCodeText(link=hub.read_qr_code(bytes(pixels), width, height))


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


# --- Phones (#30) -------------------------------------------------------------

PHONE_COOKIE = "finjan_phone"
"""The cookie that holds a phone's own secret. Only the phone and a hash on the hub know it."""
PHONE_COOKIE_MAX_AGE_S = 400 * 24 * 60 * 60
"""400 days, the longest a browser keeps a cookie. Each time the app opens, it starts again."""


def _client_host(request: Request) -> str | None:
    return None if request.client is None else request.client.host


def _from_the_pi(request: Request) -> None:
    require_the_pi(_client_host(request))


def _from_a_phone(request: Request) -> None:
    require_phone_network(_client_host(request))


PI_ONLY = [Depends(_from_the_pi)]
"""Routes only the Pi itself may call: it makes the codes and signs phones out."""


@router.post(
    "/machine/connect",
    operation_id="connectMachine",
    tags=["machine"],
    summary="Open the machine's Bluetooth link ahead of a brew",
    description="Only from the Pi itself, which calls it when someone touches the screen. It "
    "never starts anything on the machine. An open link is kept for longer: it goes after 15 "
    "minutes with no brew and no call here. A machine that can't be reached is still a 200, "
    "and `link` says why.",
    responses=documented(ErrorCode.PI_ONLY),
    dependencies=PI_ONLY,
)
async def connect_machine(hub: HubDep) -> MachineState:
    return MachineState.from_core(await hub.connect_machine())


@router.post(
    "/machine/disconnect",
    operation_id="disconnectMachine",
    tags=["machine"],
    summary="Let the machine's Bluetooth link go, so the xBloom app can use it",
    description="Only from the Pi itself. While a brew runs the link stays, and `connected` "
    "is still true.",
    responses=documented(ErrorCode.PI_ONLY),
    dependencies=PI_ONLY,
)
async def disconnect_machine(hub: HubDep) -> MachineState:
    return MachineState.from_core(await hub.disconnect_machine())


@router.put(
    "/brews/{brew_id}/taste",
    operation_id="saveCupTaste",
    tags=["brews"],
    summary="Say how a cup tasted",
    description="Only from the Pi itself. Sweetness, acidity, bitterness and body, each from 1 "
    "to 5 or `null`, for the brew's own profile. They replace what was there, and four `null`s "
    "remove it. The same brews can be scored as with `PUT /brews/{brew_id}/rating`.",
    responses=documented(ErrorCode.PI_ONLY, *_RATE_ERRORS),
    dependencies=PI_ONLY,
)
def save_cup_taste(hub: HubDep, source: SourceDep, brew_id: BrewId, body: CupTaste) -> CupTaste:
    return CupTaste.from_core(hub.save_cup_taste(brew_id, body.to_core(), source=source))


@router.get(
    "/profiles/{profile_id}/cups",
    operation_id="listProfileCups",
    tags=["profiles"],
    summary="One profile's last cups, with their scores",
    description="Only from the Pi itself; a phone reads its own person's from `/phone/cups`. "
    "The guest keeps none.",
    responses=documented(ErrorCode.PI_ONLY, *_PROFILE_READ_ERRORS),
    dependencies=PI_ONLY,
)
def list_profile_cups(hub: HubDep, profile_id: ProfileId) -> Cups:
    return Cups.from_core(hub.recent_cups(profile_id))


_GRAPH_DESCRIPTION = (
    "The weight on the scale and the start of each pour, as the machine reported them, and the "
    "recipe's own pours to compare with. Kept for 90 days. `brew_not_found` for another person's "
    "cup, one with no readings, and a blind test's until both cups are rated."
)


@router.get(
    "/profiles/{profile_id}/cups/{brew_id}/graph",
    operation_id="getProfileCupGraph",
    tags=["profiles"],
    summary="What the machine reported during one cup",
    description=f"Only from the Pi itself. {_GRAPH_DESCRIPTION}",
    responses=documented(ErrorCode.PI_ONLY, ErrorCode.BREW_NOT_FOUND, *_PROFILE_READ_ERRORS),
    dependencies=PI_ONLY,
)
def get_profile_cup_graph(hub: HubDep, profile_id: ProfileId, brew_id: BrewId) -> BrewGraph:
    return BrewGraph.from_core(hub.brew_graph(profile_id, brew_id))


OVER_TAILNET = [Depends(_from_a_phone)]
"""Routes a phone calls: only over the tailnet (NFR-08), or from the Pi itself."""

PhoneSecret = Annotated[
    str | None,
    Cookie(
        alias=PHONE_COOKIE,
        max_length=128,
        description="This phone's own secret, set when it signed in. Sent by the browser.",
    ),
]


def _with_cookie(responses: dict[int | str, dict[str, Any]]) -> dict[int | str, dict[str, Any]]:
    responses[200] = {
        "description": "Successful Response",
        "headers": {
            "Set-Cookie": {
                "description": f"`{PHONE_COOKIE}`: this phone's secret, HttpOnly, kept for "
                "400 days from now.",
                "schema": {"type": "string"},
            }
        },
    }
    return responses


def _keep_phone_cookie(request: Request, response: Response, secret: str) -> None:
    response.set_cookie(
        PHONE_COOKIE,
        secret,
        max_age=PHONE_COOKIE_MAX_AGE_S,
        path="/",
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
    )


def _this_phone(hub: Hub, phone: CorePhone, profile: CoreProfile) -> ThisPhone:
    usual = hub.usual_recipe(profile.id)
    return ThisPhone(
        phone=Phone.from_core(phone),
        profile=Profile.from_core(profile),
        usual=None if usual is None else RecipeSummary.from_core(usual),
    )


@router.post(
    "/phones/sign-in-codes",
    operation_id="makePhoneSignInCode",
    tags=["phones"],
    summary="Make a one-time code for a phone to sign in",
    description="Only from the Pi itself. The code is 6 digits, works once, for 10 minutes, "
    "and stops working after 5 wrong tries. Making a new code ends any code still open. "
    "The guest has no phone of its own.",
    responses=documented(
        ErrorCode.PI_ONLY,
        ErrorCode.PROFILE_NOT_FOUND,
        ErrorCode.PROFILE_KEEPS_NOTHING,
        ErrorCode.INVALID_ACTIVITY_SOURCE,
        ErrorCode.INVALID_REQUEST,
    ),
    dependencies=PI_ONLY,
)
def make_phone_sign_in_code(hub: HubDep, source: SourceDep, body: SignInCodeAsk) -> SignInCode:
    return SignInCode.from_core(hub.make_phone_code(body.profile, source=source))


@router.get(
    "/phones",
    operation_id="listPhones",
    tags=["phones"],
    summary="List the signed-in phones",
    description="Only from the Pi itself. Each phone's profile and when it was last used.",
    responses=documented(ErrorCode.PI_ONLY),
    dependencies=PI_ONLY,
)
def list_phones(hub: HubDep) -> PhoneList:
    return PhoneList(phones=[Phone.from_core(phone) for phone in hub.phones()])


@router.delete(
    "/phones/{phone_id}",
    operation_id="removePhone",
    tags=["phones"],
    summary="Sign a phone out from the Pi",
    description="Only from the Pi itself, as for a lost or replaced phone. Its secret stops "
    "working at once, and the app asks for a new code the next time it opens.",
    responses=documented(
        ErrorCode.PI_ONLY,
        ErrorCode.PHONE_NOT_FOUND,
        ErrorCode.INVALID_ACTIVITY_SOURCE,
        ErrorCode.INVALID_REQUEST,
    ),
    dependencies=PI_ONLY,
)
def remove_phone(
    hub: HubDep,
    source: SourceDep,
    phone_id: Annotated[int, Path(ge=1, description="The hub's id for the phone.")],
) -> Phone:
    return Phone.from_core(hub.remove_phone(phone_id, source=source))


@router.post(
    "/phone/sign-in",
    operation_id="signInPhone",
    tags=["phones"],
    summary="Sign this phone in with a code from the Pi",
    description="Over the tailnet only. Sets the `finjan_phone` cookie, which says whose "
    "phone this is from now on.",
    responses=_with_cookie(
        documented(
            ErrorCode.NOT_OVER_TAILSCALE,
            ErrorCode.SIGN_IN_CODE_WRONG,
            ErrorCode.INVALID_ACTIVITY_SOURCE,
            ErrorCode.INVALID_REQUEST,
        )
    ),
    dependencies=OVER_TAILNET,
)
def sign_in_phone(
    hub: HubDep, source: SourceDep, body: PhoneSignInAsk, request: Request, response: Response
) -> ThisPhone:
    signed = hub.sign_in_phone(body.code, source=source)
    _keep_phone_cookie(request, response, signed.secret)
    return _this_phone(hub, signed.phone, hub.profile(signed.phone.profile))


@router.get(
    "/phone",
    operation_id="getThisPhone",
    tags=["phones"],
    summary="Whose phone this is",
    description="Over the tailnet only. The phone and its profile, from the `finjan_phone` "
    "cookie, so the app never shows a profile picker. Each call keeps the cookie for 400 "
    "days more.",
    responses=_with_cookie(
        documented(
            ErrorCode.NOT_OVER_TAILSCALE, ErrorCode.PHONE_NOT_SIGNED_IN, ErrorCode.INVALID_REQUEST
        )
    ),
    dependencies=OVER_TAILNET,
)
def get_this_phone(
    hub: HubDep, request: Request, response: Response, secret: PhoneSecret = None
) -> ThisPhone:
    phone, profile = hub.this_phone(secret)
    if secret is not None:
        _keep_phone_cookie(request, response, secret)
    return _this_phone(hub, phone, profile)


@router.post(
    "/phone/computers/code",
    operation_id="makeComputerCode",
    tags=["phones"],
    summary="Make a one-time code that connects an AI on a computer to this phone's person",
    description="Over the tailnet only. The code works as one made on the Pi: once, for 10 "
    "minutes, and it ends any code still open. `/connect` serves the script that uses it.",
    responses=documented(
        ErrorCode.NOT_OVER_TAILSCALE,
        ErrorCode.PHONE_NOT_SIGNED_IN,
        ErrorCode.INVALID_ACTIVITY_SOURCE,
        ErrorCode.INVALID_REQUEST,
    ),
    dependencies=OVER_TAILNET,
)
def make_computer_code(hub: HubDep, source: SourceDep, secret: PhoneSecret = None) -> SignInCode:
    return SignInCode.from_core(hub.make_computer_code(secret, source=source))


@router.get(
    "/phone/computers",
    operation_id="listComputers",
    tags=["phones"],
    summary="List the computers connected for this phone's person",
    description="Over the tailnet only. Each has the AI it is for and when it was last used.",
    responses=documented(
        ErrorCode.NOT_OVER_TAILSCALE, ErrorCode.PHONE_NOT_SIGNED_IN, ErrorCode.INVALID_REQUEST
    ),
    dependencies=OVER_TAILNET,
)
def list_computers(hub: HubDep, secret: PhoneSecret = None) -> PhoneList:
    return PhoneList(phones=[Phone.from_core(one) for one in hub.computers(secret)])


@router.delete(
    "/phone/computers/{computer_id}",
    operation_id="removeComputer",
    tags=["phones"],
    summary="Disconnect one of this person's computers",
    description="Over the tailnet only. Its secret stops working at once. A phone, or another "
    "person's computer, is `phone_not_found`.",
    responses=documented(
        ErrorCode.NOT_OVER_TAILSCALE,
        ErrorCode.PHONE_NOT_SIGNED_IN,
        ErrorCode.PHONE_NOT_FOUND,
        ErrorCode.INVALID_ACTIVITY_SOURCE,
        ErrorCode.INVALID_REQUEST,
    ),
    dependencies=OVER_TAILNET,
)
def remove_computer(
    hub: HubDep,
    source: SourceDep,
    computer_id: Annotated[int, Path(ge=1, description="The hub's id for the computer.")],
    secret: PhoneSecret = None,
) -> Phone:
    return Phone.from_core(hub.remove_computer(secret, computer_id, source=source))


_SETUP_ERRORS = (
    ErrorCode.NOT_OVER_TAILSCALE,
    ErrorCode.PHONE_NOT_SIGNED_IN,
    ErrorCode.OWNER_ONLY,
    ErrorCode.INVALID_REQUEST,
)
_SETUP_SAVE_ERRORS = (
    *_SETUP_ERRORS,
    ErrorCode.PROFILE_NOT_FOUND,
    ErrorCode.PROFILE_KEEPS_NOTHING,
    ErrorCode.INVALID_ACTIVITY_SOURCE,
    ErrorCode.OWNER_SETUP_INVALID,
)


_AI_SAVE_ERRORS = (
    *_SETUP_ERRORS,
    ErrorCode.INVALID_ACTIVITY_SOURCE,
    ErrorCode.OWNER_SETUP_INVALID,
)


@router.get(
    "/phone/setup",
    operation_id="getOwnerSetup",
    tags=["profiles"],
    summary="Read owner setup and sync status for both household profiles",
    dependencies=OVER_TAILNET,
    responses=documented(*_SETUP_ERRORS),
)
def get_owner_setup(hub: HubDep, secret: PhoneSecret = None) -> OwnerSetup:
    return OwnerSetup(profiles=[SetupProfile.from_core(p) for p in hub.owner_setup(secret)])


@router.put(
    "/phone/setup/{profile_id}/name",
    operation_id="renameSetupProfile",
    tags=["profiles"],
    summary="Change a household profile's display name as the owner",
    dependencies=OVER_TAILNET,
    responses=documented(*_SETUP_SAVE_ERRORS),
)
def rename_setup_profile(
    hub: HubDep,
    source: SourceDep,
    profile_id: ProfileId,
    body: SetupName,
    secret: PhoneSecret = None,
) -> SetupProfile:
    return SetupProfile.from_core(
        hub.rename_setup_profile(secret, profile_id, body.name, source=source)
    )


@router.put(
    "/phone/setup/{profile_id}/xbloom",
    operation_id="linkSetupAccount",
    tags=["profiles"],
    summary="Save a household profile's xBloom login as the owner and try recipe sync",
    dependencies=OVER_TAILNET,
    responses=documented(*_SETUP_SAVE_ERRORS),
)
async def link_setup_account(
    hub: HubDep,
    source: SourceDep,
    profile_id: ProfileId,
    body: SetupAccount,
    secret: PhoneSecret = None,
) -> SetupProfile:
    return SetupProfile.from_core(
        await hub.link_setup_account(
            secret,
            profile_id,
            body.email.get_secret_value(),
            body.password.get_secret_value(),
            source=source,
        )
    )


@router.get(
    "/phone/ai",
    operation_id="getAiSetup",
    tags=["profiles"],
    summary="Read which AIs have a key saved, as the owner",
    dependencies=OVER_TAILNET,
    responses=documented(*_SETUP_ERRORS, ErrorCode.OWNER_SETUP_INVALID),
)
def get_ai_setup(hub: HubDep, secret: PhoneSecret = None) -> AiSetup:
    return AiSetup.from_core(hub.ai_connections(secret))


@router.put(
    "/phone/ai/{provider}",
    operation_id="saveAiKey",
    tags=["profiles"],
    summary="Test an AI's API key and save it for the whole hub, as the owner",
    dependencies=OVER_TAILNET,
    responses=documented(
        *_AI_SAVE_ERRORS,
        ErrorCode.AI_KEY_REFUSED,
        ErrorCode.AI_LIMIT_REACHED,
        ErrorCode.AI_UNAVAILABLE,
    ),
)
async def save_ai_key(
    hub: HubDep, source: SourceDep, provider: ConnectableAi, body: AiKey, secret: PhoneSecret = None
) -> AiSetup:
    return AiSetup.from_core(
        await hub.connect_ai(secret, provider, body.key.get_secret_value(), source=source)
    )


@router.delete(
    "/phone/ai/{provider}",
    operation_id="removeAiKey",
    tags=["profiles"],
    summary="Remove an AI's API key from the hub, as the owner",
    dependencies=OVER_TAILNET,
    responses=documented(*_AI_SAVE_ERRORS),
)
def remove_ai_key(
    hub: HubDep, source: SourceDep, provider: ConnectableAi, secret: PhoneSecret = None
) -> AiSetup:
    return AiSetup.from_core(hub.disconnect_ai(secret, provider, source=source))


@router.post(
    "/phone/chat",
    operation_id="chatWithGahwaji",
    tags=["phones"],
    summary="Ask Gahwaji, as this phone's person",
    description="Over the tailnet only. Sends the conversation to the AI in use, with this "
    "person's own recipes, brews and ratings and the shared beans, waters and tank. When "
    "Gahwaji would brew or save something, `card` says exactly what, and nothing happens "
    "until the person confirms it. The hub keeps and logs none of the conversation, so the "
    "app sends all of it each time. A few fixed commands in English and Arabic need no AI and "
    "work offline: brew my usual, brew and a recipe's name, stop, and what's next. A brew still "
    "gives a card; stop stops this person's running brew at once.",
    dependencies=OVER_TAILNET,
    responses=documented(
        ErrorCode.NOT_OVER_TAILSCALE,
        ErrorCode.PHONE_NOT_SIGNED_IN,
        ErrorCode.NO_USUAL,
        ErrorCode.RECIPE_NOT_BREWABLE,
        ErrorCode.BREW_NOT_STOPPED,
        ErrorCode.AI_NOT_CONNECTED,
        ErrorCode.AI_KEY_REFUSED,
        ErrorCode.AI_LIMIT_REACHED,
        ErrorCode.AI_UNAVAILABLE,
    ),
)
async def chat_with_gahwaji(
    gahwaji: GahwajiDep, body: Chat, secret: PhoneSecret = None
) -> ChatAnswer:
    return ChatAnswer.from_core(await gahwaji.chat(secret, body.to_core()))


_TASTE_ERRORS = (ErrorCode.NOT_OVER_TAILSCALE, ErrorCode.PHONE_NOT_SIGNED_IN)


@router.get(
    "/phone/taste-notes",
    operation_id="listTasteNotes",
    tags=["phones"],
    summary="Read what Gahwaji remembers of this person's taste",
    description="Over the tailnet only. The person comes from the phone, so nobody reads "
    "another's notes. Gahwaji saves one only from a card its person confirmed.",
    dependencies=OVER_TAILNET,
    responses=documented(*_TASTE_ERRORS, ErrorCode.INVALID_REQUEST),
)
def list_taste_notes(hub: HubDep, secret: PhoneSecret = None) -> TasteNotes:
    return TasteNotes.from_core(hub.taste_notes(hub.this_phone(secret)[1].id))


@router.delete(
    "/phone/taste-notes/{note_id}",
    operation_id="deleteTasteNote",
    tags=["phones"],
    summary="Delete one of this person's taste notes",
    description="Over the tailnet only. The note is deleted for good, and later questions to "
    "Gahwaji go without it. Older backups keep it until they are replaced.",
    dependencies=OVER_TAILNET,
    responses=documented(
        *_TASTE_ERRORS, ErrorCode.TASTE_NOTE_NOT_FOUND, ErrorCode.INVALID_ACTIVITY_SOURCE
    ),
)
def delete_taste_note(
    hub: HubDep,
    source: SourceDep,
    note_id: Annotated[int, Path(ge=1, description="The note's `id`.")],
    secret: PhoneSecret = None,
) -> TasteNotes:
    profile = hub.this_phone(secret)[1].id
    hub.delete_taste_note(profile, note_id, source=source)
    return TasteNotes.from_core(hub.taste_notes(profile))


CardId = Annotated[str, Path(min_length=1, max_length=64, description="The card's `id`.")]


def _confirm_responses() -> dict[int | str, dict[str, Any]]:
    codes = {
        ErrorCode.NOT_OVER_TAILSCALE,
        ErrorCode.PHONE_NOT_SIGNED_IN,
        ErrorCode.CARD_CLOSED,
        *_START_ERRORS,
        *_MADE_RECIPE_SAVE_ERRORS,
        ErrorCode.BEAN_BAG_INVALID,
        ErrorCode.TASTE_NOTE_INVALID,
    }
    return documented(*sorted(codes))


@router.post(
    "/phone/cards/{card_id}/confirm",
    operation_id="confirmCard",
    tags=["phones"],
    summary="Confirm what Gahwaji offered on a card",
    description="Over the tailnet only, for the card's own person. Does exactly what the card "
    "says, once. A brew also needs the person's `ready` answer, and can't skip the ready check. "
    "A `then_brew` card saves and syncs, then answers with the brew's card in `next`. "
    "It is logged as Gahwaji's, with its AI, or as the iPhone's when no AI took part. A retry "
    "with the same `Idempotency-Key` does nothing new. A refused Confirm leaves the card open "
    "until it expires, 15 minutes after it was shown.",
    dependencies=OVER_TAILNET,
    responses=_confirm_responses(),
)
async def confirm_card(
    gahwaji: GahwajiDep,
    card_id: CardId,
    body: CardConfirm,
    idempotency_key: Annotated[
        str,
        Header(
            alias=IDEMPOTENCY_KEY,
            min_length=1,
            max_length=128,
            pattern=r"^[!-~]+$",
            description="A key the app makes up for this tap. Send it again when retrying.",
        ),
    ],
    secret: PhoneSecret = None,
) -> CardResult:
    ready = None if body.ready is None else body.ready.to_core()
    return CardResult.from_core(await gahwaji.confirm(secret, card_id, idempotency_key, ready))


@router.post(
    "/phone/cards/{card_id}/undo",
    operation_id="undoCard",
    tags=["phones"],
    summary="Take back what a confirmed card saved",
    description="Over the tailnet only, for the card's own person, within 15 minutes. A changed "
    "recipe gets its earlier version back, as a new version. A new recipe or bag is removed, "
    "unless it was changed, used or written to xBloom since (`undo_too_late`). A brew can't be "
    "undone, only stopped.",
    dependencies=OVER_TAILNET,
    responses=documented(
        ErrorCode.NOT_OVER_TAILSCALE,
        ErrorCode.PHONE_NOT_SIGNED_IN,
        ErrorCode.CARD_CLOSED,
        ErrorCode.UNDO_TOO_LATE,
        ErrorCode.INVALID_ACTIVITY_SOURCE,
    ),
)
async def undo_card(
    gahwaji: GahwajiDep, source: SourceDep, card_id: CardId, secret: PhoneSecret = None
) -> CardResult:
    await gahwaji.undo(secret, card_id, source=source)
    return CardResult(brew=None, can_undo=False, next=None)


_PHONE_READ_ERRORS = (
    ErrorCode.NOT_OVER_TAILSCALE,
    ErrorCode.PHONE_NOT_SIGNED_IN,
    ErrorCode.INVALID_REQUEST,
)


# --- A recipe sent from the iPhone to the Pi (#179) ---------------------------


@router.get(
    "/phone/sent-recipe",
    operation_id="getSentRecipe",
    tags=["phones", "recipes"],
    summary="The recipe this person sent to the Pi, while it waits there",
    description="Over the tailnet only.",
    responses=documented(*_PHONE_READ_ERRORS),
    dependencies=OVER_TAILNET,
)
def get_sent_recipe(hub: HubDep, secret: PhoneSecret = None) -> SentRecipeState:
    return SentRecipeState.from_core(hub.sent_recipe(hub.this_phone(secret)[1].id))


@router.put(
    "/phone/sent-recipe",
    operation_id="sendRecipe",
    tags=["phones", "recipes"],
    summary="Send one of this person's recipes to the Pi",
    description="Over the tailnet only. It waits on the Pi for 15 minutes, in place of one sent "
    "before, and shows only once this person taps their name there. It starts nothing and holds "
    "no place in the queue.",
    responses=documented(
        *_PHONE_READ_ERRORS,
        ErrorCode.INVALID_ACTIVITY_SOURCE,
        ErrorCode.RECIPE_NOT_FOUND,
        ErrorCode.RECIPE_NOT_BREWABLE,
        ErrorCode.RECIPE_CHANGED,
    ),
    dependencies=OVER_TAILNET,
)
def send_recipe(
    hub: HubDep, source: SourceDep, body: RecipeSend, secret: PhoneSecret = None
) -> SentRecipeState:
    profile = hub.this_phone(secret)[1].id
    hub.send_recipe(profile, body.recipe_id, body.version, source=source)
    return SentRecipeState.from_core(hub.sent_recipe(profile))


@router.delete(
    "/phone/sent-recipe",
    operation_id="cancelSentRecipe",
    tags=["phones", "recipes"],
    summary="Take this person's waiting recipe off the Pi",
    description="Over the tailnet only. It doesn't stop a brew.",
    responses=documented(
        *_PHONE_READ_ERRORS, ErrorCode.INVALID_ACTIVITY_SOURCE, ErrorCode.SENT_RECIPE_GONE
    ),
    dependencies=OVER_TAILNET,
)
def cancel_sent_recipe(
    hub: HubDep, source: SourceDep, secret: PhoneSecret = None
) -> SentRecipeState:
    profile = hub.this_phone(secret)[1].id
    hub.cancel_sent_recipe(profile, source=source)
    return SentRecipeState.from_core(hub.sent_recipe(profile))


@router.get(
    "/profiles/{profile_id}/sent-recipe",
    operation_id="getSentRecipeForProfile",
    tags=["profiles", "recipes"],
    summary="The recipe waiting on the Pi for the person who tapped their name",
    description="Only from the Pi itself. The guest has none.",
    responses=documented(ErrorCode.PI_ONLY, *_PROFILE_READ_ERRORS),
    dependencies=PI_ONLY,
)
def get_sent_recipe_for_profile(hub: HubDep, profile_id: ProfileId) -> SentRecipeState:
    return SentRecipeState.from_core(hub.sent_recipe(profile_id))


def _sent_brew_responses() -> dict[int | str, dict[str, Any]]:
    codes = {
        ErrorCode.PI_ONLY,
        *_PROFILE_READ_ERRORS,
        ErrorCode.SENT_RECIPE_GONE,
        *_START_ERRORS,
    } - {ErrorCode.RECIPE_NOT_FOUND}  # A sent recipe always has a local copy: copies are kept.
    responses = documented(*sorted(codes))
    responses[202] = _start_responses()[202]
    return responses


@router.post(
    "/profiles/{profile_id}/sent-recipe/brews",
    operation_id="brewSentRecipe",
    tags=["brews"],
    summary="Brew the recipe waiting on the Pi, as it was sent",
    description="Only from the Pi's own touchscreen. The same as `POST /profiles/{profile_id}"
    "/brews`, for the version that was sent, even if the recipe changed since. One that was "
    "brewed, cancelled, replaced or is out of time is refused with `sent_recipe_gone`. A brew "
    "that didn't start leaves it waiting.",
    status_code=202,
    responses=_sent_brew_responses(),
    dependencies=PI_ONLY,
)
async def brew_sent_recipe(  # noqa: PLR0913, PLR0917 - each part of the request
    hub: HubDep,
    source: SourceDep,
    profile_id: ProfileId,
    body: SentRecipeBrew,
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
    started = await hub.brew_sent_recipe(
        profile_id, body.sent_id, idempotency_key, source=source, ready=ready
    )
    if started.replayed:
        response.headers[REPLAYED] = "true"
    return BrewRequest.from_core(started.view)


def _usual_brew_responses() -> dict[int | str, dict[str, Any]]:
    codes = {
        ErrorCode.NOT_OVER_TAILSCALE,
        ErrorCode.PHONE_NOT_SIGNED_IN,
        ErrorCode.NO_USUAL,
        *_START_ERRORS,
    } - {ErrorCode.RECIPE_NOT_FOUND}  # A usual always has its local copy: copies are kept.
    responses = documented(*sorted(codes))
    responses[202] = _start_responses()[202]
    return responses


@router.post(
    "/phone/usual/brews",
    operation_id="brewUsualFromThisPhone",
    tags=["phones", "brews"],
    summary="Brew this phone's usual",
    description="Over the tailnet only. Asks for a brew of the usual of the profile the "
    "`finjan_phone` cookie belongs to, so the brew counts for that person; the request "
    "names no recipe or profile. Otherwise it is `POST /brews`: the ready check runs at "
    "the brew's turn, the body's `ready` answer counts when the turn comes at once, a "
    "queued brew asks again at its turn, and a retry with the same `Idempotency-Key` gets "
    "the same request back and never brews twice.",
    status_code=202,
    responses=_usual_brew_responses(),
    dependencies=OVER_TAILNET,
)
async def brew_usual_from_this_phone(  # noqa: PLR0913, PLR0917 - each is a separate input FastAPI reads
    hub: HubDep,
    source: SourceDep,
    body: UsualBrewStart,
    response: Response,
    idempotency_key: Annotated[
        str,
        Header(
            alias=IDEMPOTENCY_KEY,
            min_length=1,
            max_length=128,
            pattern=r"^[!-~]+$",
            description="A key the app makes up for this brew. Send the same key when "
            "retrying the same request.",
        ),
    ],
    secret: PhoneSecret = None,
) -> BrewRequest:
    ready = None if body.ready is None else body.ready.to_core()
    started = await hub.brew_usual(secret, idempotency_key, source=source, ready=ready)
    if started.replayed:
        response.headers[REPLAYED] = "true"
    return BrewRequest.from_core(started.view)


@router.get(
    "/phone/dial-in",
    operation_id="getDialIn",
    tags=["phones", "brews"],
    summary="Where this person's dial-in stands",
    description="Over the tailnet only. The cups so far, what to brew next, and the best cup "
    "once all three are rated (#93).",
    responses=documented(*_PHONE_READ_ERRORS),
    dependencies=OVER_TAILNET,
)
def get_dial_in(hub: HubDep, secret: PhoneSecret = None) -> DialInState:
    return DialInState.from_core(hub.dial_in(hub.this_phone(secret)[1].id))


@router.post(
    "/phone/dial-in",
    operation_id="startDialIn",
    tags=["phones", "brews"],
    summary="Start three test cups of the bag in use",
    description="Over the tailnet only. The first cup is the recipe as saved; the others "
    "change only its grind. It takes the place of a dial-in still open. Nothing is brewed.",
    responses=documented(
        *_PHONE_READ_ERRORS,
        ErrorCode.INVALID_ACTIVITY_SOURCE,
        ErrorCode.RECIPE_NOT_FOUND,
        ErrorCode.RECIPE_NOT_BREWABLE,
        ErrorCode.DIAL_IN_NOT_NOW,
    ),
    dependencies=OVER_TAILNET,
)
def start_dial_in(
    hub: HubDep, source: SourceDep, body: DialInStart, secret: PhoneSecret = None
) -> DialInState:
    profile = hub.this_phone(secret)[1].id
    hub.start_dial_in(profile, body.recipe_id, source=source)
    return DialInState.from_core(hub.dial_in(profile))


@router.delete(
    "/phone/dial-in",
    operation_id="stopDialIn",
    tags=["phones", "brews"],
    summary="Stop the dial-in and save nothing",
    description="Over the tailnet only. The cups stay in history. It doesn't stop a brew.",
    responses=documented(
        *_PHONE_READ_ERRORS, ErrorCode.INVALID_ACTIVITY_SOURCE, ErrorCode.DIAL_IN_NOT_NOW
    ),
    dependencies=OVER_TAILNET,
)
def stop_dial_in(hub: HubDep, source: SourceDep, secret: PhoneSecret = None) -> DialInState:
    profile = hub.this_phone(secret)[1].id
    hub.stop_dial_in(profile, source=source)
    return DialInState.from_core(hub.dial_in(profile))


@router.post(
    "/phone/dial-in/recipe",
    operation_id="saveDialIn",
    tags=["phones", "recipes"],
    summary="Save the best test cup as the bean's recipe",
    description="Over the tailnet only. Saves a new recipe named after the beans, once all "
    "three cups are rated, and ends the dial-in. It is then written to this person's own "
    "xBloom account, as every recipe made in Finjan.",
    status_code=201,
    responses=documented(
        *_PHONE_READ_ERRORS,
        ErrorCode.INVALID_ACTIVITY_SOURCE,
        ErrorCode.DIAL_IN_NOT_NOW,
        ErrorCode.RECIPE_OUTSIDE_LIMITS,
    ),
    dependencies=OVER_TAILNET,
)
def save_dial_in(
    hub: HubDep, source: SourceDep, background: BackgroundTasks, secret: PhoneSecret = None
) -> MadeRecipe:
    profile = hub.this_phone(secret)[1].id
    made = hub.save_dial_in(profile, source=source)
    background.add_task(hub.write_to_xbloom, profile)
    return MadeRecipe.from_core(made)


def _test_cup_responses(not_now: ErrorCode) -> dict[int | str, dict[str, Any]]:
    codes = {
        ErrorCode.NOT_OVER_TAILSCALE,
        ErrorCode.PHONE_NOT_SIGNED_IN,
        not_now,
        *_START_ERRORS,
    } - {ErrorCode.RECIPE_NOT_FOUND}  # Its recipe always has a local copy: copies are kept.
    responses = documented(*sorted(codes))
    responses[202] = _start_responses()[202]
    return responses


@router.post(
    "/phone/dial-in/brews",
    operation_id="brewDialInCup",
    tags=["phones", "brews"],
    summary="Brew the dial-in's next test cup",
    description="Over the tailnet only. As `POST /phone/usual/brews`, with the same ready "
    "check and `Idempotency-Key`. The hub picks the recipe and the grind.",
    status_code=202,
    responses=_test_cup_responses(ErrorCode.DIAL_IN_NOT_NOW),
    dependencies=OVER_TAILNET,
)
async def brew_dial_in_cup(  # noqa: PLR0913, PLR0917 - each is a separate input FastAPI reads
    hub: HubDep,
    source: SourceDep,
    body: UsualBrewStart,
    response: Response,
    idempotency_key: Annotated[
        str,
        Header(
            alias=IDEMPOTENCY_KEY,
            min_length=1,
            max_length=128,
            pattern=r"^[!-~]+$",
            description="A key the app makes up for this brew. Send the same key when "
            "retrying the same request.",
        ),
    ],
    secret: PhoneSecret = None,
) -> BrewRequest:
    ready = None if body.ready is None else body.ready.to_core()
    started = await hub.brew_dial_in_cup(
        hub.this_phone(secret)[1].id, idempotency_key, source=source, ready=ready
    )
    if started.replayed:
        response.headers[REPLAYED] = "true"
    return BrewRequest.from_core(started.view)


def _blind_state(hub: Hub, profile: str) -> BlindTestState:
    return BlindTestState.from_core(hub.blind_test(profile), hub.blind_test_choices(profile))


@router.get(
    "/phone/blind-test",
    operation_id="getBlindTest",
    tags=["phones", "brews"],
    summary="Where this person's blind taste test stands",
    description="Over the tailnet only. The open test, which never says which cup is which, "
    "the recipes a new one can compare, and past results (#102).",
    responses=documented(*_PHONE_READ_ERRORS),
    dependencies=OVER_TAILNET,
)
def get_blind_test(hub: HubDep, secret: PhoneSecret = None) -> BlindTestState:
    return _blind_state(hub, hub.this_phone(secret)[1].id)


@router.post(
    "/phone/blind-test",
    operation_id="startBlindTest",
    tags=["phones", "brews"],
    summary="Start a blind taste test of two recipes",
    description="Over the tailnet only. The hub picks the order and tells nobody. Both need "
    "the same dripper and dose. Nothing is brewed.",
    responses=documented(
        *_PHONE_READ_ERRORS,
        ErrorCode.INVALID_ACTIVITY_SOURCE,
        ErrorCode.RECIPE_NOT_FOUND,
        ErrorCode.RECIPE_NOT_BREWABLE,
        ErrorCode.BLIND_TEST_NOT_NOW,
    ),
    dependencies=OVER_TAILNET,
)
def start_blind_test(
    hub: HubDep, source: SourceDep, body: BlindTestStart, secret: PhoneSecret = None
) -> BlindTestState:
    profile = hub.this_phone(secret)[1].id
    hub.start_blind_test(profile, body.recipe_ids, source=source)
    return _blind_state(hub, profile)


@router.delete(
    "/phone/blind-test",
    operation_id="stopBlindTest",
    tags=["phones", "brews"],
    summary="Stop the blind taste test with no result",
    description="Over the tailnet only. The cups already brewed get their real names in "
    "history. The other cup isn't brewed. It doesn't stop a brew.",
    responses=documented(
        *_PHONE_READ_ERRORS, ErrorCode.INVALID_ACTIVITY_SOURCE, ErrorCode.BLIND_TEST_NOT_NOW
    ),
    dependencies=OVER_TAILNET,
)
def stop_blind_test(hub: HubDep, source: SourceDep, secret: PhoneSecret = None) -> BlindTestState:
    profile = hub.this_phone(secret)[1].id
    hub.stop_blind_test(profile, source=source)
    return _blind_state(hub, profile)


@router.post(
    "/phone/blind-test/brews",
    operation_id="brewBlindCup",
    tags=["phones", "brews"],
    summary="Brew the blind taste test's next cup",
    description="Over the tailnet only. As `POST /phone/usual/brews`, with the same ready "
    'check and `Idempotency-Key`. Its brew is "Cup A" or "Cup B", with no settings, until '
    "both cups are rated.",
    status_code=202,
    responses=_test_cup_responses(ErrorCode.BLIND_TEST_NOT_NOW),
    dependencies=OVER_TAILNET,
)
async def brew_blind_cup(  # noqa: PLR0913, PLR0917 - each is a separate input FastAPI reads
    hub: HubDep,
    source: SourceDep,
    body: UsualBrewStart,
    response: Response,
    idempotency_key: Annotated[
        str,
        Header(
            alias=IDEMPOTENCY_KEY,
            min_length=1,
            max_length=128,
            pattern=r"^[!-~]+$",
            description="A key the app makes up for this brew. Send the same key when "
            "retrying the same request.",
        ),
    ],
    secret: PhoneSecret = None,
) -> BrewRequest:
    ready = None if body.ready is None else body.ready.to_core()
    started = await hub.brew_blind_cup(
        hub.this_phone(secret)[1].id, idempotency_key, source=source, ready=ready
    )
    if started.replayed:
        response.headers[REPLAYED] = "true"
    return BrewRequest.from_core(started.view)


_RINSE_DESCRIPTION = (
    "A little hot water through the empty paper filter, as much as the profile's `rinse_ml`. "
    "It is a brew request like any other (`Idempotency-Key`, stop, live status), but it never "
    "waits in the queue: while the machine isn't free, or with the rinse off, it is "
    "`rinse_not_now`. No brew follows it by itself, and it is in no history or count."
)


@router.post(
    "/phone/rinse",
    operation_id="rinseFromThisPhone",
    tags=["phones", "brews"],
    summary="Rinse the empty paper filter",
    description=f"Over the tailnet only. {_RINSE_DESCRIPTION}",
    status_code=202,
    responses=_test_cup_responses(ErrorCode.RINSE_NOT_NOW),
    dependencies=OVER_TAILNET,
)
async def rinse_from_this_phone(  # noqa: PLR0913, PLR0917 - each is a separate input FastAPI reads
    hub: HubDep,
    source: SourceDep,
    body: RinseStart,
    response: Response,
    idempotency_key: Annotated[
        str,
        Header(
            alias=IDEMPOTENCY_KEY,
            min_length=1,
            max_length=128,
            pattern=r"^[!-~]+$",
            description="A key the app makes up for this rinse. Send the same key when "
            "retrying the same request.",
        ),
    ],
    secret: PhoneSecret = None,
) -> BrewRequest:
    profile_id = hub.this_phone(secret)[1].id
    started = await hub.rinse(profile_id, idempotency_key, body.dripper, source=source)
    if started.replayed:
        response.headers[REPLAYED] = "true"
    return BrewRequest.from_core(started.view)


_WATER_TEST_DESCRIPTION = (
    "45 ml of room temperature water and no coffee, to see that the machine pours. It is a "
    "brew request like any other (`Idempotency-Key`, stop, live status), but it never waits "
    "in the queue: while the machine isn't free it is `machine_busy`. It is in no history "
    "or count."
)


@router.post(
    "/phone/water-test",
    operation_id="testWaterFromThisPhone",
    tags=["phones", "brews"],
    summary="Test the water",
    description=f"Over the tailnet only. {_WATER_TEST_DESCRIPTION}",
    status_code=202,
    responses=_test_cup_responses(ErrorCode.MACHINE_BUSY),
    dependencies=OVER_TAILNET,
)
async def water_test_from_this_phone(  # noqa: PLR0913, PLR0917 - each is a separate input FastAPI reads
    hub: HubDep,
    source: SourceDep,
    body: WaterTestStart,
    response: Response,
    idempotency_key: Annotated[
        str,
        Header(
            alias=IDEMPOTENCY_KEY,
            min_length=1,
            max_length=128,
            pattern=r"^[!-~]+$",
            description="A key the app makes up for this test. Send the same key when "
            "retrying the same request.",
        ),
    ],
    secret: PhoneSecret = None,
) -> BrewRequest:
    started = await hub.test_water(idempotency_key, hub.this_phone(secret)[1].id, source=source)
    if started.replayed:
        response.headers[REPLAYED] = "true"
    return BrewRequest.from_core(started.view)


def _phone_brew_responses() -> dict[int | str, dict[str, Any]]:
    responses = documented(
        ErrorCode.NOT_OVER_TAILSCALE, ErrorCode.PHONE_NOT_SIGNED_IN, *_START_ERRORS
    )
    responses[202] = _start_responses()[202]
    return responses


@router.post(
    "/phone/brews",
    operation_id="brewFromThisPhone",
    tags=["phones", "brews"],
    summary="Brew one of this person's recipes from their phone",
    description="Over the tailnet only. As `POST /phone/usual/brews`, for the recipe named: "
    "one of the synced recipes of the profile the `finjan_phone` cookie belongs to, as saved "
    "or with `one_time` for this cup only (#171).",
    status_code=202,
    responses=_phone_brew_responses(),
    dependencies=OVER_TAILNET,
)
async def brew_from_this_phone(  # noqa: PLR0913, PLR0917 - each is a separate input FastAPI reads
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
            description="A key the app makes up for this brew. Send the same key when "
            "retrying the same request.",
        ),
    ],
    secret: PhoneSecret = None,
) -> BrewRequest:
    ready = None if body.ready is None else body.ready.to_core()
    started = await hub.brew_from_this_phone(
        secret,
        body.recipe_id,
        idempotency_key,
        source=source,
        ready=ready,
        change=body.change(),
    )
    if started.replayed:
        response.headers[REPLAYED] = "true"
    return BrewRequest.from_core(started.view)


StopBrewId = Annotated[int, Path(ge=1, description="The running brew's id in history.")]

_STOP_ERRORS = (
    ErrorCode.BREW_NOT_RUNNING,
    ErrorCode.BREW_NOT_STOPPED,
    ErrorCode.INVALID_ACTIVITY_SOURCE,
    ErrorCode.INVALID_REQUEST,
)
_STOP_DESCRIPTION = (
    "Sends the machine one stop for the brew that is running now, when it is this "
    "person's own (FR-04). Answers once the stop was sent, with the brew still "
    "`started`; the machine's report of the stop ends it as `stopped`, with "
    "`stop_reason` `person`, on the live stream and in history. A stop the machine "
    "didn't take is never retried (`brew_not_stopped`): stop it at the machine."
)


@router.post(
    "/phone/brews/{brew_id}/stop",
    operation_id="stopBrewFromThisPhone",
    tags=["phones", "brews"],
    summary="Stop this phone's person's running brew",
    description="Over the tailnet only. The person is the one the `finjan_phone` cookie "
    f"belongs to; nobody else's brew can be stopped. {_STOP_DESCRIPTION}",
    status_code=202,
    responses=documented(
        ErrorCode.NOT_OVER_TAILSCALE,
        ErrorCode.PHONE_NOT_SIGNED_IN,
        ErrorCode.NOT_YOUR_BREW_TO_STOP,
        *_STOP_ERRORS,
    ),
    dependencies=OVER_TAILNET,
)
async def stop_brew_from_this_phone(
    hub: HubDep, source: SourceDep, brew_id: StopBrewId, secret: PhoneSecret = None
) -> Brew:
    record = await hub.stop_brew_from_this_phone(secret, brew_id, source=source)
    return Brew.from_core(record)


@router.put(
    "/phone/brews/{brew_id}/rating",
    operation_id="rateBrewFromThisPhone",
    tags=["phones", "brews"],
    summary="Rate the cup from one of this phone's brews",
    description="Over the tailnet only. `PUT /brews/{brew_id}/rating` for the profile the "
    "`finjan_phone` cookie belongs to: the brew must be one of that profile's own, so a "
    "phone never rates someone else's cup.",
    responses=documented(
        ErrorCode.NOT_OVER_TAILSCALE,
        ErrorCode.PHONE_NOT_SIGNED_IN,
        ErrorCode.NOT_YOUR_BREW,
        *_RATE_ERRORS,
    ),
    dependencies=OVER_TAILNET,
)
def rate_brew_from_this_phone(
    hub: HubDep,
    source: SourceDep,
    brew_id: BrewId,
    body: CupScore,
    secret: PhoneSecret = None,
) -> CupRating:
    rated = hub.rate_brew_from_phone(secret, brew_id, body.score, source=source)
    return CupRating.from_core(rated)


@router.put(
    "/phone/brews/{brew_id}/taste",
    operation_id="saveCupTasteFromThisPhone",
    tags=["phones", "brews"],
    summary="Say how one of this phone's cups tasted",
    description="Over the tailnet only. `PUT /brews/{brew_id}/taste`, for this phone's own "
    "person's brews only.",
    responses=documented(
        ErrorCode.NOT_OVER_TAILSCALE,
        ErrorCode.PHONE_NOT_SIGNED_IN,
        ErrorCode.NOT_YOUR_BREW,
        *_RATE_ERRORS,
    ),
    dependencies=OVER_TAILNET,
)
def save_cup_taste_from_this_phone(
    hub: HubDep, source: SourceDep, brew_id: BrewId, body: CupTaste, secret: PhoneSecret = None
) -> CupTaste:
    saved = hub.save_cup_taste_from_phone(secret, brew_id, body.to_core(), source=source)
    return CupTaste.from_core(saved)


@router.get(
    "/phone/cups",
    operation_id="listThisPhonesCups",
    tags=["phones"],
    summary="This person's last cups, with their scores",
    description="Over the tailnet only. The person comes from the phone, so nobody reads "
    "another's scores.",
    responses=documented(*_TASTE_ERRORS, ErrorCode.INVALID_REQUEST),
    dependencies=OVER_TAILNET,
)
def list_this_phones_cups(hub: HubDep, secret: PhoneSecret = None) -> Cups:
    return Cups.from_core(hub.recent_cups(hub.this_phone(secret)[1].id))


@router.get(
    "/phone/cups/{brew_id}/graph",
    operation_id="getThisPhonesCupGraph",
    tags=["phones"],
    summary="What the machine reported during one of this person's cups",
    description=f"Over the tailnet only. {_GRAPH_DESCRIPTION}",
    responses=documented(*_TASTE_ERRORS, ErrorCode.BREW_NOT_FOUND, ErrorCode.INVALID_REQUEST),
    dependencies=OVER_TAILNET,
)
def get_this_phones_cup_graph(
    hub: HubDep, brew_id: BrewId, secret: PhoneSecret = None
) -> BrewGraph:
    return BrewGraph.from_core(hub.brew_graph(hub.this_phone(secret)[1].id, brew_id))


@router.delete(
    "/phone",
    operation_id="signOutThisPhone",
    tags=["phones"],
    summary="Sign this phone out",
    description="Over the tailnet only. The phone's secret stops working at once, and its "
    "cookie is cleared.",
    responses=documented(
        ErrorCode.NOT_OVER_TAILSCALE,
        ErrorCode.PHONE_NOT_SIGNED_IN,
        ErrorCode.INVALID_ACTIVITY_SOURCE,
        ErrorCode.INVALID_REQUEST,
    ),
    dependencies=OVER_TAILNET,
)
def sign_out_this_phone(
    hub: HubDep, source: SourceDep, response: Response, secret: PhoneSecret = None
) -> Phone:
    phone = hub.sign_out_phone(secret, source=source)
    response.delete_cookie(PHONE_COOKIE, path="/", httponly=True, samesite="lax")
    return Phone.from_core(phone)


# --- The Pi's name tap (#32) ---------------------------------------------------


def _water_test_responses() -> dict[int | str, dict[str, Any]]:
    # It is built in, so it is always found.
    codes = {*_START_ERRORS, ErrorCode.PI_ONLY} - {ErrorCode.RECIPE_NOT_FOUND}
    responses = documented(*sorted(codes))
    responses[202] = _start_responses()[202]
    return responses


def _pi_start_responses(*more: ErrorCode) -> dict[int | str, dict[str, Any]]:
    responses = documented(
        *_START_ERRORS,
        *more,
        ErrorCode.PROFILE_NOT_FOUND,
        ErrorCode.PI_ONLY,
        ErrorCode.NOT_ON_GUEST_MENU,
    )
    responses[202] = _start_responses()[202]
    return responses


@router.post(
    "/profiles/{profile_id}/rinse",
    operation_id="rinseForProfile",
    tags=["brews"],
    summary="Rinse the empty paper filter, from the Pi",
    description=f"Only from the Pi's own touchscreen. {_RINSE_DESCRIPTION}",
    status_code=202,
    responses=_pi_start_responses(ErrorCode.RINSE_NOT_NOW),
    dependencies=PI_ONLY,
)
async def rinse_for_profile(  # noqa: PLR0913, PLR0917 - each is a separate input FastAPI reads
    hub: HubDep,
    source: SourceDep,
    profile_id: ProfileId,
    body: RinseStart,
    response: Response,
    idempotency_key: Annotated[
        str,
        Header(
            alias=IDEMPOTENCY_KEY,
            min_length=1,
            max_length=128,
            pattern=r"^[!-~]+$",
            description="A key the app makes up for this rinse. Send the same key when "
            "retrying the same request.",
        ),
    ],
) -> BrewRequest:
    started = await hub.rinse(profile_id, idempotency_key, body.dripper, source=source)
    if started.replayed:
        response.headers[REPLAYED] = "true"
    return BrewRequest.from_core(started.view)


@router.post(
    "/water-test",
    operation_id="testWater",
    tags=["brews"],
    summary="Test the water, from the Pi",
    description="Only from the Pi's own touchscreen, and nobody has to tap a name. "
    f"{_WATER_TEST_DESCRIPTION}",
    status_code=202,
    responses=_water_test_responses(),
    dependencies=PI_ONLY,
)
async def water_test_from_the_pi(
    hub: HubDep,
    source: SourceDep,
    body: WaterTestStart,
    response: Response,
    idempotency_key: Annotated[
        str,
        Header(
            alias=IDEMPOTENCY_KEY,
            min_length=1,
            max_length=128,
            pattern=r"^[!-~]+$",
            description="A key the app makes up for this test. Send the same key when "
            "retrying the same request.",
        ),
    ],
) -> BrewRequest:
    started = await hub.test_water(idempotency_key, source=source)
    if started.replayed:
        response.headers[REPLAYED] = "true"
    return BrewRequest.from_core(started.view)


@router.post(
    "/profiles/{profile_id}/brews",
    operation_id="startBrewForProfile",
    tags=["brews"],
    summary="Ask for a brew for the person who tapped their name on the Pi",
    description="Only from the Pi's own touchscreen (`Finjan-Surface: pi`, from the Pi "
    "itself). The same as `POST /brews`, with the queue, the ready check and the same "
    "`Idempotency-Key` rules, but the brew, its history and its activity log entry belong "
    "to this profile, and the recipe is one of this profile's own synced recipes. For the "
    "guest (`/profiles/guest/brews`), the recipe is one on the guest menu instead: the "
    "brew goes to the activity log and counts in nobody's history.",
    status_code=202,
    responses=_pi_start_responses(),
    dependencies=PI_ONLY,
)
async def start_brew_for_profile(  # noqa: PLR0913, PLR0917 - each part of the request
    hub: HubDep,
    source: SourceDep,
    profile_id: ProfileId,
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
    started = await hub.start_brew_at_the_pi(
        profile_id,
        body.recipe_id,
        idempotency_key,
        source=source,
        ready=ready,
        change=body.change(),
    )
    if started.replayed:
        response.headers[REPLAYED] = "true"
    return BrewRequest.from_core(started.view)


@router.delete(
    "/profiles/{profile_id}/queue/{request_id}",
    operation_id="cancelBrewRequestForProfile",
    tags=["brews"],
    summary="Cancel a waiting brew for the person who tapped their name on the Pi",
    description="Only from the Pi's own touchscreen, and only this profile's own request "
    "while it is still waiting, as for `DELETE /queue/{request_id}`.",
    responses=documented(
        ErrorCode.BREW_REQUEST_NOT_FOUND,
        ErrorCode.NOT_YOUR_BREW_REQUEST,
        ErrorCode.BREW_REQUEST_NOT_WAITING,
        ErrorCode.PI_ONLY,
        ErrorCode.INVALID_ACTIVITY_SOURCE,
        ErrorCode.INVALID_REQUEST,
    ),
    dependencies=PI_ONLY,
)
def cancel_brew_request_for_profile(
    hub: HubDep, source: SourceDep, profile_id: ProfileId, request_id: RequestId
) -> BrewRequest:
    view = hub.cancel_brew_request_at_the_pi(request_id, profile_id, source=source)
    return BrewRequest.from_core(view)


@router.post(
    "/profiles/{profile_id}/brews/{brew_id}/stop",
    operation_id="stopBrewForProfile",
    tags=["brews"],
    summary="Stop the running brew from the Pi, whoever's brew it is",
    description="Only from the Pi's own touchscreen (`Finjan-Surface: pi`, from the Pi "
    "itself). The Pi stops any running brew, since it is the one control everyone at the "
    "machine can reach; `profile_id` is the person who tapped their name, or the brew's "
    f"own person when nobody did, and the log names it. {_STOP_DESCRIPTION}",
    status_code=202,
    responses=documented(ErrorCode.PROFILE_NOT_FOUND, ErrorCode.PI_ONLY, *_STOP_ERRORS),
    dependencies=PI_ONLY,
)
async def stop_brew_for_profile(
    hub: HubDep, source: SourceDep, profile_id: ProfileId, brew_id: StopBrewId
) -> Brew:
    record = await hub.stop_brew_at_the_pi(brew_id, profile_id, source=source)
    return Brew.from_core(record)


# --- Guest mode (#38) -----------------------------------------------------------


@router.get(
    "/guest/menu",
    operation_id="getGuestMenu",
    tags=["guest"],
    summary="The guest menu: the short list of recipes a guest brews from",
    description="The recipes Hakim put on the guest menu, from his own synced recipes, in the "
    "order he added them. A guest brews one on the Pi with `POST "
    "/profiles/guest/brews`; the brew goes to the activity log and counts in nobody's "
    "history. The menu shows no profile, history or setting.",
    responses=documented(),
)
def get_guest_menu(hub: HubDep) -> GuestMenu:
    return GuestMenu.from_core(hub.guest_menu(), GUEST_MENU_SIZE)


_GUEST_MENU_ERRORS = (
    ErrorCode.PROFILE_NOT_FOUND,
    ErrorCode.OWNER_ONLY,
    ErrorCode.PI_ONLY,
    ErrorCode.INVALID_ACTIVITY_SOURCE,
    ErrorCode.INVALID_REQUEST,
)


@router.put(
    "/profiles/{profile_id}/guest-menu/{recipe_id}",
    operation_id="addToGuestMenu",
    tags=["guest"],
    summary="Put one of the owner's recipes on the guest menu",
    description="Only from the Pi's own touchscreen (`Finjan-Surface: pi`, from the Pi itself), "
    "and only for the owner, Hakim, after he tapped his name. The recipe must be one of his "
    f"own synced recipes, and brewable. The menu holds at most {GUEST_MENU_SIZE}. Adding one "
    "that is already on it is harmless. Answers with the menu as it now stands.",
    responses=documented(
        *_GUEST_MENU_ERRORS,
        ErrorCode.RECIPE_NOT_FOUND,
        ErrorCode.RECIPE_NOT_BREWABLE,
        ErrorCode.GUEST_MENU_FULL,
    ),
    dependencies=PI_ONLY,
)
def add_to_guest_menu(
    hub: HubDep, source: SourceDep, profile_id: ProfileId, recipe_id: FavouriteRecipeId
) -> GuestMenu:
    return GuestMenu.from_core(
        hub.add_to_guest_menu(profile_id, recipe_id, source=source), GUEST_MENU_SIZE
    )


@router.delete(
    "/profiles/{profile_id}/guest-menu/{recipe_id}",
    operation_id="removeFromGuestMenu",
    tags=["guest"],
    summary="Take a recipe off the guest menu",
    description="Only from the Pi's own touchscreen, and only for the owner, as for adding "
    "one. Harmless when the recipe isn't on the menu.",
    responses=documented(*_GUEST_MENU_ERRORS),
    dependencies=PI_ONLY,
)
def remove_from_guest_menu(
    hub: HubDep, source: SourceDep, profile_id: ProfileId, recipe_id: FavouriteRecipeId
) -> GuestMenu:
    return GuestMenu.from_core(
        hub.remove_from_guest_menu(profile_id, recipe_id, source=source), GUEST_MENU_SIZE
    )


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


@router.get(
    "/backup/restore-test",
    operation_id="getRestoreTestStatus",
    tags=["hub"],
    summary="The weekly restore test: failing or not, last pass, newest runs",
    description="Once a week the hub rebuilds a working hub from the newest backup, on the "
    "simulated machine, and checks it against the live database (#49). `failing` is true "
    "when the newest run failed; each run says why, as a stable code and a message for a "
    "person, and gives the record counts it compared.",
    responses=documented(),
)
def get_restore_test_status(hub: HubDep) -> RestoreTestState:
    return RestoreTestState.from_core(hub.restore_status())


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
            await hub.close()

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
    _serve_iphone_app(app)
    _serve_phone_app(app)
    _serve_strings(app)
    install_log_view(app)
    install_phone_view(app)
    install_connect_script(app, OVER_TAILNET)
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


def _serve_iphone_app(app: FastAPI) -> None:
    """Serve the iPhone web app at :data:`IPHONE_APP_PATH` (#30).

    Like the Pi screen, it is a plain page that calls this API, and it stays
    out of the OpenAPI document.
    """
    app.mount(
        IPHONE_APP_PATH,
        StaticFiles(directory=IPHONE_APP_DIR, html=True),
        name="iphone_app",
    )


class _CheckedFiles(StaticFiles):
    """Files the browser keeps, but asks about each time it opens the page.

    The new app's page, script and words are separate files with names that never change.
    Checking each one means a phone never runs half of an old version after an update.
    """

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


def _serve_phone_app(app: FastAPI) -> None:
    """Serve the new phone app at :data:`PHONE_APP_PATH` (#255), outside the OpenAPI document."""
    files = _CheckedFiles(directory=PHONE_APP_DIR, html=True)
    app.mount(PHONE_APP_PATH, files, name="phone_app")


def _serve_strings(app: FastAPI) -> None:
    """Serve the English and Arabic words at :data:`STRINGS_PATH` (#31).

    The touchscreen and the iPhone app both load ``strings.js`` from here, so
    each word is written once. It stays out of the OpenAPI document.
    """
    app.mount(STRINGS_PATH, _CheckedFiles(directory=STRINGS_DIR), name="strings")


def create_app(hub: Hub, *, run_background: bool = True) -> FastAPI:
    """The API for ``hub``.

    While the app runs, it also runs the hub's timed work (the recipe sync
    timer), unless ``run_background`` is false.
    """
    app = _build(run_background=run_background)
    app.state.hub = hub
    app.state.gahwaji = Gahwaji(hub)
    return app


def openapi_document() -> dict[str, Any]:
    """The OpenAPI document of API v1, as the code describes it."""
    return _build(run_background=False).openapi()
