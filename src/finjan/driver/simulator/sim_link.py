"""A simulated Bluetooth link, so the real driver can run against the simulated machine.

``XBloomDriver(simulated_link_factory(studio))`` connects to a
:class:`SimulatedStudio` the way it connects to the real one: it opens the
link, reads the firmware from the machine's status reply, and sees a held
link or a missing machine as the same errors. It also hears the machine's
low-water switch, decoded the way xbloom-py decodes it.

Brew commands over this link come with #11, when the real driver sends them.
"""

import asyncio
from collections.abc import Mapping

from finjan.driver.interface import EventKind, MachineEvent
from finjan.driver.link import BleLink, LinkFactory, NotificationHandler
from finjan.driver.simulator.studio import MODEL, SimulatedStudio

# xbloom-py's codes for the status reply and the low-water notification.
STATUS_REPLY_CODE = 40521
LOW_WATER_CODE = 40522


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
        }

    def _hear(self, event: MachineEvent) -> None:
        if event.kind is not EventKind.WATER_LEVEL:
            return
        decoded = {"cmd": LOW_WATER_CODE, "water_enough": 0 if event.detail.get("low") else 1}
        task = asyncio.get_running_loop().create_task(self._deliver(decoded))
        self._pending.add(task)
        task.add_done_callback(self._pending.discard)

    async def _deliver(self, decoded: Mapping[str, object]) -> None:
        await self._on_notification(decoded)


def simulated_link_factory(studio: SimulatedStudio) -> LinkFactory:
    """A link factory for :class:`~finjan.driver.xbloom_driver.XBloomDriver` on ``studio``."""

    def make(on_notification: NotificationHandler) -> BleLink:
        return SimulatedLink(studio, on_notification)

    return make
