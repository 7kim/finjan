"""Brew, queue and history (#19): idempotency keys, the queue and history, through the hub.

The integration test sends the same brew request twice with one key and sees
one brew on the simulated xBloom Studio. The rest check the keys in core: a
retry while the first is still starting, after a hub restart, after a day,
and from another profile. All values are fake, and nothing reaches a machine.
"""

import asyncio
import time
from collections.abc import Iterator
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

import finjan.main as hub_main
from finjan.api.app import API_PREFIX, REPLAYED, create_app
from finjan.core.brewing import WHOLE_BEANS_STOPPED, BrewFailure, BrewStatus, list_brews
from finjan.core.brewing.keys import KEY_LIFETIME, find_key, next_request_id, save_key
from finjan.core.brewing.queue import (
    NotYourRequestError,
    RequestNotFoundError,
    RequestNotWaitingError,
    RequestStatus,
)
from finjan.core.errors import (
    BrewNotFoundError,
    BrewNotStartedError,
    ErrorCode,
    IdempotencyKeyReusedError,
    NoMachineError,
)
from finjan.core.hub import RESTARTED_MESSAGE, START_FAILURES, Hub, brew_queue
from finjan.core.machine import DriverMachineStatus, NoMachineDriver
from finjan.core.storage import BrewRequestKeyRow
from finjan.driver.simulator import SimulatedDriver
from tests.fake_hub import FROM_PI, PI, READY, READY_BODY, SeededHub, seeded_hub
from tests.test_brew import NOW

BREWS = f"{API_PREFIX}/brews"
KEY = "6f1c2d9e-retry-me"
BROTHER = "brother"


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    return seeded_hub(engine)


@pytest.fixture
def client(seeded: SeededHub) -> Iterator[TestClient]:
    with TestClient(create_app(seeded.hub, run_background=False), headers=FROM_PI) as test_client:
        yield test_client


def wait_until_idle(client: TestClient) -> None:
    for _ in range(500):
        if not client.get(f"{API_PREFIX}/queue").json()["busy"]:
            return
        time.sleep(0.01)
    pytest.fail("the queue didn't empty")


async def until_idle(hub: Hub) -> None:
    """Wait until the queue has handed the machine back, not just the brew ended."""
    async with asyncio.timeout(5):
        while hub.brew_queue().busy:
            await asyncio.sleep(0.005)


def brews_in_history(engine: Engine) -> int:
    return len(list_brews(engine, limit=200))


# --- The integration test (#19 "How to test") -------------------------------


def test_the_same_request_twice_with_one_key_brews_once_on_the_simulator(
    seeded: SeededHub, client: TestClient, engine: Engine
) -> None:
    first = client.post(
        BREWS, json={"recipe_id": "r-1", "ready": READY_BODY}, headers={"Idempotency-Key": KEY}
    )
    second = client.post(
        BREWS, json={"recipe_id": "r-1", "ready": READY_BODY}, headers={"Idempotency-Key": KEY}
    )
    wait_until_idle(client)
    third = client.post(
        BREWS, json={"recipe_id": "r-1", "ready": READY_BODY}, headers={"Idempotency-Key": KEY}
    )

    assert (first.status_code, second.status_code, third.status_code) == (202, 202, 202)
    assert REPLAYED not in first.headers
    assert second.headers[REPLAYED] == "true"
    assert third.headers[REPLAYED] == "true"
    ids = {r.json()["request_id"] for r in (first, second, third)}
    brew_ids = {r.json()["brew"]["id"] for r in (first, second, third)}
    assert len(ids) == len(brew_ids) == 1
    assert third.json()["status"] == "done"
    assert third.json()["brew"]["status"] == "finished"

    assert seeded.studio.accepted == ["load_recipe", "start"]
    assert brews_in_history(engine) == 1


def test_a_new_key_is_a_new_brew(seeded: SeededHub, client: TestClient, engine: Engine) -> None:
    for key in ("key-one", "key-two"):
        response = client.post(
            BREWS, json={"recipe_id": "r-1", "ready": READY_BODY}, headers={"Idempotency-Key": key}
        )
        assert response.status_code == 202
        wait_until_idle(client)
    assert seeded.studio.accepted.count("start") == 2
    assert brews_in_history(engine) == 2


@pytest.mark.parametrize("key", ["", "has space", "x" * 129, "tab\tin"])
def test_a_bad_key_is_an_invalid_request(client: TestClient, key: str) -> None:
    response = client.post(
        BREWS, json={"recipe_id": "r-1", "ready": READY_BODY}, headers={"Idempotency-Key": key}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"


def test_an_extra_field_in_the_request_is_refused(client: TestClient) -> None:
    response = client.post(
        BREWS, json={"recipe_id": "r-1", "grind": 3}, headers={"Idempotency-Key": KEY}
    )
    assert response.status_code == 422


def test_the_machine_is_busy_while_the_queue_runs_a_brew(
    seeded: SeededHub, client: TestClient
) -> None:
    seeded.studio.timing.wall_s_per_s = 0.01
    client.post(
        BREWS, json={"recipe_id": "r-1", "ready": READY_BODY}, headers={"Idempotency-Key": KEY}
    )
    assert client.get(f"{API_PREFIX}/machine").json()["busy"] is True
    wait_until_idle(client)
    assert client.get(f"{API_PREFIX}/machine").json()["busy"] is False


def test_history_keeps_each_failure_with_its_reason(seeded: SeededHub, client: TestClient) -> None:
    seeded.studio.water_low = True
    # Brewed anyway past the low-water warning (#39), so the machine's refusal shows.
    anyway = {**READY_BODY, "brew_on_low_water": True}
    refused = client.post(
        BREWS, json={"recipe_id": "r-1", "ready": anyway}, headers={"Idempotency-Key": KEY}
    )
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "low_water"

    brews = client.get(BREWS).json()["brews"]
    assert len(brews) == 1
    assert (brews[0]["status"], brews[0]["failure"]) == ("failed", "low_water")
    assert brews[0]["message"] == refused.json()["error"]["message"]
    assert brews[0]["machine_reasons"] == ["no_water"]
    assert brews[0]["water_needed_ml"] is not None


def test_history_shows_a_whole_bean_stop_with_its_reason(
    seeded: SeededHub, client: TestClient
) -> None:
    seeded.studio.play_whole_bean_path()
    client.post(
        BREWS, json={"recipe_id": "r-1", "ready": READY_BODY}, headers={"Idempotency-Key": KEY}
    )
    wait_until_idle(client)
    seeded.studio.play_whole_bean_path(False)
    client.post(
        BREWS,
        json={"recipe_id": "r-1", "ready": READY_BODY},
        headers={"Idempotency-Key": "a-normal-one"},
    )
    wait_until_idle(client)

    normal, stopped = client.get(BREWS).json()["brews"]
    assert (stopped["status"], stopped["failure"]) == ("stopped", None)
    assert stopped["stop_reason"] == "whole_beans"
    assert stopped["message"] == WHOLE_BEANS_STOPPED
    assert (normal["status"], normal["stop_reason"]) == ("finished", None)
    assert seeded.studio.received == ["load_recipe", "start", "stop", "load_recipe", "start"]


def test_history_limit(seeded: SeededHub, client: TestClient) -> None:
    for key in ("a", "b", "c"):
        client.post(
            BREWS, json={"recipe_id": "nope", "ready": READY_BODY}, headers={"Idempotency-Key": key}
        )
    brews = client.get(BREWS, params={"limit": 2}).json()["brews"]
    assert [brew["recipe_id"] for brew in brews] == ["nope", "nope"]
    assert brews[0]["id"] > brews[1]["id"]
    assert client.get(BREWS, params={"limit": 201}).status_code == 422


# --- Keys in core ------------------------------------------------------------


def test_two_retries_at_once_ask_for_one_brew(seeded: SeededHub, engine: Engine) -> None:
    async def run() -> None:
        first, second = await asyncio.gather(
            seeded.hub.start_brew("r-1", KEY, source=PI, ready=READY),
            seeded.hub.start_brew("r-1", KEY, source=PI, ready=READY),
        )
        assert {first.replayed, second.replayed} == {False, True}
        assert first.view.request.request_id == second.view.request.request_id
        await seeded.studio.wait_until_idle()

    asyncio.run(run())
    assert seeded.studio.accepted.count("start") == 1
    assert brews_in_history(engine) == 1


def test_a_key_reused_for_another_recipe_is_refused(seeded: SeededHub) -> None:
    async def run() -> None:
        await seeded.hub.start_brew("r-1", KEY, source=PI, ready=READY)
        with pytest.raises(IdempotencyKeyReusedError) as caught:
            await seeded.hub.start_brew("r-2", KEY, source=PI, ready=READY)
        assert caught.value.code is ErrorCode.IDEMPOTENCY_KEY_REUSED
        assert caught.value.details == ("The key first asked for recipe r-1.",)
        await seeded.studio.wait_until_idle()

    asyncio.run(run())


def test_keys_are_kept_per_profile(seeded: SeededHub, engine: Engine) -> None:
    async def run() -> None:
        await seeded.hub.start_brew("r-1", KEY, source=PI, ready=READY)
        await until_idle(seeded.hub)
        # The brother has no local copies yet, so his brew fails: but it is his own.
        with pytest.raises(BrewNotStartedError) as caught:
            await seeded.hub.start_brew("r-1", KEY, BROTHER, source=PI, ready=READY)
        assert caught.value.code is ErrorCode.RECIPE_NOT_FOUND

    asyncio.run(run())
    brews = list_brews(engine)
    assert [brew.profile for brew in brews] == [BROTHER, "hakim"]


def test_a_retry_after_a_restart_finds_the_same_brew(seeded: SeededHub, engine: Engine) -> None:
    async def first_run() -> int:
        started = await seeded.hub.start_brew("r-1", KEY, source=PI, ready=READY)
        await seeded.studio.wait_until_idle()
        await asyncio.sleep(0)  # let the hub note the brew id
        assert started.view.brew is not None
        return started.view.brew.id

    brew_id = asyncio.run(first_run())

    driver = SimulatedDriver()
    restarted = Hub(engine, seeded.hub._sync, NoMachineDriver(), queue=brew_queue(engine, driver))

    async def retry() -> None:
        again = await restarted.start_brew("r-1", KEY, source=PI, ready=READY)
        assert again.replayed
        assert again.view.request.status is RequestStatus.DONE
        assert again.view.brew is not None
        assert again.view.brew.id == brew_id
        assert again.view.brew.status is BrewStatus.FINISHED
        new = await restarted.start_brew("r-1", "a-new-key", source=PI, ready=READY)
        assert new.view.request.request_id > again.view.request.request_id
        await driver.studio.wait_until_idle()

    asyncio.run(retry())
    assert driver.studio.accepted == ["load_recipe", "start"]  # only the new key's brew
    assert brews_in_history(engine) == 2


def test_a_request_lost_in_a_restart_says_so_and_never_brews(engine: Engine) -> None:
    seeded = seeded_hub(engine)
    save_key(engine, "hakim", KEY, "r-1", request_id=4, now=NOW)
    restarted = Hub(
        engine, seeded.hub._sync, NoMachineDriver(), queue=brew_queue(engine, seeded.driver)
    )

    async def retry() -> None:
        again = await restarted.start_brew("r-1", KEY, source=PI, ready=READY)
        assert again.replayed
        assert again.view.request.request_id == 4
        assert again.view.request.status is RequestStatus.NOT_STARTED
        assert again.view.request.message == RESTARTED_MESSAGE
        assert again.view.brew is None

    # The key was saved at NOW; the hub's own clock must be within a day of it.
    restarted._clock = lambda: NOW + timedelta(hours=1)
    asyncio.run(retry())
    assert seeded.studio.received == []
    assert brews_in_history(engine) == 0


def test_a_key_older_than_a_day_asks_for_a_new_brew(engine: Engine) -> None:
    migrate_and_seed = seeded_hub(engine)
    save_key(engine, "hakim", KEY, "r-1", request_id=1, now=NOW)
    assert find_key(engine, "hakim", KEY, NOW + KEY_LIFETIME - timedelta(seconds=1))
    assert find_key(engine, "hakim", KEY, NOW + KEY_LIFETIME) is None

    later = NOW + KEY_LIFETIME + timedelta(minutes=1)
    hub = migrate_and_seed.hub
    hub._clock = lambda: later

    async def run() -> None:
        started = await hub.start_brew("r-1", KEY, source=PI, ready=READY)
        assert not started.replayed
        await migrate_and_seed.studio.wait_until_idle()

    asyncio.run(run())
    with Session(engine) as session:
        rows = session.scalar(select(func.count()).select_from(BrewRequestKeyRow))
    assert rows == 1  # the expired key was dropped, the new one kept
    assert brews_in_history(engine) == 1


def test_request_ids_start_above_every_kept_key(engine: Engine) -> None:
    seeded_hub(engine)
    assert next_request_id(engine) == 1
    save_key(engine, "hakim", KEY, "r-1", request_id=41, now=NOW)
    assert next_request_id(engine) == 42


def test_each_start_failure_has_its_own_code() -> None:
    after_start = {BrewFailure.MACHINE_ERROR, BrewFailure.LINK_LOST, BrewFailure.STOP_FAILED}
    assert set(START_FAILURES) == set(BrewFailure) - after_start
    assert ErrorCode.MACHINE_HELD in START_FAILURES.values()


# --- Queue actions through the hub -----------------------------------------------


def test_cancel_through_the_hub(seeded: SeededHub) -> None:
    hub = seeded.hub

    async def run() -> None:
        seeded.studio.timing.wall_s_per_s = 0.01
        first = await hub.start_brew("r-1", "first", source=PI, ready=READY)
        second = await hub.start_brew("r-1", "second", source=PI, ready=READY)
        assert second.view.request.status is RequestStatus.WAITING
        assert hub.brew_queue().busy
        assert [w.request.request_id for w in hub.brew_queue().waiting] == [
            second.view.request.request_id
        ]
        with pytest.raises(NotYourRequestError):
            hub.cancel_brew_request(second.view.request.request_id, BROTHER, source=PI)
        cancelled = hub.cancel_brew_request(second.view.request.request_id, source=PI)
        assert cancelled.request.status is RequestStatus.CANCELLED
        with pytest.raises(RequestNotWaitingError):
            hub.cancel_brew_request(first.view.request.request_id, source=PI)
        with pytest.raises(RequestNotFoundError):
            hub.brew_request(999)
        await seeded.studio.wait_until_idle()

    asyncio.run(run())


def test_a_hub_with_no_machine_can_read_but_not_brew(engine: Engine) -> None:
    seeded = seeded_hub(engine)
    hub = Hub(engine, seeded.hub._sync, NoMachineDriver())
    assert not hub.brew_queue().busy
    assert hub.brew_queue().waiting == ()
    assert hub.brews() == []
    with pytest.raises(RequestNotFoundError):
        hub.brew_request(1)
    with pytest.raises(RequestNotFoundError):
        hub.cancel_brew_request(1, source=PI)
    with pytest.raises(BrewNotFoundError):
        hub.brew(1)
    with pytest.raises(NoMachineError) as caught:
        asyncio.run(hub.start_brew("r-1", KEY, source=PI, ready=READY))
    assert caught.value.code is ErrorCode.MACHINE_UNAVAILABLE


def test_the_entry_point_brews_on_the_simulator_and_reports_on_the_same_driver() -> None:
    assert hub_main.machine_driver({}) is None
    driver = hub_main.machine_driver({"FINJAN_MACHINE": "simulator"})
    assert isinstance(driver, SimulatedDriver)
    assert isinstance(hub_main.status_source(driver), DriverMachineStatus)
    assert isinstance(hub_main.status_source(None), NoMachineDriver)
