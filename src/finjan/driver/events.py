"""Fan-out of driver events to any number of listeners."""

import asyncio
import logging
from collections.abc import AsyncIterator

from finjan.driver.interface import MachineEvent

log = logging.getLogger("finjan.driver.events")

MAX_QUEUED_EVENTS = 256
"""A listener that falls this far behind loses its oldest events."""


class Subscription(AsyncIterator[MachineEvent]):
    """One listener's stream. It hears every event emitted after it was made."""

    def __init__(self, hub: "EventHub") -> None:
        self._hub = hub
        self._queue: asyncio.Queue[MachineEvent] = asyncio.Queue(MAX_QUEUED_EVENTS)
        self._closed = False

    def put(self, event: MachineEvent) -> None:
        if self._queue.full():
            self._queue.get_nowait()
            log.warning("A driver event listener fell behind and lost an event")
        self._queue.put_nowait(event)

    async def __anext__(self) -> MachineEvent:
        if self._closed:
            raise StopAsyncIteration
        return await self._queue.get()

    async def aclose(self) -> None:
        """Stop listening."""
        self._closed = True
        self._hub.unsubscribe(self)


class EventHub:
    """Sends each event to every open subscription."""

    def __init__(self) -> None:
        self._subscriptions: list[Subscription] = []

    def subscribe(self) -> Subscription:
        subscription = Subscription(self)
        self._subscriptions.append(subscription)
        return subscription

    def unsubscribe(self, subscription: Subscription) -> None:
        if subscription in self._subscriptions:
            self._subscriptions.remove(subscription)

    def emit(self, event: MachineEvent) -> None:
        for subscription in list(self._subscriptions):
            subscription.put(event)
