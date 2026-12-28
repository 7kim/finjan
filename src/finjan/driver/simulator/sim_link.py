"""A simulated Bluetooth link, so the real driver can run against the simulated machine.

``XBloomDriver(simulated_link_factory(studio))`` connects to a
:class:`SimulatedStudio` the way it connects to the real one: it opens the
link, reads the firmware from the machine's status reply, and sees a held
link or a missing machine as the same errors.

It carries the brew commands too (#11): the recipe the driver sends reaches
the simulated machine as the driver read it, refusals come back as the
machine's refusal field, and a command the machine leaves unanswered comes
back as no answer. What the machine does is sent back as the notifications
the real machine sends, decoded the way xbloom-py decodes them, so the real
driver's brew events are worked out from them here exactly as on the machine.
"""

import asyncio
from collections.abc import Callable, Mapping

from finjan.driver import brew_events as codes
from finjan.driver.interface import (
    BrewErrorReason,
    EventKind,
    MachineEvent,
    MachineNoReplyError,
    MachineRefusedError,
)
from finjan.driver.link import (
    BleLink,
    LinkFactory,
    LinkNoReplyError,
    LinkRefusedError,
    NotificationHandler,
)
from finjan.driver.recipe import BrewPlan, plan_as_recipe
from finjan.driver.simulator.studio import MODEL, SimulatedStudio

# xbloom-py's codes for the status reply and the low-water notification.
STATUS_REPLY_CODE = codes.MACHINE_INFO
LOW_WATER_CODE = codes.LACK_OF_WATER
WEIGHT_CODE = 20501

_PLAIN_NOTIFICATIONS: dict[EventKind, int] = {
    EventKind.GRINDER_RAN: codes.GRINDER_STOPPED,
    EventKind.BREW_FINISHED: codes.ENJOY,
}
_FAULT_CODES: dict[str, int] = {reason.value: code for code, reason in codes.FAULTS.items()}


class SimulatedLink:
    """:class:`~finjan.driver.link.BleLink` to a :class:`SimulatedStudio`."""

    def __init__(self, studio: SimulatedStudio, on_notification: NotificationHandler) -> None:
        self._studio = studio
        self._on_notification = on_notification
        self._pending: set[asyncio.Task[None]] = set()

    async def open(self) -> None:
        self._studio.open_link(self, self._hear)

    async def close(self) -> None:
        self._studio.close_link(self)

    @property
    def is_connected(self) -> bool:
        return self._studio.has_link(self)

    async def read_machine_info(self, timeout_s: float) -> Mapping[str, object] | None:
        version = self._studio.firmware_version
        if version is None:
            return None
        return {
            "cmd": STATUS_REPLY_CODE,
            "fw_version": version,
            "model": MODEL,
            "water_enough": 0 if self._studio.water_low else 1,
            "system_status": 3 if self._studio.brewing else 0,
            "ui_state": 35 if self._studio.brewing else 1,
        }

    async def send_recipe(self, plan: BrewPlan, timeout_s: float) -> None:
        recipe = plan_as_recipe(plan)
        self._command(lambda: self._studio.load_recipe(self, recipe))

    async def send_start(self, timeout_s: float) -> None:
        self._command(lambda: self._studio.start(self))
        # The machine reports its water count about every 200 ms, idle included,
        # so the count of a brew that has poured nothing yet is heard first.
        self._send({"cmd": codes.WATER_VOLUME, "water_ml": 0.0})

    async def send_stop(self, timeout_s: float) -> None:
        self._command(lambda: self._studio.stop(self))

    @staticmethod
    def _command(send: Callable[[], None]) -> None:
        try:
            send()
        except MachineRefusedError as err:
            raise LinkRefusedError(err.command, err.code) from err
        except MachineNoReplyError as err:
            raise LinkNoReplyError(err.step) from err

    def _hear(self, event: MachineEvent) -> None:
        for decoded in self._notifications(event):
            self._send(decoded)

    def _send(self, decoded: Mapping[str, object]) -> None:
        task = asyncio.get_running_loop().create_task(self._deliver(decoded))
        self._pending.add(task)
        task.add_done_callback(self._pending.discard)

    def _notifications(self, event: MachineEvent) -> list[Mapping[str, object]]:
        """What the real machine sends for ``event``, as xbloom-py decodes it.

        Grinder started, watering started, stopped and time left have no
        notification of their own: the driver works them out, as it does on
        the machine.
        """
        detail = event.detail
        plain = _PLAIN_NOTIFICATIONS.get(event.kind)
        if plain is not None:
            return [{"cmd": plain}]
        match event.kind:
            case EventKind.WATER_LEVEL:
                return [{"cmd": LOW_WATER_CODE, "water_enough": 0 if detail.get("low") else 1}]
            case EventKind.POUR:
                return [{"cmd": codes.BLOOM, "pour_index": _int(detail.get("pour")) - 1}]
            case EventKind.WEIGHT:
                # In the simulator every gram in the cup is a millilitre poured.
                grams = detail.get("grams")
                return [
                    {"cmd": WEIGHT_CODE, "weight_g": grams},
                    {"cmd": codes.WATER_VOLUME, "water_ml": grams},
                ]
            case EventKind.BREW_ERROR:
                return self._fault(str(detail.get("reason")))
            case _:
                return []

    def _fault(self, reason: str) -> list[Mapping[str, object]]:
        if reason == BrewErrorReason.NO_WATER.value:
            # The low-water switch already went out when the tank read low.
            if self._studio.water_low:
                return []
            return [{"cmd": LOW_WATER_CODE, "water_enough": 0}]
        return [{"cmd": _FAULT_CODES[reason]}]

    async def _deliver(self, decoded: Mapping[str, object]) -> None:
        await self._on_notification(decoded)


def simulated_link_factory(studio: SimulatedStudio) -> LinkFactory:
    """A link factory for :class:`~finjan.driver.xbloom_driver.XBloomDriver` on ``studio``."""

    def make(on_notification: NotificationHandler) -> BleLink:
        return SimulatedLink(studio, on_notification)

    return make


def _int(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0
