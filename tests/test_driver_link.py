"""The Bluetooth link on xbloom-py, and how connect failures are read."""

import asyncio
import importlib.util
from collections.abc import Mapping

import pytest
from xbloom.ble import NotTheMachine

from finjan.driver.interface import (
    LinkState,
    MachineConnectError,
    MachineHeldError,
    MachineNotFoundError,
    MachineUnavailableError,
)
from finjan.driver.link import (
    LinkNoReplyError,
    XBloomLink,
    classify_connect_error,
    xbloom_link_factory,
)
from finjan.driver.xbloom_driver import XBloomDriver


async def ignore(_decoded: Mapping[str, object]) -> None:
    return None


@pytest.mark.parametrize(
    ("err", "expected", "state"),
    [
        (RuntimeError("[org.bluez.Error.InProgress] Device busy"), MachineHeldError, "held"),
        (RuntimeError("Device is already connected to another central"), MachineHeldError, "held"),
        (OSError("Connection limit reached"), MachineHeldError, "held"),
        (RuntimeError("Peripheral in use"), MachineHeldError, "held"),
        (RuntimeError("[org.bluez.Error.NotPermitted] Notify acquired"), MachineHeldError, "hub"),
        (
            RuntimeError("xBloom machine 'XBLOOM 1' not found via BLE scan"),
            MachineNotFoundError,
            "",
        ),
        (RuntimeError("Device with address AA:BB was not found."), MachineNotFoundError, ""),
        (TimeoutError(), MachineNotFoundError, ""),
        (NotTheMachine("AA:BB"), MachineConnectError, "not the machine"),
        (ModuleNotFoundError("No module named 'bleak'"), MachineConnectError, "not installed"),
        (RuntimeError("le-connection-abort-by-remote"), MachineConnectError, "abort"),
    ],
)
def test_classify_connect_error(
    err: BaseException, expected: type[MachineUnavailableError], state: str
) -> None:
    result = classify_connect_error(err)
    assert type(result) is expected
    message = str(result)
    if state == "held":
        assert "held by another device" in message
        assert result.state is LinkState.HELD_ELSEWHERE
    elif state == "hub":
        assert "Another program on the hub" in message
    elif state == "not the machine":
        assert "isn't the xBloom Studio" in message
    elif state == "not installed":
        assert "Bluetooth support isn't installed" in message
    elif state == "abort":
        assert "le-connection-abort-by-remote" in message
        assert result.state is LinkState.FAILED
    else:
        assert result.state is LinkState.NOT_FOUND


def test_a_driver_error_passes_through_unchanged() -> None:
    err = MachineHeldError("custom")
    assert classify_connect_error(err) is err


class FakeClient:
    """Stands in for xbloom-py's XBloomBleClient."""

    def __init__(self, info: dict[str, object] | None) -> None:
        self.info = info
        self.entered = 0
        self.disconnected = 0
        self.is_connected = False
        self.timeouts: list[float] = []

    async def __aenter__(self) -> "FakeClient":
        self.entered += 1
        self.is_connected = True
        return self

    async def disconnect(self) -> None:
        self.disconnected += 1
        self.is_connected = False

    async def read_status_snapshot(self, timeout: float = 3.0) -> dict[str, object] | None:
        self.timeouts.append(timeout)
        return self.info


def test_the_xbloom_link_drives_the_xbloom_client(monkeypatch: pytest.MonkeyPatch) -> None:
    link = XBloomLink("XBLOOM TEST", ignore, timeout_s=1.0)
    assert link.is_connected is False
    client = FakeClient({"cmd": 40521, "fw_version": "V12.0D.500"})
    monkeypatch.setattr(link, "_client", client)

    async def scenario() -> None:
        await link.open()
        assert link.is_connected is True
        info = await link.read_machine_info(2.5)
        assert info == {"cmd": 40521, "fw_version": "V12.0D.500"}
        await link.close()

    asyncio.run(scenario())
    assert (client.entered, client.disconnected, client.timeouts) == (1, 1, [2.5])
    assert link.is_connected is False


def test_the_xbloom_link_passes_on_no_reply(monkeypatch: pytest.MonkeyPatch) -> None:
    link = XBloomLink("XBLOOM TEST", ignore)
    monkeypatch.setattr(link, "_client", FakeClient(None))
    assert asyncio.run(link.read_machine_info(1.0)) is None


def test_a_bluetooth_error_during_a_command_is_no_reply(monkeypatch: pytest.MonkeyPatch) -> None:
    """The link dropped mid-command, so whether the machine took it is unknown (#117)."""

    async def broken(*_args: object, **_kwargs: object) -> bool:
        raise OSError("Not connected")

    link = XBloomLink("XBLOOM TEST", ignore)
    monkeypatch.setattr(link._client, "send_command", broken)
    with pytest.raises(LinkNoReplyError) as caught:
        asyncio.run(link.send_start(1.0))
    assert caught.value.step == "execute"


def test_closing_an_unopened_xbloom_link_does_nothing() -> None:
    asyncio.run(XBloomLink("XBLOOM TEST", ignore).close())


def test_the_factory_makes_xbloom_links() -> None:
    make = xbloom_link_factory("XBLOOM TEST", timeout_s=2.0)
    assert isinstance(make(ignore), XBloomLink)


@pytest.mark.skipif(
    importlib.util.find_spec("bleak") is not None,
    reason="bleak is installed, so a connect would really scan for the machine",
)
def test_without_bluetooth_support_the_driver_says_so() -> None:
    driver = XBloomDriver(xbloom_link_factory("XBLOOM TEST", timeout_s=0.1))
    with pytest.raises(MachineConnectError, match="Bluetooth support isn't installed"):
        asyncio.run(driver.connect())
    assert driver.status().link is LinkState.FAILED
