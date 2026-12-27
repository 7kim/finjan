"""The Bluetooth link: the only Finjan code that reaches xbloom-py's Bluetooth client.

:class:`BleLink` is the seam the driver works through. :class:`XBloomLink`
implements it on xbloom-py's ``XBloomBleClient``; tests put a fake in its place,
so nothing in the test suite needs a real machine or a Bluetooth adapter.
"""

from collections.abc import Awaitable, Callable, Mapping
from typing import Protocol

from xbloom.ble import NotTheMachine, XBloomBleClient

from finjan.driver.interface import (
    MachineConnectError,
    MachineHeldError,
    MachineNotFoundError,
    MachineUnavailableError,
)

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


LinkFactory = Callable[[NotificationHandler], BleLink]
"""Makes a fresh, unopened link that passes notifications to the handler."""


class XBloomLink:
    """:class:`BleLink` on xbloom-py's ``XBloomBleClient``."""

    def __init__(
        self,
        device_or_name: object,
        on_notification: NotificationHandler,
        *,
        timeout_s: float = 15.0,
    ) -> None:
        self._client = XBloomBleClient(device_or_name, timeout=timeout_s, on_event=on_notification)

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
