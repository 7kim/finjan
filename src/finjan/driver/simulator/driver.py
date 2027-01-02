"""The simulated driver: the machine driver interface on a :class:`SimulatedStudio`.

It behaves like the real driver from the outside: it opens the machine's one
link only when something needs it and lets it go afterwards (NFR-05), reads
and checks the firmware on every new link (NFR-07), and raises the same
errors for a held link, a missing machine and a refused command.
"""

import asyncio
import dataclasses
import logging
from collections.abc import AsyncIterator

from finjan.driver.events import EventHub
from finjan.driver.firmware import check_firmware
from finjan.driver.interface import (
    EventKind,
    LinkState,
    MachineEvent,
    MachineStatus,
    MachineUnavailableError,
    RecipeData,
    WaterListener,
)
from finjan.driver.simulator.studio import SimulatedStudio

log = logging.getLogger("finjan.driver.simulator")

_BREW_ENDS = frozenset({EventKind.BREW_FINISHED, EventKind.BREW_STOPPED, EventKind.BREW_ERROR})


class SimulatedDriver:
    """A machine driver for a simulated xBloom Studio, with no Bluetooth at all.

    Args:
        studio: The simulated machine. A fresh one on standby, with the tested
            firmware, when not given.
        release_after_s: How long an idle link stays open, as for the real driver.
    """

    def __init__(
        self, studio: SimulatedStudio | None = None, *, release_after_s: float = 0.0
    ) -> None:
        self.studio = studio or SimulatedStudio()
        self._events = EventHub()
        self._water_listener: WaterListener | None = None
        self._held = False
        self._brew_needs_link = False
        self._release_after_s = release_after_s
        self._release_timer: asyncio.TimerHandle | None = None
        self._status = MachineStatus(link=LinkState.DISCONNECTED)

    # --- The interface ----------------------------------------------------

    async def connect(self) -> MachineStatus:
        self._open()
        self._held = True
        return self.status()

    async def release(self) -> None:
        self._held = False
        self._release_if_idle()

    async def disconnect(self) -> None:
        self._held = False
        self._let_go()

    def status(self) -> MachineStatus:
        if not self._connected:
            return self._status
        return dataclasses.replace(
            self._status,
            machine_state=self.studio.state,
            water_low=self.studio.water_low,
        )

    async def load_recipe(self, recipe: RecipeData) -> None:
        self._open()
        try:
            self.studio.load_recipe(self, recipe)
        finally:
            self._release_if_idle()

    async def start(self) -> None:
        self._open()
        try:
            self.studio.start(self)
        except Exception:
            self._release_if_idle()
            raise
        # The brew keeps the link until it ends, so its events are heard.
        self._brew_needs_link = True

    async def stop(self) -> None:
        self._open()
        try:
            self.studio.stop(self)
        finally:
            self._release_if_idle()

    def events(self) -> AsyncIterator[MachineEvent]:
        return self._events.subscribe()

    def hear_water(self, listener: WaterListener) -> None:
        self._water_listener = listener

    def _tell_water(self) -> None:
        if self._water_listener is not None:
            self._water_listener(self.studio.water_low)

    # --- The link ---------------------------------------------------------

    @property
    def _connected(self) -> bool:
        return self.studio.has_link(self)

    def _open(self) -> None:
        self._cancel_release()
        if self._connected:
            return
        self._status = self._status.without_link(LinkState.CONNECTING)
        try:
            self.studio.open_link(self, self._hear, self._lost)
        except MachineUnavailableError as failure:
            self._status = self._status.without_link(failure.state, str(failure))
            log.warning("Connecting to the simulated xBloom Studio failed (%s)", failure.state)
            self._events.emit(
                MachineEvent(
                    EventKind.CONNECT_FAILED,
                    {"state": failure.state.value, "message": str(failure)},
                )
            )
            raise
        firmware = self.studio.firmware_version
        tested = check_firmware(firmware)
        self._status = MachineStatus(
            link=LinkState.CONNECTED, firmware_version=firmware, firmware_tested=tested
        )
        self._tell_water()
        self._events.emit(MachineEvent(EventKind.CONNECTED))
        self._events.emit(MachineEvent(EventKind.FIRMWARE, {"version": firmware, "tested": tested}))

    def _release_if_idle(self) -> None:
        if self._held:
            return
        if self._release_after_s <= 0:
            self._let_go()
            return
        self._cancel_release()
        loop = asyncio.get_running_loop()
        self._release_timer = loop.call_later(self._release_after_s, self._let_go)

    def _cancel_release(self) -> None:
        if self._release_timer is not None:
            self._release_timer.cancel()
            self._release_timer = None

    def _let_go(self) -> None:
        self._cancel_release()
        if self._held or self._brew_needs_link or not self._connected:
            return
        self.studio.close_link(self)
        self._status = self._status.without_link(LinkState.DISCONNECTED)
        self._events.emit(MachineEvent(EventKind.DISCONNECTED))

    def _hear(self, event: MachineEvent) -> None:
        if event.kind is EventKind.WATER_LEVEL:
            self._tell_water()
        self._events.emit(event)
        if event.kind in _BREW_ENDS:
            self._brew_needs_link = False
            self._release_if_idle()

    def _lost(self) -> None:
        self._brew_needs_link = False
        self._status = self._status.without_link(
            LinkState.DISCONNECTED, "The Bluetooth link to the xBloom Studio dropped."
        )
        log.warning("The link to the simulated xBloom Studio dropped")
        self._events.emit(MachineEvent(EventKind.LINK_LOST))
