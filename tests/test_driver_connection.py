"""The driver owns the one Bluetooth link: it connects only when needed (NFR-05)."""

import asyncio
import logging
from collections.abc import AsyncIterator

import pytest

from finjan.driver.events import Subscription
from finjan.driver.interface import (
    EventKind,
    LinkState,
    MachineDriver,
    MachineEvent,
    MachineHeldError,
    MachineNotFoundError,
)
from finjan.driver.xbloom_driver import XBloomDriver
from tests.fake_link import FakeLinkFactory, LinkScript


def drain(events: list[MachineEvent], stream: AsyncIterator[MachineEvent]) -> None:
    """Move every queued event from a subscription into ``events``."""
    assert isinstance(stream, Subscription)
    while not stream._queue.empty():
        events.append(stream._queue.get_nowait())


def kinds(events: list[MachineEvent]) -> list[EventKind]:
    return [event.kind for event in events]


def test_the_xbloom_driver_implements_the_interface() -> None:
    driver: MachineDriver = XBloomDriver(FakeLinkFactory())
    assert isinstance(driver, MachineDriver)


def test_a_new_driver_has_no_link() -> None:
    factory = FakeLinkFactory()
    driver = XBloomDriver(factory)
    assert driver.status().link is LinkState.DISCONNECTED
    assert factory.links == []


def test_connect_opens_the_link_reads_the_firmware_and_holds_it() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        stream = driver.events()
        status = await driver.connect()
        assert status.link is LinkState.CONNECTED
        assert status.firmware_version == "V12.0D.500"
        assert status.firmware_tested is True
        assert len(factory.open_links) == 1

        # A session while connected reuses the link and leaves it open.
        async with driver.session():
            pass
        assert len(factory.links) == 1
        assert driver.status().link is LinkState.CONNECTED

        await driver.disconnect()
        assert driver.status().link is LinkState.DISCONNECTED
        assert factory.open_links == []

        events: list[MachineEvent] = []
        drain(events, stream)
        assert kinds(events) == [EventKind.CONNECTED, EventKind.FIRMWARE, EventKind.DISCONNECTED]
        assert events[1].detail == {"version": "V12.0D.500", "tested": True}

    asyncio.run(scenario())


def test_a_session_lets_the_link_go_when_it_ends() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        async with driver.session() as status:
            assert status.link is LinkState.CONNECTED
            assert len(factory.open_links) == 1
        assert factory.open_links == []
        assert factory.links[0].closed == 1
        assert driver.status().link is LinkState.DISCONNECTED

    asyncio.run(scenario())


def test_nested_and_concurrent_sessions_share_one_link() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory)

        async def use() -> None:
            async with driver.session():
                await asyncio.sleep(0.01)

        async with driver.session():
            await asyncio.gather(use(), use(), use())
            assert len(factory.links) == 1
            assert len(factory.open_links) == 1
        assert factory.open_links == []
        assert len(factory.links) == 1

    asyncio.run(scenario())


def test_disconnect_waits_for_running_sessions() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        await driver.connect()
        async with driver.session():
            await driver.disconnect()
            assert len(factory.open_links) == 1
        assert factory.open_links == []

    asyncio.run(scenario())


def test_disconnect_without_a_link_does_nothing() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        await driver.disconnect()
        assert driver.status().link is LinkState.DISCONNECTED

    asyncio.run(scenario())


def test_an_idle_link_waits_release_after_s_before_it_goes() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory, release_after_s=0.05)
        async with driver.session():
            pass
        assert len(factory.open_links) == 1  # still open for a moment

        async with driver.session():  # reused, not reconnected
            pass
        assert len(factory.links) == 1

        await asyncio.sleep(0.1)
        assert factory.open_links == []
        assert driver.status().link is LinkState.DISCONNECTED

    asyncio.run(scenario())


def test_a_session_that_starts_as_the_linger_ends_keeps_the_link() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory, release_after_s=0.01)
        async with driver.session():
            pass
        await asyncio.sleep(0.01)  # the release is due now
        async with driver.session():
            await asyncio.sleep(0.05)
            assert len(factory.open_links) == 1
        await asyncio.sleep(0.05)
        assert factory.open_links == []

    asyncio.run(scenario())


def test_the_linger_does_not_close_a_link_held_by_connect() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory, release_after_s=0.01)
        async with driver.session():
            pass
        await driver.connect()
        await asyncio.sleep(0.05)
        assert len(factory.open_links) == 1
        await driver.disconnect()
        assert factory.open_links == []

    asyncio.run(scenario())


def test_an_explicit_disconnect_skips_the_linger() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory, release_after_s=60)
        await driver.connect()
        await driver.disconnect()
        assert factory.open_links == []

    asyncio.run(scenario())


def test_a_dropped_link_is_reported_and_the_next_session_reconnects(
    caplog: pytest.LogCaptureFixture,
) -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        stream = driver.events()
        await driver.connect()
        factory.links[0].drop()

        with caplog.at_level(logging.WARNING, logger="finjan.driver"):
            status = driver.status()
        assert status.link is LinkState.DISCONNECTED
        assert status.detail == "The Bluetooth link to the xBloom Studio dropped."
        assert "dropped" in caplog.text

        async with driver.session() as again:
            assert again.link is LinkState.CONNECTED
        assert len(factory.links) == 2

        events: list[MachineEvent] = []
        drain(events, stream)
        assert EventKind.LINK_LOST in kinds(events)

    asyncio.run(scenario())


def test_a_link_found_dropped_on_open_is_closed_and_replaced() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        await driver.connect()
        factory.links[0].drop()
        await driver.connect()  # notices the drop itself, without status()
        assert len(factory.links) == 2
        assert factory.links[0].closed == 1
        assert driver.status().link is LinkState.CONNECTED

    asyncio.run(scenario())


def test_a_held_link_gives_a_clear_error_and_status() -> None:
    factory = FakeLinkFactory(
        LinkScript(open_error=RuntimeError("[org.bluez.Error.InProgress] Device busy")),
    )

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        stream = driver.events()
        with pytest.raises(MachineHeldError, match="held by another device"):
            await driver.connect()
        status = driver.status()
        assert status.link is LinkState.HELD_ELSEWHERE
        assert status.detail is not None
        assert "xBloom app" in status.detail
        assert factory.links[0].closed == 1  # nothing left half open

        events: list[MachineEvent] = []
        drain(events, stream)
        assert kinds(events) == [EventKind.CONNECT_FAILED]
        assert events[0].detail["state"] == "held_elsewhere"

    asyncio.run(scenario())


def test_a_held_link_fails_a_session_without_leaving_it_counted() -> None:
    factory = FakeLinkFactory(LinkScript(open_error=RuntimeError("device in use")))

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        with pytest.raises(MachineHeldError):
            async with driver.session():
                pytest.fail("the block must not run without a link")
        async with driver.session() as status:  # works once the phone lets go
            assert status.link is LinkState.CONNECTED

    asyncio.run(scenario())


def test_a_machine_that_does_not_answer_names_the_held_link_as_a_cause() -> None:
    factory = FakeLinkFactory(
        LinkScript(open_error=RuntimeError("xBloom machine 'XBLOOM' not found via BLE scan")),
    )

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        with pytest.raises(MachineNotFoundError, match="xBloom app"):
            await driver.connect()
        assert driver.status().link is LinkState.NOT_FOUND

    asyncio.run(scenario())


def test_a_failed_close_after_a_failed_open_is_not_raised() -> None:
    factory = FakeLinkFactory(
        LinkScript(open_error=TimeoutError(), close_error=RuntimeError("already gone")),
    )

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        with pytest.raises(MachineNotFoundError):
            await driver.connect()

    asyncio.run(scenario())


def test_a_failed_close_still_lets_the_link_go() -> None:
    factory = FakeLinkFactory(LinkScript(close_error=RuntimeError("already gone")))

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        await driver.connect()
        await driver.disconnect()
        assert driver.status().link is LinkState.DISCONNECTED

    asyncio.run(scenario())


def test_machine_notifications_become_events() -> None:
    factory = FakeLinkFactory()

    async def scenario() -> None:
        driver = XBloomDriver(factory)
        await driver.connect()
        stream = driver.events()
        await factory.links[0].notify({"cmd": 8023, "activity": 1})
        event = await asyncio.wait_for(anext(stream), 1)
        assert event == MachineEvent(EventKind.MACHINE_NOTICE, {"cmd": 8023, "activity": 1})

    asyncio.run(scenario())


@pytest.mark.parametrize("command", ["load_recipe", "start", "stop"])
def test_commands_wait_for_issue_11(command: str) -> None:
    driver = XBloomDriver(FakeLinkFactory())

    async def scenario() -> None:
        if command == "load_recipe":
            await driver.load_recipe({})
        elif command == "start":
            await driver.start()
        else:
            await driver.stop()

    with pytest.raises(NotImplementedError, match="#11"):
        asyncio.run(scenario())
