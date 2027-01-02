"""Brew a synced recipe (FR-01): the one brew action every surface calls.

The steps, in order, each run once:

1. Read the recipe's local copy and run the limits check on it again (NFR-01,
   NFR-14). A recipe that fails is never sent.
2. The ready check (FR-03): a person says beans, filter, water and cup are in
   place, or skips the check for this one brew. The hub's
   :class:`~finjan.core.ready.ReadyGate` plugs in here through
   ``Brewer(ready_check=...)`` (#28, decision 0024).
3. Open the link and check the machine is on its home (standby) screen
   (NFR-22). Where the driver can't see the screen, the machine's own refusal
   of the recipe says so, and gets the same message. Then the low-water
   warning (NFR-23, #39): while the tank reads low, a recipe that needs more
   water than is left doesn't go on unless the person said to brew it anyway.
4. Load the recipe, then start it, as two separate steps (decision 0011).
   The whole-bean check (NFR-21) arms between them, for a recipe that grinds.
   Once the machine has started, the recipe's dose is taken from the bag of
   beans in use (#51).
5. Follow the brew's events until it finishes, stops or fails. If water starts
   before the grinder has run, send the machine one stop.

Every request is written to history first and updated at each step, so a brew
that never reached the machine is in history too, with its reason.

When the machine reports a problem, the brew stops there and the problem is
reported. Nothing is ever retried (NFR-04): each driver command is called at
most once per brew.

Nothing here needs the internet (NFR-06): the recipe comes from the Pi's own
copy and the machine is reached over Bluetooth.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, NoReturn

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from finjan.core import blind_test
from finjan.core.beans import take_dose
from finjan.core.brewing.history import (
    BrewFailure,
    BrewRecord,
    BrewStatus,
    StopReason,
    add_brew,
    get_brew,
    update_brew,
)
from finjan.core.brewing.water import low_water_warning, warns_on_low_water
from finjan.core.brewing.whole_beans import WHOLE_BEANS_STOPPED, WholeBeanCheck
from finjan.core.errors import CoreError, ErrorCode
from finjan.core.guest.menu import brewing_profile_for
from finjan.core.recipes import (
    CheckedRecipe,
    OneTimeChange,
    RecipeRefusedError,
    RecipeSource,
    check_before_send,
)
from finjan.core.rinse import RINSES, is_rinse
from finjan.core.storage import BrewRow
from finjan.core.sync.local import (
    DEFAULT_PROFILE,
    LocalRecipeNotFoundError,
    RecipeNotBrewableError,
    get_local_recipe,
    recipe_for_brewing,
    recipe_to_json,
)
from finjan.core.tank import note_switch
from finjan.core.waters import note_water
from finjan.driver.interface import (
    BrewErrorReason,
    CommandRefusal,
    DriverError,
    EventKind,
    MachineDriver,
    MachineEvent,
    MachineHeldError,
    MachineNoReplyError,
    MachineRefusedError,
    MachineState,
    MachineUnavailableError,
    RecipeFormatError,
    RecipeNotSupportedError,
    refusal_message,
)

log = logging.getLogger(__name__)

GO_TO_HOME_SCREEN = (
    "The xBloom Studio isn't on its home screen. Go back to the home screen on the "
    "machine, then try again."
)
"""What the person sees when the machine is off its standby screen (NFR-22)."""

NO_RETRY = "Finjan won't try again by itself. Check the machine before you brew again."

STOPPED_BY_PERSON = "The brew was stopped from Finjan, as asked."
"""What history keeps for a brew its person stopped on the Pi or their iPhone (#36)."""


class BrewNotRunningError(CoreError):
    """The brew isn't the one running on the machine now, so it can't be stopped (#36)."""

    code = ErrorCode.BREW_NOT_RUNNING

    def __init__(self, brew_id: int) -> None:
        self.brew_id = brew_id
        super().__init__("This brew isn't running now, so there is nothing to stop.")


class BrewNotStoppedError(CoreError):
    """The machine didn't take a stop a person asked for (#36, NFR-04)."""

    code = ErrorCode.BREW_NOT_STOPPED

    def __init__(self, brew_id: int, detail: str) -> None:
        self.brew_id = brew_id
        super().__init__(
            "Finjan sent the stop, but the machine didn't take it. Stop the brew at the "
            "machine now.",
            (detail,) if detail else (),
        )


"""Added to every machine problem during a brew (NFR-04)."""

_BREW_FAULTS: dict[BrewErrorReason, str] = {
    BrewErrorReason.NO_WATER: "The xBloom Studio ran out of water and ended the brew.",
    BrewErrorReason.NO_BEANS: "The xBloom Studio found no beans and ended the brew.",
    BrewErrorReason.DOSE_WATER_ERROR: (
        "The xBloom Studio ended the brew with a water dosing fault."
    ),
    BrewErrorReason.GEAR_POSITION_ERROR: (
        "The xBloom Studio ended the brew with a grinder gear fault."
    ),
}

_BREW_ENDS = frozenset(
    {EventKind.BREW_FINISHED, EventKind.BREW_STOPPED, EventKind.BREW_ERROR, EventKind.LINK_LOST}
)


@dataclass(frozen=True)
class BrewRequest:
    """A brew that passed the limits check, as the ready check sees it."""

    brew_id: int
    profile: str
    account_recipe_id: str
    recipe: CheckedRecipe
    request_id: int | None = None
    """The queue's id for the brew request, when the queue asked for this brew."""


class NotReadyError(Exception):
    """Raised by a ready check to stop a brew. Its message is shown to the person."""


@dataclass(frozen=True)
class ReadyResult:
    """What a passed ready check tells the rest of the brew."""

    brew_on_low_water: bool = False
    """The person said to brew this one even if the tank reads low (NFR-23, #39)."""


ReadyCheck = Callable[[BrewRequest], Awaitable[ReadyResult | None]]
"""Runs after the limits check and before anything reaches the machine.

It returns to let the brew go on, or raises :class:`NotReadyError`. The
stage 2 ready check (#28) plugs in here. ``None`` is the same as a plain
:class:`ReadyResult`: no go-ahead for a low tank.
"""


async def no_ready_check(_request: BrewRequest) -> None:
    """Stage 1 has no ready check (FR-03 is stage 2), so every brew goes on."""


def _now() -> datetime:
    return datetime.now(UTC)


class _BrewEndedError(Exception):
    """A step of the brew failed and was recorded; the brew goes no further."""

    def __init__(self, record: BrewRecord) -> None:
        self.record = record
        super().__init__(record.message or record.status)


class BrewRun:
    """One brew that was asked for.

    Attributes:
        started: The result of asking: ``STARTED`` once the machine acknowledged
            the start, or ``FAILED`` with the reason.
    """

    def __init__(self, started: BrewRecord, ended: "asyncio.Task[BrewRecord] | None") -> None:
        self.started = started
        self._ended = ended

    @property
    def brew_id(self) -> int:
        return self.started.id

    async def ended(self) -> BrewRecord:
        """Wait for the brew to end and return how it ended, as saved in history."""
        if self._ended is None:
            return self.started
        return await asyncio.shield(self._ended)


class Brewer:
    """Brews synced recipes on one machine and saves each result to history.

    Args:
        engine: The local database, migrated.
        driver: The machine driver: the real xBloom Studio or the simulator.
        ready_check: Runs before the machine is touched. None in stage 1.
        clock: The time now, in UTC. Tests pass a fixed one.
    """

    def __init__(
        self,
        engine: Engine,
        driver: MachineDriver,
        *,
        ready_check: ReadyCheck = no_ready_check,
        clock: Callable[[], datetime] = _now,
    ) -> None:
        self._engine = engine
        self._driver = driver
        self._ready_check = ready_check
        self._clock = clock
        driver.hear_water(self._note_switch)
        self._following: set[asyncio.Task[BrewRecord]] = set()
        self._starting = asyncio.Lock()
        """Held from the machine's checks to its start, so no other brew's recipe
        can be loaded in between (#116)."""

    @property
    def ready_check(self) -> ReadyCheck:
        """The ready check this brew action runs before the machine is touched."""
        return self._ready_check

    async def brew(
        self,
        account_recipe_id: str,
        profile: str = DEFAULT_PROFILE,
        *,
        request_id: int | None = None,
        change: OneTimeChange | None = None,
    ) -> BrewRun:
        """Brew the local copy of a synced recipe.

        ``request_id`` is the queue's id for the request, passed on to the
        ready check so it can find that request's answer (#28). ``change`` is another
        dose and ratio for this one cup (#171): the scaled copy goes through the same
        limits check, and the saved recipe isn't touched.

        Returns once the machine has started the brew, or as soon as a step
        fails. It never raises for a problem with the recipe or the machine:
        the run's ``started`` record carries the failure and its message, as
        saved in history. ``await run.ended()`` gives how the brew ended.
        """
        record = add_brew(
            self._engine,
            profile,
            account_recipe_id,
            self._clock(),
            one_time=change is not None and change.recipe is None,
        )
        try:
            checked = self._checked_recipe(record, change)
            ready = await self._run_ready_check(record, checked, request_id)
            async with self._starting:
                stream, check = await self._start(record, checked, ready)
        except _BrewEndedError as ended:
            return BrewRun(ended.record, None)
        started = get_brew(self._engine, record.id)
        task = asyncio.get_running_loop().create_task(self._follow(record.id, stream, check))
        self._following.add(task)
        task.add_done_callback(self._following.discard)
        return BrewRun(started, task)

    async def stop(self, brew_id: int) -> None:
        """Send the machine one stop for a running brew a person asked to stop (#36, FR-04).

        The reason is saved before the stop goes out, so the machine's stopped
        event ends the brew as stopped by a person. Nothing is retried
        (NFR-04): when the machine doesn't take the stop, the reason is taken
        back, the brew goes on as the machine runs it, and
        :class:`BrewNotStoppedError` says to stop it at the machine.

        Raises:
            BrewNotRunningError: The brew isn't running now.
            BrewNotStoppedError: The machine didn't take the stop.
        """
        record = get_brew(self._engine, brew_id)
        if record.status is not BrewStatus.STARTED:
            raise BrewNotRunningError(brew_id)
        if record.stop_reason is not None:
            # Finjan is already stopping it (the whole-bean check, or a tap a moment ago).
            return
        log.info("Brew %s: stopping it for the person who asked for it", brew_id)
        update_brew(self._engine, brew_id, stop_reason=StopReason.PERSON)
        try:
            await self._driver.stop()
        except Exception as err:
            # A DriverError, or a raw Bluetooth error while the link drops: the
            # stop may never have reached the machine. Never retried (NFR-04).
            log.warning("Brew %s: the machine didn't take the stop: %s", brew_id, err)
            update_brew(self._engine, brew_id, stop_reason=None)
            detail = str(err) if isinstance(err, DriverError) else type(err).__name__
            raise BrewNotStoppedError(brew_id, detail) from err

    # --- The steps --------------------------------------------------------

    def _checked_recipe(self, record: BrewRecord, change: OneTimeChange | None) -> CheckedRecipe:
        if blind_test.is_blind(record.account_recipe_id):
            return self._blind_cup(record)
        if is_rinse(record.account_recipe_id):
            return self._rinse(record)
        # A guest brews the owner's copy of a recipe on the guest menu (#38).
        owner = brewing_profile_for(self._engine, record.profile, record.account_recipe_id)
        try:
            local = get_local_recipe(self._engine, record.account_recipe_id, owner)
        except LocalRecipeNotFoundError:
            self._fail(
                record,
                BrewFailure.NO_LOCAL_COPY,
                "Finjan has no copy of that recipe. Sync your recipes, then try again.",
            )
        update_brew(self._engine, record.id, recipe_name=local.name)
        try:
            return recipe_for_brewing(self._engine, record.account_recipe_id, owner, change)
        except RecipeNotBrewableError as err:
            self._fail(
                record,
                BrewFailure.NOT_BREWABLE,
                f"{local.name} can't be brewed: {err.reason}. Change it in the xBloom app "
                "and sync again.",
            )
        except RecipeRefusedError as err:
            reasons = "; ".join(str(violation) for violation in err.violations)
            self._fail(
                record,
                BrewFailure.LIMITS,
                f"{local.name} is outside the machine's limits, so it wasn't sent: {reasons}.",
            )

    def _rinse(self, record: BrewRecord) -> CheckedRecipe:
        """A filter rinse (#160): Finjan's own water-only recipe, checked like any other."""
        recipe = RINSES[record.account_recipe_id]
        update_brew(self._engine, record.id, recipe_name=recipe.name)
        return check_before_send(recipe, RecipeSource.BUTTON)

    def _blind_cup(self, record: BrewRecord) -> CheckedRecipe:
        """A blind taste test's hidden cup (#102). No message says anything about its recipe."""
        recipe = blind_test.recipe_behind(self._engine, record.profile, record.account_recipe_id)
        if recipe is None:
            self._fail(record, BrewFailure.NO_LOCAL_COPY, "This blind taste test is over.")
        update_brew(self._engine, record.id, recipe_name=recipe.name)
        try:
            return check_before_send(recipe, RecipeSource.SYNC)
        except RecipeRefusedError:
            self._fail(
                record,
                BrewFailure.LIMITS,
                f"{recipe.name} is outside the machine's limits, so it wasn't sent.",
            )

    async def _run_ready_check(
        self, record: BrewRecord, checked: CheckedRecipe, request_id: int | None
    ) -> ReadyResult:
        request = BrewRequest(
            record.id, record.profile, record.account_recipe_id, checked, request_id
        )
        try:
            result = await self._ready_check(request)
        except NotReadyError as err:
            self._fail(record, BrewFailure.NOT_READY, str(err))
        return result or ReadyResult()

    async def _start(
        self, record: BrewRecord, checked: CheckedRecipe, ready: ReadyResult
    ) -> tuple[AsyncIterator[MachineEvent], WholeBeanCheck]:
        """Open the link, check the screen and the water, load, start.

        Returns the brew's event stream and its whole-bean check, armed before
        the start, so the first event of the brew is already checked.
        """
        driver = self._driver
        # A machine already known to be brewing isn't touched: the hub may be
        # holding the link until a brew from before a restart ends (#117).
        self._check_screen(record, driver.status().machine_state)
        try:
            status = await driver.connect()
        except MachineHeldError as err:
            self._fail(record, BrewFailure.MACHINE_HELD, str(err))
        except MachineUnavailableError as err:
            self._fail(record, BrewFailure.MACHINE_UNAVAILABLE, str(err))
        stream = driver.events()
        try:
            update_brew(self._engine, record.id, firmware_version=status.firmware_version)
            self._check_screen(record, status.machine_state)
            self._check_water(record, checked, status.water_low, ready)
            sent = recipe_to_json(checked.recipe)
            if not blind_test.is_blind(record.account_recipe_id):  # kept out until the reveal
                update_brew(self._engine, record.id, recipe=sent)
            await self._command(record, driver.load_recipe(sent))
            check = WholeBeanCheck(checked.recipe)
            await self._command(record, driver.start())
        except BaseException:
            await _close(stream)
            await driver.release()
            raise
        update_brew(self._engine, record.id, status=BrewStatus.STARTED, started_at=self._clock())
        if not is_rinse(record.account_recipe_id):  # it uses no beans, and is no cup
            self._take_beans(record, checked)
            self._note_water(record)
        # The driver keeps the link while the brew runs, so its events are heard.
        await driver.release()
        log.info("Brew %s of %r started", record.id, checked.recipe.name)
        return stream, check

    def _take_beans(self, record: BrewRecord, checked: CheckedRecipe) -> None:
        """Take the started brew's dose from the bag in use (#51, decision 0043).

        The grinder runs once the machine has started, so the beans are used
        whatever happens next. Counting beans never stops a brew: a problem
        here is logged, and the brew goes on.
        """
        try:
            take_dose(self._engine, record.id, checked.recipe, clock=self._clock)
        except Exception:
            log.exception("Brew %s started, but its beans couldn't be counted", record.id)

    def _note_water(self, record: BrewRecord) -> None:
        """Note the started brew with the water in use (#54). It never stops a brew either."""
        try:
            note_water(self._engine, record.id)
        except Exception:
            log.exception("Brew %s started, but its water couldn't be noted", record.id)

    def _note_switch(self, low: bool) -> None:
        """Keep the low-water switch's reading for the water estimate (#252). It never
        stops a brew."""
        try:
            note_switch(self._engine, low, clock=self._clock)
        except Exception:
            log.exception("The low-water switch's reading couldn't be saved")

    def _check_screen(self, record: BrewRecord, state: MachineState | None) -> None:
        if state is MachineState.NOT_ON_STANDBY:
            self._fail(record, BrewFailure.NOT_ON_STANDBY, GO_TO_HOME_SCREEN)
        if state is MachineState.BUSY:
            self._fail(
                record,
                BrewFailure.MACHINE_BUSY,
                refusal_message((CommandRefusal.MACHINE_BUSY,)),
            )
        # STANDBY goes on. None means the driver can't see the screen; the
        # machine refuses the recipe if it is off standby, and that refusal
        # gets the same message.

    def _check_water(
        self,
        record: BrewRecord,
        checked: CheckedRecipe,
        water_low: bool | None,
        ready: ReadyResult,
    ) -> None:
        """Warn before a brew that needs more water than a low tank has left (NFR-23).

        The reading is the one the machine gave on this connect. The brew goes
        on when the person already said to brew it anyway.
        """
        recipe = checked.recipe
        if blind_test.is_blind(record.account_recipe_id):
            # Both cups warn alike, or the warning would tell them apart.
            with Session(self._engine) as session:
                recipe = blind_test.most_water(session, record.account_recipe_id)
        rinsed = self._rinsed_ml(record)
        if not warns_on_low_water(recipe, water_low, rinsed):
            return
        needed = recipe.water_ml + rinsed
        if ready.brew_on_low_water:
            log.info(
                "Brew %s needs %s ml and the tank reads low; the person said to brew it anyway",
                record.id,
                needed,
            )
            return
        self._fail(
            record,
            BrewFailure.LOW_WATER_WARNING,
            low_water_warning(needed),
            water_needed_ml=needed,
        )

    def _rinsed_ml(self, record: BrewRecord) -> float:
        """The water a filter rinse took just before this brew (#160), or 0."""
        before = (
            select(BrewRow.account_recipe_id)
            .where(BrewRow.id < record.id, BrewRow.started_at.is_not(None))
            .order_by(BrewRow.id.desc())
            .limit(1)
        )
        with Session(self._engine) as session:
            rinse = RINSES.get(session.scalar(before) or "")
        return 0 if rinse is None else rinse.water_ml

    async def _command(self, record: BrewRecord, command: Awaitable[None]) -> None:
        """Run one driver command, once. Any problem ends the brew (NFR-04)."""
        try:
            await command
        except MachineRefusedError as err:
            self._refused(record, err)
        except MachineNoReplyError as err:
            self._fail(record, BrewFailure.NO_REPLY, str(err))
        except (RecipeFormatError, RecipeNotSupportedError) as err:
            self._fail(record, BrewFailure.RECIPE_NOT_SUPPORTED, str(err))
        except MachineHeldError as err:
            self._fail(record, BrewFailure.MACHINE_HELD, str(err))
        except MachineUnavailableError as err:
            self._fail(record, BrewFailure.MACHINE_UNAVAILABLE, str(err))
        except DriverError as err:
            self._fail(record, BrewFailure.DRIVER_ERROR, f"{err} {NO_RETRY}")

    def _refused(self, record: BrewRecord, err: MachineRefusedError) -> None:
        reasons = tuple(dict.fromkeys(err.reasons))
        needed = None if blind_test.is_blind(record.account_recipe_id) else err.water_needed_ml
        parts = [
            GO_TO_HOME_SCREEN
            if reason is CommandRefusal.NOT_ON_HOME_SCREEN
            else refusal_message((reason,), needed)
            for reason in reasons
        ]
        if CommandRefusal.NOT_ON_HOME_SCREEN in reasons:
            failure = BrewFailure.NOT_ON_STANDBY
        elif CommandRefusal.NO_WATER in reasons:
            failure = BrewFailure.LOW_WATER
            self._note_switch(True)  # the machine itself says it is short, so the next fill counts
        elif CommandRefusal.MACHINE_BUSY in reasons:
            failure = BrewFailure.MACHINE_BUSY
        else:
            failure = BrewFailure.MACHINE_REFUSED
        self._fail(
            record,
            failure,
            " ".join(parts),
            machine_reasons=[reason.value for reason in reasons],
            water_needed_ml=needed,
        )

    # --- Following the brew -----------------------------------------------

    async def _follow(
        self, brew_id: int, stream: AsyncIterator[MachineEvent], check: WholeBeanCheck
    ) -> BrewRecord:
        """Save how the brew ends.

        The only thing it ever sends the machine is the one stop of the
        whole-bean check.
        """
        poured: float | None = None
        try:
            async for event in stream:
                if event.kind is EventKind.WATER:
                    poured = _float(event.detail.get("ml"))
                if check.tripped_by(event):
                    failed = await self._stop_on_whole_beans(brew_id)
                    if failed is not None:
                        return failed
                    continue
                if event.kind in _BREW_ENDS:
                    return self._ended(brew_id, event, poured)
        finally:
            await _close(stream)
        return get_brew(self._engine, brew_id)  # pragma: no cover - the stream never ends

    async def _stop_on_whole_beans(self, brew_id: int) -> BrewRecord | None:
        """Water started before the grinder ran: stop the brew, once (NFR-21, NFR-04).

        The reason is saved before the stop goes out. Returns None when the
        machine took the stop, so its stopped event ends the brew; otherwise
        the brew is saved as failed, with the message to stop it at the machine.
        """
        log.warning("Brew %s: water started before the grinder ran; stopping it", brew_id)
        update_brew(self._engine, brew_id, stop_reason=StopReason.WHOLE_BEANS)
        try:
            await self._driver.stop()
        except DriverError as err:
            log.warning("Brew %s: the machine didn't take the stop: %s", brew_id, err)
            return update_brew(
                self._engine,
                brew_id,
                status=BrewStatus.FAILED,
                failure=BrewFailure.STOP_FAILED,
                message=(
                    "Water started before the grinder had run, so it was pouring onto "
                    f"whole beans, and Finjan couldn't stop the brew: {err} Stop it at the "
                    f"machine now. {NO_RETRY}"
                ),
                ended_at=self._clock(),
            )
        except Exception as err:
            # Anything else, such as a raw Bluetooth error while the link drops:
            # the stop may never have reached the machine, so fail safe. Never
            # retried (NFR-04).
            log.exception("Brew %s: stopping the machine failed unexpectedly", brew_id)
            return update_brew(
                self._engine,
                brew_id,
                status=BrewStatus.FAILED,
                failure=BrewFailure.STOP_FAILED,
                message=(
                    "Water started before the grinder had run, so it was pouring onto "
                    "whole beans, and Finjan couldn't stop the brew "
                    f"({type(err).__name__}). Stop it at the machine now. {NO_RETRY}"
                ),
                ended_at=self._clock(),
            )
        return None

    def _ended(self, brew_id: int, event: MachineEvent, poured: float | None) -> BrewRecord:
        """Save the end. ``poured`` is the water the machine said it had poured by then, kept
        for a brew that ended early. After a dropped link it may pour on, so it isn't kept."""
        detail = event.detail
        ended_at = self._clock()
        if event.kind is EventKind.BREW_FINISHED:
            log.info("Brew %s finished", brew_id)
            return update_brew(
                self._engine,
                brew_id,
                status=BrewStatus.FINISHED,
                grams=_float(detail.get("grams")),
                seconds=_float(detail.get("seconds")),
                ended_at=ended_at,
            )
        if event.kind is EventKind.BREW_STOPPED:
            at_machine = detail.get("by") == "machine"
            whole_beans = (
                not at_machine
                and get_brew(self._engine, brew_id).stop_reason is StopReason.WHOLE_BEANS
            )
            by_person = (
                not at_machine and get_brew(self._engine, brew_id).stop_reason is StopReason.PERSON
            )
            if whole_beans:
                message = WHOLE_BEANS_STOPPED
            elif by_person:
                message = STOPPED_BY_PERSON
            elif at_machine:
                message = "The brew was stopped at the machine."
            else:
                message = "Finjan stopped the brew."
            log.info("Brew %s stopped (%s)", brew_id, detail.get("by"))
            return update_brew(
                self._engine,
                brew_id,
                status=BrewStatus.STOPPED,
                message=message,
                poured_ml=poured,
                ended_at=ended_at,
            )
        if event.kind is EventKind.BREW_ERROR:
            reason = detail.get("reason")
            text = _fault_message(reason)
            log.warning("Brew %s ended with a machine fault: %s", brew_id, reason)
            return update_brew(
                self._engine,
                brew_id,
                status=BrewStatus.FAILED,
                failure=BrewFailure.MACHINE_ERROR,
                message=f"{text} {NO_RETRY}",
                machine_reasons=[str(reason)] if reason is not None else None,
                poured_ml=poured,
                ended_at=ended_at,
            )
        log.warning("The link dropped during brew %s", brew_id)
        return update_brew(
            self._engine,
            brew_id,
            status=BrewStatus.FAILED,
            failure=BrewFailure.LINK_LOST,
            message=(
                "The link to the xBloom Studio dropped during the brew, so Finjan can't tell "
                f"how it ended. {NO_RETRY}"
            ),
            ended_at=ended_at,
        )

    # --- Recording a failure ----------------------------------------------

    def _fail(
        self,
        record: BrewRecord,
        failure: BrewFailure,
        message: str,
        **extra: Any,  # noqa: ANN401 - more brew columns
    ) -> NoReturn:
        log.warning("Brew %s failed (%s): %s", record.id, failure, message)
        saved = update_brew(
            self._engine,
            record.id,
            status=BrewStatus.FAILED,
            failure=failure,
            message=message,
            ended_at=self._clock(),
            **extra,
        )
        raise _BrewEndedError(saved)


async def _close(stream: AsyncIterator[MachineEvent]) -> None:
    close = getattr(stream, "aclose", None)
    if close is not None:
        await close()


def _fault_message(reason: object) -> str:
    if isinstance(reason, str) and reason in BrewErrorReason:
        return _BREW_FAULTS[BrewErrorReason(reason)]
    return "The xBloom Studio ended the brew with a fault."


def _float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)
