"""One brew at a time, from a first-come queue (FR-02, NFR-05, R-04).

Two people share one machine, so every surface asks for a brew here rather
than calling :class:`~finjan.core.brewing.Brewer` itself:

- Only one brew runs at a time. The queue hands a request to the brew action
  only when the one before it has ended: finished, stopped or failed.
- A request made while the machine is busy waits, in the order received.
- :meth:`BrewQueue.state` gives the busy state and the queue, for any surface.
- A waiting request can be cancelled by the profile that made it.

Each request runs the whole brew action at its turn, so the limits check, the
ready check (FR-02 asks for it to run again before a queued brew starts) and
the standby check all see the machine as it is then, not as it was when the
request was made.

When a brew ends with a machine problem whose cause or aftermath Finjan can't
see (a fault during the brew, a dropped link, no answer, a driver error), the
requests waiting behind it are not started: each ends as ``not_started`` with a
message, and the person asks again once the machine is checked. The same goes
after a whole-bean stop (#16) or a stop the machine didn't take. Finjan never
goes on to the next brew by itself after such a problem (NFR-04). A request
that failed before the machine did anything (limits, no local copy, the ready
check, off the standby screen, a refusal) doesn't stop the queue; the next one
gets its turn.

The queue lives in memory. Requests are not saved until their turn, when the
brew action writes them to history; a hub restart empties the queue, and a brew
that was starting or running then is recorded as interrupted when the hub
starts again, never resumed (#40, decision 0025).

See ``docs/decisions/0014-one-brew-queue.md``.
"""

import asyncio
import itertools
import logging
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum

from finjan.core.brewing.brew import Brewer, BrewNotRunningError, BrewRun, ReadyCheck
from finjan.core.brewing.history import BrewFailure, BrewRecord, StopReason
from finjan.core.errors import CoreError, ErrorCode
from finjan.core.machine import MachineStatus, MachineStatusSource
from finjan.core.recipes import OneTimeChange
from finjan.core.sync.local import DEFAULT_PROFILE

log = logging.getLogger(__name__)

CANCELLED_MESSAGE = "This brew was cancelled before it started."
"""What any surface shows for a request its maker cancelled."""

NOT_STARTED_MESSAGE = (
    "Finjan didn't start this brew, because the brew before it ended with a machine "
    "problem. Check the machine, then ask again."
)
"""What any surface shows for a request held back after a machine problem (NFR-04)."""

STOPS_THE_QUEUE = frozenset(
    {
        BrewFailure.MACHINE_ERROR,
        BrewFailure.LINK_LOST,
        BrewFailure.NO_REPLY,
        BrewFailure.DRIVER_ERROR,
        BrewFailure.STOP_FAILED,
    }
)
"""Failures after which nothing waiting is started: the machine's state is unknown."""


def _stops_the_queue(record: BrewRecord) -> bool:
    """True when nothing waiting may start after ``record``.

    A whole-bean stop (decision 0015) leaves wet whole beans in the dripper,
    so it holds back the queue too, until the person has emptied it and asks
    again.
    """
    return record.failure in STOPS_THE_QUEUE or record.stop_reason is StopReason.WHOLE_BEANS


class RequestStatus(StrEnum):
    """Where a brew request stands in the queue."""

    WAITING = "waiting"
    """In the queue, behind the running brew."""
    RUNNING = "running"
    """Its turn: the brew action is checking, starting or following it."""
    DONE = "done"
    """The brew action ran it. Its brew in history says how it ended."""
    CANCELLED = "cancelled"
    """Its maker cancelled it while it waited."""
    NOT_STARTED = "not_started"
    """Held back, because the brew before it ended with a machine problem."""


@dataclass(frozen=True)
class QueuedBrew:
    """One brew request, as any surface reads it."""

    request_id: int
    profile: str
    """Who asked: the profile that may cancel it."""
    account_recipe_id: str
    requested_at: datetime
    status: RequestStatus
    position: int | None
    """0 for the running brew, 1 for the next one to run, and so on. None once
    the request has left the queue."""
    brew_id: int | None
    """The brew in history, once its turn came. None while it waits, and for a
    request that was cancelled or not started."""
    message: str | None
    """Why a request left the queue without running. None otherwise; the brew in
    history carries the message for a brew that ran."""
    change: OneTimeChange | None = None
    """What was asked for instead of the recipe as saved (#171). None after a restart."""


@dataclass(frozen=True)
class QueueState:
    """The machine's busy state and the queue, at one moment."""

    running: QueuedBrew | None
    """The brew whose turn it is, from its checks until it ends."""
    waiting: tuple[QueuedBrew, ...]
    """The requests behind it, first come first."""

    @property
    def busy(self) -> bool:
        """True while a brew has the machine."""
        return self.running is not None


class RequestNotFoundError(CoreError):
    """No request has that id."""

    code = ErrorCode.BREW_REQUEST_NOT_FOUND

    def __init__(self, request_id: int) -> None:
        self.request_id = request_id
        super().__init__(f"Finjan has no brew request {request_id}.")


class NotYourRequestError(CoreError):
    """Someone other than its maker tried to cancel a request."""

    code = ErrorCode.NOT_YOUR_BREW_REQUEST

    def __init__(self, request_id: int) -> None:
        self.request_id = request_id
        super().__init__("Only the person who asked for this brew can cancel it.")


class NotYourBrewToStopError(CoreError):
    """Someone other than the person whose brew is running tried to stop it (#36)."""

    code = ErrorCode.NOT_YOUR_BREW_TO_STOP

    def __init__(self, brew_id: int) -> None:
        self.brew_id = brew_id
        super().__init__(
            "Only the person whose brew this is can stop it from a phone. "
            "Anyone can stop it on the Pi's screen."
        )


class RequestNotWaitingError(CoreError):
    """The request has left the queue, so it can't be cancelled."""

    code = ErrorCode.BREW_REQUEST_NOT_WAITING

    def __init__(self, request_id: int, status: RequestStatus) -> None:
        self.request_id = request_id
        self.status = status
        if status is RequestStatus.RUNNING:
            text = "This brew has already started, so it can't be taken out of the queue."
        else:
            text = "This brew isn't waiting any more, so there is nothing to cancel."
        super().__init__(text)


def _now() -> datetime:
    return datetime.now(UTC)


class BrewTicket:
    """One brew request, for whoever made it.

    ``await ticket.started()`` waits for its turn and gives the brew as the
    brew action started it, or None if it never got a turn. ``await
    ticket.ended()`` gives how the brew ended, as saved in history, or None.
    """

    def __init__(  # noqa: PLR0913, PLR0917 - each is part of the request
        self,
        request_id: int,
        profile: str,
        account_recipe_id: str,
        requested_at: datetime,
        loop: asyncio.AbstractEventLoop,
        change: OneTimeChange | None = None,
    ) -> None:
        self.request_id = request_id
        self.change = change
        """Another dose and ratio for this one cup (#171)."""
        self.profile = profile
        self.account_recipe_id = account_recipe_id
        self.requested_at = requested_at
        self._status = RequestStatus.WAITING
        self._brew_id: int | None = None
        self._message: str | None = None
        self._started: asyncio.Future[BrewRun | None] = loop.create_future()
        self._ended: asyncio.Future[BrewRecord | None] = loop.create_future()

    @property
    def status(self) -> RequestStatus:
        return self._status

    @property
    def brew_id(self) -> int | None:
        return self._brew_id

    @property
    def message(self) -> str | None:
        return self._message

    async def started(self) -> BrewRun | None:
        """Wait for this request's turn. None if it was cancelled or not started."""
        return await asyncio.shield(self._started)

    async def ended(self) -> BrewRecord | None:
        """Wait for this request's brew to end. None if it never ran."""
        return await asyncio.shield(self._ended)

    def view(self, position: int | None = None) -> QueuedBrew:
        return QueuedBrew(
            request_id=self.request_id,
            profile=self.profile,
            account_recipe_id=self.account_recipe_id,
            requested_at=self.requested_at,
            status=self._status,
            position=position,
            brew_id=self._brew_id,
            message=self._message,
            change=self.change,
        )

    # --- Moved on by the queue only ---------------------------------------

    def _run(self) -> None:
        self._status = RequestStatus.RUNNING

    def _brew_started(self, run: BrewRun) -> None:
        self._brew_id = run.brew_id
        self._started.set_result(run)

    def _brew_ended(self, record: BrewRecord) -> None:
        self._status = RequestStatus.DONE
        self._ended.set_result(record)

    def _leave(self, status: RequestStatus, message: str) -> None:
        self._status = status
        self._message = message
        for future in (self._started, self._ended):
            if not future.done():
                future.set_result(None)

    def _broke(self, error: BaseException) -> None:
        self._status = RequestStatus.DONE
        for future in (self._started, self._ended):
            if not future.done():
                future.set_exception(error)


class BrewQueue:
    """Runs brew requests on one machine, one at a time, first come first.

    Args:
        brewer: The brew action. The queue is the only caller of its ``brew``.
        clock: The time now, in UTC. Tests pass a fixed one.
        first_request_id: The id of the first request. The hub starts it above
            every id an idempotency key still holds (#19), so an id from an
            earlier hub run never names a new request.
    """

    def __init__(
        self,
        brewer: Brewer,
        *,
        clock: Callable[[], datetime] = _now,
        first_request_id: int = 1,
    ) -> None:
        self._brewer = brewer
        self._clock = clock
        self._ids = itertools.count(first_request_id)
        self._tickets: dict[int, BrewTicket] = {}
        self._waiting: deque[BrewTicket] = deque()
        self._running: BrewTicket | None = None
        self._worker: asyncio.Task[None] | None = None

    @property
    def ready_check(self) -> ReadyCheck:
        """The ready check the brew action runs at each request's turn (#28)."""
        return self._brewer.ready_check

    def request(
        self,
        account_recipe_id: str,
        profile: str = DEFAULT_PROFILE,
        change: OneTimeChange | None = None,
    ) -> BrewTicket:
        """Ask for a brew of a synced recipe. Call it from the hub's event loop.

        The request runs at once when the machine is free, and otherwise waits
        its turn. It never raises for a problem with the recipe or the machine:
        those come back on the ticket, as the brew action saved them.
        """
        loop = asyncio.get_running_loop()
        ticket = BrewTicket(
            next(self._ids), profile, account_recipe_id, self._clock(), loop, change
        )
        self._tickets[ticket.request_id] = ticket
        self._waiting.append(ticket)
        if self._worker is None:
            self._next_turn()
            self._worker = loop.create_task(self._work())
        else:
            log.info(
                "Brew request %s for %r waits at position %s",
                ticket.request_id,
                account_recipe_id,
                len(self._waiting),
            )
        return ticket

    def state(self) -> QueueState:
        """The busy state and the queue, as they stand now."""
        running = None if self._running is None else self._running.view(position=0)
        waiting = tuple(
            ticket.view(position=place) for place, ticket in enumerate(self._waiting, start=1)
        )
        return QueueState(running=running, waiting=waiting)

    def get(self, request_id: int) -> QueuedBrew:
        """One request as it stands now, waiting, running or gone from the queue."""
        ticket = self._ticket(request_id)
        if ticket is self._running:
            return ticket.view(position=0)
        if ticket.status is RequestStatus.WAITING:
            return ticket.view(position=self._waiting.index(ticket) + 1)
        return ticket.view()

    async def wait_started(self, request_id: int) -> None:
        """Wait until a request's brew has started or failed, or it left the queue.

        Raises what broke the brew action, if anything did.
        """
        await self._ticket(request_id).started()

    def cancel(self, request_id: int, profile: str) -> QueuedBrew:
        """Take a waiting request out of the queue. Only the profile that made it may.

        Raises:
            RequestNotFoundError: No request has that id.
            NotYourRequestError: Another profile made it.
            RequestNotWaitingError: Its turn has come, or it has already left the queue.
        """
        ticket = self._ticket(request_id)
        if ticket.profile != profile:
            raise NotYourRequestError(request_id)
        if ticket.status is not RequestStatus.WAITING:
            raise RequestNotWaitingError(request_id, ticket.status)
        self._waiting.remove(ticket)
        ticket._leave(RequestStatus.CANCELLED, CANCELLED_MESSAGE)
        log.info("Brew request %s was cancelled by %r", request_id, profile)
        return ticket.view()

    async def stop(self, brew_id: int, profile: str, *, anyones: bool = False) -> QueuedBrew:
        """Stop the running brew (#36, FR-04).

        Only the brew whose turn it is, once the machine has started it. A phone
        stops only its own profile's brew; ``anyones`` is for the Pi's own
        touchscreen, the one control everyone at the machine can reach, which
        stops whoever's brew is running. Returns its request as it stands; the
        brew ends when the machine reports the stop, as for any brew.

        Raises:
            BrewNotRunningError: That brew isn't the one running now.
            NotYourBrewToStopError: Another profile asked for it, and not from the Pi.
            BrewNotStoppedError: The machine didn't take the stop.
        """
        ticket = self._running
        if ticket is None or ticket.brew_id != brew_id:
            raise BrewNotRunningError(brew_id)
        if ticket.profile != profile and not anyones:
            raise NotYourBrewToStopError(brew_id)
        await self._brewer.stop(brew_id)
        log.info("Brew %s was stopped by %r", brew_id, profile)
        return ticket.view(position=0)

    # --- Turns ------------------------------------------------------------

    def _ticket(self, request_id: int) -> BrewTicket:
        ticket = self._tickets.get(request_id)
        if ticket is None:
            raise RequestNotFoundError(request_id)
        return ticket

    def _next_turn(self) -> None:
        """Give the machine to the first request waiting, or to nobody."""
        self._running = self._waiting.popleft() if self._waiting else None
        if self._running is not None:
            self._running._run()

    async def _work(self) -> None:
        try:
            while self._running is not None:
                await self._take_turn(self._running)
                self._next_turn()
        finally:
            self._worker = None

    async def _take_turn(self, ticket: BrewTicket) -> None:
        log.info("Brew request %s for %r takes its turn", ticket.request_id, ticket.profile)
        try:
            run = await self._brewer.brew(
                ticket.account_recipe_id,
                ticket.profile,
                request_id=ticket.request_id,
                change=ticket.change,
            )
            ticket._brew_started(run)
            record = await run.ended()
        except Exception as err:
            # Not a recipe or machine problem: the brew action reports those on
            # the run. The machine's state is unknown, so stop here.
            log.exception("Brew request %s broke the brew action", ticket.request_id)
            ticket._broke(err)
            self._hold_back_waiting()
            return
        ticket._brew_ended(record)
        if _stops_the_queue(record):
            self._hold_back_waiting()

    def _hold_back_waiting(self) -> None:
        """End every waiting request without starting it (NFR-04)."""
        while self._waiting:
            ticket = self._waiting.popleft()
            ticket._leave(RequestStatus.NOT_STARTED, NOT_STARTED_MESSAGE)
            log.warning(
                "Brew request %s was not started after a machine problem", ticket.request_id
            )


class QueueMachineStatus:
    """The machine status with the queue's busy state added (decision 0013).

    Busy while the queue has a brew running, from its checks until it ends, or
    while the machine itself says it is busy, such as a brew started at the
    machine. Connected and firmware come from ``machine`` as they are.
    """

    def __init__(self, queue: BrewQueue, machine: MachineStatusSource) -> None:
        self._queue = queue
        self._machine = machine

    async def machine_status(self) -> MachineStatus:
        status = await self._machine.machine_status()
        return replace(status, busy=status.busy or self._queue.state().busy)
