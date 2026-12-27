"""Driver events reach every listener that subscribed before they happened."""

import asyncio

from finjan.driver.events import MAX_QUEUED_EVENTS, EventHub
from finjan.driver.interface import EventKind, MachineEvent

CONNECTED = MachineEvent(EventKind.CONNECTED)
DISCONNECTED = MachineEvent(EventKind.DISCONNECTED)


def test_every_listener_hears_each_event() -> None:
    async def scenario() -> None:
        hub = EventHub()
        first, second = hub.subscribe(), hub.subscribe()
        hub.emit(CONNECTED)
        assert await anext(first) == CONNECTED
        assert await anext(second) == CONNECTED

    asyncio.run(scenario())


def test_a_listener_hears_only_what_came_after_it_subscribed() -> None:
    async def scenario() -> None:
        hub = EventHub()
        hub.emit(CONNECTED)
        late = hub.subscribe()
        hub.emit(DISCONNECTED)
        assert await anext(late) == DISCONNECTED

    asyncio.run(scenario())


def test_a_closed_listener_stops() -> None:
    async def scenario() -> None:
        hub = EventHub()
        stream = hub.subscribe()
        await stream.aclose()
        await stream.aclose()  # twice is fine
        hub.emit(CONNECTED)
        async for _ in stream:
            raise AssertionError("a closed stream yields nothing")

    asyncio.run(scenario())


def test_a_listener_that_falls_behind_loses_the_oldest_events() -> None:
    async def scenario() -> None:
        hub = EventHub()
        stream = hub.subscribe()
        for index in range(MAX_QUEUED_EVENTS + 1):
            hub.emit(MachineEvent(EventKind.MACHINE_NOTICE, {"n": index}))
        first = await anext(stream)
        assert first.detail == {"n": 1}

    asyncio.run(scenario())
