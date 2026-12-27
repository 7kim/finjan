"""The hub's ready check, run at each brew request's turn (FR-03, FR-02, #28).

:class:`ReadyGate` is the :data:`~finjan.core.brewing.ReadyCheck` the brew
action runs after the limits check and before the machine is touched. The hub
tells it about every brew request it makes (:meth:`ReadyGate.expect`):

- A request whose turn came at once uses the answer it was made with. With no
  answer, it doesn't start: the person checks, then asks again.
- A request that waited in the queue is asked again when its turn comes, since
  the cup and filter of the brew before it are still in the machine. Its
  request reads as asking (:meth:`ReadyGate.answer_by`) until a person answers
  (:meth:`ReadyGate.answer`) or the time to answer runs out, and the brew
  doesn't start.
- A brew no request told it about (one the hub didn't ask for) doesn't start.

An answer counts for that one brew only. Every answer was checked by
:func:`~finjan.core.ready.accept_answer` before it got here.
"""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from finjan.core.brewing.brew import BrewRequest, NotReadyError, ReadyResult
from finjan.core.ready.model import GivenAnswer, ReadyAnswer

log = logging.getLogger(__name__)

ANSWER_WITHIN = timedelta(minutes=5)
"""How long a queued brew waits at its turn for a person to answer (a working default)."""

CHECK_FIRST = (
    "Before Finjan brews, check that the beans, filter, water and cup are in place, "
    "then brew again."
)
"""What a brew asked for with no ready check answer gets."""

NOT_ANSWERED = (
    "Nobody answered the ready check when this brew's turn came, so Finjan didn't start it. "
    "Ask again when the beans, filter, water and cup are in place."
)
"""What a queued brew gets when its turn came and nobody answered in time."""


def not_ready_message(answer: ReadyAnswer) -> str:
    """What the person sees when they said something isn't in place."""
    missing = [item.value for item in answer.missing]
    things = missing[0] if len(missing) == 1 else f"{', '.join(missing[:-1])} and {missing[-1]}"
    verb = "isn't" if len(missing) == 1 else "aren't"
    return (
        f"The {things} {verb} in place, so Finjan didn't start the brew. "
        "Put them in place, then brew again."
    )


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass
class _Expected:
    at_once: bool
    given: GivenAnswer | None


@dataclass
class _Asking:
    answer_by: datetime
    future: "asyncio.Future[GivenAnswer]"


class ReadyGate:
    """Runs the ready check at each brew request's turn.

    Args:
        answer_within: How long a queued brew waits for its answer at its turn.
        clock: The time now, in UTC. Tests pass a fixed one.
    """

    def __init__(
        self,
        *,
        answer_within: timedelta = ANSWER_WITHIN,
        clock: Callable[[], datetime] = _now,
    ) -> None:
        self._answer_within = answer_within
        self._clock = clock
        self._expected: dict[int, _Expected] = {}
        self._asking: dict[int, _Asking] = {}

    def expect(self, request_id: int, *, at_once: bool, given: GivenAnswer | None) -> None:
        """Note a new brew request before its turn can run.

        ``at_once`` is true when the request's turn came as it was made, so its
        answer counts. A request that waits is asked again at its turn.
        """
        self._expected[request_id] = _Expected(at_once=at_once, given=given if at_once else None)

    def answer_by(self, request_id: int) -> datetime | None:
        """When a request asking for its answer stops waiting. None when it isn't asking."""
        asking = self._asking.get(request_id)
        return None if asking is None else asking.answer_by

    def answer(self, request_id: int, given: GivenAnswer) -> bool:
        """Answer a request that is asking. False when it isn't asking."""
        asking = self._asking.get(request_id)
        if asking is None or asking.future.done():
            return False
        asking.future.set_result(given)
        return True

    async def __call__(self, request: BrewRequest) -> ReadyResult:
        expected = None if request.request_id is None else self._expected.pop(request.request_id)
        if expected is None or (expected.at_once and expected.given is None):
            raise NotReadyError(CHECK_FIRST)
        given = expected.given if expected.given is not None else await self._ask(request)
        _check(given)
        return ReadyResult(brew_on_low_water=given.answer.brew_on_low_water)

    async def _ask(self, request: BrewRequest) -> GivenAnswer:
        assert request.request_id is not None  # noqa: S101 - only queued requests wait
        loop = asyncio.get_running_loop()
        asking = _Asking(answer_by=self._clock() + self._answer_within, future=loop.create_future())
        self._asking[request.request_id] = asking
        log.info("Brew request %s asks for its ready check", request.request_id)
        try:
            async with asyncio.timeout(self._answer_within.total_seconds()):
                return await asking.future
        except TimeoutError:
            log.info("Nobody answered brew request %s's ready check", request.request_id)
            raise NotReadyError(NOT_ANSWERED) from None
        finally:
            del self._asking[request.request_id]


def _check(given: GivenAnswer) -> None:
    if not given.answer.passed:
        raise NotReadyError(not_ready_message(given.answer))
    if given.answer.override:
        log.info("The ready check was skipped for one brew, by a person on %s", given.source)
