"""The simulated machine: an xBloom Studio that lives in memory.

:class:`SimulatedStudio` plays the machine's side: its screen and water
switch, its one Bluetooth link, the commands it accepts or refuses, and the
brews it runs. Tests script it through its attributes and methods; the hub
reaches it only through a driver (:class:`~finjan.driver.simulator.SimulatedDriver`
or the real :class:`~finjan.driver.xbloom_driver.XBloomDriver` on a simulated
link), never directly.

Brew time is machine time. By default a whole brew runs as fast as the event
loop allows, in order; set :attr:`BrewTiming.wall_s_per_s` to 1.0 to run it in
real time, for a hub someone watches.
"""

import asyncio
import logging
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import NoReturn

from finjan.driver.firmware import TESTED_FIRMWARE
from finjan.driver.interface import (
    LOW_WATER_LEFT_ML,
    BrewErrorReason,
    CommandRefusal,
    EventKind,
    MachineConnectError,
    MachineEvent,
    MachineHeldError,
    MachineNoReplyError,
    MachineNotFoundError,
    MachineRefusedError,
    MachineState,
    RecipeData,
)
from finjan.driver.refusals import refusal_code, refusals_for

log = logging.getLogger("finjan.driver.simulator")

_EMPTY_ML = 1e-9
"""Less water than this in a modelled tank counts as none."""

EventListener = Callable[[MachineEvent], None]
"""Hears every event the machine sends over the link."""

LinkLostListener = Callable[[], None]
"""Told when the link drops without its owner letting it go."""

StudioAction = Callable[["SimulatedStudio"], None]
"""A step of a scripted scenario, run by the studio at a point in a brew."""

MODEL = "J15"
"""The model code the xBloom Studio reports."""

LOAD_RECIPE = "load_recipe"
START = "start"
STOP = "stop"
COMMANDS = (LOAD_RECIPE, START, STOP)

_BREW_COMMANDS = (LOAD_RECIPE, START)


@dataclass(frozen=True)
class SimulatedPour:
    """One pour, as the simulated machine runs it."""

    water_ml: float
    flow_ml_s: float
    pause_s: float = 0.0
    temperature: float | str | None = None
    """The recipe's target, passed on with the pour. The machine measures none."""

    @property
    def seconds(self) -> float:
        return self.water_ml / self.flow_ml_s


@dataclass(frozen=True)
class SimulatedRecipe:
    """The parts of a recipe the simulated machine needs."""

    dose_g: float
    grind: int
    """0 skips the grinder."""
    pours: tuple[SimulatedPour, ...]

    @property
    def grinds(self) -> bool:
        return self.grind > 0

    @property
    def water_ml(self) -> float:
        return sum(pour.water_ml for pour in self.pours)


def parse_recipe(recipe: RecipeData) -> SimulatedRecipe | None:
    """Read a recipe the way the machine's own gate would, or None if it rejects it.

    The recipe uses Finjan's field names (``dose_g``, ``grind`` and ``pours``,
    each pour with ``water_ml``, ``flow_ml_s`` and ``pause_s``). The machine
    limits are checked earlier, in core (#12); this only rejects what the
    machine itself can't run: no dose, no pours, or a pour with no water or
    no flow.
    """
    dose = _number(recipe.get("dose_g"))
    grind = _number(recipe.get("grind", 0))
    raw_pours = recipe.get("pours")
    if dose is None or dose <= 0 or grind is None or grind < 0:
        return None
    if not isinstance(raw_pours, Sequence) or isinstance(raw_pours, str) or not raw_pours:
        return None
    pours: list[SimulatedPour] = []
    for raw in raw_pours:
        pour = _parse_pour(raw)
        if pour is None:
            return None
        pours.append(pour)
    return SimulatedRecipe(dose_g=dose, grind=int(grind), pours=tuple(pours))


def _parse_pour(raw: object) -> SimulatedPour | None:
    if not isinstance(raw, Mapping):
        return None
    water = _number(raw.get("water_ml"))
    flow = _number(raw.get("flow_ml_s"))
    pause = _number(raw.get("pause_s", 0))
    if water is None or flow is None or pause is None:
        return None
    if water <= 0 or flow <= 0 or pause < 0:
        return None
    temperature = raw.get("temperature")
    target = temperature if isinstance(temperature, str) else _number(temperature)
    return SimulatedPour(water_ml=water, flow_ml_s=flow, pause_s=pause, temperature=target)


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    if math.isnan(value) or math.isinf(value):
        return None
    return float(value)


@dataclass
class BrewTiming:
    """How long the simulated machine takes, in machine seconds."""

    grind_s_per_g: float = 0.5
    """Grinding time for each gram of the dose."""
    tick_s: float = 1.0
    """Machine seconds between weight and time-left readings."""
    wall_s_per_s: float = 0.0
    """Real seconds per machine second. 0 runs a brew as fast as the loop allows."""


class _BrewOverError(Exception):
    """Ends the brew loop early, after the ending event was sent."""


class SimulatedStudio:
    """A fake xBloom Studio with scriptable states and scenarios.

    The states, set straight on the attributes or with the helper methods:

    - standby: :attr:`on_standby` true and nothing running. The only state that
      takes a brew.
    - busy: a brew is running, or :attr:`busy_elsewhere` is true.
    - not on the standby screen: :attr:`on_standby` false.
    - held by another device: :meth:`hold_link`.
    - low water: :attr:`water_low` true. By default the machine then refuses
      every brew command and ends a brew at its next pouring reading. With
      :meth:`tank_reads_low` the tank holds a set amount, and
      :attr:`refuses_when_low` says whether the machine still refuses (#39).

    Args:
        firmware_version: What the machine reports on connect. None makes it
            report nothing, as a machine that doesn't answer the status request.
        timing: How long grinding, pouring and readings take.
    """

    def __init__(
        self,
        *,
        firmware_version: str | None = TESTED_FIRMWARE,
        timing: BrewTiming | None = None,
    ) -> None:
        self.firmware_version = firmware_version
        self.timing = timing or BrewTiming()
        self.powered_on = True
        self.on_standby = True
        self.busy_elsewhere = False
        self.held_by: str | None = None
        self.water_before_grinder = False
        """Water starts before the grinder runs: see :meth:`play_whole_bean_path`."""
        self.reporting = True
        """False while the machine sends nothing over the link: see :meth:`stop_reporting`."""
        self._water_low = False
        self.refuses_when_low = True
        """While the switch reads low: True refuses every brew command, as stage 1
        models the machine; False takes the brew and pours until the tank is empty.
        Which one the real xBloom Studio does is still to check (#39)."""
        self.water_left_ml: float | None = None
        """The water in the tank, when a scenario sets it with :meth:`tank_reads_low`.
        None leaves it unmodelled: a tank that reads low ends a brew at once."""
        self._owner: object | None = None
        self._listener: EventListener | None = None
        self._on_lost: LinkLostListener | None = None
        self._forced: list[tuple[str | None, CommandRefusal]] = []
        self._silent: list[tuple[str | None, bool]] = []
        self._hooks: dict[int, list[StudioAction]] = {}
        self._loaded: SimulatedRecipe | None = None
        self._brew: asyncio.Task[None] | None = None
        self._brewing = False
        self._stop_requested = False
        self._fault: BrewErrorReason | None = None
        self._pour = 0
        self._weight = 0.0
        self._elapsed = 0.0
        self._total = 0.0
        self.emitted: list[MachineEvent] = []
        """Every event the machine sent, whether or not anyone was listening."""
        self.accepted: list[str] = []
        """Every command the machine accepted, in order."""
        self.received: list[str] = []
        """Every command that reached the machine, refused or not, in order."""
        self.link_opens = 0
        """How many times a link to the machine was opened."""

    # --- What the machine is doing ------------------------------------------

    @property
    def state(self) -> MachineState:
        if self._brewing or self.busy_elsewhere:
            return MachineState.BUSY
        if not self.on_standby:
            return MachineState.NOT_ON_STANDBY
        return MachineState.STANDBY

    @property
    def brewing(self) -> bool:
        return self._brewing

    @property
    def water_low(self) -> bool:
        return self._water_low

    @water_low.setter
    def water_low(self, low: bool) -> None:
        if low == self._water_low:
            return
        self._water_low = low
        # The machine sends its low-water switch on every change.
        self._emit(EventKind.WATER_LEVEL, {"low": low})

    @property
    def loaded_recipe(self) -> SimulatedRecipe | None:
        """The recipe waiting for ``start``, if one was loaded."""
        return self._loaded

    # --- Scenario helpers ---------------------------------------------------

    def hold_link(self, by: str = "the xBloom app") -> None:
        """Another device takes the machine's one link, as the xBloom app does."""
        if self._owner is not None:
            raise RuntimeError("Finjan holds the link, so no other device can take it")
        self.held_by = by

    def release_link(self) -> None:
        """The other device lets the link go."""
        self.held_by = None

    def leave_standby(self) -> None:
        """Someone opens another screen on the machine."""
        self.on_standby = False

    def go_to_standby(self) -> None:
        """Someone takes the machine back to its standby screen."""
        self.on_standby = True

    def refuse_next(self, reason: CommandRefusal, command: str | None = None) -> None:
        """Refuse the next command (or the next ``command``) with ``reason``.

        Use it for refusals no state gives, such as ``NOT_READY`` after a power
        cut. It adds to any refusals the machine's state gives.
        """
        if command is not None and command not in COMMANDS:
            raise ValueError(f"Unknown command {command!r}; use one of {COMMANDS}")
        self._forced.append((command, reason))

    def stay_silent_next(self, command: str | None = None, *, took_it: bool = False) -> None:
        """Send no answer to the next command (or the next ``command``).

        With ``took_it`` the machine carries the command out and only its
        answer is lost, as when the link drops after it arrived; otherwise the
        command never reached it. Either way the sender can't tell which.
        """
        if command is not None and command not in COMMANDS:
            raise ValueError(f"Unknown command {command!r}; use one of {COMMANDS}")
        self._silent.append((command, took_it))

    def tank_reads_low(self, left_ml: float = LOW_WATER_LEFT_ML, *, refuses: bool = False) -> None:
        """The low-water switch trips with ``left_ml`` still in the tank (#39, NFR-23).

        With ``refuses`` false the machine takes a brew anyway and pours until
        the tank is empty, then ends the brew as ``no_water``. With it true it
        refuses every brew command, as :attr:`water_low` alone does.
        """
        if left_ml < 0:
            raise ValueError("A tank can't hold less than nothing")
        self.water_left_ml = float(left_ml)
        self.refuses_when_low = refuses
        self.water_low = True

    def fill_tank(self) -> None:
        """Someone fills the tank: the switch reads full again."""
        self.water_left_ml = None
        self.refuses_when_low = True
        self.water_low = False

    def at_pour(self, pour: int, action: StudioAction) -> None:
        """Run ``action`` when pour ``pour`` (1-based) of the next brew starts.

        Pour 0 is when the grinder starts. Each action runs once, and actions
        for pours the brew never reached are dropped when it ends.
        """
        if pour < 0:
            raise ValueError("Pours count from 1; use 0 for the grinder")
        self._hooks.setdefault(pour, []).append(action)

    def fault(self, reason: BrewErrorReason) -> None:
        """The machine hits a fault, which ends the brew that is running."""
        if not self._brewing:
            raise RuntimeError("The machine can only fault during a brew")
        self._fault = reason

    def fault_at_pour(self, pour: int, reason: BrewErrorReason) -> None:
        """Fault as pour ``pour`` of the next brew starts (0: while grinding)."""
        self.at_pour(pour, lambda studio: studio.fault(reason))

    def play_whole_bean_path(self, on: bool = True) -> None:
        """Play the whole-bean path: water starts before the grinder runs.

        The real machine sometimes pours the first water onto whole beans and
        grinds afterwards, and reports no error. The simulator does the same,
        so #16 can test the hub's own check for it.
        """
        self.water_before_grinder = on

    def stop_reporting(self) -> None:
        """The machine goes on brewing but stops sending anything over the link.

        The link stays up and no event says so, as when the real machine falls
        silent mid-brew. Its end is not sent either. :meth:`resume_reporting`
        starts it sending again (#35).
        """
        self.reporting = False

    def resume_reporting(self) -> None:
        """The machine sends its events again, from the next one on."""
        self.reporting = True

    def stop_reporting_at_pour(self, pour: int) -> None:
        """Stop reporting as pour ``pour`` of the next brew starts (0: as the grinder starts)."""
        self.at_pour(pour, lambda studio: studio.stop_reporting())

    def drop_link(self) -> None:
        """The link drops without its owner letting it go, as out of range."""
        if self._owner is None:
            return
        on_lost = self._on_lost
        self._clear_link()
        log.info("The simulated xBloom Studio's link dropped")
        if on_lost is not None:
            on_lost()

    def switch_off(self) -> None:
        """The machine loses power: any brew stops and the link drops."""
        self.powered_on = False
        if self._brew is not None and not self._brew.done():
            self._brew.cancel()
        self._brewing = False
        self._loaded = None
        self.drop_link()

    def switch_on(self) -> None:
        """Power comes back, on the standby screen."""
        self.powered_on = True
        self.on_standby = True

    async def wait_until_idle(self) -> None:
        """Wait for the brew that is running, if any, to end."""
        if self._brew is not None:
            await asyncio.wait({self._brew})

    # --- The one Bluetooth link ---------------------------------------------

    def open_link(
        self,
        owner: object,
        on_event: EventListener,
        on_lost: LinkLostListener | None = None,
    ) -> None:
        """Give ``owner`` the machine's one link, or raise as the real machine fails."""
        if not self.powered_on:
            raise MachineNotFoundError()
        if self.held_by is not None:
            raise MachineHeldError()
        if self._owner is not None and self._owner is not owner:
            raise MachineHeldError()
        if self._owner is None:
            self.link_opens += 1
        self._owner = owner
        self._listener = on_event
        self._on_lost = on_lost

    def close_link(self, owner: object) -> None:
        """``owner`` lets the link go. Safe when it doesn't hold it."""
        if self._owner is owner:
            self._clear_link()

    def has_link(self, owner: object) -> bool:
        return self._owner is not None and self._owner is owner

    @property
    def link_open(self) -> bool:
        return self._owner is not None

    def _clear_link(self) -> None:
        self._owner = None
        self._listener = None
        self._on_lost = None

    # --- Commands -----------------------------------------------------------

    def load_recipe(self, owner: object, recipe: RecipeData) -> None:
        """Take a recipe for the next ``start``, or refuse it."""
        self._receive(owner, LOAD_RECIPE)
        took_it = self._take_silence(LOAD_RECIPE)
        if took_it is False:
            raise MachineNoReplyError(LOAD_RECIPE, "recipe")
        reasons = self._refusals(LOAD_RECIPE)
        parsed = parse_recipe(recipe)
        if parsed is None:
            reasons.append(CommandRefusal.RECIPE_REJECTED)
        if parsed is None or reasons:
            self._refuse(LOAD_RECIPE, reasons, parsed)
        self._loaded = parsed
        self.accepted.append(LOAD_RECIPE)
        if took_it:
            raise MachineNoReplyError(LOAD_RECIPE, "recipe")

    def start(self, owner: object) -> None:
        """Start the loaded recipe, or refuse."""
        self._receive(owner, START)
        took_it = self._take_silence(START)
        if took_it is False:
            raise MachineNoReplyError(START, "execute")
        reasons = self._refusals(START)
        recipe = self._loaded
        if recipe is None:
            # The firmware's "not in a state that accepts this command".
            reasons.append(CommandRefusal.MACHINE_BUSY)
        if recipe is None or reasons:
            self._refuse(START, reasons, recipe)
        self._loaded = None
        self.accepted.append(START)
        self._begin(recipe)
        self._brew = asyncio.get_running_loop().create_task(self._run(recipe))
        if took_it:
            raise MachineNoReplyError(START, "execute")

    def stop(self, owner: object) -> None:
        """Stop the brew that is running. Accepted, and does nothing, when idle."""
        self._receive(owner, STOP)
        took_it = self._take_silence(STOP)
        if took_it is False:
            raise MachineNoReplyError(STOP, "stop")
        reasons = self._refusals(STOP)
        if reasons:
            self._refuse(STOP, reasons, None)
        self.accepted.append(STOP)
        if self._brewing:
            self._stop_requested = True
        if took_it:
            raise MachineNoReplyError(STOP, "stop")

    def _receive(self, owner: object, command: str) -> None:
        self._require_link(owner)
        self.received.append(command)

    def _take_silence(self, command: str) -> bool | None:
        """None to answer; False to drop the command unheard; True to do it unanswered."""
        for index, (wanted, took_it) in enumerate(self._silent):
            if wanted is None or wanted == command:
                del self._silent[index]
                log.info("The simulated xBloom Studio sends no answer to %s", command)
                return took_it
        return None

    def _require_link(self, owner: object) -> None:
        if not self.has_link(owner):
            raise MachineConnectError("The link to the simulated xBloom Studio isn't open.")

    def _refusals(self, command: str) -> list[CommandRefusal]:
        reasons = self._take_forced(command)
        if command not in _BREW_COMMANDS:
            return reasons
        if self._water_low and self.refuses_when_low:
            reasons.append(CommandRefusal.NO_WATER)
        if self._brewing or self.busy_elsewhere:
            reasons.append(CommandRefusal.MACHINE_BUSY)
        elif not self.on_standby:
            reasons.append(CommandRefusal.NOT_ON_HOME_SCREEN)
        return reasons

    def _take_forced(self, command: str) -> list[CommandRefusal]:
        for index, (wanted, reason) in enumerate(self._forced):
            if wanted is None or wanted == command:
                del self._forced[index]
                return [reason]
        return []

    @staticmethod
    def _refuse(
        command: str, reasons: list[CommandRefusal], recipe: SimulatedRecipe | None
    ) -> NoReturn:
        # The firmware ORs every condition into one field; the reasons are read
        # from it bit by bit, as the app does.
        code = refusal_code(*reasons)
        read = refusals_for(code) or (reasons[0],)
        water = recipe.water_ml if recipe is not None and CommandRefusal.NO_WATER in read else None
        log.info("The simulated xBloom Studio refused %s: %s (0x%06X)", command, read, code)
        raise MachineRefusedError(command, read[0], code, reasons=read, water_needed_ml=water)

    # --- The brew -----------------------------------------------------------

    def _begin(self, recipe: SimulatedRecipe) -> None:
        self._brewing = True
        self._stop_requested = False
        self._fault = None
        self._pour = 0
        self._weight = 0.0
        self._elapsed = 0.0
        grind_s = recipe.dose_g * self.timing.grind_s_per_g if recipe.grinds else 0.0
        self._recipe_ml = sum(pour.water_ml for pour in recipe.pours)
        self._total = grind_s + sum(pour.seconds + pour.pause_s for pour in recipe.pours)

    async def _run(self, recipe: SimulatedRecipe) -> None:
        try:
            if recipe.grinds and not self.water_before_grinder:
                await self._grind(recipe)
            for number, pour in enumerate(recipe.pours, start=1):
                self._pour = number
                if number == 1:
                    self._emit(EventKind.WATERING_STARTED)
                detail: dict[str, object] = {"pour": number, "pours": len(recipe.pours)}
                if pour.temperature is not None:
                    detail["target_temperature"] = pour.temperature
                self._emit(EventKind.POUR, detail)
                self._run_hooks(number)
                await self._advance(pour.seconds, flow_ml_s=pour.flow_ml_s)
                if number == 1 and recipe.grinds and self.water_before_grinder:
                    await self._grind(recipe)
                await self._advance(pour.pause_s)
        except _BrewOverError:
            return
        self._end(
            EventKind.BREW_FINISHED,
            {"grams": round(self._weight, 1), "seconds": round(self._elapsed, 1)},
        )

    async def _grind(self, recipe: SimulatedRecipe) -> None:
        pour = self._pour
        self._pour = 0
        self._emit(EventKind.GRINDER_STARTED)
        self._run_hooks(0)
        seconds = recipe.dose_g * self.timing.grind_s_per_g
        await self._advance(seconds)
        self._emit(EventKind.GRINDER_RAN, {"seconds": round(seconds, 1)})
        self._pour = pour

    async def _advance(self, seconds: float, *, flow_ml_s: float | None = None) -> None:
        """Run ``seconds`` of machine time, in readings ``tick_s`` apart."""
        remaining = seconds
        while remaining > 1e-9:
            step = min(self.timing.tick_s, remaining)
            await asyncio.sleep(step * self.timing.wall_s_per_s)
            self._check_for_end(pouring=flow_ml_s is not None)
            remaining -= step
            self._elapsed += step
            if flow_ml_s is not None:
                self._weight += flow_ml_s * step
                if self.water_left_ml is not None:
                    self.water_left_ml = max(self.water_left_ml - flow_ml_s * step, 0.0)
                self._emit(EventKind.WEIGHT, {"grams": round(self._weight, 1)})
                self._emit(EventKind.WATER, {"ml": round(self._weight), "of_ml": self._recipe_ml})
            self._emit(
                EventKind.TIME_LEFT, {"seconds": round(max(self._total - self._elapsed, 0.0), 1)}
            )

    def _check_for_end(self, *, pouring: bool) -> None:
        if self._stop_requested:
            self._end(EventKind.BREW_STOPPED, {"pour": self._pour, "by": "finjan"})
            raise _BrewOverError
        reason = self._fault
        if reason is None and self._tank_ran_out(pouring=pouring):
            reason = BrewErrorReason.NO_WATER
        if reason is not None:
            self._end(EventKind.BREW_ERROR, {"reason": reason.value, "pour": self._pour})
            raise _BrewOverError

    def _tank_ran_out(self, *, pouring: bool) -> bool:
        if not pouring:
            return False
        if self.water_left_ml is not None:
            return self.water_left_ml <= _EMPTY_ML
        return self._water_low

    def _end(self, kind: EventKind, detail: Mapping[str, object]) -> None:
        # Back on standby before the last event, so a listener that reads the
        # status on it sees a free machine.
        self._brewing = False
        self._stop_requested = False
        self._fault = None
        self._hooks.clear()
        self._emit(kind, detail)

    def _run_hooks(self, pour: int) -> None:
        for action in self._hooks.pop(pour, []):
            action(self)

    def _emit(self, kind: EventKind, detail: Mapping[str, object] | None = None) -> None:
        if not self.reporting:
            return
        event = MachineEvent(kind, dict(detail or {}))
        self.emitted.append(event)
        if self._listener is not None:
            self._listener(event)
