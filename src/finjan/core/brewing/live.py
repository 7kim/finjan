"""The live status of the running brew (FR-04), for the Pi and the iPhones.

:class:`LiveBrew` follows the brew that is running: the current pour, the
weight and the time left, as the machine reports them through the driver's
events. Every surface reads the same status, and can watch it change.

Three rules keep the numbers honest:

- **Only what the machine reported.** A number is shown only once the machine
  has reported it. Time left from the real machine is worked out by the driver
  from the water poured and the recipe, and says so (``seconds_left_estimated``).
- **Stale, not old.** When the machine has sent nothing for
  :data:`STALE_AFTER_S` seconds while a brew runs, the status says it is
  stale and leaves the pour, weight and time left out, instead of repeating
  the last numbers. Any report from the machine makes it live again.
- **Temperature is the target.** The machine never reports a measured
  temperature, so the status carries the recipe's target for the current
  pour, named as a target.

The brew's start and end come from the brew action, through the hub: the start
once the machine acknowledged it, the end as saved in history. The readings
come from the driver's events, which can arrive before the hub hears of the
start; they are kept for the brew they belong to.

See ``docs/decisions/0022-live-brew-status-stream.md``.
"""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum

from finjan.core.blind_test import is_blind
from finjan.core.brewing.history import BrewRecord, BrewStatus
from finjan.core.brewing.trace import TraceRecorder
from finjan.driver.interface import EventKind, MachineDriver, MachineEvent

log = logging.getLogger(__name__)

STALE_AFTER_S = 5.0
"""Seconds without any report from the machine before a running brew's numbers are stale.

A working default (decision 0022): the real machine reports the water poured
about every 200 ms while it brews, so 5 seconds of silence means it stopped
reporting. To check on the machine (#22), during the grind most of all.
"""

Temperature = float | str
"""Degrees Celsius, or ``"room temperature"`` or ``"boiling point"``."""

_READINGS = frozenset(
    {
        EventKind.GRINDER_STARTED,
        EventKind.GRINDER_RAN,
        EventKind.WATERING_STARTED,
        EventKind.POUR,
        EventKind.WEIGHT,
        EventKind.WATER,
        EventKind.TIME_LEFT,
    }
)
"""Brew events that report the brew's progress: the machine only sends them while it brews."""

_REPORTS = _READINGS | {EventKind.MACHINE_NOTICE, EventKind.WATER_LEVEL}
"""Any of these shows the machine is still reporting."""


class LivePhase(StrEnum):
    """Where the brew stands, for the live screens."""

    IDLE = "idle"
    """No brew has run since the hub started."""
    BREWING = "brewing"
    """The machine started the brew and it hasn't ended."""
    FINISHED = "finished"
    STOPPED = "stopped"
    """Stopped before it finished, by Finjan or at the machine."""
    FAILED = "failed"
    """Ended with a machine fault, or the link dropped (history says which)."""


_ENDS: Mapping[EventKind, LivePhase] = {
    EventKind.BREW_FINISHED: LivePhase.FINISHED,
    EventKind.BREW_STOPPED: LivePhase.STOPPED,
    EventKind.BREW_ERROR: LivePhase.FAILED,
}

_RECORD_ENDS: Mapping[BrewStatus, LivePhase] = {
    BrewStatus.FINISHED: LivePhase.FINISHED,
    BrewStatus.STOPPED: LivePhase.STOPPED,
    BrewStatus.FAILED: LivePhase.FAILED,
}


@dataclass(frozen=True)
class LiveStatus:
    """The running brew as every surface sees it, at one moment.

    The pour, the weight, the water, the time left and the pour's target temperature are
    ``None`` until the machine has reported them, and while the status is
    stale. After the brew ends they hold its last report, and ``stale`` is
    false: nothing more is coming.
    """

    sequence: int
    """Goes up by one with every change, so a surface can tell a newer status."""
    phase: LivePhase
    brew_id: int | None
    """The brew in history. ``None`` while idle, and for a moment at the start,
    when the machine reports before the hub has saved the start."""
    profile: str | None
    recipe_id: str | None
    recipe_name: str | None
    pour: int | None
    """The current pour, counted from 1. ``None`` before the first pour."""
    pours: int | None
    """How many pours the recipe has."""
    pours_ml: tuple[float, ...] | None
    """The water of each of the recipe's pours, as sent. ``None`` when it isn't known."""
    grinding: bool | None
    """True until the grinder has run or water pours. ``None`` when the recipe isn't known."""
    target_temperature: Temperature | None
    """The recipe's target for the current pour: never a measurement."""
    grams: float | None
    """The weight on the scale, as the machine reported it."""
    water_ml: float | None
    """The water poured so far, as the machine reported it (decision 0081)."""
    water_of_ml: float | None
    """All the water the recipe pours."""
    seconds_left: float | None
    seconds_left_estimated: bool
    """True when the time left was worked out rather than reported by the machine."""
    stale: bool
    """True while a brew runs and the machine has sent nothing for :data:`STALE_AFTER_S`."""
    last_report_at: datetime | None
    """When the machine last reported during this brew (UTC), as of the last change or
    the moment the status went stale. ``None`` while idle."""
    message: str | None
    """For a brew that ended badly, what the person was shown, as saved in history."""

    @property
    def live(self) -> bool:
        return self.phase is LivePhase.BREWING


IDLE = LiveStatus(
    sequence=0,
    phase=LivePhase.IDLE,
    brew_id=None,
    profile=None,
    recipe_id=None,
    recipe_name=None,
    pour=None,
    pours=None,
    pours_ml=None,
    grinding=None,
    target_temperature=None,
    grams=None,
    water_ml=None,
    water_of_ml=None,
    seconds_left=None,
    seconds_left_estimated=False,
    stale=False,
    last_report_at=None,
    message=None,
)


def _now() -> datetime:
    return datetime.now(UTC)


def _plan(brew: BrewRecord) -> tuple[tuple[float, ...] | None, bool | None]:
    """Each pour's water and whether the recipe grinds, as sent for this brew."""
    if brew.recipe is None:
        return None, None
    pours = tuple(float(pour["water_ml"]) for pour in brew.recipe["pours"])
    return pours, brew.recipe["grind"] > 0


class LiveBrew:
    """Follows the running brew on one machine, and tells every watcher when it changes.

    Args:
        driver: The machine driver whose events carry the readings. ``None``
            for a hub with no machine: the status stays idle.
        stale_after_s: Seconds of silence before a running brew is stale.
        clock: The time now, in UTC, for ``last_report_at``.
    """

    def __init__(
        self,
        driver: MachineDriver | None,
        *,
        stale_after_s: float = STALE_AFTER_S,
        clock: Callable[[], datetime] = _now,
    ) -> None:
        self._driver = driver
        self._stale_after_s = stale_after_s
        self._clock = clock
        self._status = IDLE
        self.blind_turn: Callable[[], bool] = lambda: False
        """Whether the brew whose turn it is belongs to a blind taste test (#102). The hub
        sets it: the machine can report before the hub names the brew."""
        self._targets: tuple[Temperature | None, ...] = ()
        self._changed = asyncio.Event()
        self._stale_timer: asyncio.TimerHandle | None = None
        self._listener: asyncio.Task[None] | None = None
        self._stream: AsyncIterator[MachineEvent] | None = None
        self._last_report: datetime | None = None
        """When the machine last sent anything during the brew, published or not."""
        self._trace = TraceRecorder(clock())
        """The brew's readings, for its graph (#172)."""

    # --- Reading ------------------------------------------------------------

    def status(self) -> LiveStatus:
        """The status now, with stale numbers left out."""
        status = self._status
        if is_blind(status.recipe_id) or (status.brew_id is None and self.blind_turn()):
            return replace(
                status,
                pour=None,
                pours=None,
                pours_ml=None,
                grinding=None,
                target_temperature=None,
                grams=None,
                water_ml=None,
                water_of_ml=None,
                seconds_left=None,
                seconds_left_estimated=False,
            )
        if status.stale:
            return replace(
                status,
                pour=None,
                target_temperature=None,
                grams=None,
                water_ml=None,
                seconds_left=None,
            )
        return status

    async def watch(self) -> AsyncIterator[LiveStatus]:
        """The status now, then each newer one, for as long as the caller listens.

        A watcher that falls behind gets the newest status, never a backlog.
        """
        self.listen()
        sent = -1
        while True:
            changed = self._changed
            status = self.status()
            if status.sequence != sent:
                sent = status.sequence
                yield status
                continue
            await changed.wait()

    # --- Fed by the hub and the driver ---------------------------------------

    def listen(self) -> None:
        """Start hearing the driver's events, if not already. Call it from the event loop.

        The hub calls it before it asks for a brew, so no reading is missed.
        """
        if self._driver is None or self._listener is not None:
            return
        self._stream = self._driver.events()
        self._listener = asyncio.get_running_loop().create_task(self._hear_all(self._stream))

    async def close(self) -> None:
        """Stop hearing the driver and stop the stale timer."""
        self._cancel_stale_timer()
        listener, self._listener = self._listener, None
        stream, self._stream = self._stream, None
        if listener is not None:
            listener.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await listener
        if stream is not None:
            await _close(stream)

    def begin(self, brew: BrewRecord, targets: Sequence[object] = ()) -> None:
        """The machine acknowledged the start of ``brew``.

        ``targets`` are the recipe's target temperatures, one for each pour, for
        a pour whose event doesn't carry its own.
        """
        current = self._status
        self._targets = tuple(_temperature(target) for target in targets)
        pours = len(self._targets) or None
        pours_ml, grinds = _plan(brew)
        if current.brew_id is None and current.phase is not LivePhase.IDLE:
            # The machine reported before the hub heard of the start: those
            # readings are this brew's.
            self._change(
                brew_id=brew.id,
                profile=brew.profile,
                recipe_id=brew.account_recipe_id,
                recipe_name=brew.recipe_name,
                pours=current.pours or pours,
                pours_ml=pours_ml,
                grinding=grinds if current.grinding is None else current.grinding,
                target_temperature=current.target_temperature or self._target(current.pour),
            )
            return
        self._change(
            phase=LivePhase.BREWING,
            brew_id=brew.id,
            profile=brew.profile,
            recipe_id=brew.account_recipe_id,
            recipe_name=brew.recipe_name,
            pour=None,
            pours=pours,
            pours_ml=pours_ml,
            grinding=grinds,
            target_temperature=None,
            grams=None,
            water_ml=None,
            water_of_ml=None,
            seconds_left=None,
            seconds_left_estimated=False,
            stale=False,
            # The start's acknowledgement is the machine's first report.
            last_report_at=self._clock(),
            message=None,
        )
        self._last_report = self._status.last_report_at
        self._trace = TraceRecorder(self._clock())
        self._arm_stale_timer()

    def trace(self) -> TraceRecorder:
        """What the machine reported during the newest brew."""
        return self._trace

    def end(self, brew: BrewRecord) -> None:
        """``brew`` ended, as saved in history."""
        current = self._status
        if current.brew_id not in (None, brew.id):
            return
        phase = _RECORD_ENDS.get(brew.status)
        if phase is None:
            return
        self._cancel_stale_timer()
        grams = brew.grams if brew.grams is not None else current.grams
        self._change(
            phase=phase,
            brew_id=brew.id,
            stale=False,
            grams=grams,
            seconds_left=0.0 if phase is LivePhase.FINISHED else None,
            message=None if phase is LivePhase.FINISHED else brew.message,
        )

    def hear(self, event: MachineEvent) -> None:
        """One event from the driver."""
        if event.kind not in _REPORTS and event.kind not in _ENDS:
            return
        current = self._status
        if not current.live:
            if event.kind not in _READINGS:
                return
            # A brew is reporting before the hub heard of its start.
            self._start_unknown()
        if event.kind in _ENDS:
            self._ended_by_machine(event)
            return
        now = self._clock()
        self._last_report = now
        updates = self._reading(event)
        grams = updates.get("grams")
        if isinstance(grams, float):
            self._trace.weight(now, grams)
        elif "pour" in updates:
            self._trace.pour(now)
        if updates or self._status.stale:
            self._change(stale=False, last_report_at=now, **updates)
        # A report that changes nothing on screen, such as the real driver's
        # notifications, keeps the status live without sending a new one.
        self._arm_stale_timer()

    # --- Inside -----------------------------------------------------------

    def _start_unknown(self) -> None:
        self._targets = ()
        self._trace = TraceRecorder(self._clock())
        self._change(
            phase=LivePhase.BREWING,
            brew_id=None,
            profile=None,
            recipe_id=None,
            recipe_name=None,
            pour=None,
            pours=None,
            pours_ml=None,
            grinding=None,
            target_temperature=None,
            grams=None,
            water_ml=None,
            water_of_ml=None,
            seconds_left=None,
            seconds_left_estimated=False,
            stale=False,
            last_report_at=self._clock(),
            message=None,
        )

    # One return for each kind.
    def _reading(self, event: MachineEvent) -> dict[str, object]:  # noqa: PLR0911
        detail = event.detail
        if event.kind is EventKind.GRINDER_RAN:
            return {"grinding": False}
        if event.kind is EventKind.POUR:
            pour = _whole(detail.get("pour"))
            if pour is None:
                return {}
            pours = _whole(detail.get("pours")) or self._status.pours
            target = _temperature(detail.get("target_temperature"))
            return {
                "pour": pour,
                "pours": pours,
                "grinding": False,
                "target_temperature": target if target is not None else self._target(pour),
            }
        if event.kind is EventKind.WEIGHT:
            grams = _number(detail.get("grams"))
            return {} if grams is None else {"grams": grams}
        if event.kind is EventKind.WATER:
            ml = _number(detail.get("ml"))
            of_ml = _number(detail.get("of_ml"))
            return {} if ml is None else {"water_ml": ml, "water_of_ml": of_ml}
        if event.kind is EventKind.TIME_LEFT:
            seconds = _number(detail.get("seconds"))
            if seconds is None:
                return {}
            return {
                "seconds_left": max(seconds, 0.0),
                "seconds_left_estimated": detail.get("estimated") is True,
            }
        return {}

    def _ended_by_machine(self, event: MachineEvent) -> None:
        """The machine said the brew ended. History adds its message when the hub saves it."""
        self._cancel_stale_timer()
        phase = _ENDS[event.kind]
        updates: dict[str, object] = {"phase": phase, "stale": False}
        if phase is LivePhase.FINISHED:
            grams = _number(event.detail.get("grams"))
            if grams is not None:
                updates["grams"] = grams
            updates["seconds_left"] = 0.0
        self._change(last_report_at=self._clock(), **updates)

    def _target(self, pour: int | None) -> Temperature | None:
        if pour is None or not 1 <= pour <= len(self._targets):
            return None
        return self._targets[pour - 1]

    def _change(self, **updates: object) -> None:
        candidate = replace(self._status, **updates)  # type: ignore[arg-type]
        if candidate == self._status:
            return
        self._status = replace(candidate, sequence=self._status.sequence + 1)
        changed, self._changed = self._changed, asyncio.Event()
        changed.set()

    # --- Staleness ----------------------------------------------------------

    def _arm_stale_timer(self) -> None:
        self._cancel_stale_timer()
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:  # pragma: no cover - the hub always runs in its loop
            return
        self._stale_timer = loop.call_later(self._stale_after_s, self._went_stale)

    def _cancel_stale_timer(self) -> None:
        if self._stale_timer is not None:
            self._stale_timer.cancel()
            self._stale_timer = None

    def _went_stale(self) -> None:
        self._stale_timer = None
        if self._status.live and not self._status.stale:
            log.warning(
                "The xBloom Studio has sent nothing for %.0f s during brew %s",
                self._stale_after_s,
                self._status.brew_id,
            )
            self._trace.gap(self._last_report or self._clock())
            self._change(
                stale=True, last_report_at=self._last_report or self._status.last_report_at
            )

    async def _hear_all(self, stream: AsyncIterator[MachineEvent]) -> None:
        async for event in stream:
            self.hear(event)


async def _close(stream: AsyncIterator[MachineEvent]) -> None:
    close = getattr(stream, "aclose", None)
    if close is not None:
        await close()


def _temperature(value: object) -> Temperature | None:
    if isinstance(value, str):
        return str(value)
    return _number(value)


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _whole(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return None
    return value
