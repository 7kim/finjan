"""Stop the running brew (#36, FR-04): only the person whose brew it is, once.

On the simulated xBloom Studio through the hub, and through the API from the
Pi's touchscreen and an iPhone: a person stops their own running brew and it
ends as stopped by them, in history, on the live status and in the activity
log; nobody else can stop it; a brew that isn't running can't be stopped; and
a stop the machine doesn't take is never retried. All values are fake, and
nothing reaches xBloom or a machine.
"""

import asyncio
import time
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from finjan.api.app import API_PREFIX, create_app
from finjan.core.activity import (
    DONE,
    ActivityAction,
    ActivityEntry,
    ActivitySource,
    AiName,
    Surface,
    list_activity,
)
from finjan.core.brewing import BrewRecord, BrewStatus, StopReason
from finjan.core.brewing.brew import STOPPED_BY_PERSON, BrewNotRunningError, BrewNotStoppedError
from finjan.core.brewing.live import LivePhase
from finjan.core.brewing.queue import NotYourBrewToStopError
from finjan.core.errors import ErrorCode, NameTapOnlyOnThePiError, PhoneNotSignedInError
from finjan.core.hub import Hub
from finjan.core.machine import NoMachineDriver
from finjan.core.profiles import BROTHER, HAKIM
from finjan.driver.interface import DriverError
from tests.fake_hub import FROM_PI, PI, READY, READY_BODY, FakeSync, SeededHub, seeded_hub

IPHONE = ActivitySource(Surface.IPHONE)
SLOW = 0.02
"""Real seconds per machine second: a brew runs for a few seconds, long enough to stop."""
THE_PI = ("127.0.0.1", 50000)
OVER_TAILNET = ("100.101.102.103", 50000)


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    seeded = seeded_hub(engine)
    seeded.studio.timing.wall_s_per_s = SLOW
    return seeded


async def start_hakims_brew(hub: Hub, key: str = "stop-key") -> int:
    started = await hub.start_brew_at_the_pi(HAKIM, "r-1", key, source=PI, ready=READY)
    assert started.view.brew is not None
    assert started.view.brew.status is BrewStatus.STARTED
    return started.view.brew.id


async def ended(hub: Hub, brew_id: int, within_s: float = 15) -> BrewRecord:
    async with asyncio.timeout(within_s):
        while (record := hub.brew(brew_id)).status is BrewStatus.STARTED:
            await asyncio.sleep(0.01)
    return record


def stop_entries(engine: Engine) -> list[ActivityEntry]:
    return [
        entry
        for entry in list_activity(engine, limit=200)[::-1]
        if entry.action is ActivityAction.BREW_STOPPED
    ]


def phone_secret(hub: Hub, profile: str) -> str:
    made = hub.make_phone_code(profile, source=PI)
    return hub.sign_in_phone(made.code, source=IPHONE).secret


# --- In core, through the hub --------------------------------------------------


def test_your_own_brew_stops_from_the_pi_and_ends_as_stopped_by_you(
    seeded: SeededHub, engine: Engine
) -> None:
    hub = seeded.hub

    async def run() -> tuple[BrewRecord, BrewRecord, LivePhase, str | None]:
        brew_id = await start_hakims_brew(hub)
        sent = await hub.stop_brew_at_the_pi(brew_id, HAKIM, source=PI)
        record = await ended(hub, brew_id)
        live = hub.live_status()
        return sent, record, live.phase, live.message

    sent, record, phase, message = asyncio.run(run())
    assert sent.stop_reason is StopReason.PERSON
    assert (record.status, record.stop_reason, record.message) == (
        BrewStatus.STOPPED,
        StopReason.PERSON,
        STOPPED_BY_PERSON,
    )
    assert (phase, message) == (LivePhase.STOPPED, STOPPED_BY_PERSON)
    assert seeded.studio.accepted.count("stop") == 1
    [entry] = stop_entries(engine)
    assert (entry.profile, entry.source, entry.outcome) == (HAKIM, PI, DONE)
    assert (entry.brew_id, entry.recipe_id) == (record.id, "r-1")
    assert entry.request_id is not None


def test_your_own_brew_stops_from_your_iphone(seeded: SeededHub, engine: Engine) -> None:
    hub = seeded.hub
    secret = phone_secret(hub, HAKIM)

    async def run() -> BrewRecord:
        brew_id = await start_hakims_brew(hub)
        await hub.stop_brew_from_this_phone(secret, brew_id, source=IPHONE)
        return await ended(hub, brew_id)

    record = asyncio.run(run())
    assert (record.status, record.stop_reason) == (BrewStatus.STOPPED, StopReason.PERSON)
    [entry] = stop_entries(engine)
    assert (entry.profile, entry.source.surface, entry.outcome) == (HAKIM, Surface.IPHONE, DONE)


def test_nobody_else_can_stop_your_brew_from_their_phone(seeded: SeededHub, engine: Engine) -> None:
    hub = seeded.hub
    brothers_phone = phone_secret(hub, BROTHER)

    async def run() -> BrewRecord:
        brew_id = await start_hakims_brew(hub)
        with pytest.raises(NotYourBrewToStopError):
            await hub.stop_brew_from_this_phone(brothers_phone, brew_id, source=IPHONE)
        seeded.studio.timing.wall_s_per_s = 0.0
        return await ended(hub, brew_id)

    record = asyncio.run(run())
    # Nothing reached the machine, and the brew ran to its end.
    assert "stop" not in seeded.studio.received
    assert (record.status, record.stop_reason) == (BrewStatus.FINISHED, None)
    [entry] = stop_entries(engine)
    assert (entry.profile, entry.outcome) == (BROTHER, ErrorCode.NOT_YOUR_BREW_TO_STOP)
    assert entry.brew_id == record.id


def test_anyone_at_the_pi_can_stop_any_running_brew(seeded: SeededHub, engine: Engine) -> None:
    """The Pi's screen is the one control everyone at the machine can reach (#36)."""
    hub = seeded.hub

    async def run() -> BrewRecord:
        brew_id = await start_hakims_brew(hub)
        await hub.stop_brew_at_the_pi(brew_id, BROTHER, source=PI)
        return await ended(hub, brew_id)

    record = asyncio.run(run())
    assert seeded.studio.received.count("stop") == 1
    assert (record.status, record.stop_reason) == (BrewStatus.STOPPED, StopReason.PERSON)
    [entry] = stop_entries(engine)
    assert (entry.profile, entry.source.surface, entry.outcome) == (BROTHER, Surface.PI, DONE)
    assert entry.brew_id == record.id
    assert entry.detail == f"{HAKIM}'s brew, stopped from the Pi"


def test_only_the_pi_names_whose_brew_to_stop(seeded: SeededHub) -> None:
    hub = seeded.hub
    mcp = ActivitySource(Surface.MCP, AiName.CLAUDE)

    async def run() -> None:
        brew_id = await start_hakims_brew(hub)
        for source in (mcp, IPHONE, ActivitySource(Surface.SCHEDULE)):
            with pytest.raises(NameTapOnlyOnThePiError):
                await hub.stop_brew_at_the_pi(brew_id, HAKIM, source=source)
        seeded.studio.timing.wall_s_per_s = 0.0
        await ended(hub, brew_id)

    asyncio.run(run())
    assert "stop" not in seeded.studio.received


def test_a_phone_that_isnt_signed_in_stops_nothing(seeded: SeededHub) -> None:
    hub = seeded.hub

    async def run() -> None:
        brew_id = await start_hakims_brew(hub)
        with pytest.raises(PhoneNotSignedInError):
            await hub.stop_brew_from_this_phone("not-a-secret", brew_id, source=IPHONE)
        seeded.studio.timing.wall_s_per_s = 0.0
        await ended(hub, brew_id)

    asyncio.run(run())
    assert "stop" not in seeded.studio.received


def test_a_brew_that_isnt_running_cant_be_stopped(seeded: SeededHub, engine: Engine) -> None:
    hub = seeded.hub
    seeded.studio.timing.wall_s_per_s = 0.0

    async def run() -> int:
        brew_id = await start_hakims_brew(hub)
        await ended(hub, brew_id)
        with pytest.raises(BrewNotRunningError):
            await hub.stop_brew_at_the_pi(brew_id, HAKIM, source=PI)
        with pytest.raises(BrewNotRunningError):
            await hub.stop_brew_at_the_pi(999, HAKIM, source=PI)
        return brew_id

    brew_id = asyncio.run(run())
    assert "stop" not in seeded.studio.received
    finished, unknown = stop_entries(engine)
    assert (finished.brew_id, finished.outcome) == (brew_id, ErrorCode.BREW_NOT_RUNNING)
    # The log names a brew only when history has it.
    assert (unknown.brew_id, unknown.outcome) == (None, ErrorCode.BREW_NOT_RUNNING)


def test_a_stop_the_machine_doesnt_take_is_never_retried(seeded: SeededHub, engine: Engine) -> None:
    hub = seeded.hub
    driver = seeded.driver
    calls: list[str] = []

    async def broken() -> None:
        calls.append("stop")
        raise DriverError("A made-up driver problem.")

    async def run() -> tuple[BrewRecord, BrewRecord]:
        brew_id = await start_hakims_brew(hub)
        driver.stop = broken  # type: ignore[method-assign]
        with pytest.raises(BrewNotStoppedError) as raised:
            await hub.stop_brew_at_the_pi(brew_id, HAKIM, source=PI)
        assert raised.value.details == ("A made-up driver problem.",)
        during = hub.brew(brew_id)
        seeded.studio.timing.wall_s_per_s = 0.0
        return during, await ended(hub, brew_id)

    during, record = asyncio.run(run())
    assert calls == ["stop"]
    # The reason is taken back, and the brew goes on as the machine runs it.
    assert (during.status, during.stop_reason) == (BrewStatus.STARTED, None)
    assert (record.status, record.stop_reason) == (BrewStatus.FINISHED, None)
    [entry] = stop_entries(engine)
    assert entry.outcome == ErrorCode.BREW_NOT_STOPPED


def test_a_second_tap_while_stopping_sends_no_second_stop(seeded: SeededHub) -> None:
    hub = seeded.hub

    async def run() -> BrewRecord:
        brew_id = await start_hakims_brew(hub)
        await asyncio.gather(
            hub.stop_brew_at_the_pi(brew_id, HAKIM, source=PI),
            hub.stop_brew_at_the_pi(brew_id, HAKIM, source=PI),
        )
        return await ended(hub, brew_id)

    record = asyncio.run(run())
    assert record.status is BrewStatus.STOPPED
    assert seeded.studio.received.count("stop") == 1


def test_a_hub_with_no_machine_has_no_brew_to_stop(engine: Engine) -> None:
    seeded_hub(engine)  # migrate and seed
    hub = Hub(engine, FakeSync(result=None), NoMachineDriver())  # type: ignore[arg-type]

    with pytest.raises(BrewNotRunningError):
        asyncio.run(hub.stop_brew_at_the_pi(1, HAKIM, source=PI))


# --- Through the API -----------------------------------------------------------


@pytest.fixture
def pi(seeded: SeededHub) -> Iterator[TestClient]:
    app = create_app(seeded.hub, run_background=False)
    with TestClient(app, headers=FROM_PI, client=THE_PI) as client:
        yield client


@pytest.fixture
def iphone(seeded: SeededHub) -> Iterator[TestClient]:
    app = create_app(seeded.hub, run_background=False)
    with TestClient(app, headers={"Finjan-Surface": "iphone"}, client=OVER_TAILNET) as client:
        yield client


def start_over_the_api(pi: TestClient) -> int:
    started = pi.post(
        f"{API_PREFIX}/profiles/hakim/brews",
        json={"recipe_id": "r-1", "ready": READY_BODY},
        headers={"Idempotency-Key": "api-stop"},
    )
    assert started.status_code == 202, started.text
    brew_id: int = started.json()["brew"]["id"]
    return brew_id


def wait_for_end(client: TestClient, brew_id: int) -> dict[str, object]:
    for _ in range(1500):
        brew: dict[str, object] = client.get(f"{API_PREFIX}/brews/{brew_id}").json()
        if brew["status"] != "started":
            return brew
        time.sleep(0.01)
    raise AssertionError("the brew never ended")  # pragma: no cover


def test_the_pi_stops_the_brew_of_the_person_who_tapped(pi: TestClient) -> None:
    brew_id = start_over_the_api(pi)
    answer = pi.post(f"{API_PREFIX}/profiles/hakim/brews/{brew_id}/stop")
    assert answer.status_code == 202, answer.text
    assert answer.json()["stop_reason"] == "person"
    brew = wait_for_end(pi, brew_id)
    assert (brew["status"], brew["stop_reason"]) == ("stopped", "person")
    live = pi.get(f"{API_PREFIX}/live-brew").json()
    assert (live["phase"], live["brew_id"], live["message"]) == (
        "stopped",
        brew_id,
        STOPPED_BY_PERSON,
    )


def test_a_stop_needs_to_say_where_it_comes_from(pi: TestClient) -> None:
    brew_id = start_over_the_api(pi)
    answer = pi.post(
        f"{API_PREFIX}/profiles/hakim/brews/{brew_id}/stop", headers={"Finjan-Surface": ""}
    )
    assert answer.status_code == 422
    assert pi.post(f"{API_PREFIX}/profiles/hakim/brews/{brew_id}/stop").status_code == 202


def test_the_iphone_stops_its_own_persons_brew(
    seeded: SeededHub, pi: TestClient, iphone: TestClient
) -> None:
    brew_id = start_over_the_api(pi)
    iphone.cookies.set("finjan_phone", phone_secret(seeded.hub, HAKIM))
    answer = iphone.post(f"{API_PREFIX}/phone/brews/{brew_id}/stop")
    assert answer.status_code == 202, answer.text
    brew = wait_for_end(iphone, brew_id)
    assert (brew["status"], brew["stop_reason"]) == ("stopped", "person")


def test_a_phone_cant_use_the_pis_stop(
    seeded: SeededHub, pi: TestClient, iphone: TestClient
) -> None:
    brew_id = start_over_the_api(pi)
    iphone.cookies.set("finjan_phone", phone_secret(seeded.hub, HAKIM))
    answer = iphone.post(f"{API_PREFIX}/profiles/hakim/brews/{brew_id}/stop")
    assert (answer.status_code, answer.json()["error"]["code"]) == (403, "pi_only")
    seeded.studio.timing.wall_s_per_s = 0.0
    assert wait_for_end(pi, brew_id)["status"] == "finished"
