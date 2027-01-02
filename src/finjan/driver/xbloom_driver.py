"""The xBloom Studio driver: the one owner of the machine's Bluetooth link (NFR-05).

The machine takes one Bluetooth connection at a time, and Hakim's phone app
needs it too. So the driver opens the link only while something needs the
machine and lets it go afterwards, the way homebridge-xbloom does:

- :meth:`XBloomDriver.session` opens the link for a block of work and lets it
  go when the last block ends (after ``release_after_s``, default at once).
- :meth:`XBloomDriver.connect` holds the link open until :meth:`release`, for
  work that spans many calls, such as a brew. The link then stays for
  ``release_after_s`` more. :meth:`disconnect` lets it go at once.

On every new link the driver reads the firmware version, logs it and warns when
it isn't the tested one (NFR-07). When another device holds the link, connect
raises :class:`MachineHeldError` or :class:`MachineNotFoundError`, never a
silent failure.

Loading a recipe and starting it are separate steps (#11), each returning only
once the machine acknowledged it. A loaded recipe keeps the link open until it
is started, for up to ``loaded_hold_s``, and a running brew keeps it until the
brew ends, so its events are heard. Every command goes out once: a refusal or
a missing answer is reported, never re-sent (NFR-04). Each loaded recipe is
started once, and nothing is started while a brew runs (#116).

While a link is open the driver watches it, so a drop is reported as it happens
and not when someone next asks. During a brew, a link that stays up but carries
nothing for ``silent_after_s`` counts as dropped too (#117).
"""

import asyncio
import contextlib
import dataclasses
import logging
import time
from collections.abc import AsyncIterator, Callable, Mapping

from finjan.driver.brew_events import (
    LACK_OF_WATER,
    MACHINE_INFO,
    BrewTracker,
    says_brew_over,
    says_brewing,
)
from finjan.driver.events import EventHub
from finjan.driver.firmware import check_firmware
from finjan.driver.interface import (
    CommandRefusal,
    EventKind,
    LinkState,
    MachineEvent,
    MachineNoReplyError,
    MachineRefusedError,
    MachineState,
    MachineStatus,
    MachineUnavailableError,
    NothingLoadedError,
    RecipeData,
    WaterListener,
)
from finjan.driver.link import (
    BleLink,
    LinkFactory,
    LinkNoReplyError,
    LinkRefusedError,
    classify_connect_error,
)
from finjan.driver.recipe import BrewPlan, plan_recipe
from finjan.driver.refusals import refusals_for

log = logging.getLogger("finjan.driver")

LOAD_RECIPE = "load_recipe"
START = "start"
STOP = "stop"

CLOSE_TIMEOUT_S = 10.0
"""The longest a link is given to close: one that fell silent may never answer."""


class XBloomDriver:
    """:class:`~finjan.driver.interface.MachineDriver` for the real xBloom Studio.

    Args:
        link_factory: Makes a fresh Bluetooth link. Use
            :func:`finjan.driver.link.xbloom_link_factory` for the machine.
        release_after_s: How long an idle link stays open after the last
            session ends, so back-to-back calls don't reconnect each time.
            0 lets it go at once.
        firmware_timeout_s: How long to wait for the machine's status reply
            that carries the firmware version.
        command_timeout_s: How long each frame of a command waits for the
            machine's answer. 3 s is xbloom-py's wait for a brew step.
        loaded_hold_s: How long a loaded recipe keeps the link open waiting
            for ``start``. After that the link is let go; the machine may keep
            the recipe, but the driver no longer counts on it.
        watch_every_s: How often an open link is checked for a drop.
        silent_after_s: How long the machine may send nothing during a brew
            before the link counts as dropped. It reports its water count about
            every 200 ms; 15 s is xbloom-py's limit (``LINK_SILENT_S``).
        clock: Seconds, for brew timings. Tests pass a fake one.
    """

    def __init__(  # noqa: PLR0913 (one factory and keyword-only settings)
        self,
        link_factory: LinkFactory,
        *,
        release_after_s: float = 0.0,
        firmware_timeout_s: float = 3.0,
        command_timeout_s: float = 3.0,
        loaded_hold_s: float = 120.0,
        watch_every_s: float = 0.5,
        silent_after_s: float = 15.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._link_factory = link_factory
        self._release_after_s = release_after_s
        self._firmware_timeout_s = firmware_timeout_s
        self._lock = asyncio.Lock()
        self._link: BleLink | None = None
        self._users = 0
        self._held = False
        self._release_task: asyncio.Task[None] | None = None
        self._command_timeout_s = command_timeout_s
        self._loaded_hold_s = loaded_hold_s
        self._command_lock = asyncio.Lock()
        self._loaded: BrewPlan | None = None
        self._loaded_task: asyncio.Task[None] | None = None
        self._watch_every_s = watch_every_s
        self._silent_after_s = silent_after_s
        self._watch_task: asyncio.Task[None] | None = None
        self._last_heard = 0.0
        self._brew = BrewTracker(clock)
        self._events = EventHub()
        self._water_listener: WaterListener | None = None
        self._status = MachineStatus(link=LinkState.DISCONNECTED)

    # --- The interface ----------------------------------------------------

    async def connect(self) -> MachineStatus:
        if not self._needs_link:
            await self._recheck()
        await self._open()
        self._held = True
        return self.status()

    async def release(self) -> None:
        """Stop holding the link: it goes ``release_after_s`` after the last use."""
        self._held = False
        await self._release_if_idle()

    async def disconnect(self) -> None:
        """Let the link go now, unless a command or a brew is running on it.

        A recipe that was loaded and never started doesn't keep it: whoever
        asks for this wants the machine free.
        """
        self._held = False
        if self._users == 0 and not self._brew.active:
            self._drop_loaded()
            await self._close()

    def status(self) -> MachineStatus:
        link = self._link
        if link is not None and self._status.link is LinkState.CONNECTED and not link.is_connected:
            self._lost()
        status = self._status
        if status.link is LinkState.CONNECTED and self._brew.active:
            return dataclasses.replace(status, machine_state=MachineState.BUSY)
        return status

    async def load_recipe(self, recipe: RecipeData) -> None:
        plan = plan_recipe(recipe)  # a malformed recipe fails before the link opens
        async with self._command_lock, self.session():
            link = self._require_link()
            try:
                await link.send_recipe(plan, self._command_timeout_s)
            except LinkRefusedError as err:
                raise self._refused(LOAD_RECIPE, err, plan) from err
            except LinkNoReplyError as err:
                unanswered = self._unanswered(LOAD_RECIPE, err)
                if not (link.is_connected and self._status.water_low):
                    raise unanswered from err
                # The machine itself said the tank is low, and nothing was started, so
                # the water is what to fix first (#224).
                raise MachineRefusedError(
                    LOAD_RECIPE, CommandRefusal.NO_WATER, 0, water_needed_ml=plan.water_ml
                ) from err
            log.info("The xBloom Studio took the recipe %r; it waits for start", plan.name)
            self._hold_loaded(plan)

    async def start(self) -> None:
        # The loaded recipe is read under the lock, so each one is started once
        # and a second start finds nothing loaded (#116).
        async with self._command_lock:
            if self._loaded is None:
                raise NothingLoadedError()
            if self._brew.active:
                # The machine would refuse it, and following the new brew would
                # lose the running one. Nothing is sent, so there is no code.
                raise MachineRefusedError(START, CommandRefusal.MACHINE_BUSY, 0)
            async with self.session():
                await self._start_loaded()

    async def _start_loaded(self) -> None:
        plan = self._loaded
        if plan is None:  # it went with a link that had dropped
            raise NothingLoadedError()
        link = self._require_link()
        # Followed from before the start goes out, so a notification that
        # comes on the heels of the machine's answer is heard as this brew's.
        self._brew.begin(plan)
        self._heard()
        try:
            await link.send_start(self._command_timeout_s)
        except LinkRefusedError as err:
            self._brew.forget()
            raise self._refused(START, err, plan) from err
        except LinkNoReplyError as err:
            # Whether a brew started is unknown, so the recipe isn't kept
            # for another start: a second start could brew twice.
            self._brew.forget()
            self._drop_loaded()
            raise self._unanswered(START, err) from err
        self._drop_loaded()
        log.info("The xBloom Studio started the recipe %r", plan.name)

    async def stop(self) -> None:
        async with self._command_lock, self.session():
            link = self._require_link()
            try:
                await link.send_stop(self._command_timeout_s)
            except LinkRefusedError as err:
                raise self._refused(STOP, err, None) from err
            except LinkNoReplyError as err:
                raise self._unanswered(STOP, err) from err
            log.info("The xBloom Studio took the stop")
            for event in self._brew.stopped():
                self._events.emit(event)

    def events(self) -> AsyncIterator[MachineEvent]:
        return self._events.subscribe()

    def hear_water(self, listener: WaterListener) -> None:
        self._water_listener = listener

    # --- Connect only when needed -----------------------------------------

    @contextlib.asynccontextmanager
    async def session(self) -> AsyncIterator[MachineStatus]:
        """Hold the link open for the block, then let it go if nothing else needs it."""
        self._users += 1
        try:
            await self._open()
            yield self.status()
        finally:
            self._users -= 1
            await self._release_if_idle()

    @property
    def _needs_link(self) -> bool:
        """Something still needs the link: a caller, a recipe waiting, or a brew."""
        return self._users > 0 or self._held or self._loaded is not None or self._brew.active

    async def _release_if_idle(self) -> None:
        if self._needs_link:
            return
        if self._release_after_s <= 0:
            await self._close()
            return
        self._cancel_release()
        self._release_task = asyncio.create_task(self._release_later())

    async def _release_later(self) -> None:
        await asyncio.sleep(self._release_after_s)
        self._release_task = None
        await self._close(only_if_idle=True)

    def _cancel_release(self) -> None:
        task = self._release_task
        self._release_task = None
        if task is not None and not task.done() and task is not asyncio.current_task():
            task.cancel()

    # --- The link ---------------------------------------------------------

    async def _recheck(self) -> None:
        """Read the machine again over a link that stayed open with nothing using it.

        Its water and screen may have changed since, and a link can look open
        after the machine stopped answering. One that doesn't answer is let go,
        so a fresh one opens before any command is sent.
        """
        self._cancel_release()
        async with self._lock:
            link = self._link
            if link is None or not link.is_connected:
                return
            info = await self._read_info(link)
            if self._link is not link:
                return  # it dropped meanwhile, which is already reported
            if info is not None:
                self._set_status(_status_from(info))
                self._tell_water()
                return
            log.warning("The xBloom Studio didn't answer on the open link; connecting again")
            self._link = None
            await self._close_quietly(link)
            self._set_status(self._status.without_link(LinkState.DISCONNECTED))
            self._events.emit(MachineEvent(EventKind.DISCONNECTED))

    async def _open(self) -> None:
        self._cancel_release()
        async with self._lock:
            if self._link is not None and self._link.is_connected:
                return
            if self._link is not None:
                dropped = self._link
                self._lost()  # first, so nothing else reports the same drop
                await self._close_quietly(dropped)
            self._set_status(self._status.without_link(LinkState.CONNECTING))
            link = self._link_factory(self._on_notification)
            try:
                await link.open()
            except Exception as err:  # every Bluetooth failure is reported, none is silent
                await self._close_quietly(link)
                failure = classify_connect_error(err)
                self._fail(failure, err)
                raise failure from err
            self._link = link
            info = await self._read_info(link)
            self._set_status(_status_from(info))
            self._tell_water()
            firmware = self._status.firmware_version
            self._heard()
            if self._watch_task is not None:
                self._watch_task.cancel()
            self._watch_task = asyncio.create_task(self._watch(link))
            log.info("Connected to the xBloom Studio")
            self._events.emit(MachineEvent(EventKind.CONNECTED))
            self._events.emit(
                MachineEvent(
                    EventKind.FIRMWARE,
                    {"version": firmware, "tested": self._status.firmware_tested},
                )
            )

    async def _read_info(self, link: BleLink) -> Mapping[str, object] | None:
        try:
            return await link.read_machine_info(self._firmware_timeout_s)
        except Exception as err:  # a failed read is logged; the link stays usable
            log.warning("Reading the machine's status reply failed: %s", err)
            return None

    async def _close(self, *, only_if_idle: bool = False) -> None:
        self._cancel_release()
        async with self._lock:
            if only_if_idle and self._needs_link:
                return  # someone started using the link while this waited
            link = self._link
            self._link = None
            if link is None:
                return
            await self._close_quietly(link)
            self._set_status(self._status.without_link(LinkState.DISCONNECTED))
            log.info("Let go of the xBloom Studio's Bluetooth link")
            self._events.emit(MachineEvent(EventKind.DISCONNECTED))

    @staticmethod
    async def _close_quietly(link: BleLink) -> None:
        try:
            async with asyncio.timeout(CLOSE_TIMEOUT_S):
                await link.close()
        except Exception as err:  # the link is given up either way
            log.debug("Closing the Bluetooth link failed: %r", err)

    def _heard(self) -> None:
        self._last_heard = asyncio.get_running_loop().time()

    @property
    def _silent(self) -> bool:
        """A brew is running, but the machine has sent nothing for too long."""
        if not self._brew.active and self._status.machine_state is not MachineState.BUSY:
            return False
        return asyncio.get_running_loop().time() - self._last_heard > self._silent_after_s

    async def _watch(self, link: BleLink) -> None:
        """Report ``link`` as lost when it drops or falls silent, while it is the open one."""
        while self._link is link:
            self.status()  # reports a drop
            if self._link is link and self._silent:
                async with self._lock:
                    if self._link is not link:
                        return
                    log.warning("The xBloom Studio sent nothing for %g s", self._silent_after_s)
                    self._lost()
                    # Let go of it, or the machine can't be reached on a new link.
                    await self._close_quietly(link)
                return
            await asyncio.sleep(self._watch_every_s)

    def _lost(self) -> None:
        self._link = None
        # Nothing more can be heard on the link, so neither the waiting recipe
        # nor the brew is followed any further.
        self._drop_loaded()
        self._brew.forget()
        self._set_status(
            self._status.without_link(
                LinkState.DISCONNECTED, "The Bluetooth link to the xBloom Studio dropped."
            )
        )
        log.warning("The Bluetooth link to the xBloom Studio dropped")
        self._events.emit(MachineEvent(EventKind.LINK_LOST))

    def _fail(self, failure: MachineUnavailableError, err: BaseException) -> None:
        self._set_status(self._status.without_link(failure.state, str(failure)))
        log.warning("Connecting to the xBloom Studio failed (%s): %r", failure.state, err)
        self._events.emit(
            MachineEvent(
                EventKind.CONNECT_FAILED,
                {"state": failure.state.value, "message": str(failure)},
            )
        )

    def _set_status(self, status: MachineStatus) -> None:
        self._status = status

    # --- Commands -----------------------------------------------------------

    def _require_link(self) -> BleLink:
        link = self._link
        if link is None:  # the session opened it; only a drop since can clear it
            raise MachineUnavailableError("The Bluetooth link to the xBloom Studio dropped.")
        return link

    def _refused(
        self, command: str, err: LinkRefusedError, plan: BrewPlan | None
    ) -> MachineRefusedError:
        reasons = refusals_for(err.code) or (CommandRefusal.MACHINE_BUSY,)
        if err.unexplained:
            low = plan is not None and self._status.water_low
            reasons = (CommandRefusal.NO_WATER if low else CommandRefusal.COMMAND_ERROR,)
        water = plan.water_ml if plan is not None and CommandRefusal.NO_WATER in reasons else None
        if CommandRefusal.NO_WATER in reasons:
            self._set_water_low(low=True)
        log.warning(
            "The xBloom Studio refused %s at %r: %s (0x%06X)",
            command,
            err.step,
            ", ".join(reasons),
            err.code,
        )
        return MachineRefusedError(
            command, reasons[0], err.code, reasons=reasons, water_needed_ml=water
        )

    @staticmethod
    def _unanswered(command: str, err: LinkNoReplyError) -> MachineNoReplyError:
        log.warning("The xBloom Studio didn't answer %s at %r; not re-sent", command, err.step)
        return MachineNoReplyError(command, err.step)

    def _hold_loaded(self, plan: BrewPlan) -> None:
        self._drop_loaded()
        self._loaded = plan
        self._loaded_task = asyncio.create_task(self._let_loaded_go())

    async def _let_loaded_go(self) -> None:
        await asyncio.sleep(self._loaded_hold_s)
        self._loaded_task = None
        if self._loaded is not None:
            log.info("No start came for the loaded recipe; letting the link go")
            self._loaded = None
            await self._release_if_idle()

    def _drop_loaded(self) -> None:
        self._loaded = None
        task = self._loaded_task
        self._loaded_task = None
        if task is not None and not task.done() and task is not asyncio.current_task():
            task.cancel()

    # --- What the machine says -------------------------------------------

    def _set_water_low(self, *, low: bool) -> None:
        if self._status.link is LinkState.CONNECTED:
            self._set_status(dataclasses.replace(self._status, water_low=low))

    def _tell_water(self) -> None:
        """Pass on what the switch itself just read. A refusal over water is the brew's to note."""
        low = self._status.water_low
        if self._water_listener is not None and low is not None:
            self._water_listener(low)

    async def _on_notification(self, decoded: Mapping[str, object]) -> None:
        self._heard()
        self._events.emit(MachineEvent(EventKind.MACHINE_NOTICE, dict(decoded)))
        if self._status.machine_state is MachineState.BUSY and says_brew_over(decoded):
            self._set_status(dataclasses.replace(self._status, machine_state=None))
        cmd = decoded.get("cmd")
        water = decoded.get("water_enough")
        if cmd in (LACK_OF_WATER, MACHINE_INFO) and water in (0, 1):
            low = water == 0
            changed = self._status.water_low is not low
            self._set_water_low(low=low)
            self._tell_water()
            if cmd == LACK_OF_WATER and changed:
                self._events.emit(MachineEvent(EventKind.WATER_LEVEL, {"low": low}))
        was_brewing = self._brew.active
        for event in self._brew.feed(decoded):
            self._events.emit(event)
        if was_brewing and not self._brew.active:
            await self._release_if_idle()


def _status_from(info: Mapping[str, object] | None) -> MachineStatus:
    """The status of an open link, from the machine's status reply."""
    firmware = _firmware_of(info)
    water = info.get("water_enough") if info is not None else None
    return MachineStatus(
        link=LinkState.CONNECTED,
        firmware_version=firmware,
        firmware_tested=check_firmware(firmware),
        machine_state=MachineState.BUSY if info is not None and says_brewing(info) else None,
        water_low=water == 0 if water in (0, 1) else None,
    )


def _firmware_of(info: Mapping[str, object] | None) -> str | None:
    version = info.get("fw_version") if info is not None else None
    return version if isinstance(version, str) else None
