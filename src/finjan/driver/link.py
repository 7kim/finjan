"""The Bluetooth link: the only Finjan code that reaches xbloom-py's Bluetooth client.

:class:`BleLink` is the seam the driver works through. :class:`XBloomLink`
implements it on xbloom-py's ``XBloomBleClient``; tests put a fake in its place,
so nothing in the test suite needs a real machine or a Bluetooth adapter.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from typing import Protocol

from xbloom.ble import (
    CMD_BREW_STOP,
    CMD_EXECUTE,
    NOTIFY_MACHINE_INFO,
    SETTLE_AFTER_ECHO_S,
    CommandRefused,
    NotTheMachine,
    XBloomBleClient,
    _build_frame,
    build_brew_frames,
    frame_command_code,
    refusal_code,
)

from finjan.driver.interface import (
    MachineConnectError,
    MachineHeldError,
    MachineNotFoundError,
    MachineUnavailableError,
)
from finjan.driver.recipe import BrewPlan, to_xbloom_recipe

log = logging.getLogger("finjan.driver")

NotificationHandler = Callable[[Mapping[str, object]], Awaitable[None]]
"""Called with each decoded notification the machine sends."""


class BleLink(Protocol):
    """One Bluetooth connection to the machine, opened at most once."""

    async def open(self) -> None:
        """Connect to the machine. Raises whatever the Bluetooth stack raises."""
        ...

    async def close(self) -> None:
        """Disconnect. Safe to call when not connected."""
        ...

    @property
    def is_connected(self) -> bool:
        """True while the link is actually up."""
        ...

    async def read_machine_info(self, timeout_s: float) -> Mapping[str, object] | None:
        """Ask the machine for its status reply, or None if it didn't answer in time."""
        ...

    async def send_recipe(self, plan: BrewPlan, timeout_s: float) -> None:
        """Send a recipe without starting it, one frame at a time, each sent once.

        Each frame waits up to
        ``timeout_s`` for the machine's answer before the next goes. Raises
        :class:`LinkRefusedError` or :class:`LinkNoReplyError` and sends nothing
        more.
        """
        ...

    async def send_start(self, timeout_s: float) -> None:
        """Start the recipe the machine was sent. Raises as :meth:`send_recipe` does."""
        ...

    async def send_stop(self, timeout_s: float) -> None:
        """Stop the brew that is running. Raises as :meth:`send_recipe` does."""
        ...


class LinkRefusedError(Exception):
    """The machine answered a frame with a refusal.

    Attributes:
        step: The frame's name, such as "recipe" or "execute".
        code: The raw 24-bit refusal field from the reply, 0 if it couldn't be read.
        unexplained: True for :data:`COMMAND_ERROR`, which carries no reason.
    """

    def __init__(self, step: str, code: int, *, unexplained: bool = False) -> None:
        super().__init__(f"The machine refused {step!r} (0x{code:06X})")
        self.step = step
        self.code = code
        self.unexplained = unexplained


class LinkNoReplyError(Exception):
    """The machine sent no answer to a frame, so whether it took it is unknown."""

    def __init__(self, step: str) -> None:
        super().__init__(f"The machine didn't answer {step!r}")
        self.step = step


LinkFactory = Callable[[NotificationHandler], BleLink]
"""Makes a fresh, unopened link that passes notifications to the handler."""


COMMAND_ERROR = 52000
"""Some machines refuse a command with this notification, and no reason, instead of the
command's own code (xbloom-py 0.9.0's changelog). The pinned 0.8.0 hears it as no answer."""

LATE_REPLY_S = 5.0
"""How long after an unanswered command the hub logs what it heard, to catch a late reply."""

LOAD_STEPS = ("bypass+dose", "set_cup", "recipe")
"""The frames that load a recipe, in order. The handshake went out on connect."""
START_STEP = "execute"
STOP_STEP = "stop"


def load_frames(plan: BrewPlan) -> list[tuple[str, bytes]]:
    """The frames that load ``plan``, named, in send order.

    These are xbloom-py's brew frames without the handshake, which went out on
    connect, and without execute, which is :data:`START_FRAME`: loading and
    starting are separate steps, as in the machine's own app.
    """
    frames = build_brew_frames(to_xbloom_recipe(plan))[1:4]
    return list(zip(LOAD_STEPS, frames, strict=True))


# xbloom-py builds these inside its own brew calls only, so the frames are made
# with its frame builder here: execute (8002) and the full brew stop (40519).
START_FRAME = _build_frame(CMD_EXECUTE)
STOP_FRAME = _build_frame(CMD_BREW_STOP)


class _ReplyKeepingClient(XBloomBleClient):
    """xbloom-py's client, keeping the last reply frame to each command.

    ``write_confirmed`` reports a refusal by its reason only; the driver needs
    the raw field too, to read every bit it carries (NFR-22, NFR-23).
    """

    def __init__(
        self,
        device_or_name: object,
        *,
        timeout: float,
        on_event: NotificationHandler,
    ) -> None:
        super().__init__(device_or_name, timeout=timeout, on_event=on_event)
        self.replies: dict[int, bytes] = {}
        self.heard: dict[int, tuple[float, bytes]] = {}
        """The last frame of each kind and when it came, to log when a command goes
        unanswered. Never the status reply: it holds the machine's serial number."""

    def note_reply(self, frame: bytes) -> None:
        code = frame_command_code(frame)
        if code is not None:
            # Kept before the waiter is told, so the raw frame is there when it wakes.
            self.replies[code] = bytes(frame)
            if code != NOTIFY_MACHINE_INFO:
                self.heard[code] = (time.monotonic(), bytes(frame))
        super().note_reply(frame)


class XBloomLink:
    """:class:`BleLink` on xbloom-py's ``XBloomBleClient``."""

    def __init__(
        self,
        device_or_name: object,
        on_notification: NotificationHandler,
        *,
        timeout_s: float = 15.0,
    ) -> None:
        self._client = _ReplyKeepingClient(
            device_or_name, timeout=timeout_s, on_event=on_notification
        )

    async def open(self) -> None:
        # XBloomBleClient connects in its async context entry; the driver needs
        # the link to outlive one ``async with`` block, so it enters directly.
        await self._client.__aenter__()

    async def close(self) -> None:
        await self._client.disconnect()

    @property
    def is_connected(self) -> bool:
        return self._client.is_connected

    async def read_machine_info(self, timeout_s: float) -> Mapping[str, object] | None:
        info = await self._client.read_status_snapshot(timeout=timeout_s)
        return dict(info) if info is not None else None

    async def send_recipe(self, plan: BrewPlan, timeout_s: float) -> None:
        for number, (step, frame) in enumerate(load_frames(plan)):
            if number:
                await asyncio.sleep(SETTLE_AFTER_ECHO_S)
            await self._send(step, frame, timeout_s)

    async def send_start(self, timeout_s: float) -> None:
        await self._send(START_STEP, START_FRAME, timeout_s)

    async def send_stop(self, timeout_s: float) -> None:
        await self._send(STOP_STEP, STOP_FRAME, timeout_s)

    async def _send(self, step: str, frame: bytes, timeout_s: float) -> None:
        """Send one frame once and wait for its answer (NFR-04: never re-sent)."""
        code = frame_command_code(frame)
        if code is not None:
            self._client.replies.pop(code, None)
        self._client.replies.pop(COMMAND_ERROR, None)
        sent_at = time.monotonic()
        try:
            accepted = await self._client.send_command(
                step,
                frame,
                timeout=timeout_s,
                max_attempts=1,
                retry_only_when_sleeping=False,
            )
        except CommandRefused as err:
            reply = self._client.replies.get(code) if code is not None else None
            raise LinkRefusedError(step, (refusal_code(reply) or 0) if reply else 0) from err
        except Exception as err:
            # The Bluetooth stack's own error, as when the link drops mid-command:
            # the frame may or may not have arrived (#117).
            raise LinkNoReplyError(step) from err
        if not accepted:
            asyncio.get_running_loop().call_later(LATE_REPLY_S, self._log_heard, step, sent_at)
        if not accepted and COMMAND_ERROR in self._client.replies:
            log.warning("The xBloom Studio answered %r with error %d", step, COMMAND_ERROR)
            raise LinkRefusedError(step, 0, unexplained=True)
        if not accepted:
            # No answer, or no way to read answers on this link: either way the
            # machine's side is unknown.
            raise LinkNoReplyError(step)

    def _log_heard(self, step: str, sent_at: float) -> None:
        heard = sorted(self._client.heard.items(), key=lambda kept: kept[1][0])
        log.warning(
            "No answer to %r. The last of each message from the xBloom Studio, in seconds "
            "from the send: %s",
            step,
            ", ".join(f"{at - sent_at:+.1f} {kind} {raw.hex()}" for kind, (at, raw) in heard)
            or "none",
        )


def xbloom_link_factory(device_or_name: object, *, timeout_s: float = 15.0) -> LinkFactory:
    """A factory for links to the machine at ``device_or_name``.

    ``device_or_name`` is a bleak ``BLEDevice`` or the machine's advertised
    Bluetooth name, as xbloom-py takes it.
    """

    def make(on_notification: NotificationHandler) -> BleLink:
        return XBloomLink(device_or_name, on_notification, timeout_s=timeout_s)

    return make


# The same words xbloom-py 0.8.0 reads as "busy" in ModeListener._classify_connect_error,
# plus the BlueZ and CoreBluetooth wordings for a link another client holds.
_HELD_WORDS = (
    "busy",
    "in use",
    "already connected",
    "connection limit",
    "too many connections",
)
# BlueZ refuses the notify subscription when another program on the hub itself
# holds it (xbloom-py, XBloomBleClient.brew).
_HELD_ON_HUB_WORDS = ("notify acquired", "notpermitted", "not permitted")
_NOT_FOUND_WORDS = (
    "not found",
    "no devices",
    "not discovered",
    "was not found",
)


def classify_connect_error(err: BaseException) -> MachineUnavailableError:
    """Turn whatever the Bluetooth stack raised on connect into a driver error.

    A machine held by another device usually stops advertising, so a held link
    often shows up only as "not found". That case gets
    :class:`MachineNotFoundError`, whose message names the held link as one
    likely cause. An error that says outright that the link is in use gets
    :class:`MachineHeldError`.
    """
    if isinstance(err, MachineUnavailableError):
        return err
    return _classify_by_type(err) or _classify_by_message(err)


def _classify_by_type(err: BaseException) -> MachineUnavailableError | None:
    if isinstance(err, NotTheMachine):
        return MachineConnectError(
            "A Bluetooth device answered at the machine's address, but it isn't the xBloom Studio."
        )
    if isinstance(err, ImportError):
        return MachineConnectError(
            "Bluetooth support isn't installed on the hub (xbloom-py's ble extra)."
        )
    if isinstance(err, TimeoutError):
        return MachineNotFoundError()
    return None


def _classify_by_message(err: BaseException) -> MachineUnavailableError:
    message = str(err).lower()
    if any(word in message for word in _HELD_ON_HUB_WORDS):
        return MachineHeldError(
            "Another program on the hub is holding the xBloom Studio's Bluetooth link. "
            "Only Finjan should connect to the machine."
        )
    if any(word in message for word in _HELD_WORDS):
        return MachineHeldError()
    if any(word in message for word in _NOT_FOUND_WORDS):
        return MachineNotFoundError()
    return MachineConnectError(f"Finjan couldn't connect to the xBloom Studio: {err}")
