"""One brew at a time, from a first-come queue (FR-02, #17), on the simulated xBloom Studio.

Mid-brew checks run as studio hooks at a pour of the first brew, so they see
the queue while the machine is busy.
"""

import asyncio
from collections.abc import Awaitable, Callable

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from finjan.core.brewing import (
    Brewer,
    BrewFailure,
    BrewRequest,
    BrewStatus,
    NotReadyError,
    list_brews,
)
from finjan.core.brewing.queue import (
    CANCELLED_MESSAGE,
    NOT_STARTED_MESSAGE,
    BrewQueue,
    BrewTicket,
    NotYourRequestError,
    QueueMachineStatus,
    QueueState,
    RequestNotFoundError,
    RequestNotWaitingError,
    RequestStatus,
)
from finjan.core.errors import ErrorCode
from finjan.core.machine import DriverMachineStatus, MachineStatus, NoMachineDriver
from finjan.core.storage import SyncedRecipeRow, migrate
from finjan.core.sync.local import DEFAULT_PROFILE, recipe_to_json
from finjan.driver.interface import BrewErrorReason, CommandRefusal, MachineDriver
from finjan.driver.simulator import SimulatedDriver, SimulatedStudio
from tests.test_brew import NOW, USUAL, keep_local_copy, real_driver

BROTHER = "brother"
SECOND_RECIPE = "acct-2"
THIRD_RECIPE = "acct-3"
LOAD_START = ["load_recipe", "start"]

Scenario = Callable[[BrewQueue], Awaitable[None]]


@pytest.fixture
def db(engine: Engine) -> Engine:
    migrate(engine)
    keep_local_copy(engine)
    keep_local_copy(engine, recipe_id=SECOND_RECIPE)
    keep_local_copy(engine, recipe_id=THIRD_RECIPE)
    keep_brothers_copy(engine, SECOND_RECIPE)
    return engine


def keep_brothers_copy(engine: Engine, recipe_id: str) -> None:
    """The brother's own synced copy: local copies are kept per profile."""
    with Session(engine) as session:
        session.add(
            SyncedRecipeRow(
                profile=BROTHER,
                account_recipe_id=recipe_id,
                name="Brother's V60",
                recipe=recipe_to_json(USUAL),
                brewable=True,
                in_account=True,
                first_synced_at=NOW,
                last_seen_at=NOW,
                changed_at=NOW,
            )
        )
        session.commit()


def make_queue(engine: Engine, driver: MachineDriver, **kwargs: object) -> BrewQueue:
    brewer = Brewer(engine, driver, clock=lambda: NOW, **kwargs)  # type: ignore[arg-type]
    return BrewQueue(brewer, clock=lambda: NOW)


def driver_for(which: str, studio: SimulatedStudio) -> MachineDriver:
    return SimulatedDriver(studio) if which == "simulated" else real_driver(studio)


def play(engine: Engine, driver: MachineDriver, scenario: Scenario, **kwargs: object) -> None:
    async def run() -> None:
        async with asyncio.timeout(5):
            await scenario(make_queue(engine, driver, **kwargs))

    asyncio.run(run())


async def ended(*tickets: BrewTicket) -> None:
    for ticket in tickets:
        await ticket.ended()


# --- One at a time, in order -----------------------------------------------------


@pytest.mark.parametrize("which", ["simulated", "real on a simulated link"])
def test_the_second_of_two_requests_starts_only_after_the_first_finishes(
    db: Engine, which: str
) -> None:
    studio = SimulatedStudio()
    seen_mid_brew: list[tuple[list[str], QueueState]] = []

    async def scenario(queue: BrewQueue) -> None:
        studio.at_pour(2, lambda s: seen_mid_brew.append((list(s.received), queue.state())))
        first = queue.request("acct-1")
        second = queue.request(SECOND_RECIPE)
        await ended(first, second)

        first_brew = await first.ended()
        second_brew = await second.ended()
        assert first_brew is not None
        assert second_brew is not None
        assert first_brew.status is BrewStatus.FINISHED
        assert second_brew.status is BrewStatus.FINISHED
        assert first_brew.id < second_brew.id
        assert first.status is second.status is RequestStatus.DONE
        assert not queue.state().busy

    play(db, driver_for(which, studio), scenario)

    # While the first brew poured, only its load and start had reached the
    # machine, and the second request was waiting.
    [(received, state)] = seen_mid_brew
    assert received == LOAD_START
    assert state.busy
    assert state.running is not None
    assert state.running.account_recipe_id == "acct-1"
    assert [(w.account_recipe_id, w.status, w.position) for w in state.waiting] == [
        (SECOND_RECIPE, RequestStatus.WAITING, 1)
    ]
    assert studio.received == LOAD_START + LOAD_START


def test_requests_made_while_busy_run_in_the_order_received(db: Engine) -> None:
    studio = SimulatedStudio()
    seen: list[QueueState] = []

    async def scenario(queue: BrewQueue) -> None:
        def ask_while_busy(_: SimulatedStudio) -> None:
            queue.request(THIRD_RECIPE)
            queue.request(SECOND_RECIPE, BROTHER)
            seen.append(queue.state())

        studio.at_pour(1, ask_while_busy)
        first = queue.request("acct-1")
        await first.ended()
        while queue.state().busy:
            await asyncio.sleep(0)

    play(db, SimulatedDriver(studio), scenario)

    [state] = seen
    assert [(w.account_recipe_id, w.profile, w.position) for w in state.waiting] == [
        (THIRD_RECIPE, DEFAULT_PROFILE, 1),
        (SECOND_RECIPE, BROTHER, 2),
    ]
    oldest_first = list(reversed(list_brews(db)))
    assert [brew.account_recipe_id for brew in oldest_first] == [
        "acct-1",
        THIRD_RECIPE,
        SECOND_RECIPE,
    ]
    assert all(brew.status is BrewStatus.FINISHED for brew in oldest_first)
    assert studio.received == LOAD_START * 3


def test_a_request_to_a_free_machine_runs_at_once(db: Engine) -> None:
    async def scenario(queue: BrewQueue) -> None:
        assert queue.state() == QueueState(running=None, waiting=())
        assert not queue.state().busy

        ticket = queue.request("acct-1")

        # Busy from the moment of the request, before any await.
        state = queue.state()
        assert state.busy
        assert state.running is not None
        assert state.running.request_id == ticket.request_id
        assert state.running.position == 0
        assert state.waiting == ()
        run = await ticket.started()
        assert run is not None
        assert run.started.status is BrewStatus.STARTED
        assert ticket.brew_id == run.brew_id
        await ticket.ended()

        # Once idle, a later request runs at once too.
        later = queue.request(SECOND_RECIPE)
        assert queue.state().running is not None
        record = await later.ended()
        assert record is not None
        assert record.status is BrewStatus.FINISHED

    play(db, SimulatedDriver(), scenario)


# --- The busy state and the queue, for any surface ---------------------------------


def test_any_surface_reads_the_busy_state_queue_and_each_request(db: Engine) -> None:
    studio = SimulatedStudio()

    async def scenario(queue: BrewQueue) -> None:
        def check_mid_brew(_: SimulatedStudio) -> None:
            state = queue.state()
            assert state.busy
            assert state.running is not None
            assert state.running.profile == DEFAULT_PROFILE
            assert state.running.status is RequestStatus.RUNNING
            assert state.running.requested_at == NOW
            assert [w.request_id for w in state.waiting] == [second.request_id]
            waiting = queue.get(second.request_id)
            assert waiting.status is RequestStatus.WAITING
            assert waiting.position == 1
            assert waiting.brew_id is None
            assert waiting.profile == BROTHER
            assert queue.get(first.request_id).position == 0

        studio.at_pour(2, check_mid_brew)
        first = queue.request("acct-1")
        second = queue.request(SECOND_RECIPE, BROTHER)
        await ended(first, second)

        done = queue.get(first.request_id)
        assert done.status is RequestStatus.DONE
        assert done.position is None
        assert done.brew_id == first.brew_id
        assert done.message is None

    play(db, SimulatedDriver(studio), scenario)


# --- Cancelling a queued request ---------------------------------------------------


def test_the_maker_can_cancel_a_waiting_request_and_no_one_else_can(db: Engine) -> None:
    studio = SimulatedStudio()
    errors: list[Exception] = []

    async def scenario(queue: BrewQueue) -> None:
        def cancel_mid_brew(_: SimulatedStudio) -> None:
            with pytest.raises(NotYourRequestError) as not_theirs:
                queue.cancel(second.request_id, BROTHER)
            errors.append(not_theirs.value)
            cancelled = queue.cancel(second.request_id, DEFAULT_PROFILE)
            assert cancelled.status is RequestStatus.CANCELLED
            assert cancelled.message == CANCELLED_MESSAGE
            assert cancelled.position is None
            # The third request moves up.
            assert [(w.request_id, w.position) for w in queue.state().waiting] == [
                (third.request_id, 1)
            ]

        studio.at_pour(1, cancel_mid_brew)
        first = queue.request("acct-1")
        second = queue.request(SECOND_RECIPE)
        third = queue.request(SECOND_RECIPE, BROTHER)
        await ended(first, second, third)

        assert await second.started() is None
        assert await second.ended() is None
        assert second.status is RequestStatus.CANCELLED
        assert second.brew_id is None
        third_brew = await third.ended()
        assert third_brew is not None
        assert third_brew.status is BrewStatus.FINISHED

    play(db, SimulatedDriver(studio), scenario)

    [not_theirs] = errors
    assert str(not_theirs) == "Only the person who asked for this brew can cancel it."
    # The cancelled request never reached the machine or history.
    assert studio.received == LOAD_START * 2
    assert [(brew.profile, brew.account_recipe_id) for brew in list_brews(db)] == [
        (BROTHER, SECOND_RECIPE),
        (DEFAULT_PROFILE, "acct-1"),
    ]


def test_a_request_that_has_started_or_ended_cant_be_cancelled(db: Engine) -> None:
    studio = SimulatedStudio()
    errors: list[RequestNotWaitingError] = []

    async def scenario(queue: BrewQueue) -> None:
        def cancel_the_running_one(_: SimulatedStudio) -> None:
            with pytest.raises(RequestNotWaitingError) as running:
                queue.cancel(first.request_id, DEFAULT_PROFILE)
            errors.append(running.value)

        studio.at_pour(1, cancel_the_running_one)
        first = queue.request("acct-1")
        await first.ended()

        with pytest.raises(RequestNotWaitingError) as done:
            queue.cancel(first.request_id, DEFAULT_PROFILE)
        errors.append(done.value)
        with pytest.raises(RequestNotFoundError, match="no brew request 99"):
            queue.cancel(99, DEFAULT_PROFILE)
        with pytest.raises(RequestNotFoundError):
            queue.get(99)

    play(db, SimulatedDriver(studio), scenario)

    running, done = errors
    assert running.status is RequestStatus.RUNNING
    assert "already started" in str(running)
    assert done.status is RequestStatus.DONE
    assert "isn't waiting" in str(done)
    # Trying to cancel the running brew sent the machine nothing.
    assert studio.received == LOAD_START


# --- After a problem ----------------------------------------------------------------


@pytest.mark.parametrize("which", ["simulated", "real on a simulated link"])
def test_a_machine_fault_holds_back_the_requests_waiting(db: Engine, which: str) -> None:
    studio = SimulatedStudio()
    studio.fault_at_pour(2, BrewErrorReason.NO_WATER)

    async def scenario(queue: BrewQueue) -> None:
        first = queue.request("acct-1")
        second = queue.request(SECOND_RECIPE, BROTHER)
        await ended(first, second)

        faulted = await first.ended()
        assert faulted is not None
        assert faulted.failure is BrewFailure.MACHINE_ERROR
        assert await second.started() is None
        held = queue.get(second.request_id)
        assert held.status is RequestStatus.NOT_STARTED
        assert held.message == NOT_STARTED_MESSAGE
        assert not queue.state().busy

        # The queue isn't stuck: a request made once the machine is checked runs.
        again = queue.request(SECOND_RECIPE, BROTHER)
        record = await again.ended()
        assert record is not None
        assert record.status is BrewStatus.FINISHED

    play(db, driver_for(which, studio), scenario)

    # Nothing went to the machine for the held request.
    assert studio.received == LOAD_START + LOAD_START


def test_a_dropped_link_holds_back_the_requests_waiting(db: Engine) -> None:
    studio = SimulatedStudio()
    studio.at_pour(1, lambda s: s.drop_link())

    async def scenario(queue: BrewQueue) -> None:
        first = queue.request("acct-1")
        second = queue.request(SECOND_RECIPE)
        await ended(first, second)
        lost = await first.ended()
        assert lost is not None
        assert lost.failure is BrewFailure.LINK_LOST
        assert second.status is RequestStatus.NOT_STARTED

    play(db, SimulatedDriver(studio), scenario)
    assert studio.received == LOAD_START


def test_a_request_that_fails_before_the_machine_lets_the_next_go_on(db: Engine) -> None:
    studio = SimulatedStudio()

    async def scenario(queue: BrewQueue) -> None:
        missing = queue.request("not-synced")
        second = queue.request(SECOND_RECIPE)
        await ended(missing, second)
        failed = await missing.ended()
        assert failed is not None
        assert failed.failure is BrewFailure.NO_LOCAL_COPY
        assert missing.status is RequestStatus.DONE
        record = await second.ended()
        assert record is not None
        assert record.status is BrewStatus.FINISHED

    play(db, SimulatedDriver(studio), scenario)
    assert studio.received == LOAD_START


def test_a_refusal_at_load_lets_the_next_go_on(db: Engine) -> None:
    studio = SimulatedStudio()
    studio.refuse_next(CommandRefusal.NOT_READY, "load_recipe")

    async def scenario(queue: BrewQueue) -> None:
        first = queue.request("acct-1")
        second = queue.request(SECOND_RECIPE)
        await ended(first, second)
        refused = await first.ended()
        assert refused is not None
        assert refused.failure is BrewFailure.MACHINE_REFUSED
        record = await second.ended()
        assert record is not None
        assert record.status is BrewStatus.FINISHED

    play(db, SimulatedDriver(studio), scenario)
    assert studio.received == ["load_recipe", *LOAD_START]


def test_the_ready_check_runs_at_each_requests_turn(db: Engine) -> None:
    studio = SimulatedStudio()
    checked: list[tuple[str, list[str]]] = []

    async def ready_check(request: BrewRequest) -> None:
        checked.append((request.account_recipe_id, list(studio.received)))
        if request.account_recipe_id == THIRD_RECIPE:
            raise NotReadyError("Put a cup under the dripper.")

    async def scenario(queue: BrewQueue) -> None:
        first = queue.request("acct-1")
        second = queue.request(SECOND_RECIPE)
        third = queue.request(THIRD_RECIPE)
        await ended(first, second, third)
        not_ready = await third.ended()
        assert not_ready is not None
        assert not_ready.failure is BrewFailure.NOT_READY
        assert not_ready.message == "Put a cup under the dripper."

    play(db, SimulatedDriver(studio), scenario, ready_check=ready_check)

    # Each request's check ran at its turn, after the brew before it ended.
    assert checked == [
        ("acct-1", []),
        (SECOND_RECIPE, LOAD_START),
        (THIRD_RECIPE, LOAD_START * 2),
    ]


def test_a_broken_brew_action_is_reported_and_holds_back_the_rest(db: Engine) -> None:
    studio = SimulatedStudio()

    async def broken_check(_request: BrewRequest) -> None:
        raise RuntimeError("the ready check broke")

    async def scenario(queue: BrewQueue) -> None:
        first = queue.request("acct-1")
        second = queue.request(SECOND_RECIPE)
        with pytest.raises(RuntimeError, match="broke"):
            await first.started()
        with pytest.raises(RuntimeError, match="broke"):
            await first.ended()
        assert await second.ended() is None
        assert second.status is RequestStatus.NOT_STARTED
        assert first.status is RequestStatus.DONE
        assert not queue.state().busy

    play(db, SimulatedDriver(studio), scenario, ready_check=broken_check)
    assert studio.received == []


# --- The busy state in the machine status ---------------------------------------------


def test_the_machine_status_is_busy_while_the_queue_runs_a_brew(db: Engine) -> None:
    studio = SimulatedStudio()
    driver = SimulatedDriver(studio)
    seen: list[MachineStatus] = []

    async def scenario(queue: BrewQueue) -> None:
        status = QueueMachineStatus(queue, NoMachineDriver())
        assert not (await status.machine_status()).busy

        ticket = queue.request("acct-1")
        # Busy during the checks, before the machine has been sent anything.
        busy = await status.machine_status()
        assert busy == MachineStatus(connected=False, firmware=None, busy=True)
        await ticket.ended()
        seen.append(await status.machine_status())

        # A brew started at the machine counts as busy too.
        studio.busy_elsewhere = True
        with_driver = QueueMachineStatus(queue, DriverMachineStatus(driver))
        await driver.connect()
        assert (await with_driver.machine_status()).busy
        await driver.disconnect()

    play(db, driver, scenario)
    assert not seen[0].busy


def test_queue_errors_carry_stable_codes() -> None:
    assert RequestNotFoundError(1).code is ErrorCode.BREW_REQUEST_NOT_FOUND
    assert NotYourRequestError(1).code is ErrorCode.NOT_YOUR_BREW_REQUEST
    assert RequestNotWaitingError(1, RequestStatus.DONE).code is ErrorCode.BREW_REQUEST_NOT_WAITING
