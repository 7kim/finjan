"""The hub's actions, as every surface calls them (FR-48, NFR-24).

:class:`Hub` is the one door from a surface into core. The API calls only
these methods, and the MCP server will call the same ones (stage 4), so each
rule stays in core and is written once. A method that fails raises a
:class:`~finjan.core.errors.CoreError` with a stable code.

The hub's entry point (``finjan.main``) builds a :class:`Hub` with the real
database, recipe sync and machine status; tests build one with fakes.

Brewing (#19) goes through the one brew queue (decision 0014): a brew request
carries an idempotency key, and a retry with the same key gets the same
request back and never asks for a second brew (decision 0016).

Profiles (#26) are Hakim, his brother and a guest (decision 0017). Each keeps
its own favourites, usual, language and history; the guest keeps nothing.

The ready check (#28, decision 0024) runs inside the brew action at each
request's turn, so no surface or AI can skip it. A person answers it when
asking for a brew, and again when a queued brew's turn comes; an override for
one brew is taken only from a person on the Pi or their iPhone.

On the Pi (#32), a person taps their name before brewing, so the brew and its
log entry count for them; only the Pi's touchscreen may name the profile.

Guest mode (#38, decision 0038) is the guest's button on the same screen: a
guest brews a recipe from the short menu Hakim picked, through the same queue
and ready check. The brew is the guest's, so it goes to the activity log and
counts in nobody's history.

Phones (#30) sign in once to one profile, with a code made on the Pi, so the
iPhone web app knows whose phone it is (decision 0026). A signed-in phone
brews its profile's usual in one tap (#34, decision 0030): the profile comes
from the phone, never from the request, so the brew counts for that phone's
person.

While a brew runs (#36, decision 0036), anyone at the Pi's touchscreen can stop
it, whoever's brew it is, and a phone stops only its own person's brew; the hub
sends the machine one stop and never retries it (NFR-04).

Beans (#51, decision 0043) are shared: every profile sees the same bags, and
each brew the machine starts takes its dose from the bag in use.

Recipes made in Finjan (#42, decision 0033) belong to the profile that made
them, and every save runs the limits check first (NFR-01). A recipe can also come
from a friend's xBloom share link or its QR code (#45, decision 0042): the hub
shows it first, and adds it to the person's own recipes only when they save it.
After a brew, its person rates the cup from 1 to 5 in one tap, or skips (#55,
decision 0034). The score belongs to the brew's own profile, and feeds that
profile's rating sort; a skip writes nothing and never holds up the next brew.

Every action that changes something writes exactly one entry to the activity
log (#27, decision 0018): what, when, for which profile, from which surface and
which AI, and whether it worked or the code it failed with. Each such action
takes the request's :class:`~finjan.core.activity.ActivitySource`, so the
surface and the AI are never guessed.
"""

import asyncio
import contextlib
import itertools
import logging
import random
from collections import Counter
from collections.abc import AsyncIterator, Callable, Coroutine, Iterator, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from typing import Any, NoReturn, Protocol

from sqlalchemy import Engine
from sqlalchemy.exc import NoResultFound

from finjan.core import blind_test, dial_in
from finjan.core.about import HubInfo, hub_info
from finjan.core.activity import (
    DONE,
    ActivityAction,
    ActivityEntry,
    ActivitySource,
    AiName,
    NewEntry,
    Surface,
    list_activity,
    note_brew,
    record_activity,
)
from finjan.core.ai import AiConnection, AiConnections, AiProvider, ConnectableAi
from finjan.core.ai.chat import BREWS_TOLD, LOG_TOLD, ChatFacts
from finjan.core.backup import (
    BackupRunner,
    BackupStatus,
    RestoreStatus,
    RestoreTester,
    backup_status,
    restore_status,
)
from finjan.core.beans import (
    TAKES_BEANS,
    BagDraft,
    BeanBag,
    BeanStock,
    BeanStockSource,
    Roast,
    add_bag,
    bean_stock,
    choose_bag,
    get_bag,
    set_coffee,
    set_decaf,
    set_low_level,
    set_rest,
    set_roast,
    undo_new_bag,
)
from finjan.core.blind_test import BlindResult, BlindTest
from finjan.core.brewing import (
    Brewer,
    BrewFailure,
    BrewRecord,
    BrewStatus,
    get_brew,
    list_brews,
)
from finjan.core.brewing.brew import BrewNotRunningError
from finjan.core.brewing.keys import BrewKey, find_key, next_request_id, save_brew_id, save_key
from finjan.core.brewing.live import LiveBrew, LiveStatus
from finjan.core.brewing.queue import (
    BrewQueue,
    BrewTicket,
    QueuedBrew,
    QueueMachineStatus,
    QueueState,
    RequestNotFoundError,
    RequestStatus,
)
from finjan.core.brewing.trace import BrewGraph, brew_graph, save_trace
from finjan.core.care import (
    CareStatus,
    CareTask,
    care_tasks,
    mark_done,
    set_care_rule,
    snooze,
)
from finjan.core.decaf import DecafAdvice, decaf_advice, is_late
from finjan.core.dial_in import DialIn
from finjan.core.errors import (
    AiNotConnectedError,
    BlindTestNotNowError,
    BrewNotFoundError,
    BrewNotStartedError,
    ConfirmNeededError,
    CoreError,
    DialInNotNowError,
    ErrorCode,
    IdempotencyKeyReusedError,
    NameTapOnlyOnThePiError,
    NoMachineError,
    NotOnGuestMenuError,
    NotYourBrewError,
    NoUsualError,
    OwnerOnlyError,
    OwnerSetupInvalidError,
    PhoneNotFoundError,
    ProfileNotFoundError,
    ReadyCheckNeedsAPersonError,
    ReadyCheckNotAskedError,
    RecipeChangedError,
    SentRecipeGoneError,
    SharedRecipeUnreadableError,
    SignInCodeWrongError,
    SyncFailedError,
    UndoTooLateError,
)
from finjan.core.first_recipe import FirstRecipe, first_recipe, liked_cups
from finjan.core.guest import (
    add_to_guest_menu,
    brewing_profile_for,
    guest_menu,
    is_on_guest_menu,
    remove_from_guest_menu,
)
from finjan.core.idle import (
    NO_SCHEDULE,
    BeansLeftSource,
    IdleScreen,
    NextBrew,
    NextBrewSource,
)
from finjan.core.insights import InsightPeriod, Insights, insights
from finjan.core.machine import LinkState, MachineStatus, MachineStatusSource
from finjan.core.made_recipes import (
    MadeRecipe,
    MadeRecipeVersion,
    change_recipe,
    get_made_recipe,
    get_version,
    list_made_recipes,
    list_versions,
    make_recipe,
    restore_version,
    undo_new,
)
from finjan.core.phones import (
    Phone,
    PhoneSignIn,
    SignInCode,
    claim_sign_in_code,
    get_phone,
    list_phones,
    make_sign_in_code,
    phone_for_secret,
    remove_phone,
    sign_out_phone,
)
from finjan.core.picks import Picks, cups_around, pick
from finjan.core.profiles import (
    GUEST,
    Language,
    Profile,
    ProfileRole,
    ProfileSyncs,
    add_favourite,
    clear_usual,
    get_profile,
    list_profiles,
    remove_favourite,
    rename_profile,
    require_profile,
    require_profile_with_data,
    set_caffeine_cut_off,
    set_language,
    set_rinse,
    set_usual,
)
from finjan.core.ratings import (
    Cup,
    CupRating,
    CupTaste,
    cup_scores,
    cup_tastes,
    profile_ratings,
    rate_brew,
    recent_cups,
    save_cup_taste,
)
from finjan.core.ready import (
    OVERRIDE_SURFACES,
    GivenAnswer,
    ReadyAnswer,
    ReadyGate,
    ReadyItem,
    SaidBy,
    accept_answer,
)
from finjan.core.recipes import (
    DripperType,
    OneTimeChange,
    Recipe,
    RecipeSource,
    check_before_save,
    check_recipe,
    dose_to_finish,
    scale_recipe,
)
from finjan.core.recipes.sort import (
    RecipeSort,
    RecipeStats,
    profile_recipe_stats,
    sort_recipes,
)
from finjan.core.rinse import (
    RINSES,
    WATER_TEST,
    RinseMl,
    RinseNotNowError,
    WaterTestNotNowError,
    is_rinse,
    rinse_id,
)
from finjan.core.screensaver import ScreensaverMode, screensaver_mode, set_screensaver_mode
from finjan.core.secrets import redact
from finjan.core.sent_recipe import WAITS_FOR, SentRecipe
from finjan.core.shared_recipes import SharedRecipePreview, read_qr_code, read_shared_recipe
from finjan.core.supplies import Supply, SupplyEdit, SupplyStatus, change_supply, supplies
from finjan.core.sync import (
    DEFAULT_PROFILE,
    LocalRecipe,
    LocalRecipeNotFoundError,
    RecipeNotBrewableError,
    SyncResult,
    SyncRun,
    get_local_recipe,
    last_sync_run,
    list_local_recipes,
)
from finjan.core.sync.local import recipe_from_json
from finjan.core.tank import Tank, set_tank, tank
from finjan.core.taste import (
    TasteNote,
    add_taste_note,
    check_taste_note,
    delete_taste_note,
    list_taste_notes,
)
from finjan.core.waters import (
    Water,
    add_water,
    list_waters,
    remove_water,
    rename_water,
    use_water,
)
from finjan.driver.interface import MachineDriver, MachineUnavailableError
from finjan.driver.shared import SharedRecipes

log = logging.getLogger(__name__)

RESTARTED_MESSAGE = (
    "Finjan restarted before this brew started. If it had just reached the machine, "
    "your history shows it as interrupted. Check the machine, then ask again."
)
"""What a retry gets for a keyed request that the queue lost in a hub restart.

Usually the request was still waiting its turn. In the moment between its turn
and the machine's answer, the brew may have reached the machine: that brew is
in history as interrupted (#40), and is never resumed or retried.
"""

START_FAILURES: dict[BrewFailure, ErrorCode] = {
    BrewFailure.NO_LOCAL_COPY: ErrorCode.RECIPE_NOT_FOUND,
    BrewFailure.NOT_BREWABLE: ErrorCode.RECIPE_NOT_BREWABLE,
    BrewFailure.LIMITS: ErrorCode.RECIPE_OUTSIDE_LIMITS,
    BrewFailure.NOT_READY: ErrorCode.NOT_READY,
    BrewFailure.MACHINE_UNAVAILABLE: ErrorCode.MACHINE_UNAVAILABLE,
    BrewFailure.MACHINE_HELD: ErrorCode.MACHINE_HELD,
    BrewFailure.NOT_ON_STANDBY: ErrorCode.NOT_ON_STANDBY,
    BrewFailure.LOW_WATER: ErrorCode.LOW_WATER,
    BrewFailure.LOW_WATER_WARNING: ErrorCode.LOW_WATER_WARNING,
    BrewFailure.MACHINE_BUSY: ErrorCode.MACHINE_BUSY,
    BrewFailure.MACHINE_REFUSED: ErrorCode.MACHINE_REFUSED,
    BrewFailure.NO_REPLY: ErrorCode.MACHINE_NO_REPLY,
    BrewFailure.RECIPE_NOT_SUPPORTED: ErrorCode.RECIPE_NOT_SUPPORTED,
    BrewFailure.DRIVER_ERROR: ErrorCode.DRIVER_ERROR,
}
"""The error code for each way a brew can fail before the machine starts it.

A machine fault, a dropped link and a whole-bean stop the machine didn't take
only happen once a brew has started, so a brew that failed with them was
started, and is no error to the request.
"""


def brew_queue(
    engine: Engine, driver: MachineDriver, *, ready: ReadyGate | None = None
) -> BrewQueue:
    """The brew action and its queue on ``driver``, with request ids above every kept key.

    The brew action runs the hub's ready check (#28) at each request's turn:
    ``ready``, or a new :class:`~finjan.core.ready.ReadyGate` with its defaults.
    """
    brewer = Brewer(engine, driver, ready_check=ready or ReadyGate())
    return BrewQueue(brewer, first_request_id=next_request_id(engine))


def _now() -> datetime:
    return datetime.now(UTC)


GUEST_SHOWN_AS = "Guest"
"""How every surface names a guest's brew in the queue (#33): never a person's name."""


@dataclass(frozen=True)
class QueuePerson:
    """Who a brew request is for, as every surface shows it in the queue (#33, FR-02)."""

    profile_id: str
    name: str
    """The profile's name, or :data:`GUEST_SHOWN_AS` for the guest."""
    guest: bool
    """True for the guest, so a screen can say Guest in its own language."""


def queue_person(profile_id: str, profiles: Mapping[str, Profile]) -> QueuePerson:
    """How the queue names ``profile_id``: the guest as Guest, anyone else by name.

    A profile Finjan no longer has shows by its id, so the queue never fails to
    name a request.
    """
    profile = profiles.get(profile_id)
    if profile is None:
        return QueuePerson(profile_id=profile_id, name=profile_id, guest=False)
    if profile.role is ProfileRole.GUEST:
        return QueuePerson(profile_id=profile_id, name=GUEST_SHOWN_AS, guest=True)
    return QueuePerson(profile_id=profile_id, name=profile.name, guest=False)


@dataclass(frozen=True)
class BrewRequestView:
    """One brew request as a surface reads it, with its brew once it has one."""

    request: QueuedBrew
    brew: BrewRecord | None
    """The brew in history, once the request's turn came."""
    who: QueuePerson
    """Who asked, as the queue shows them (#33)."""
    ready_check_answer_by: datetime | None = None
    """Set while the request's turn has come and it asks for its ready check (#28):
    when it stops waiting for a person's answer and doesn't start."""
    brewing_now: QueuePerson | None = None
    """While the request waits: whose brew has the machine now (#33). None
    otherwise, and while the machine is busy with a brew started at the machine."""


@dataclass(frozen=True)
class StartedBrewRequest:
    """What asking for a brew gave."""

    view: BrewRequestView
    replayed: bool
    """True when the key had already asked: this is that request, not a new one."""


@dataclass(frozen=True)
class QueueView:
    """The busy state and the queue, each request with its brew once it has one."""

    running: BrewRequestView | None
    waiting: tuple[BrewRequestView, ...]

    @property
    def busy(self) -> bool:
        return self.running is not None


@dataclass
class _Logged:
    """What an action fills in for its log entry while it runs."""

    recipe_id: str | None = None
    request_id: int | None = None
    brew_id: int | None = None
    detail: str | None = None
    skip: bool = False
    """True when the action turned out to do nothing new, such as a replayed key."""
    entry: ActivityEntry | None = field(default=None, init=False)
    """The entry once it is written."""


class RecipeSync(Protocol):
    """The recipe sync, as the hub drives it: :class:`~finjan.core.profiles.ProfileSyncs`.

    One sync for each profile with its own xBloom account (#41).
    """

    async def sync_now(self, profile: str = DEFAULT_PROFILE) -> SyncResult:
        """Sync one profile now, after any run of its own already going.

        A failed run is returned, not raised. A profile that can't sync (not
        found, the guest, no account) raises its core error.
        """
        ...

    async def run_on_timer(self) -> NoReturn:
        """Sync every profile at once, then on the timer, until cancelled."""
        ...


@dataclass(frozen=True)
class RecipeList:
    """One profile's local recipes in the order asked for, and its newest sync run."""

    recipes: list[LocalRecipe]
    last_sync: SyncRun | None
    """``None`` before the first sync."""
    sort: RecipeSort = RecipeSort.NAME
    stats: Mapping[str, RecipeStats] = field(default_factory=dict)
    """The profile's own favourites, brews and ratings, by recipe id (#46). A recipe
    not in it has none."""
    sort_note: str | None = None
    """A plain line when the profile has nothing yet for the sort, so the list is in
    name order (decision 0031)."""


@dataclass(frozen=True)
class OneTimeRecipe:
    """A recipe with another dose or ratio, worked out but not saved or sent (#171)."""

    saved: Recipe
    recipe: Recipe
    problems: tuple[str, ...]
    """What is outside the limits. It can't be brewed or saved unless this is empty."""
    bag_dose_g: float | None
    """The dose that would use up the bag in use, when it has less left than the saved
    recipe needs. None when it has enough or the scaled recipe can't be brewed."""


@dataclass(frozen=True)
class SetupProfile:
    """The safe settings an owner can read for one household profile."""

    id: str
    name: str
    connected: bool
    last_success_at: datetime | None
    sync_error: str | None


class Hub:
    """The core actions every surface uses."""

    def __init__(  # noqa: PLR0913 - each is a separate thing a test can swap
        self,
        engine: Engine,
        sync: RecipeSync,
        machine: MachineStatusSource,
        *,
        profile: str = DEFAULT_PROFILE,
        about: Callable[[], HubInfo] = hub_info,
        queue: BrewQueue | None = None,
        live: LiveBrew | None = None,
        backup: BackupRunner | None = None,
        restore: RestoreTester | None = None,
        shares: SharedRecipes | None = None,
        at_start: Callable[[], Coroutine[Any, Any, None]] | None = None,
        clock: Callable[[], datetime] = _now,
        schedule: NextBrewSource = NO_SCHEDULE,
        beans: BeansLeftSource | None = None,
        ai: AiConnections | None = None,
        driver: MachineDriver | None = None,
    ) -> None:
        self._engine = engine
        self._driver = driver
        """The machine whose link a touch opens ahead of a brew. None with no machine."""
        self._ai = ai
        """The AI keys (#67). None on a hub with no secrets file: none can be saved."""
        self._sync = sync
        # The queue's busy state joins the machine's own (decision 0014).
        self._machine = machine if queue is None else QueueMachineStatus(queue, machine)
        self._profile = profile
        self._about = about
        self._queue = queue
        """None when the hub has no machine to brew on: brewing says so."""
        self._clock = clock
        self._live = live or LiveBrew(None)
        self._live.blind_turn = self._blind_turn
        """The running brew's live status (#35). Idle for good with no machine."""
        self._backup = backup
        """The daily backup (#48). None in tests and on a hub that doesn't back up."""
        self._restore = restore
        """The weekly restore test (#49). None in tests and on a hub that doesn't run it."""
        self._shares = shares
        """Where shared recipes are read (#45). None reads as xBloom being unavailable."""
        self._at_start = at_start
        """Run once when the background work starts: the check for a brew still
        running after a restart (#117). None when there is nothing to check."""
        self._noting: set[asyncio.Task[None]] = set()
        self._waiting_entries: dict[int, int] = {}
        """Log entry ids of brew requests still waiting for their brew, by request id."""
        # ponytail: in memory, so a restart drops it unlogged. A table if 15 minutes grows.
        self._sent: dict[str, SentRecipe] = {}
        """The recipe each person sent to wait on the Pi (#179), by profile."""
        self._sent_ids = itertools.count(1)
        self._ready = _ready_gate(queue)
        """The ready check the queue's brew action runs (#28). None with no machine."""
        self._schedule = schedule
        """The next scheduled brew, for the idle screen (#37). Nothing until #65."""
        self._beans = BeanStockSource(engine) if beans is None else beans
        """The beans left, for the idle screen (#37): the bag in use (#51) unless a
        test passes its own."""

    def info(self) -> HubInfo:
        """The hub's version and the xbloom-py version it runs on."""
        return self._about()

    async def machine_status(self) -> MachineStatus:
        """Whether the machine is connected, its firmware, and whether it is busy.

        Busy while the machine says so, and while the queue has a brew running,
        its checks included (decision 0014).
        """
        return await self._machine.machine_status()

    async def connect_machine(self) -> MachineStatus:
        """Open the machine's link ahead of a brew, or keep an open one for longer.

        Called when someone touches the Pi. It never loads or starts anything.
        The link goes once it has been idle for ``LINK_KEPT_S``. A machine that
        can't be reached isn't an error here: the status says why.
        """
        driver = self._driver
        if driver is not None and not self._machine_in_use():
            try:
                if driver.status().link is not LinkState.CONNECTED:
                    await driver.connect()
                await driver.release()
            except MachineUnavailableError:
                pass  # the driver logged it, and its status says what went wrong
        return await self.machine_status()

    async def disconnect_machine(self) -> MachineStatus:
        """Let the machine's link go now, so the xBloom app can use it.

        While a brew has the machine the link stays, and the status says so.
        """
        if self._driver is not None and not self._machine_in_use():
            await self._driver.disconnect()
        return await self.machine_status()

    async def close(self) -> None:
        """Let the machine's link go as the hub stops, so nothing else is kept off it."""
        if self._driver is not None:
            await self._driver.disconnect()

    def _machine_in_use(self) -> bool:
        return self._queue is not None and self._queue.state().busy

    def recipes(self, sort: RecipeSort = RecipeSort.NAME) -> RecipeList:
        """Every local recipe, brewable or not, in ``sort`` order, with the newest sync run.

        The stage 1 list: the hub's own profile, Hakim's. Each sort uses only that
        profile's favourites, brews and cup ratings (#46, #55, decision 0031).
        """
        return self._sorted_recipes(self._profile, sort)

    def _sorted_recipes(self, profile_id: str, sort: RecipeSort) -> RecipeList:
        profile = get_profile(self._engine, profile_id)
        stats = profile_recipe_stats(
            self._engine,
            profile_id,
            profile.favourite_recipe_ids,
            ratings=profile_ratings(self._engine, profile_id),
        )
        ordered = sort_recipes(list_local_recipes(self._engine, profile_id), sort, stats)
        return RecipeList(
            recipes=ordered.recipes,
            last_sync=last_sync_run(self._engine, profile_id),
            sort=sort,
            stats=ordered.stats,
            sort_note=ordered.note,
        )

    def recipe(self, recipe_id: str) -> LocalRecipe:
        """One local recipe. Raises :class:`~finjan.core.sync.LocalRecipeNotFoundError`."""
        return get_local_recipe(self._engine, recipe_id, self._profile)

    def profile_recipes(self, profile_id: str, sort: RecipeSort = RecipeSort.NAME) -> RecipeList:
        """One profile's own synced recipes, brewable or not, and its newest sync run (#41).

        In ``sort`` order, from this profile's own favourites, brews and cup ratings only
        (#46, #55).
        Raises the profile's errors (not found, the guest), each with its code.
        """
        require_profile_with_data(self._engine, profile_id)
        return self._sorted_recipes(profile_id, sort)

    def one_time_recipe(
        self,
        profile_id: str,
        recipe_id: str,
        dose_g: float | None = None,
        ratio: float | None = None,
        ice_percent: int = 0,
    ) -> OneTimeRecipe:
        """One of the profile's recipes with another dose, ratio or some ice, to look at first.

        Changes nothing and logs nothing. A number left out is the recipe's own.
        """
        require_profile_with_data(self._engine, profile_id)
        local = get_local_recipe(self._engine, recipe_id, profile_id)
        if not local.brewable:
            raise RecipeNotBrewableError(local.name, local.not_brewable_reason or "unknown")
        saved = local.recipe
        change = OneTimeChange(
            saved.dose_g if dose_g is None else dose_g,
            saved.ratio if ratio is None else ratio,
            ice_percent=ice_percent,
        )
        scaled = scale_recipe(saved, change)
        left = self.bean_stock().grams_left if saved.dripper in TAKES_BEANS else None
        return OneTimeRecipe(
            saved=saved,
            recipe=scaled,
            problems=tuple(str(problem) for problem in check_recipe(scaled)),
            bag_dose_g=None if left is None else dose_to_finish(saved, left),
        )

    async def sync_now(
        self, profile_id: str | None = None, *, source: ActivitySource
    ) -> SyncResult:
        """Sync a profile's recipes now, for a person who asked. Hakim's by default.

        Raises :class:`~finjan.core.errors.SyncFailedError` with the reason when
        the run fails, or reads only part of the account (that part is saved,
        #120). The local copies are kept then, and still brew.
        Raises the profile's errors (not found, the guest, no xBloom account)
        before any sync starts. Either way, the log gets one entry, for the
        profile synced.
        """
        profile = self._profile if profile_id is None else profile_id
        with self._logged(ActivityAction.RECIPES_SYNCED, source, profile):
            result = await self._sync.sync_now(profile)
            if not result.ok:
                raise SyncFailedError(result.error or "The reason wasn't recorded.")
            return result

    # --- Brewing (#19) -----------------------------------------------------

    async def start_brew(  # noqa: PLR0913 - each part of the request
        self,
        recipe_id: str,
        key: str,
        profile: str = DEFAULT_PROFILE,
        *,
        source: ActivitySource,
        ready: ReadyAnswer | None = None,
        change: OneTimeChange | None = None,
        confirmed: bool = False,
    ) -> StartedBrewRequest:
        """Ask for a brew of a synced recipe, once for each idempotency key.

        ``confirmed`` says a person confirmed this brew on a card (#71). A brew that comes
        through an AI is refused without it, and there is no setting to skip that (FR-40).

        ``ready`` is a person's ready check answer (#28): beans, filter, water
        and cup in place, or an override for this one brew. It counts when the
        request's turn comes at once; with none, that brew doesn't start. A
        request that waits in the queue is asked again when its turn comes,
        through :meth:`answer_ready_check`. An answer that wasn't a person's
        to give is refused before anything is queued.

        ``change`` is another dose and ratio for this one cup (#171). The hub scales its own
        copy at the brew's turn and checks it against the limits like any brew.

        A new key asks the queue for a brew. A key already used by ``profile``
        within a day gives that same request back, as it stands now, and asks
        for nothing. When the request's turn comes at once, this returns once
        the machine has started the brew.

        A new request writes one log entry, whether it starts, waits or fails.
        A retry with a kept key writes none: it asks for nothing new.

        Raises:
            ProfileNotFoundError: Finjan has no such profile.
            IdempotencyKeyReusedError: The key already asked for another recipe.
            BrewNotStartedError: The brew failed before the machine started it,
                with the code for why. A retry with the key gets the same error.
            NoMachineError: The hub has no machine to brew on.
            ReadyCheckNeedsAPersonError: ``ready`` wasn't a person's to give.
            ConfirmNeededError: An AI asked, and no person confirmed it.
        """
        require_profile(self._engine, profile)
        if is_rinse(recipe_id) and not (ready is not None and ready.rinse):
            # Only :meth:`rinse` and :meth:`test_water` ask for one.
            raise LocalRecipeNotFoundError(recipe_id)
        with self._logged(
            ActivityAction.BREW_REQUESTED, source, profile, _Logged(recipe_id=recipe_id)
        ) as logged:
            queue = self._brewing()
            if ready is not None:
                accept_answer(ready, source)
            if source.ai is not None and not confirmed:
                raise ConfirmNeededError
            now = self._clock()
            kept = find_key(self._engine, profile, key, now)
            if kept is not None:
                if kept.account_recipe_id != recipe_id:
                    raise IdempotencyKeyReusedError(kept.account_recipe_id)
                logged.skip = True
                view = await self._settled(self._kept_request(queue, kept))
                return StartedBrewRequest(view=view, replayed=True)
            # Hear the machine before the brew can start, so no reading is missed.
            self._live.listen()
            # Nothing awaits between the look-up and the save, so two requests with
            # one key can't both get here.
            ticket = queue.request(recipe_id, profile, change)
            said = [] if change is None else [str(change)]
            if self._expect_ready(ticket, ready, source) and ready is not None:
                # The answer is part of this request, so its one entry says what it was.
                said.append(ready.detail)
            logged.detail = "; ".join(said) or None
            logged.request_id = ticket.request_id
            save_key(self._engine, profile, key, recipe_id, ticket.request_id, now)
            self._note_brew_when_started(ticket)
            view = await self._settled(queue.get(ticket.request_id))
            logged.brew_id = None if view.brew is None else view.brew.id
            return StartedBrewRequest(view=view, replayed=False)

    def brew_queue(self) -> QueueView:
        """The busy state and the queue, as they stand now. Empty with no machine."""
        if self._queue is None:
            return QueueView(running=None, waiting=())
        state: QueueState = self._queue.state()
        names = self._queue_names()
        return QueueView(
            running=None if state.running is None else self._view(state.running, names),
            waiting=tuple(self._view(request, names) for request in state.waiting),
        )

    def brew_request(self, request_id: int) -> BrewRequestView:
        """One brew request, waiting, running or gone from the queue.

        Raises :class:`~finjan.core.brewing.queue.RequestNotFoundError`.
        """
        if self._queue is None:
            raise RequestNotFoundError(request_id)
        return self._view(self._queue.get(request_id))

    def cancel_brew_request(
        self,
        request_id: int,
        profile: str = DEFAULT_PROFILE,
        *,
        source: ActivitySource,
    ) -> BrewRequestView:
        """Take a waiting brew request out of the queue. Only its maker may.

        Raises the queue's errors, each with its code: not found, not yours, not waiting.
        """
        with self._logged(
            ActivityAction.BREW_REQUEST_CANCELLED, source, profile, _Logged(request_id=request_id)
        ) as logged:
            if self._queue is None:
                raise RequestNotFoundError(request_id)
            view = self._view(self._queue.cancel(request_id, profile))
            logged.recipe_id = view.request.account_recipe_id
            return view

    # --- The Pi's name tap (#32, FR-49) -------------------------------------

    async def start_brew_at_the_pi(  # noqa: PLR0913 - each part of the request
        self,
        profile: str,
        recipe_id: str,
        key: str,
        *,
        source: ActivitySource,
        ready: ReadyAnswer | None = None,
        change: OneTimeChange | None = None,
    ) -> StartedBrewRequest:
        """Brew for the person who tapped their name on the Pi (#32, FR-49).

        The same as :meth:`start_brew`, with the queue, the ready check, history
        and the log, for ``profile`` instead of Hakim: the cup counts for them.
        Only the Pi's touchscreen may name the profile like this, since the
        hub can't see who tapped. From any other surface it raises
        :class:`~finjan.core.errors.NameTapOnlyOnThePiError` and asks for nothing.

        For the guest (#38), the recipe must be on the guest menu, or it raises
        :class:`~finjan.core.errors.NotOnGuestMenuError` before anything is queued.
        """
        _require_the_pi_screen(source)
        if profile == GUEST and not is_on_guest_menu(self._engine, recipe_id):
            # A guest brews only from the menu Hakim picked (#38, FR-06).
            raise NotOnGuestMenuError(recipe_id)
        return await self.start_brew(
            recipe_id, key, profile, source=source, ready=ready, change=change
        )

    def cancel_brew_request_at_the_pi(
        self, request_id: int, profile: str, *, source: ActivitySource
    ) -> BrewRequestView:
        """Cancel a waiting brew for the person who tapped their name on the Pi (#32).

        Only that profile's own request, and only from the Pi's touchscreen,
        as for :meth:`start_brew_at_the_pi`.
        """
        _require_the_pi_screen(source)
        return self.cancel_brew_request(request_id, profile, source=source)

    # --- Stop the running brew (#36, FR-04) ---------------------------------

    async def stop_brew_at_the_pi(
        self, brew_id: int, profile: str, *, source: ActivitySource
    ) -> BrewRecord:
        """Stop the running brew from the Pi's touchscreen, whoever's brew it is (#36).

        The Pi is the one control everyone at the machine can reach, so it stops
        any running brew (a spilled or wrong cup, a missing filter). ``profile``
        is the person who tapped their name, or the brew's own person when
        nobody did; the log names it. Only from the Pi's touchscreen, as for
        :meth:`start_brew_at_the_pi`. See :meth:`_stop_brew`.
        """
        _require_the_pi_screen(source)
        require_profile(self._engine, profile)
        return await self._stop_brew(brew_id, profile, source, anyones=True)

    async def stop_brew_from_this_phone(
        self, secret: str | None, brew_id: int, *, source: ActivitySource
    ) -> BrewRecord:
        """Stop the running brew for the person whose phone holds ``secret`` (#36).

        The profile comes from the phone alone, as for :meth:`brew_usual`.

        Raises:
            PhoneNotSignedInError: No signed-in phone holds ``secret``.
            And everything :meth:`_stop_brew` raises.
        """
        phone = phone_for_secret(self._engine, secret, clock=self._clock)
        return await self._stop_brew(brew_id, phone.profile, source)

    async def _stop_brew(
        self, brew_id: int, profile: str, source: ActivitySource, *, anyones: bool = False
    ) -> BrewRecord:
        """Send the machine one stop for the running brew, and log it once for ``profile``.

        Returns the brew as history has it once the stop was sent: still
        ``started`` until the machine reports the stop, which ends it as
        ``stopped`` with ``stop_reason`` ``person``. The live status (#35) shows
        the end as for any brew.

        Raises:
            BrewNotRunningError: That brew isn't the one running now, or the hub
                has no machine.
            NotYourBrewToStopError: Another profile asked for it, and not from
                the Pi (``anyones``).
            BrewNotStoppedError: The machine didn't take the stop. Never retried.
        """
        noted = _Logged()
        with contextlib.suppress(NoResultFound):
            # The log names the brew only when history has it.
            noted.brew_id = get_brew(self._engine, brew_id).id
        with self._logged(ActivityAction.BREW_STOPPED, source, profile, noted) as logged:
            if self._queue is None:
                # No machine, so no brew can be running.
                raise BrewNotRunningError(brew_id)
            request = await self._queue.stop(brew_id, profile, anyones=anyones)
            logged.recipe_id = request.account_recipe_id
            logged.request_id = request.request_id
            if request.profile != profile:
                logged.detail = f"{request.profile}'s brew, stopped from the Pi"
            return get_brew(self._engine, brew_id)

    async def answer_ready_check(
        self, request_id: int, answer: ReadyAnswer, *, source: ActivitySource
    ) -> BrewRequestView:
        """Answer the ready check of a brew request whose turn has come (#28, FR-02).

        A person says beans, filter, water and cup are in place, or skips the
        check for this one brew. Returns once the machine has started the brew,
        like :meth:`start_brew`. The log gets one entry, for the brew's owner.

        Raises:
            RequestNotFoundError: No brew request has that id.
            ReadyCheckNeedsAPersonError: The answer wasn't a person's to give.
            ReadyCheckNotAskedError: The request isn't asking for its ready check.
            BrewNotStartedError: The brew didn't start: something isn't in place,
                or a later check stopped it, with the code for why.
        """
        if self._queue is None or self._ready is None:
            raise RequestNotFoundError(request_id)
        request = self._queue.get(request_id)
        action = (
            ActivityAction.READY_CHECK_OVERRIDDEN
            if answer.override
            else ActivityAction.READY_CHECK_ANSWERED
        )
        noted = _Logged(
            recipe_id=request.account_recipe_id, request_id=request_id, detail=answer.detail
        )
        with self._logged(action, source, request.profile, noted) as logged:
            accept_answer(answer, source)
            if not self._ready.answer(request_id, GivenAnswer(answer, source)):
                raise ReadyCheckNotAskedError(request_id)
            view = await self._settled(self._queue.get(request_id))
            logged.brew_id = None if view.brew is None else view.brew.id
            return view

    def brews(self, limit: int = 50, water_id: int | None = None) -> list[BrewRecord]:
        """Brew history, newest first, for everyone: each brew's result or reason.
        With ``water_id``, only the brews noted with that water (#54)."""
        return list_brews(self._engine, limit=limit, water_id=water_id)

    def brew(self, brew_id: int) -> BrewRecord:
        """One brew from history. Raises :class:`~finjan.core.errors.BrewNotFoundError`."""
        try:
            return get_brew(self._engine, brew_id)
        except NoResultFound as err:
            raise BrewNotFoundError(brew_id) from err

    # --- Cup ratings (#55) --------------------------------------------------

    def rate_brew(self, brew_id: int, score: int, *, source: ActivitySource) -> CupRating:
        """Give the cup from one brew a score from 1 to 5, for the brew's own profile.

        The cup counts for the person who brewed it (FR-49), whichever surface
        rates it. A second score replaces the first. A skip is no call at all,
        so nothing waits on a rating. The log gets one entry, for the brew's
        profile; a brew that isn't in history writes none, as it has no profile.

        Raises:
            BrewNotFoundError: History has no such brew.
            RatingOutOfRangeError: ``score`` isn't a whole number from 1 to 5.
            ProfileKeepsNothingError: The brew is the guest's (Q-03).
            BrewNotRateableError: The brew never started, or hasn't ended yet.
        """
        brew = self.brew(brew_id)
        noted = _Logged(recipe_id=brew.account_recipe_id, brew_id=brew_id, detail=f"score {score}")
        with self._logged(ActivityAction.CUP_RATED, source, brew.profile, noted):
            rating = rate_brew(self._engine, brew_id, score, clock=self._clock)
        if blind_test.is_blind(brew.account_recipe_id):
            # After the log entry, so the reveal names the recipe there too (#102).
            blind_test.reveal_when_rated(self._engine, brew.profile)
        return rating

    def rate_brew_from_phone(
        self, secret: str | None, brew_id: int, score: int, *, source: ActivitySource
    ) -> CupRating:
        """Rate a cup from the phone holding ``secret``: only one of its own profile's brews.

        Raises :class:`~finjan.core.errors.PhoneNotSignedInError`,
        :class:`~finjan.core.errors.NotYourBrewError` for another profile's brew
        (logged as a failed rating for the phone's profile), and everything
        :meth:`rate_brew` raises.
        """
        self._own_cup(secret, brew_id, ActivityAction.CUP_RATED, source)
        return self.rate_brew(brew_id, score, source=source)

    def _own_cup(
        self, secret: str | None, brew_id: int, action: ActivityAction, source: ActivitySource
    ) -> None:
        phone = phone_for_secret(self._engine, secret, clock=self._clock)
        if self.brew(brew_id).profile != phone.profile:
            with self._logged(action, source, phone.profile, _Logged(brew_id=brew_id)):
                raise NotYourBrewError(brew_id)

    def recent_cups(self, profile_id: str) -> list[Cup]:
        """The person's own last cups with their scores, newest first (#178)."""
        return recent_cups(self._engine, profile_id)

    def brew_graph(self, profile_id: str, brew_id: int) -> BrewGraph:
        """What the machine reported during one of the person's own cups (#172)."""
        require_profile_with_data(self._engine, profile_id)
        return brew_graph(self._engine, profile_id, brew_id)

    def save_cup_taste(self, brew_id: int, taste: CupTaste, *, source: ActivitySource) -> CupTaste:
        """Keep how the cup tasted, for the brew's own profile (#178).

        It replaces what was there, and with no score at all removes it. Raises as
        :meth:`rate_brew` does.
        """
        brew = self.brew(brew_id)
        noted = _Logged(recipe_id=brew.account_recipe_id, brew_id=brew_id)
        with self._logged(ActivityAction.CUP_TASTE_SAVED, source, brew.profile, noted):
            return save_cup_taste(self._engine, brew_id, taste, self._clock)

    def save_cup_taste_from_phone(
        self, secret: str | None, brew_id: int, taste: CupTaste, *, source: ActivitySource
    ) -> CupTaste:
        """As :meth:`save_cup_taste`, from a phone: only its own profile's brews."""
        self._own_cup(secret, brew_id, ActivityAction.CUP_TASTE_SAVED, source)
        return self.save_cup_taste(brew_id, taste, source=source)

    # --- Dial-in mode (#93) ---------------------------------------------------

    def dial_in(self, profile_id: str) -> tuple[DialIn, Recipe | None] | None:
        """The person's open dial-in, with the recipe of the cup to brew now, if there is one."""
        require_profile_with_data(self._engine, profile_id)
        found = dial_in.current(self._engine, profile_id)
        if found is None:
            return None
        cup = found.to_brew
        if cup is None:
            return found, None
        saved = get_local_recipe(self._engine, found.recipe_id, profile_id).recipe
        return found, scale_recipe(saved, OneTimeChange(found.dose_g, found.ratio, cup.grind))

    def _open_dial_in(self, profile_id: str) -> DialIn:
        found = dial_in.current(self._engine, profile_id)
        if found is None:
            raise DialInNotNowError("There is no dial-in open. Start one first.")
        return found

    def start_dial_in(self, profile_id: str, recipe_id: str, *, source: ActivitySource) -> None:
        """Start three test cups of the bag in use, from one of the person's own recipes.

        Raises the recipe's errors (not found, not brewable), or ``DialInNotNowError`` with
        no bag in use or a recipe that doesn't grind.
        """
        with self._logged(
            ActivityAction.DIAL_IN_STARTED, source, profile_id, _Logged(recipe_id=recipe_id)
        ) as logged:
            require_profile_with_data(self._engine, profile_id)
            local = get_local_recipe(self._engine, recipe_id, profile_id)
            if not local.brewable:
                raise RecipeNotBrewableError(local.name, local.not_brewable_reason or "unknown")
            bag = self.bean_stock().in_use
            if bag is None:
                raise DialInNotNowError("No bag is in use. Choose the beans to dial in first.")
            logged.detail = bag.name
            now = self._clock()
            dial_in.start(self._engine, profile_id, recipe_id, local.recipe, bag_id=bag.id, now=now)

    async def brew_dial_in_cup(
        self,
        profile_id: str,
        key: str,
        *,
        source: ActivitySource,
        ready: ReadyAnswer | None = None,
    ) -> StartedBrewRequest:
        """Brew the dial-in's next test cup: an ordinary brew, with its ready check.

        The hub picks the grind, so nobody can send one. Raises as :meth:`start_brew`, and
        ``DialInNotNowError`` when no cup is next or another bag is in use.
        """
        found = self._open_dial_in(profile_id)
        kept = find_key(self._engine, profile_id, key, self._clock())
        cup = found.cups[-1]
        if kept is None:
            if cup.brew_id is not None:
                raise DialInNotNowError("Rate the last cup first.")
            bag = self.bean_stock().in_use
            if bag is None or bag.id != found.bag_id:
                raise DialInNotNowError(f"Another bag is in use. Choose {found.bean} first.")
            if self._own_requests(profile_id):
                raise DialInNotNowError("Your last brew isn't over yet.")
            dial_in.keep_plan(self._engine, found)
        change = OneTimeChange(found.dose_g, found.ratio, cup.grind)
        return await self.start_brew(
            found.recipe_id, key, profile_id, source=source, ready=ready, change=change
        )

    def save_dial_in(self, profile_id: str, *, source: ActivitySource) -> MadeRecipe:
        """Save the best test cup as the bean's own recipe, named after it, and end there.

        Raises ``DialInNotNowError`` until all three cups are rated.
        """
        found = self._open_dial_in(profile_id)
        if found.best is None:
            raise DialInNotNowError("Brew and rate all three cups first.")
        brew_id = found.cups[found.best].brew_id
        assert brew_id is not None  # noqa: S101 - a rated cup was brewed
        sent = self.brew(brew_id).recipe
        assert sent is not None  # noqa: S101 - it was found by what was sent
        best = replace(recipe_from_json(sent), name=found.bean)
        made = self.make_recipe(profile_id, best, source=source)
        dial_in.close(self._engine, profile_id, made.id)
        return made

    def stop_dial_in(self, profile_id: str, *, source: ActivitySource) -> None:
        """End the dial-in with nothing saved. Its cups stay in history."""
        with self._logged(ActivityAction.DIAL_IN_STOPPED, source, profile_id):
            self._open_dial_in(profile_id)
            dial_in.close(self._engine, profile_id)

    def _own_requests(self, profile_id: str) -> list[QueuedBrew]:
        """The person's requests that aren't over: the running one and those waiting."""
        queue = self.brew_queue()
        asked = [*([] if queue.running is None else [queue.running]), *queue.waiting]
        return [view.request for view in asked if view.request.profile == profile_id]

    # --- The filter rinse (#160) ----------------------------------------------

    def set_rinse(self, profile_id: str, ml: RinseMl | None, *, source: ActivitySource) -> Profile:
        """Offer a filter rinse before each of this person's brews, or None for no rinse."""
        said = _Logged(detail="off" if ml is None else f"{ml} ml")
        with self._logged(ActivityAction.FILTER_RINSE_SET, source, profile_id, said):
            return set_rinse(self._engine, profile_id, ml)

    async def rinse(
        self, profile_id: str, key: str, dripper: DripperType, *, source: ActivitySource
    ) -> StartedBrewRequest:
        """Rinse the empty paper filter. Call it only once a person said the filter is empty,
        with water in the tank and a cup under it.

        It never waits in the queue, so the answer is always for the filter as it is now, and
        no brew follows it by itself. Raises as :meth:`start_brew`, and ``RinseNotNowError``
        when the person has it off or the machine isn't free.
        """
        if source.ai is not None or source.surface not in OVERRIDE_SURFACES:
            raise ReadyCheckNeedsAPersonError(
                "Only a person on the Pi touchscreen or their iPhone can rinse the filter."
            )
        kept = find_key(self._engine, profile_id, key, self._clock())
        if kept is not None:
            recipe_id = kept.account_recipe_id
        else:
            ml = self.profile(profile_id).rinse_ml
            recipe_id = "" if ml is None else rinse_id(ml, dripper)
            if recipe_id not in RINSES:
                raise RinseNotNowError("The filter rinse is off, or this dripper has no filter.")
            queue = self.brew_queue()
            if queue.running is not None or queue.waiting:
                raise RinseNotNowError("The machine isn't free, so nothing was rinsed.")
        in_place = frozenset({ReadyItem.FILTER, ReadyItem.WATER, ReadyItem.CUP})
        ready = ReadyAnswer(SaidBy.PERSON, in_place, rinse=True)
        return await self.start_brew(recipe_id, key, profile_id, source=source, ready=ready)

    async def test_water(
        self, key: str, profile_id: str = GUEST, *, source: ActivitySource
    ) -> StartedBrewRequest:
        """Pour a little water, to see that the machine works. Call it only once a person said
        there is water in the tank and an empty cup in place.

        For the guest when nobody tapped a name. Like :meth:`rinse` it never waits in the
        queue. The tank's estimate doesn't hold it back: the person just looked, and the
        machine still refuses when its own switch says there is no water.
        """
        if source.ai is not None or source.surface not in OVERRIDE_SURFACES:
            raise ReadyCheckNeedsAPersonError(
                "Only a person on the Pi touchscreen or their iPhone can test the water."
            )
        if find_key(self._engine, profile_id, key, self._clock()) is None:
            queue = self.brew_queue()
            if queue.running is not None or queue.waiting:
                raise WaterTestNotNowError("The machine isn't free, so no water was poured.")
        in_place = frozenset({ReadyItem.FILTER, ReadyItem.WATER, ReadyItem.CUP})
        ready = ReadyAnswer(SaidBy.PERSON, in_place, brew_on_low_water=True, rinse=True)
        return await self.start_brew(WATER_TEST, key, profile_id, source=source, ready=ready)

    # --- The blind taste test (#102) ------------------------------------------

    def _blind_turn(self) -> bool:
        running = None if self._queue is None else self._queue.state().running
        return running is not None and blind_test.is_blind(running.account_recipe_id)

    def blind_test(self, profile_id: str) -> tuple[BlindTest | None, list[BlindResult]]:
        """The person's open test, which never says which cup is which, and past results."""
        require_profile_with_data(self._engine, profile_id)
        return blind_test.current(self._engine, profile_id), blind_test.results(
            self._engine, profile_id
        )

    def blind_test_choices(self, profile_id: str) -> list[LocalRecipe]:
        """The person's recipes that at least one other can be compared with."""
        found = [
            local
            for local in self.profile_recipes(profile_id).recipes
            if local.brewable and not local.recipe.ice_g
        ]
        alike = Counter((local.recipe.dripper, local.recipe.dose_g) for local in found)
        return [one for one in found if alike[one.recipe.dripper, one.recipe.dose_g] > 1]

    def start_blind_test(
        self, profile_id: str, recipe_ids: tuple[str, str], *, source: ActivitySource
    ) -> None:
        """Start a test of two of the person's own recipes, in an order nobody is told.

        Raises the recipes' errors (not found, not brewable), or ``BlindTestNotNowError``
        while a test is open, or for two recipes that would give themselves away: the
        dripper to put in, and the beans taken from the bag, show on their own.
        """
        with self._logged(ActivityAction.BLIND_TEST_STARTED, source, profile_id) as logged:
            require_profile_with_data(self._engine, profile_id)
            if blind_test.current(self._engine, profile_id) is not None:
                raise BlindTestNotNowError("A blind taste test is already open.")
            found = [get_local_recipe(self._engine, one, profile_id) for one in recipe_ids]
            for local in found:
                if not local.brewable:
                    raise RecipeNotBrewableError(local.name, local.not_brewable_reason or "unknown")
            first, second = (local.recipe for local in found)
            if recipe_ids[0] == recipe_ids[1]:
                raise BlindTestNotNowError("Choose two different recipes.")
            if (first.dripper, first.dose_g) != (second.dripper, second.dose_g):
                raise BlindTestNotNowError(
                    "Choose two recipes with the same dripper and the same grams of coffee."
                )
            if first.ice_g or second.ice_g:
                raise BlindTestNotNowError("Choose two recipes without ice.")
            logged.detail = " / ".join(sorted(local.name for local in found))[:200]
            pairs = [(local.account_recipe_id, local.recipe) for local in found]
            random.SystemRandom().shuffle(pairs)
            blind_test.start(self._engine, profile_id, pairs, self._clock())

    async def brew_blind_cup(
        self,
        profile_id: str,
        key: str,
        *,
        source: ActivitySource,
        ready: ReadyAnswer | None = None,
    ) -> StartedBrewRequest:
        """Brew the test's next cup: an ordinary brew, with its own ready check.

        Raises as :meth:`start_brew`, and ``BlindTestNotNowError`` with no cup to brew.
        """
        kept = find_key(self._engine, profile_id, key, self._clock())
        if kept is not None and blind_test.is_blind(kept.account_recipe_id):
            stand_in = kept.account_recipe_id
        else:
            found = blind_test.current(self._engine, profile_id)
            if found is None or found.to_brew is None:
                raise BlindTestNotNowError("There is no cup to brew now.")
            if self._own_requests(profile_id):
                raise BlindTestNotNowError("Your last brew isn't over yet.")
            stand_in = found.to_brew.stand_in
        return await self.start_brew(stand_in, key, profile_id, source=source, ready=ready)

    def stop_blind_test(self, profile_id: str, *, source: ActivitySource) -> None:
        """End the test with no result. A cup still waiting in the queue is taken out, and
        one that is brewing goes on, as Stop is its own button."""
        with self._logged(ActivityAction.BLIND_TEST_STOPPED, source, profile_id):
            if blind_test.current(self._engine, profile_id) is None:
                raise BlindTestNotNowError("There is no blind taste test open.")
            for request in self._own_requests(profile_id):
                waiting = request.status is RequestStatus.WAITING
                if waiting and blind_test.is_blind(request.account_recipe_id):
                    self._brewing().cancel(request.request_id, profile_id)
            blind_test.stop(self._engine, profile_id)

    # --- A recipe sent from the iPhone to the Pi (#179) -----------------------

    def sent_recipe(self, profile_id: str) -> tuple[SentRecipe, bool] | None:
        """What waits on the Pi for this person, and whether the recipe changed since."""
        require_profile_with_data(self._engine, profile_id)
        sent = self._waiting_on_the_pi(profile_id)
        if sent is None:
            return None
        saved = get_local_recipe(self._engine, sent.recipe_id, profile_id)
        return sent, saved.recipe != sent.recipe

    def _waiting_on_the_pi(self, profile_id: str) -> SentRecipe | None:
        sent = self._sent.get(profile_id)
        if sent is None or self._clock() < sent.expires_at:
            return sent
        if self._sent.pop(profile_id, None) is sent:
            noted = _Logged(recipe_id=sent.recipe_id, detail=sent.recipe.name)
            self._write(ActivityAction.RECIPE_SEND_EXPIRED, sent.source, profile_id, noted, DONE)
        return None

    async def _expire_sent_recipes(self) -> NoReturn:
        """Drop and log each one whose time is up, even when no screen asks for it."""
        while True:
            await asyncio.sleep(60)
            for profile_id in list(self._sent):
                self._waiting_on_the_pi(profile_id)

    def send_recipe(
        self, profile_id: str, recipe_id: str, version: datetime, *, source: ActivitySource
    ) -> None:
        """Show one of the person's own recipes on the Pi, in place of one still waiting.

        Starts nothing. ``version`` is the ``changed_at`` the phone shows. Raises the recipe's
        errors (not found, not brewable), or ``RecipeChangedError`` if it changed since.
        """
        with self._logged(
            ActivityAction.RECIPE_SENT, source, profile_id, _Logged(recipe_id=recipe_id)
        ) as logged:
            require_profile_with_data(self._engine, profile_id)
            local = get_local_recipe(self._engine, recipe_id, profile_id)
            logged.detail = local.name
            if not local.brewable:
                raise RecipeNotBrewableError(local.name, local.not_brewable_reason or "unknown")
            if local.changed_at.replace(tzinfo=UTC) != version:
                raise RecipeChangedError
            replaced = self._waiting_on_the_pi(profile_id)
            if replaced is not None:
                logged.detail += f", in place of {replaced.recipe.name}"
            self._sent[profile_id] = SentRecipe(
                id=next(self._sent_ids),
                recipe_id=recipe_id,
                recipe=local.recipe,
                version=version,
                expires_at=self._clock() + WAITS_FOR,
                source=source,
            )

    def cancel_sent_recipe(self, profile_id: str, *, source: ActivitySource) -> None:
        """Take the person's waiting recipe off the Pi. Raises ``SentRecipeGoneError``."""
        with self._logged(ActivityAction.RECIPE_SEND_CANCELLED, source, profile_id) as logged:
            sent = self._waiting_on_the_pi(profile_id)
            if sent is None:
                raise SentRecipeGoneError
            logged.recipe_id, logged.detail = sent.recipe_id, sent.recipe.name
            self._sent.pop(profile_id, None)

    async def brew_sent_recipe(
        self,
        profile_id: str,
        sent_id: int,
        key: str,
        *,
        source: ActivitySource,
        ready: ReadyAnswer | None = None,
    ) -> StartedBrewRequest:
        """Brew what waits for this person, as it was sent. Only from the Pi's touchscreen.

        An ordinary brew, so it raises as :meth:`start_brew`, and ``SentRecipeGoneError`` when
        ``sent_id`` isn't what waits. A brew that didn't start leaves it waiting.
        """
        _require_the_pi_screen(source)
        require_profile_with_data(self._engine, profile_id)
        kept = find_key(self._engine, profile_id, key, self._clock())
        if kept is not None:
            return await self.start_brew(
                kept.account_recipe_id, key, profile_id, source=source, ready=ready
            )
        sent = self._waiting_on_the_pi(profile_id)
        if sent is None or sent.id != sent_id:
            raise SentRecipeGoneError
        # Taken before anything awaits, so a second tap can't brew it twice.
        del self._sent[profile_id]
        recipe = sent.recipe
        try:
            return await self.start_brew(
                sent.recipe_id,
                key,
                profile_id,
                source=source,
                ready=ready,
                change=OneTimeChange(recipe.dose_g, recipe.ratio, recipe=recipe),
            )
        except CoreError:
            self._sent.setdefault(profile_id, sent)
            raise

    # --- The Pi's idle screen (#37) -------------------------------------------

    def idle_screen(self) -> IdleScreen:
        """The next scheduled brew and the beans left, for the Pi's idle screen (FR-05).

        Only reads, so nothing is logged. A scheduled brew already past, or one
        for a profile the hub doesn't have, isn't shown as the next one.
        """
        now = self._clock()
        scheduled = self._schedule.next_brew(now)
        next_brew = None
        if scheduled is not None and scheduled.at >= now:
            try:
                profile = self.profile(scheduled.profile_id)
            except ProfileNotFoundError:
                profile = None
            if profile is not None:
                next_brew = NextBrew(
                    at=scheduled.at,
                    profile_id=profile.id,
                    profile_name=profile.name,
                    recipe_id=scheduled.recipe_id,
                    recipe_name=scheduled.recipe_name,
                )
        care = tuple(status.task for status in self.care() if status.reminds)
        bag = self.bean_stock().in_use
        return IdleScreen(
            next_brew=next_brew,
            beans=self._beans.beans_left(),
            care=care,
            supplies_low=tuple(one.item for one in self.supplies() if one.low),
            tank=self.tank(),
            screensaver=screensaver_mode(self._engine),
            bag=bag if bag is not None and bag.grams_left > 0 else None,
        )

    def set_screensaver(
        self,
        mode: ScreensaverMode,
        profile_id: str | None = None,
        *,
        source: ActivitySource,
    ) -> ScreensaverMode:
        """Choose what the Pi's screensaver shows, for everyone."""
        profile = self._profile if profile_id is None else profile_id
        with self._logged(
            ActivityAction.SCREENSAVER_SET, source, profile, _Logged(detail=str(mode))
        ):
            return set_screensaver_mode(self._engine, mode, profile)

    # --- The water in the tank (#166) ---------------------------------------

    def tank(self) -> Tank:
        """The water left in the tank, as an estimate."""
        return tank(self._engine)

    def set_tank(
        self, ml: float, profile_id: str | None = None, *, added: bool, source: ActivitySource
    ) -> Tank:
        """Record a refill, or correct how much the tank holds. The log keeps both amounts."""
        profile = self._profile if profile_id is None else profile_id
        what = f"added {ml:g} ml" if added else f"holds {ml:g} ml"
        with self._logged(
            ActivityAction.TANK_FILLED, source, profile, _Logged(detail=what)
        ) as logged:
            before, after = set_tank(self._engine, ml, profile, added=added, clock=self._clock)
            was = "unknown" if before.left_ml is None else f"{before.left_ml:g} ml"
            logged.detail = f"{what}: now {after.left_ml:g} ml, was {was}"
        return after

    # --- Machine care (#58) -------------------------------------------------

    def care(self) -> list[CareStatus]:
        """Every care task as it stands today. Shared by every profile."""
        return care_tasks(self._engine, clock=self._clock)

    def care_done(
        self,
        task: CareTask,
        done_on: date | None = None,
        profile_id: str | None = None,
        *,
        use_supply: bool = False,
        source: ActivitySource,
    ) -> list[CareStatus]:
        """Mark a task done now, or enter or correct the date it was last done.
        ``use_supply`` also takes one of the supply it uses (#169).

        The log keeps the date it replaced. Raises
        :class:`~finjan.core.care.CareInvalidError` for a date that can't be right.
        """
        profile = self._profile if profile_id is None else profile_id
        with self._logged(
            ActivityAction.CARE_DONE, source, profile, _Logged(detail=f"{task} {done_on or ''}")
        ) as logged:
            day, before, took = mark_done(
                self._engine, task, done_on, profile, use_supply=use_supply, clock=self._clock
            )
            used = "" if took is None else f", used one {took}"
            logged.detail = f"{task} {day}, was {before or 'unknown'}{used}"
        return self.care()

    def snooze_care(
        self, task: CareTask, days: int, profile_id: str | None = None, *, source: ActivitySource
    ) -> list[CareStatus]:
        """Quiet a due reminder for some days. Raises ``CareInvalidError``."""
        profile = self._profile if profile_id is None else profile_id
        with self._logged(
            ActivityAction.CARE_SNOOZED, source, profile, _Logged(detail=f"{task} {days} days")
        ) as logged:
            until = snooze(self._engine, task, days, profile, clock=self._clock)
            logged.detail = f"{task} until {until}"
        return self.care()

    def set_care_rule(
        self,
        task: CareTask,
        count: int | None,
        interval: int | None,
        profile_id: str | None = None,
        *,
        source: ActivitySource,
    ) -> list[CareStatus]:
        """Change how often a task comes round. Raises ``CareInvalidError``."""
        profile = self._profile if profile_id is None else profile_id
        changed = [f"{name} {n}" for name, n in (("count", count), ("interval", interval)) if n]
        detail = " ".join([task.value, *changed])
        with self._logged(ActivityAction.CARE_RULE_SET, source, profile, _Logged(detail=detail)):
            set_care_rule(self._engine, task, count, interval, profile)
        return self.care()

    # --- Supplies (#169) ----------------------------------------------------

    def supplies(self) -> list[SupplyStatus]:
        """How many of each supply are left. Shared by every profile."""
        return supplies(self._engine)

    def change_supply(
        self,
        item: Supply,
        edit: SupplyEdit,
        profile_id: str | None = None,
        *,
        source: ActivitySource,
    ) -> list[SupplyStatus]:
        """Change a supply's count, low level or place on the shopping list.

        Raises :class:`~finjan.core.supplies.SupplyChangedError` when the count is no
        longer the one the person saw.
        """
        profile = self._profile if profile_id is None else profile_id
        logged = _Logged(detail=f"{item}: {edit}")
        with self._logged(ActivityAction.SUPPLY_CHANGED, source, profile, logged):
            change_supply(self._engine, item, edit, profile)
        return self.supplies()

    # --- Bean bags (#51) ----------------------------------------------------

    def bean_stock(self) -> BeanStock:
        """Every bag of beans, the one in use and the low level. Shared by every profile."""
        return bean_stock(self._engine, clock=self._clock)

    def bean_bag(self, bag_id: int) -> BeanBag:
        """One bag. Raises :class:`~finjan.core.beans.BeanBagNotFoundError`."""
        return get_bag(self._engine, bag_id, clock=self._clock)

    def add_bean_bag(
        self, draft: BagDraft, profile_id: str | None = None, *, source: ActivitySource
    ) -> BeanBag:
        """Add a bag a person typed in. Hakim's by default, for the log; the bag is everyone's.

        The first bag becomes the bag in use. Raises the profile's not found,
        then :class:`~finjan.core.beans.BeanBagInvalidError` naming each field
        that can't be right; nothing is saved then. Either way, one log entry.
        """
        profile = self._profile if profile_id is None else profile_id
        with self._logged(
            ActivityAction.BEAN_BAG_ADDED, source, profile, _Logged(detail=draft.name)
        ) as logged:
            bag = add_bag(self._engine, draft, profile, clock=self._clock)
            logged.detail = f"#{bag.id} {bag.name}, {bag.weight_g:g} g"
            return bag

    def use_bean_bag(
        self, bag_id: int, profile_id: str | None = None, *, source: ActivitySource
    ) -> BeanStock:
        """Make one bag the bag every brew takes its dose from."""
        profile = self._profile if profile_id is None else profile_id
        with self._logged(
            ActivityAction.BEAN_BAG_CHOSEN, source, profile, _Logged(detail=f"#{bag_id}")
        ) as logged:
            stock = choose_bag(self._engine, bag_id, profile, clock=self._clock)
            if stock.in_use is not None:
                logged.detail = f"#{bag_id} {stock.in_use.name}"
            return stock

    def set_bag_resting(
        self,
        bag_id: int,
        from_days: int | None,
        to_days: int | None,
        profile_id: str | None = None,
        *,
        source: ActivitySource,
    ) -> BeanBag:
        """Set a bag's resting range, in days after roast, or clear it with two Nones (#52).

        Raises :class:`~finjan.core.beans.BeanBagNotFoundError`, or
        :class:`~finjan.core.beans.BeanBagInvalidError` naming the end that can't be right.
        """
        profile = self._profile if profile_id is None else profile_id
        days = "none" if from_days is None and to_days is None else f"{from_days} to {to_days} days"
        with self._logged(
            ActivityAction.BEAN_BAG_RESTING_SET,
            source,
            profile,
            _Logged(detail=f"#{bag_id} {days}"),
        ):
            return set_rest(self._engine, bag_id, from_days, to_days, profile, clock=self._clock)

    def set_bag_decaf(
        self,
        bag_id: int,
        profile_id: str | None = None,
        *,
        decaf: bool,
        source: ActivitySource,
    ) -> BeanBag:
        """Mark a bag as decaf, or not (#78)."""
        profile = self._profile if profile_id is None else profile_id
        with self._logged(
            ActivityAction.BEAN_BAG_DECAF_SET,
            source,
            profile,
            _Logged(detail=f"#{bag_id} {'decaf' if decaf else 'not decaf'}"),
        ):
            return set_decaf(self._engine, bag_id, profile, decaf=decaf, clock=self._clock)

    def set_bag_roast(
        self,
        bag_id: int,
        roast: Roast | None,
        profile_id: str | None = None,
        *,
        source: ActivitySource,
    ) -> BeanBag:
        """Say how dark a bag was roasted, or None to clear it (#94)."""
        profile = self._profile if profile_id is None else profile_id
        with self._logged(
            ActivityAction.BEAN_BAG_ROAST_SET,
            source,
            profile,
            _Logged(detail=f"#{bag_id} {roast or 'no roast'}"),
        ):
            return set_roast(self._engine, bag_id, roast, profile, clock=self._clock)

    def set_bag_coffee(
        self,
        bag_id: int,
        variety: str | None,
        process: str | None,
        profile_id: str | None = None,
        *,
        source: ActivitySource,
    ) -> BeanBag:
        """Say a bag's variety and process, or None to clear each."""
        profile = self._profile if profile_id is None else profile_id
        with self._logged(
            ActivityAction.BEAN_BAG_COFFEE_SET, source, profile, _Logged(detail=f"#{bag_id}")
        ):
            return set_coffee(self._engine, bag_id, variety, process, profile, clock=self._clock)

    def first_recipe(self, profile_id: str, bag_id: int) -> tuple[BeanBag, FirstRecipe]:
        """A recipe to start a bag with, for this person (#94). Nothing is saved."""
        require_profile_with_data(self._engine, profile_id)
        bag = self.bean_bag(bag_id)
        return bag, first_recipe(bag, liked_cups(self._engine, profile_id))

    def set_low_beans_level(
        self, grams: float, profile_id: str | None = None, *, source: ActivitySource
    ) -> BeanStock:
        """Change the grams below which a bag is low. Raises ``BeanBagInvalidError``."""
        profile = self._profile if profile_id is None else profile_id
        with self._logged(
            ActivityAction.LOW_BEANS_LEVEL_SET, source, profile, _Logged(detail=f"{grams:g} g")
        ):
            return set_low_level(self._engine, grams, profile, clock=self._clock)

    # --- Waters (#54) -------------------------------------------------------

    def waters(self) -> list[Water]:
        """The shared list of waters, with the one in use marked."""
        return list_waters(self._engine)

    def taste_notes(self, profile_id: str) -> list[TasteNote]:
        """What Gahwaji remembers of one person's taste (#74). Raises the profile's errors."""
        return list_taste_notes(self._engine, profile_id)

    def check_taste_note(self, profile_id: str, note: str) -> str:
        """The note as it would be saved. Raises ``TasteNoteInvalidError``."""
        return check_taste_note(self._engine, profile_id, note)

    def add_taste_note(self, profile_id: str, note: str, *, source: ActivitySource) -> TasteNote:
        """Remember one thing this person likes or doesn't. The log gets only its number,
        because the Pi's log page shows everyone's entries."""
        with self._logged(ActivityAction.TASTE_NOTE_SAVED, source, profile_id) as logged:
            saved = add_taste_note(self._engine, profile_id, note, clock=self._clock)
            logged.detail = f"#{saved.id}"
            return saved

    def delete_taste_note(self, profile_id: str, note_id: int, *, source: ActivitySource) -> None:
        """Forget one of this person's own notes. Raises ``TasteNoteNotFoundError``."""
        noted = _Logged(detail=f"#{note_id}")
        with self._logged(ActivityAction.TASTE_NOTE_DELETED, source, profile_id, noted):
            delete_taste_note(self._engine, profile_id, note_id)

    def add_water(
        self, name: str, profile_id: str | None = None, *, source: ActivitySource
    ) -> list[Water]:
        """Add a water to the list. Raises :class:`~finjan.core.waters.WaterInvalidError`."""
        profile = self._profile if profile_id is None else profile_id
        with self._logged(ActivityAction.WATER_ADDED, source, profile, _Logged(detail=name)):
            return add_water(self._engine, name, profile)

    def rename_water(
        self, water_id: int, name: str, profile_id: str | None = None, *, source: ActivitySource
    ) -> list[Water]:
        """Give a water another name, on past brews too. Raises ``WaterNotFoundError`` or
        ``WaterInvalidError``."""
        profile = self._profile if profile_id is None else profile_id
        with self._logged(
            ActivityAction.WATER_RENAMED, source, profile, _Logged(detail=f"#{water_id} {name}")
        ):
            return rename_water(self._engine, water_id, name, profile)

    def remove_water(
        self, water_id: int, profile_id: str | None = None, *, source: ActivitySource
    ) -> list[Water]:
        """Take a water off the list. Past brews keep it. Raises ``WaterNotFoundError``."""
        profile = self._profile if profile_id is None else profile_id
        with self._logged(
            ActivityAction.WATER_REMOVED, source, profile, _Logged(detail=f"#{water_id}")
        ):
            return remove_water(self._engine, water_id, profile)

    def use_water(
        self, water_id: int | None, profile_id: str | None = None, *, source: ActivitySource
    ) -> list[Water]:
        """Note every brew from now on with this water, or with none."""
        profile = self._profile if profile_id is None else profile_id
        detail = "none" if water_id is None else f"#{water_id}"
        with self._logged(ActivityAction.WATER_CHOSEN, source, profile, _Logged(detail=detail)):
            return use_water(self._engine, water_id, profile)

    # --- Profiles (#26) -----------------------------------------------------

    def profiles(self) -> list[Profile]:
        """Every profile, as the Pi lists them: Hakim, his brother, the guest."""
        return list_profiles(self._engine)

    def profile(self, profile_id: str) -> Profile:
        """One profile. Raises :class:`~finjan.core.errors.ProfileNotFoundError`."""
        return get_profile(self._engine, profile_id)

    def set_usual(self, profile_id: str, recipe_id: str, *, source: ActivitySource) -> Profile:
        """Make one of the profile's own brewable synced recipes its usual.

        Raises the profile's errors (not found, the guest) and the recipe's
        (no local copy for this profile, not brewable), each with its code.
        """
        with self._logged(
            ActivityAction.USUAL_SET, source, profile_id, _Logged(recipe_id=recipe_id)
        ):
            return set_usual(self._engine, profile_id, recipe_id)

    def clear_usual(self, profile_id: str, *, source: ActivitySource) -> Profile:
        """Leave the profile with no usual."""
        with self._logged(ActivityAction.USUAL_CLEARED, source, profile_id):
            return clear_usual(self._engine, profile_id)

    def add_favourite(self, profile_id: str, recipe_id: str, *, source: ActivitySource) -> Profile:
        """Mark one of the profile's own synced recipes as a favourite. Twice is harmless."""
        with self._logged(
            ActivityAction.FAVOURITE_ADDED, source, profile_id, _Logged(recipe_id=recipe_id)
        ):
            return add_favourite(self._engine, profile_id, recipe_id, clock=self._clock)

    def remove_favourite(
        self, profile_id: str, recipe_id: str, *, source: ActivitySource
    ) -> Profile:
        """Take a recipe off the profile's favourites. Harmless when it isn't one."""
        with self._logged(
            ActivityAction.FAVOURITE_REMOVED, source, profile_id, _Logged(recipe_id=recipe_id)
        ):
            return remove_favourite(self._engine, profile_id, recipe_id)

    def set_language(
        self, profile_id: str, language: Language, *, source: ActivitySource
    ) -> Profile:
        """Set the language of the profile's screens and messages (NFR-16)."""
        with self._logged(
            ActivityAction.LANGUAGE_SET, source, profile_id, _Logged(detail=language.value)
        ):
            return set_language(self._engine, profile_id, language)

    def set_caffeine_cut_off(
        self, profile_id: str, hour: int | None, *, source: ActivitySource
    ) -> Profile:
        """Set the hour at home after which Finjan suggests decaf (#78), or None for never."""
        with self._logged(
            ActivityAction.CAFFEINE_CUT_OFF_SET,
            source,
            profile_id,
            _Logged(detail="none" if hour is None else f"{hour}:00"),
        ):
            return set_caffeine_cut_off(self._engine, profile_id, hour)

    def decaf_advice(self, profile_id: str, recipe_id: str) -> DecafAdvice:
        """Whether to suggest decaf before this profile brews this recipe now (#78)."""
        profile = require_profile_with_data(self._engine, profile_id)
        recipe = get_local_recipe(self._engine, recipe_id, profile_id).recipe
        hour = self._clock().astimezone().hour
        return decaf_advice(recipe.dripper, self.bean_stock(), profile.caffeine_cut_off_hour, hour)

    def picks(self, profile_id: str) -> Picks:
        """One to three of the person's own recipes to brew now (#95). It needs no AI."""
        profile = require_profile_with_data(self._engine, profile_id)
        listed = self.profile_recipes(profile_id)
        hour = self._clock().astimezone().hour
        return pick(
            listed.recipes,
            listed.stats,
            usual=profile.usual_recipe_id,
            around_now=cups_around(self._engine, profile_id, hour),
            stock=self.bean_stock(),
            late=is_late(profile.caffeine_cut_off_hour, hour),
        )

    # --- Recipes made in Finjan (#42) ---------------------------------------

    def made_recipes(self, profile_id: str) -> list[MadeRecipe]:
        """Every recipe the profile made in Finjan, by name. The guest keeps none."""
        return list_made_recipes(self._engine, profile_id)

    def made_recipe(self, profile_id: str, recipe_id: int) -> MadeRecipe:
        """One recipe the profile made. Another profile's reads as not found."""
        return get_made_recipe(self._engine, profile_id, recipe_id)

    def make_recipe(self, profile_id: str, recipe: Recipe, *, source: ActivitySource) -> MadeRecipe:
        """Save a new recipe for the profile, once it passes the limits check (NFR-01).

        Raises the profile's errors (not found, the guest) first, then
        ``RecipeRefusedError`` naming each field outside the limits. Nothing is
        saved then. Either way, the log gets one entry.
        """
        with self._logged(
            ActivityAction.RECIPE_MADE, source, profile_id, _Logged(detail=recipe.name)
        ) as logged:
            require_profile_with_data(self._engine, profile_id)
            checked = check_before_save(recipe, _recipe_source(source))
            made = make_recipe(self._engine, profile_id, checked, source=source, clock=self._clock)
            logged.detail = _made_detail(made)
            return made

    def undo_made_recipe(self, profile_id: str, recipe_id: int, *, source: ActivitySource) -> None:
        """Take back a recipe only just made, while it is only in Finjan (#71).

        Raises the recipe's not found, or ``UndoTooLateError`` once it was changed, was
        written to xBloom, or is being written now.
        """
        with self._logged(
            ActivityAction.RECIPE_UNDONE, source, profile_id, _Logged(detail=f"#{recipe_id}")
        ) as logged:
            if isinstance(self._sync, ProfileSyncs) and self._sync.busy(profile_id):
                raise UndoTooLateError
            logged.detail = f"#{recipe_id} {undo_new(self._engine, profile_id, recipe_id)}"

    def undo_bean_bag(self, bag_id: int, profile_id: str, *, source: ActivitySource) -> None:
        """Take back a bag only just added, before a brew used it (#71).

        Raises the bag's not found, or ``UndoTooLateError``.
        """
        with self._logged(
            ActivityAction.BEAN_BAG_UNDONE, source, profile_id, _Logged(detail=f"#{bag_id}")
        ) as logged:
            logged.detail = f"#{bag_id} {undo_new_bag(self._engine, bag_id)}"

    def change_recipe(
        self, profile_id: str, recipe_id: int, recipe: Recipe, *, source: ActivitySource
    ) -> MadeRecipe:
        """Save a change to one of the profile's own recipes, once it passes the limits check.

        Raises the profile's errors, the recipe's (not one this profile made),
        then ``RecipeRefusedError``. The recipe is unchanged then.
        """
        with self._logged(
            ActivityAction.RECIPE_CHANGED,
            source,
            profile_id,
            _Logged(detail=f"#{recipe_id} {recipe.name}"),
        ) as logged:
            get_made_recipe(self._engine, profile_id, recipe_id)
            checked = check_before_save(recipe, _recipe_source(source))
            made = change_recipe(
                self._engine, profile_id, recipe_id, checked, source=source, clock=self._clock
            )
            logged.detail = _made_detail(made)
            return made

    # --- Recipes from a share link or its QR code (#45) ---------------------

    async def preview_shared_recipe(self, profile_id: str, link: str) -> SharedRecipePreview:
        """The recipe a share link names, checked against the limits. Nothing is saved.

        Raises the profile's errors (not found, the guest) first, then the
        link's: not a share link, no such recipe, or xBloom unavailable.
        """
        require_profile_with_data(self._engine, profile_id)
        return await read_shared_recipe(self._shares, link)

    async def add_shared_recipe(
        self, profile_id: str, link: str, *, source: ActivitySource
    ) -> MadeRecipe:
        """Add the recipe a share link names to the profile's own recipes made in Finjan.

        Reads the link again, so what is saved is xBloom's copy now, then runs
        the limits check (NFR-01). Raises the profile's errors, the link's,
        ``SharedRecipeUnreadableError`` and then ``RecipeRefusedError`` naming
        each field outside the limits. Nothing is saved then. Either way, the
        log gets one entry.
        """
        with self._logged(ActivityAction.RECIPE_ADDED_FROM_LINK, source, profile_id) as logged:
            require_profile_with_data(self._engine, profile_id)
            preview = await read_shared_recipe(self._shares, link)
            logged.detail = f"share {preview.share_id} {preview.recipe.name}"
            if preview.unreadable:
                raise SharedRecipeUnreadableError(preview.unreadable)
            checked = check_before_save(preview.recipe, _recipe_source(source))
            made = make_recipe(self._engine, profile_id, checked, source=source, clock=self._clock)
            logged.detail = f"{_made_detail(made)} from share {preview.share_id}"
            return made

    def read_qr_code(self, pixels: bytes, width: int, height: int) -> str:
        """The text in a picture's QR code: one grey level per pixel, row by row.

        Raises :class:`~finjan.core.errors.QrCodeUnreadableError`.
        """
        return read_qr_code(pixels, width, height)

    # --- Writing recipes to xBloom (#44) -------------------------------------

    async def write_to_xbloom(self, profile_id: str) -> SyncResult | None:
        """Write the profile's new and changed recipes to its xBloom account now (#44).

        The surfaces call this right after a save, so the recipe reaches the
        maker's xBloom app, and the brew list, without waiting for the timer.
        It is one sync run of that profile: the writes, then the pull. Never
        raises: a profile with no account, and the guest, have nothing to
        write to, and a failed write is logged, kept on the recipe and tried
        again at the next run.
        """
        try:
            return await self._sync.sync_now(profile_id)
        except CoreError as error:
            log.info("Recipes of %s aren't written to xBloom: %s", profile_id, error)
        except Exception:
            log.exception("Writing the recipes of %s to xBloom failed", profile_id)
        return None

    def recipe_versions(self, profile_id: str, recipe_id: int) -> list[MadeRecipeVersion]:
        """Every version of one of the profile's own recipes, newest first (#43, FR-16)."""
        return list_versions(self._engine, profile_id, recipe_id)

    def recipe_version(self, profile_id: str, recipe_id: int, number: int) -> MadeRecipeVersion:
        """One version of one of the profile's own recipes."""
        return get_version(self._engine, profile_id, recipe_id, number)

    def restore_recipe_version(
        self, profile_id: str, recipe_id: int, number: int, *, source: ActivitySource
    ) -> MadeRecipe:
        """Make an earlier version of one of the profile's recipes the newest again (#43).

        The restore is a save like any other: it adds a new version with that
        version's settings, after the limits check (NFR-01), so one saved before
        the limits changed can't come back outside them. Every version stays.
        Raises the profile's errors, the recipe's, the version's
        (``recipe_version_not_found``), then ``RecipeRefusedError``.
        """
        with self._logged(
            ActivityAction.RECIPE_VERSION_RESTORED,
            source,
            profile_id,
            _Logged(detail=f"#{recipe_id} version {number}"),
        ) as logged:
            version = get_version(self._engine, profile_id, recipe_id, number)
            checked = check_before_save(version.recipe, _recipe_source(source))
            made = restore_version(
                self._engine,
                profile_id,
                recipe_id,
                number,
                checked,
                source=source,
                clock=self._clock,
            )
            logged.detail = f"{_made_detail(made)}, version {number} as version {made.version}"
            return made

    # --- Guest mode (#38, FR-06) ---------------------------------------------

    def guest_menu(self) -> list[LocalRecipe]:
        """The recipes on the guest menu, in the order Hakim added them, brewable or not."""
        return guest_menu(self._engine)

    def add_to_guest_menu(
        self, profile_id: str, recipe_id: str, *, source: ActivitySource
    ) -> list[LocalRecipe]:
        """Put one of the owner's own brewable recipes on the guest menu. Twice is harmless.

        Only the owner, on the Pi's touchscreen. Raises
        :class:`~finjan.core.errors.NameTapOnlyOnThePiError` from anywhere else,
        before anything is logged, and the menu's own errors (not the owner, no
        local copy, not brewable, full), each with its code.
        """
        _require_the_pi_screen(source)
        with self._logged(
            ActivityAction.GUEST_MENU_ADDED, source, profile_id, _Logged(recipe_id=recipe_id)
        ):
            return add_to_guest_menu(self._engine, profile_id, recipe_id, clock=self._clock)

    def remove_from_guest_menu(
        self, profile_id: str, recipe_id: str, *, source: ActivitySource
    ) -> list[LocalRecipe]:
        """Take a recipe off the guest menu. Harmless when it isn't on it.

        Only the owner, on the Pi's touchscreen, as for :meth:`add_to_guest_menu`.
        """
        _require_the_pi_screen(source)
        with self._logged(
            ActivityAction.GUEST_MENU_REMOVED, source, profile_id, _Logged(recipe_id=recipe_id)
        ):
            return remove_from_guest_menu(self._engine, profile_id, recipe_id)

    def profile_brews(
        self, profile_id: str, limit: int = 50, water_id: int | None = None
    ) -> list[BrewRecord]:
        """One profile's brew history, newest first, with any water or one (#54).
        The guest keeps none (Q-03)."""
        require_profile_with_data(self._engine, profile_id)
        return list_brews(self._engine, profile=profile_id, limit=limit, water_id=water_id)

    def insights(
        self, profile_id: str, period: InsightPeriod, water_id: int | None = None
    ) -> Insights:
        """One profile's own cups by recipe and by bean, with any water or one (#56).
        The guest keeps none (Q-03)."""
        require_profile_with_data(self._engine, profile_id)
        return insights(self._engine, profile_id, period, self._clock(), water_id)

    # --- Phones (#30) -----------------------------------------------------

    def make_phone_code(self, profile_id: str, *, source: ActivitySource) -> SignInCode:
        """A one-time code, shown once on the Pi, that signs one phone in to the profile.

        Any code still open stops working. Raises the profile's errors (not
        found, the guest, which has no phone of its own).
        """
        with self._logged(ActivityAction.PHONE_CODE_MADE, source, profile_id):
            return make_sign_in_code(self._engine, profile_id, clock=self._clock)

    def sign_in_phone(self, code: str, *, source: ActivitySource) -> PhoneSignIn:
        """Sign a phone in with a code from the Pi. The code then stops working.

        The sign-in is logged for the code's profile. A wrong code is logged as
        failed for the profile whose code was open, so a guess shows in the log.
        Raises :class:`~finjan.core.errors.SignInCodeWrongError`.
        """
        try:
            ai = source.ai if source.surface is Surface.MCP else None
            signed = claim_sign_in_code(self._engine, code, ai=ai, clock=self._clock)
        except SignInCodeWrongError as err:
            if err.profile is not None:
                self._write(
                    ActivityAction.PHONE_SIGNED_IN, source, err.profile, _Logged(), err.code
                )
            raise
        self._write(
            ActivityAction.PHONE_SIGNED_IN,
            source,
            signed.phone.profile,
            _Logged(detail=_phone_detail(signed.phone)),
            DONE,
        )
        return signed

    def this_phone(self, secret: str | None) -> tuple[Phone, Profile]:
        """The phone that holds ``secret``, and its profile. Marks the phone as just seen.

        Raises :class:`~finjan.core.errors.PhoneNotSignedInError`.
        """
        phone = phone_for_secret(self._engine, secret, clock=self._clock)
        return phone, get_profile(self._engine, phone.profile)

    def make_computer_code(self, secret: str | None, *, source: ActivitySource) -> SignInCode:
        """A code for the phone's own person, to connect an AI on a computer (#247).

        Raises :class:`~finjan.core.errors.PhoneNotSignedInError`.
        """
        phone, _ = self.this_phone(secret)
        return self.make_phone_code(phone.profile, source=source)

    def computers(self, secret: str | None) -> list[Phone]:
        """The computers connected for the phone's own person (#247).

        Raises :class:`~finjan.core.errors.PhoneNotSignedInError`.
        """
        mine, _ = self.this_phone(secret)
        return [one for one in self.phones() if one.ai and one.profile == mine.profile]

    def remove_computer(
        self, secret: str | None, computer_id: int, *, source: ActivitySource
    ) -> Phone:
        """Disconnect one of the phone's own person's computers. It stops working at once.

        Raises:
            PhoneNotSignedInError: No signed-in phone holds ``secret``.
            PhoneNotFoundError: Not a computer, or another person's.
        """
        if computer_id not in {one.id for one in self.computers(secret)}:
            raise PhoneNotFoundError(computer_id)
        return self.remove_phone(computer_id, source=source)

    def _setup_owner(self, secret: str | None) -> Profile:
        _, profile = self.this_phone(secret)
        if not profile.is_admin:
            raise OwnerOnlyError("Only the owner can change Finjan's setup.")
        return profile

    def _setup_status(self, profile: Profile) -> SetupProfile:
        connected = isinstance(self._sync, ProfileSyncs) and self._sync.has_saved_login(
            profile.xbloom_login
        )
        last = last_sync_run(self._engine, profile.id, after_id=profile.xbloom_sync_after_id)
        success = (
            last
            if last is not None and last.ok
            else last_sync_run(
                self._engine, profile.id, successful=True, after_id=profile.xbloom_sync_after_id
            )
        )
        return SetupProfile(
            profile.id,
            profile.name,
            connected,
            None if not connected or success is None else success.finished_at,
            redact(last.error) if connected and last is not None and last.error else None,
        )

    def owner_setup(self, secret: str | None) -> list[SetupProfile]:
        """Read setup for the two household profiles, with the owner's phone credential."""
        self._setup_owner(secret)
        return [self._setup_status(p) for p in list_profiles(self._engine) if p.keeps_data]

    def rename_setup_profile(
        self, secret: str | None, profile_id: str, name: str, *, source: ActivitySource
    ) -> SetupProfile:
        owner = self._setup_owner(secret)
        with self._logged(ActivityAction.PROFILE_RENAMED, source, owner.id):
            profile = require_profile_with_data(self._engine, profile_id)
            try:
                changed = rename_profile(self._engine, profile.id, name, by_owner=True)
            except ValueError as error:
                raise OwnerSetupInvalidError(str(error)) from None
            return self._setup_status(changed)

    async def link_setup_account(
        self,
        secret: str | None,
        profile_id: str,
        email: str,
        password: str,
        *,
        source: ActivitySource,
    ) -> SetupProfile:
        owner = self._setup_owner(secret)
        with self._logged(ActivityAction.XBLOOM_ACCOUNT_SET, source, owner.id):
            profile = require_profile_with_data(self._engine, profile_id)
            if not isinstance(self._sync, ProfileSyncs):
                raise OwnerSetupInvalidError("This hub can't save xBloom accounts.")
            await self._sync.set_account(profile.id, email, password)
            return self._setup_status(require_profile_with_data(self._engine, profile_id))

    def ai_connections(self, secret: str | None) -> list[AiConnection]:
        """Which AIs have a key saved, for the owner's phone (#67). Never the keys."""
        self._setup_owner(secret)
        return self._ai_or_refuse().status()

    async def connect_ai(
        self, secret: str | None, ai: ConnectableAi, key: str, *, source: ActivitySource
    ) -> list[AiConnection]:
        """Test an AI key and save it for the whole hub, as the owner (#67, FR-46)."""
        owner = self._setup_owner(secret)
        with self._logged(ActivityAction.AI_KEY_SAVED, source, owner.id):
            connections = self._ai_or_refuse()
            await connections.connect(ai, key)
            return connections.status()

    def disconnect_ai(
        self, secret: str | None, ai: ConnectableAi, *, source: ActivitySource
    ) -> list[AiConnection]:
        """Take an AI key off the hub, as the owner (#67)."""
        owner = self._setup_owner(secret)
        with self._logged(ActivityAction.AI_KEY_REMOVED, source, owner.id):
            connections = self._ai_or_refuse()
            connections.disconnect(ai)
            return connections.status()

    def _ai_or_refuse(self) -> AiConnections:
        if self._ai is None:
            raise OwnerSetupInvalidError("This hub can't save AI keys.")
        return self._ai

    def ai_in_use(self) -> tuple[AiName, AiProvider]:
        """The AI that answers, ready to ask. Raises ``AiNotConnectedError`` with none."""
        ai = None if self._ai is None else self._ai.in_use()
        provider = None if self._ai is None else self._ai.provider()
        if ai is None or provider is None:
            raise AiNotConnectedError
        return ai, provider

    def now(self) -> datetime:
        """The hub's own clock."""
        return self._clock()

    def chat_facts(self, profile_id: str) -> ChatFacts:
        """One person's own data and what the household shares, for an AI to answer from.

        Raises the profile's errors (not found, the guest).
        """
        listed = self.profile_recipes(profile_id)
        return ChatFacts(
            profile=self.profile(profile_id),
            now=self._clock(),
            recipes=listed.recipes,
            stats=listed.stats,
            picks=self.picks(profile_id),
            made=self.made_recipes(profile_id),
            brews=self.profile_brews(profile_id, limit=BREWS_TOLD),
            log=self.activity(profile=profile_id, limit=LOG_TOLD),
            taste=self.taste_notes(profile_id),
            scores=cup_scores(self._engine, profile_id),
            tastes=cup_tastes(self._engine, profile_id),
            totals=[self.insights(profile_id, period) for period in InsightPeriod],
            beans=self.bean_stock(),
            waters=self.waters(),
            tank=self.tank(),
        )

    def usual_recipe(self, profile_id: str) -> LocalRecipe | None:
        """The local copy of the profile's usual, or None when it has no usual (#34).

        Raises :class:`~finjan.core.errors.ProfileNotFoundError`.
        """
        profile = get_profile(self._engine, profile_id)
        if profile.usual_recipe_id is None:
            return None
        try:
            return get_local_recipe(self._engine, profile.usual_recipe_id, profile.id)
        except LocalRecipeNotFoundError:
            return None

    async def brew_usual(
        self,
        secret: str | None,
        key: str,
        *,
        source: ActivitySource,
        ready: ReadyAnswer | None = None,
    ) -> StartedBrewRequest:
        """Brew the usual of the profile the phone holding ``secret`` belongs to (#34).

        The profile comes from the phone alone, so the brew, its history and its
        log entry are that person's (FR-49). The brew goes through
        :meth:`start_brew`, so the ready check, the queue and the idempotency
        key work as for any brew: ``ready`` counts when the turn comes at once,
        and a queued brew asks again at its turn. A retry with a key the profile
        already used gets that same request back, even if the usual has changed
        since, and never brews twice.

        Raises:
            PhoneNotSignedInError: No signed-in phone holds ``secret``.
            NoUsualError: The profile hasn't picked a usual. Logged as a failed
                brew request for the profile.
            And everything :meth:`start_brew` raises.
        """
        phone = phone_for_secret(self._engine, secret, clock=self._clock)
        profile = get_profile(self._engine, phone.profile)
        kept = find_key(self._engine, profile.id, key, self._clock())
        recipe_id = profile.usual_recipe_id if kept is None else kept.account_recipe_id
        if recipe_id is None:
            with self._logged(ActivityAction.BREW_REQUESTED, source, profile.id):
                raise NoUsualError(profile.name)
        return await self.start_brew(recipe_id, key, profile.id, source=source, ready=ready)

    async def brew_from_this_phone(  # noqa: PLR0913 - each part of the request
        self,
        secret: str | None,
        recipe_id: str,
        key: str,
        *,
        source: ActivitySource,
        ready: ReadyAnswer | None = None,
        change: OneTimeChange | None = None,
    ) -> StartedBrewRequest:
        """Brew one of the recipes of the phone's own person, changed for one cup or not (#171).

        As with :meth:`brew_usual`, whose brew it is comes from the phone alone.
        """
        phone = phone_for_secret(self._engine, secret, clock=self._clock)
        return await self.start_brew(
            recipe_id, key, phone.profile, source=source, ready=ready, change=change
        )

    def sign_out_phone(self, secret: str | None, *, source: ActivitySource) -> Phone:
        """Sign out the phone that holds ``secret``, from the phone itself.

        Raises :class:`~finjan.core.errors.PhoneNotSignedInError`.
        """
        phone = phone_for_secret(self._engine, secret, clock=self._clock)
        with self._logged(
            ActivityAction.PHONE_SIGNED_OUT,
            source,
            phone.profile,
            _Logged(detail=_phone_detail(phone)),
        ):
            return sign_out_phone(self._engine, secret)

    def phones(self) -> list[Phone]:
        """Every signed-in phone, in the Pi's profile order."""
        return list_phones(self._engine)

    def remove_phone(self, phone_id: int, *, source: ActivitySource) -> Phone:
        """Sign one phone out from the Pi, as for a lost or replaced phone.

        Raises :class:`~finjan.core.errors.PhoneNotFoundError`.
        """
        phone = get_phone(self._engine, phone_id)
        with self._logged(
            ActivityAction.PHONE_REMOVED,
            source,
            phone.profile,
            _Logged(detail=_phone_detail(phone)),
        ):
            return remove_phone(self._engine, phone_id)

    # --- The live brew (#35) ----------------------------------------------

    def live_status(self) -> LiveStatus:
        """The running brew now: pour, weight, time left, or stale (decision 0022)."""
        return self._live.status()

    def watch_live_status(self) -> AsyncIterator[LiveStatus]:
        """The live status now, then each change, for as long as the caller listens."""
        return self._live.watch()

    # --- The activity log (#27) -------------------------------------------

    def activity(
        self,
        *,
        profile: str | None = None,
        surface: Surface | None = None,
        limit: int = 50,
    ) -> list[ActivityEntry]:
        """The activity log, newest first, for one profile or surface or both when given.

        The guest's entries are in it too (FR-06). Raises
        :class:`~finjan.core.errors.ProfileNotFoundError` for an unknown profile.
        """
        if profile is not None:
            require_profile(self._engine, profile)
        return list_activity(self._engine, profile=profile, surface=surface, limit=limit)

    @contextlib.contextmanager
    def _logged(
        self,
        action: ActivityAction,
        source: ActivitySource,
        profile: str,
        logged: _Logged | None = None,
    ) -> Iterator[_Logged]:
        """Write the action's one log entry once it ends, done or with its error code.

        An action for a profile Finjan doesn't have writes nothing: there is
        no profile to tie the entry to, and nothing was done.
        """
        logged = logged or _Logged()
        try:
            yield logged
        except BrewNotStartedError as err:
            logged.brew_id = err.brew_id
            self._write(action, source, profile, logged, err.code)
            raise
        except CoreError as err:
            self._write(action, source, profile, logged, err.code)
            raise
        except Exception:
            self._write(action, source, profile, logged, ErrorCode.INTERNAL_ERROR)
            raise
        else:
            self._write(action, source, profile, logged, DONE)

    def _write(
        self,
        action: ActivityAction,
        source: ActivitySource,
        profile: str,
        logged: _Logged,
        outcome: str,
    ) -> None:
        if logged.skip:
            return
        try:
            require_profile(self._engine, profile)
        except ProfileNotFoundError:
            return
        logged.entry = record_activity(
            self._engine,
            NewEntry(
                at=self._clock(),
                action=action,
                profile=profile,
                source=source,
                outcome=outcome,
                recipe_id=logged.recipe_id,
                request_id=logged.request_id,
                brew_id=logged.brew_id,
                detail=logged.detail,
            ),
        )
        waiting = outcome == DONE and logged.brew_id is None
        if waiting and action is ActivityAction.BREW_REQUESTED and logged.request_id is not None:
            self._waiting_entries[logged.request_id] = logged.entry.id

    # --- Brewing helpers --------------------------------------------------

    def _brewing(self) -> BrewQueue:
        if self._queue is None:
            raise NoMachineError()
        return self._queue

    def _queue_names(self) -> dict[str, Profile]:
        """Every profile by id, to name the queue's requests (#33)."""
        return {profile.id: profile for profile in list_profiles(self._engine)}

    def _view(
        self, request: QueuedBrew, names: Mapping[str, Profile] | None = None
    ) -> BrewRequestView:
        profiles = self._queue_names() if names is None else names
        brew = None if request.brew_id is None else get_brew(self._engine, request.brew_id)
        answer_by = None if self._ready is None else self._ready.answer_by(request.request_id)
        brewing_now = None
        if request.status is RequestStatus.WAITING and self._queue is not None:
            running = self._queue.state().running
            if running is not None:
                brewing_now = queue_person(running.profile, profiles)
        return BrewRequestView(
            request=request,
            brew=brew,
            who=queue_person(request.profile, profiles),
            ready_check_answer_by=answer_by,
            brewing_now=brewing_now,
        )

    # --- The ready check (#28) --------------------------------------------

    def _expect_ready(
        self, ticket: BrewTicket, ready: ReadyAnswer | None, source: ActivitySource
    ) -> bool:
        """Tell the ready check about a new request, before its turn can run.

        True when its turn came at once, so the answer it was made with counts.
        """
        assert self._ready is not None  # noqa: S101 - a hub with a queue has one
        at_once = ticket.status is RequestStatus.RUNNING
        self._ready.expect(
            ticket.request_id,
            at_once=at_once,
            given=None if ready is None else GivenAnswer(ready, source),
        )
        return at_once

    def _kept_request(self, queue: BrewQueue, kept: BrewKey) -> QueuedBrew:
        """The request a kept key made: from the queue, or rebuilt after a restart."""
        try:
            return queue.get(kept.request_id)
        except RequestNotFoundError:
            pass
        if kept.brew_id is not None:
            status, message = RequestStatus.DONE, None
        else:
            status, message = RequestStatus.NOT_STARTED, RESTARTED_MESSAGE
        return QueuedBrew(
            request_id=kept.request_id,
            profile=kept.profile,
            account_recipe_id=kept.account_recipe_id,
            requested_at=kept.created_at,
            status=status,
            position=None,
            brew_id=kept.brew_id,
            message=message,
        )

    async def _settled(self, request: QueuedBrew) -> BrewRequestView:
        """The request once its start is known, or the error its brew failed with.

        A request whose turn has come but whose brew hasn't started yet is
        waited for, so the answer says whether the machine started it.
        """
        if request.status is RequestStatus.RUNNING and request.brew_id is None:
            assert self._queue is not None  # noqa: S101 - only queued requests run
            await self._queue.wait_started(request.request_id)
            request = self._queue.get(request.request_id)
        view = self._view(request)
        brew = view.brew
        if brew is not None and brew.status is BrewStatus.FAILED and brew.started_at is None:
            raise _not_started(brew)
        return view

    def _note_brew_when_started(self, ticket: BrewTicket) -> None:
        """Save the brew id a keyed request gets, so a retry after a restart finds it.

        It also tells the live status when the brew starts and how it ended (#35).
        """

        async def note() -> None:
            try:
                run = await ticket.started()
            except Exception:  # the queue logged it; there is no brew to note
                self._waiting_entries.pop(ticket.request_id, None)
                return
            entry_id = self._waiting_entries.pop(ticket.request_id, None)
            if run is None:
                return
            save_brew_id(self._engine, ticket.request_id, run.brew_id)
            if entry_id is not None:
                note_brew(self._engine, entry_id, run.brew_id)
            if run.started.started_at is None:
                return  # it failed before the machine started it
            self._live.begin(run.started, self._pour_targets(run.started))
            try:
                ended = await run.ended()
            except Exception:  # the brew action logged it; the status goes stale
                return
            self._live.end(ended)
            if not is_rinse(ended.account_recipe_id):
                save_trace(self._engine, ended, self._live.trace(), self._clock())

        task = asyncio.get_running_loop().create_task(note())
        self._noting.add(task)
        task.add_done_callback(self._noting.discard)

    def _pour_targets(self, brew: BrewRecord) -> tuple[object, ...]:
        """Each pour's target temperature in the brew's recipe, for the live status."""
        try:
            owner = brewing_profile_for(self._engine, brew.profile, brew.account_recipe_id)
            local = get_local_recipe(self._engine, brew.account_recipe_id, owner)
        except LocalRecipeNotFoundError:
            return ()
        return tuple(pour.temperature for pour in local.recipe.pours)

    def backup_status(self) -> BackupStatus:
        """The daily backup's newest runs, and when it last worked (#48)."""
        return backup_status(self._engine)

    def restore_status(self) -> RestoreStatus:
        """The weekly restore test's newest runs, and when one last passed (#49)."""
        return restore_status(self._engine)

    async def run_background(self) -> NoReturn:
        """Run the hub's timed work until cancelled.

        The recipe sync timer (FR-12) and, when the hub has them, the daily
        backup (#48) and the weekly restore test (#49). None stops another:
        each catches its own failures. ``at_start`` runs once beside them.
        """
        timed: list[Coroutine[Any, Any, None]] = [
            self._sync.run_on_timer(),
            self._expire_sent_recipes(),
        ]
        if self._at_start is not None:
            timed.append(self._at_start())
        if self._backup is not None:
            timed.append(self._backup.run_daily())
        if self._restore is not None:
            timed.append(self._restore.run_weekly())
        await asyncio.gather(*timed)
        msg = "The hub's timed work stopped."  # pragma: no cover - both run until cancelled
        raise RuntimeError(msg)  # pragma: no cover


def _require_the_pi_screen(source: ActivitySource) -> None:
    """Only the Pi's touchscreen names the profile a brew is for (#32)."""
    if source.surface is not Surface.PI:
        raise NameTapOnlyOnThePiError


def _ready_gate(queue: BrewQueue | None) -> ReadyGate | None:
    """The queue's ready check. A queue whose brew action skips it can't brew for the hub."""
    if queue is None:
        return None
    check = queue.ready_check
    if not isinstance(check, ReadyGate):
        msg = "The hub's brew queue must run the hub's ready check (#28): use brew_queue()."
        raise TypeError(msg)
    return check


_RECIPE_SOURCES: dict[Surface, RecipeSource] = {
    Surface.PI: RecipeSource.BUTTON,
    Surface.IPHONE: RecipeSource.BUTTON,
    Surface.SCHEDULE: RecipeSource.BUTTON,
    Surface.GAHWAJI: RecipeSource.AI,
    Surface.ALEXA: RecipeSource.AI,
    Surface.MCP: RecipeSource.MCP,
    Surface.WIDGET: RecipeSource.MCP,
}


def _recipe_source(source: ActivitySource) -> RecipeSource:
    """Where a recipe came from, for the limits check: a person's buttons, an AI or MCP."""
    return _RECIPE_SOURCES[source.surface]


def _made_detail(made: MadeRecipe) -> str:
    """The log entry's detail for a recipe made in Finjan: its id and its name."""
    return f"#{made.id} {made.name}"


def _phone_detail(phone: Phone) -> str:
    return f"{'computer' if phone.ai else 'phone'} {phone.id}"


def _not_started(brew: BrewRecord) -> BrewNotStartedError:
    code = ErrorCode.DRIVER_ERROR if brew.failure is None else START_FAILURES.get(brew.failure)
    message = brew.message or "The brew failed before the machine started it."
    return BrewNotStartedError(
        code or ErrorCode.DRIVER_ERROR, message, brew.machine_reasons, brew.id
    )
