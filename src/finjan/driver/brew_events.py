"""Turn the machine's notifications during a brew into the driver's brew events.

The real driver hands :class:`BrewTracker` every notification the machine
sends, decoded by xbloom-py into ``{"cmd": code, ...}``. While a brew it
started runs, the tracker emits the same brew events the simulator emits:
grinder ran, watering started, pour, weight, time left, finished, stopped and
error with the machine's reason.

What the tracker reports is only what the machine said, with two exceptions
that say so in their detail:

- time left is worked out from the water the machine reports poured and the
  recipe's flow rates and pauses (``estimated: True``);
- a pour's temperature is the recipe's target, because the machine never
  reports a measured one.

Nothing here imports xbloom-py; the notification codes are copied below.
"""

import time
from collections.abc import Callable, Mapping

from finjan.driver.interface import BrewErrorReason, EventKind, MachineEvent
from finjan.driver.recipe import BrewPlan

# From xbloom-py (https://github.com/Alshekhi/xbloom-py), release 0.8.0 on PyPI, xbloom/ble.py NOTIFY_* and xbloom/spec.py FAULTS, changed  # noqa: E501
WEIGHT_CODES = frozenset({20501, 10507})
"""A scale reading, ``weight_g``."""
WATER_VOLUME = 40523
"""The water the brew has poured so far, ``water_ml``. Sent about every 200 ms."""
BLOOM = 40510
"""A pour started, ``pour_index`` counted from 0."""
ENJOY = 40512
"""The brew finished."""
BREW_ABANDONED = 40513
"""A brew paused at the machine was left for the home screen."""
GRINDER_STOPPED = 40507
"""The grinder stopped. Straight after :data:`GRINDER_PAUSED` it is a pause instead."""
GRINDER_PAUSED = 9009
MACHINE_INFO = 40521
"""The status reply to a handshake. Carries ``water_enough`` too."""
LACK_OF_WATER = 40522
"""The low-water switch, ``water_enough``: 1 water, 0 low."""
FAULTS: Mapping[int, BrewErrorReason] = {
    40517: BrewErrorReason.NO_BEANS,
    8204: BrewErrorReason.DOSE_WATER_ERROR,
    8203: BrewErrorReason.GEAR_POSITION_ERROR,
}
"""The machine's faults that end a brew. Low water is :data:`LACK_OF_WATER` reading 0."""

MACHINE_ACTIVITY = 8023
"""The machine changed screen, ``activity``."""

# How the status reply says whether a brew runs. From xbloom-studio
# (https://github.com/Alshekhi/xbloom-studio), custom_components/xbloom/__init__.py
# brew_state_on_reconnect, changed; screen 69 is from ha-xbloom's docs/en/protocol.md.
STATUS_OVER = frozenset({0, 4})
STATUS_BREWING = frozenset({3, 12})
SCREENS_OVER = frozenset({1, 36, 65})
"""Home (two modes) and brew done."""
SCREENS_BREWING = frozenset({12, 30, 31, 34, 35, 69})
"""Short of water, gear moving, paused, grinding, pouring and tea steeping."""

WATER_STARTED_ML = 1.0
"""Poured water above this much counts as watering started."""
WEIGHT_STEP_G = 0.1
"""A weight reading is passed on when it moved at least this much."""


def says_brewing(info: Mapping[str, object]) -> bool:
    """True when the machine's status reply says a brew is running, whoever started it.

    The system status decides, and the screen only when that code isn't known.
    A reply with neither known is not read as brewing: the machine itself still
    refuses a recipe while it brews.
    """
    status = info.get("system_status")
    if status in STATUS_OVER:
        return False
    return status in STATUS_BREWING or info.get("ui_state") in SCREENS_BREWING


def says_brew_over(decoded: Mapping[str, object]) -> bool:
    """True when a notification says the brew that was running has ended."""
    cmd = decoded.get("cmd")
    if cmd == MACHINE_ACTIVITY:
        return decoded.get("activity") in SCREENS_OVER
    return cmd in (ENJOY, BREW_ABANDONED) or cmd in FAULTS


class BrewTracker:
    """Follows one brew at a time from the machine's notifications.

    Args:
        clock: Seconds, for how long the grinder ran and the brew took.
    """

    _started_at: float
    _pour: int
    _grams: float
    _sent_grams: float | None
    _sent_time_left: float | None
    _sent_ml: int | None
    _water_zero: float | None
    _watering: bool
    _grinder_ran: bool
    _pour_done_at: dict[int, float]
    _last_cmd: object

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._plan: BrewPlan | None = None
        self._reset()

    @property
    def active(self) -> bool:
        """True from an accepted start until the brew's last event."""
        return self._plan is not None

    def begin(self, plan: BrewPlan) -> None:
        """The machine accepted the start of ``plan``."""
        self._reset()
        self._plan = plan
        self._started_at = self._clock()

    def stopped(self) -> list[MachineEvent]:
        """The machine accepted Finjan's stop. Ends the brew, if one was running."""
        if self._plan is None:
            return []
        return [self._end(EventKind.BREW_STOPPED, {"pour": self._pour, "by": "finjan"})]

    def forget(self) -> None:
        """The link dropped, so nothing more about this brew can be heard."""
        self._plan = None

    def feed(self, decoded: Mapping[str, object]) -> list[MachineEvent]:
        """The events one notification means for the brew that is running."""
        plan = self._plan
        cmd = decoded.get("cmd")
        last_cmd, self._last_cmd = self._last_cmd, cmd
        if plan is None or not isinstance(cmd, int):
            return []
        if cmd in WEIGHT_CODES:
            return self._weight(decoded.get("weight_g"))
        if cmd == WATER_VOLUME:
            return self._water(plan, decoded.get("water_ml"))
        if cmd == BLOOM:
            return self._bloom(plan, decoded.get("pour_index"))
        if cmd == GRINDER_STOPPED and last_cmd != GRINDER_PAUSED:
            return self._grinder_stopped()
        ending = self._ending(cmd, decoded)
        return [ending] if ending is not None else []

    def _ending(self, cmd: int, decoded: Mapping[str, object]) -> MachineEvent | None:
        """The event for a notification that ends the brew, if this is one."""
        if cmd == ENJOY:
            return self._end(
                EventKind.BREW_FINISHED,
                {"grams": round(self._grams, 1), "seconds": self._elapsed()},
            )
        if cmd == BREW_ABANDONED:
            return self._end(EventKind.BREW_STOPPED, {"pour": self._pour, "by": "machine"})
        if cmd == LACK_OF_WATER and decoded.get("water_enough") == 0:
            return self._fault(BrewErrorReason.NO_WATER)
        if cmd in FAULTS:
            return self._fault(FAULTS[cmd])
        return None

    # --- Readings -----------------------------------------------------------

    def _weight(self, grams: object) -> list[MachineEvent]:
        if not isinstance(grams, int | float) or isinstance(grams, bool):
            return []
        self._grams = float(grams)
        last = self._sent_grams
        if last is not None and abs(self._grams - last) < WEIGHT_STEP_G:
            return []
        self._sent_grams = self._grams
        return [MachineEvent(EventKind.WEIGHT, {"grams": round(self._grams, 1)})]

    def _water(self, plan: BrewPlan, water_ml: object) -> list[MachineEvent]:
        if not isinstance(water_ml, int | float) or isinstance(water_ml, bool):
            return []
        reading = float(water_ml)
        # The first reading after the start is the zero: the machine may still
        # report the last brew's total until this one pours. A reading below it
        # means the machine has reset its count for this brew.
        if self._water_zero is None or reading < self._water_zero:
            self._water_zero = 0.0 if self._water_zero is not None else reading
        poured = reading - self._water_zero
        events: list[MachineEvent] = []
        if poured > WATER_STARTED_ML:
            events.extend(self._watering_started())
        if round(poured) != self._sent_ml:
            self._sent_ml = round(poured)
            events.append(
                MachineEvent(EventKind.WATER, {"ml": self._sent_ml, "of_ml": plan.water_ml})
            )
        seconds = self._time_left(plan, poured)
        if seconds != self._sent_time_left:
            self._sent_time_left = seconds
            events.append(
                MachineEvent(EventKind.TIME_LEFT, {"seconds": seconds, "estimated": True})
            )
        return events

    def _bloom(self, plan: BrewPlan, index: object) -> list[MachineEvent]:
        if not isinstance(index, int) or isinstance(index, bool) or index < 0:
            return []
        pour = min(index + 1, len(plan.pours))
        if pour <= self._pour:
            return []
        events = self._watering_started()
        self._pour = pour
        events.append(
            MachineEvent(
                EventKind.POUR,
                {
                    "pour": pour,
                    "pours": len(plan.pours),
                    "target_temperature": plan.pours[pour - 1].temperature,
                },
            )
        )
        return events

    def _grinder_stopped(self) -> list[MachineEvent]:
        if self._grinder_ran:
            return []
        self._grinder_ran = True
        return [MachineEvent(EventKind.GRINDER_RAN, {"seconds": self._elapsed()})]

    def _watering_started(self) -> list[MachineEvent]:
        if self._watering:
            return []
        self._watering = True
        return [MachineEvent(EventKind.WATERING_STARTED)]

    # --- Time left ----------------------------------------------------------

    def _time_left(self, plan: BrewPlan, poured: float) -> float:
        """Seconds left by the recipe's flow rates and pauses, from the water poured."""
        now = self._clock()
        left = 0.0
        end = 0.0
        for number, pour in enumerate(plan.pours):
            start, end = end, end + pour.water_ml
            if poured < end - WATER_STARTED_ML:
                left += (end - max(poured, start)) / pour.flow_ml_s + pour.pause_s
                continue
            finished_at = self._pour_done_at.setdefault(number, now)
            next_started = number + 1 < len(plan.pours) and poured > end + WATER_STARTED_ML
            if not next_started:
                left += max(pour.pause_s - (now - finished_at), 0.0)
        return round(left)

    # --- The end ------------------------------------------------------------

    def _fault(self, reason: BrewErrorReason) -> MachineEvent:
        return self._end(EventKind.BREW_ERROR, {"reason": reason.value, "pour": self._pour})

    def _end(self, kind: EventKind, detail: Mapping[str, object]) -> MachineEvent:
        self._plan = None
        return MachineEvent(kind, dict(detail))

    def _elapsed(self) -> float:
        return round(self._clock() - self._started_at, 1)

    def _reset(self) -> None:
        self._started_at = 0.0
        self._pour = 0
        self._grams = 0.0
        self._sent_grams = None
        self._sent_time_left = None
        self._sent_ml = None
        self._water_zero = None
        self._watering = False
        self._grinder_ran = False
        self._pour_done_at = {}
        self._last_cmd = None
