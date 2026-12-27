"""The xBloom Studio driver: the one owner of the machine's Bluetooth link (NFR-05).

The machine takes one Bluetooth connection at a time, and Hakim's phone app
needs it too. So the driver opens the link only while something needs the
machine and lets it go afterwards, the way homebridge-xbloom does:

- :meth:`XBloomDriver.session` opens the link for a block of work and lets it
  go when the last block ends (after ``release_after_s``, default at once).
- :meth:`XBloomDriver.connect` holds the link open until :meth:`disconnect`,
  for work that spans many calls, such as a brew.

On every new link the driver reads the firmware version, logs it and warns when
it isn't the tested one (NFR-07). When another device holds the link, connect
raises :class:`MachineHeldError` or :class:`MachineNotFoundError`, never a
silent failure.
"""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Mapping

from finjan.driver.events import EventHub
from finjan.driver.firmware import check_firmware
from finjan.driver.interface import (
    EventKind,
    LinkState,
    MachineEvent,
    MachineStatus,
    MachineUnavailableError,
    RecipeData,
)
from finjan.driver.link import BleLink, LinkFactory, classify_connect_error

log = logging.getLogger("finjan.driver")

_COMMANDS_TICKET = "Loading, starting and stopping a recipe come with issue #11."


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
    """

    def __init__(
        self,
        link_factory: LinkFactory,
        *,
        release_after_s: float = 0.0,
        firmware_timeout_s: float = 3.0,
    ) -> None:
        self._link_factory = link_factory
        self._release_after_s = release_after_s
        self._firmware_timeout_s = firmware_timeout_s
        self._lock = asyncio.Lock()
        self._link: BleLink | None = None
        self._users = 0
        self._held = False
        self._release_task: asyncio.Task[None] | None = None
        self._events = EventHub()
        self._status = MachineStatus(link=LinkState.DISCONNECTED)

    # --- The interface ----------------------------------------------------

    async def connect(self) -> MachineStatus:
        await self._open()
        self._held = True
        return self.status()

    async def disconnect(self) -> None:
        self._held = False
        if self._users == 0:
            await self._close()

    def status(self) -> MachineStatus:
        link = self._link
        if link is not None and self._status.link is LinkState.CONNECTED and not link.is_connected:
            self._lost()
        return self._status

    async def load_recipe(self, recipe: RecipeData) -> None:
        raise NotImplementedError(_COMMANDS_TICKET)

    async def start(self) -> None:
        raise NotImplementedError(_COMMANDS_TICKET)

    async def stop(self) -> None:
        raise NotImplementedError(_COMMANDS_TICKET)

    def events(self) -> AsyncIterator[MachineEvent]:
        return self._events.subscribe()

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

    async def _release_if_idle(self) -> None:
        if self._users > 0 or self._held:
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

    async def _open(self) -> None:
        self._cancel_release()
        async with self._lock:
            if self._link is not None and self._link.is_connected:
                return
            if self._link is not None:
                await self._close_quietly(self._link)
                self._lost()
            self._set_status(MachineStatus(link=LinkState.CONNECTING))
            link = self._link_factory(self._on_notification)
            try:
                await link.open()
            except Exception as err:  # every Bluetooth failure is reported, none is silent
                await self._close_quietly(link)
                failure = classify_connect_error(err)
                self._fail(failure, err)
                raise failure from err
            self._link = link
            firmware = await self._read_firmware(link)
            self._set_status(
                MachineStatus(
                    link=LinkState.CONNECTED,
                    firmware_version=firmware,
                    firmware_tested=check_firmware(firmware),
                )
            )
            log.info("Connected to the xBloom Studio")
            self._events.emit(MachineEvent(EventKind.CONNECTED))
            self._events.emit(
                MachineEvent(
                    EventKind.FIRMWARE,
                    {"version": firmware, "tested": self._status.firmware_tested},
                )
            )

    async def _read_firmware(self, link: BleLink) -> str | None:
        try:
            info = await link.read_machine_info(self._firmware_timeout_s)
        except Exception as err:  # a failed read is logged; the link stays usable
            log.warning("Reading the machine's status reply failed: %s", err)
            return None
        if info is None:
            return None
        version = info.get("fw_version")
        return version if isinstance(version, str) else None

    async def _close(self, *, only_if_idle: bool = False) -> None:
        self._cancel_release()
        async with self._lock:
            if only_if_idle and (self._users > 0 or self._held):
                return  # someone started using the link while this waited
            link = self._link
            self._link = None
            if link is None:
                return
            await self._close_quietly(link)
            self._set_status(MachineStatus(link=LinkState.DISCONNECTED))
            log.info("Let go of the xBloom Studio's Bluetooth link")
            self._events.emit(MachineEvent(EventKind.DISCONNECTED))

    @staticmethod
    async def _close_quietly(link: BleLink) -> None:
        try:
            await link.close()
        except Exception as err:  # the link is given up either way
            log.debug("Closing the Bluetooth link failed: %r", err)

    def _lost(self) -> None:
        self._link = None
        self._set_status(
            MachineStatus(
                link=LinkState.DISCONNECTED,
                detail="The Bluetooth link to the xBloom Studio dropped.",
            )
        )
        log.warning("The Bluetooth link to the xBloom Studio dropped")
        self._events.emit(MachineEvent(EventKind.LINK_LOST))

    def _fail(self, failure: MachineUnavailableError, err: BaseException) -> None:
        self._set_status(MachineStatus(link=failure.state, detail=str(failure)))
        log.warning("Connecting to the xBloom Studio failed (%s): %r", failure.state, err)
        self._events.emit(
            MachineEvent(
                EventKind.CONNECT_FAILED,
                {"state": failure.state.value, "message": str(failure)},
            )
        )

    def _set_status(self, status: MachineStatus) -> None:
        self._status = status

    async def _on_notification(self, decoded: Mapping[str, object]) -> None:
        self._events.emit(MachineEvent(EventKind.MACHINE_NOTICE, dict(decoded)))
