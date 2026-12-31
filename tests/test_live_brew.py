"""The live brew status (#35, FR-04): pour, weight, time left, and stale readings.

The integration tests brew on the simulated xBloom Studio through the hub and
watch the live status, once over the API's server-sent events: a whole brew,
and a brew whose machine stops reporting mid-brew and then starts again. The
unit tests feed :class:`LiveBrew` driver events by hand. All values are fake,
and nothing reaches a machine.
"""

import asyncio
import json
import socket
import threading
import time
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime

import httpx
import pytest
import uvicorn
from sqlalchemy import Engine

from finjan.api.app import API_PREFIX, create_app
from finjan.core.brewing import BrewRecord, BrewStatus
from finjan.core.brewing.live import IDLE, LiveBrew, LivePhase, LiveStatus
from finjan.core.hub import Hub
from finjan.core.machine import NoMachineDriver
from finjan.driver.interface import EventKind, MachineEvent
from finjan.driver.simulator import SimulatedDriver, SimulatedStudio
from tests.fake_hub import FROM_PI, PI, READY, READY_BODY, FakeSync, SeededHub, seeded_hub

STREAM = f"{API_PREFIX}/live-brew/stream"
SLOW = 0.005
"""Real seconds per machine second: about half a second of pouring per pour."""
STALE_S = 0.25
"""Short enough for a test, long enough that a busy CI runner doesn't go stale by accident."""
SILENT_SLOW = 0.01
"""For the stale scenarios: pour 2 lasts over a second, so the brew is still running
when the status goes stale and the machine starts reporting again."""
NOW = datetime(2026, 12, 27, 7, 0, tzinfo=UTC)


async def watch_until(
    statuses: AsyncIterator[LiveStatus],
    *,
    until_stale: bool = False,
    timeout_s: float = 10.0,
) -> list[LiveStatus]:
    """Every status up to the first that is stale, or that ends the brew."""
    seen: list[LiveStatus] = []
    async with asyncio.timeout(timeout_s):
        async for status in statuses:
            seen.append(status)
            if until_stale and status.stale:
                return seen
            if not until_stale and status.phase not in (LivePhase.IDLE, LivePhase.BREWING):
                return seen
    return seen  # pragma: no cover - the watch never ends by itself


# --- Integration, through the hub, on the simulator --------------------------


def test_a_whole_brew_streams_its_pours_weight_and_time_left(engine: Engine) -> None:
    seeded = seeded_hub(engine)
    seeded.studio.timing.wall_s_per_s = SLOW

    async def run() -> list[LiveStatus]:
        statuses = seeded.hub.watch_live_status()
        first = await anext(statuses)
        assert first.phase is LivePhase.IDLE
        started = await seeded.hub.start_brew("r-1", "live-key", source=PI, ready=READY)
        seen = await watch_until(statuses)
        assert started.view.brew is not None
        assert seen[-1].brew_id == started.view.brew.id
        return seen

    seen = asyncio.run(run())
    brewing = [status for status in seen if status.phase is LivePhase.BREWING]
    assert brewing, "the stream sent nothing while the brew ran"
    assert not any(status.stale for status in seen)
    assert {status.pour for status in brewing} >= {1, 2}
    # The recipe's targets, labelled as targets: 93 °C, then boiling point.
    targets = {status.pour: status.target_temperature for status in brewing if status.pour}
    assert targets == {1: 93.0, 2: "boiling point"}
    grams = [status.grams for status in brewing if status.grams is not None]
    assert grams == sorted(grams)
    assert grams[-1] > grams[0]
    water = [status.water_ml for status in brewing if status.water_ml is not None]
    assert water == sorted(water)
    assert {status.water_of_ml for status in brewing if status.water_ml is not None} == {300.0}
    left = [status.seconds_left for status in brewing if status.seconds_left is not None]
    assert left == sorted(left, reverse=True)
    assert all(status.pours == 2 for status in brewing if status.brew_id is not None)
    assert [status.sequence for status in seen] == sorted({s.sequence for s in seen})

    last = seen[-1]
    assert (last.phase, last.stale, last.seconds_left, last.message) == (
        LivePhase.FINISHED,
        False,
        0.0,
        None,
    )
    assert last.grams == pytest.approx(300.0)
    assert (last.recipe_id, last.recipe_name, last.profile) == ("r-1", "House omni", "hakim")


def test_reports_that_stop_mid_brew_turn_the_status_stale_not_old(engine: Engine) -> None:
    """The "How to test" scenario: reports stop mid-brew, then come back."""
    seeded = seeded_hub(engine, stale_after_s=STALE_S)
    studio = seeded.studio
    studio.timing.wall_s_per_s = SILENT_SLOW
    studio.stop_reporting_at_pour(2)

    async def run() -> tuple[list[LiveStatus], list[LiveStatus]]:
        statuses = seeded.hub.watch_live_status()
        await anext(statuses)
        await seeded.hub.start_brew("r-1", "stale-key", source=PI, ready=READY)
        before = await watch_until(statuses, until_stale=True)
        assert studio.brewing, "the brew should still be running at the machine"
        studio.resume_reporting()
        after = await watch_until(statuses)
        return before, after

    before, after = asyncio.run(run())
    last_live, stale = before[-2], before[-1]
    assert last_live.pour == 2
    assert last_live.grams is not None
    assert stale.phase is LivePhase.BREWING
    assert stale.stale is True
    # No old numbers: the readings are left out while the machine is silent.
    assert (stale.pour, stale.grams, stale.seconds_left, stale.target_temperature) == (
        None,
        None,
        None,
        None,
    )
    assert stale.last_report_at == last_live.last_report_at
    assert stale.pours == 2
    assert stale.brew_id == last_live.brew_id

    back = after[0]
    assert back.stale is False
    assert back.pour == 2
    assert back.grams is not None
    assert back.grams > last_live.grams
    assert after[-1].phase is LivePhase.FINISHED


def test_a_brew_stopped_at_the_machine_ends_the_live_status_with_its_message(
    engine: Engine,
) -> None:
    seeded = seeded_hub(engine)
    seeded.studio.timing.wall_s_per_s = SLOW
    stopping: list[asyncio.Task[None]] = []
    seeded.studio.at_pour(
        2, lambda _studio: stopping.append(asyncio.create_task(seeded.driver.stop()))
    )

    async def run() -> list[LiveStatus]:
        statuses = seeded.hub.watch_live_status()
        await anext(statuses)
        await seeded.hub.start_brew("r-1", "stop-key", source=PI, ready=READY)
        seen = await watch_until(statuses)
        # The machine's own end comes first; history's message follows.
        async with asyncio.timeout(5):
            while seen[-1].message is None:
                seen.append(await anext(statuses))
        return seen

    seen = asyncio.run(run())
    assert seen[-1].phase is LivePhase.STOPPED
    assert seen[-1].message == "Finjan stopped the brew."


def test_a_hub_with_no_machine_is_idle_for_good(engine: Engine) -> None:
    hub = Hub(engine, FakeSync(result=None), NoMachineDriver())  # type: ignore[arg-type]

    async def run() -> LiveStatus:
        statuses = hub.watch_live_status()
        first = await anext(statuses)
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.05):
                await anext(statuses)
        return first

    assert asyncio.run(run()) == IDLE
    assert hub.live_status() == IDLE


# --- Integration, over the API's server-sent events --------------------------


@pytest.fixture
def served(engine: Engine) -> Iterator[tuple[str, SeededHub]]:
    """The API on uvicorn on a free local port, as on the Pi."""
    seeded = seeded_hub(engine, stale_after_s=STALE_S)
    app = create_app(seeded.hub, run_background=False)
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", lifespan="on"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "the API server didn't start"
        time.sleep(0.02)
    try:
        yield f"http://127.0.0.1:{sock.getsockname()[1]}", seeded
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()


def _events(response: httpx.Response) -> Iterator[dict[str, object]]:
    data: list[str] = []
    for line in response.iter_lines():
        if line.startswith("data:"):
            data.append(line.removeprefix("data:").strip())
        elif not line and data:
            yield json.loads("\n".join(data))
            data = []


def test_the_stream_says_when_the_machine_stops_reporting(
    served: tuple[str, SeededHub],
) -> None:
    url, seeded = served
    studio = seeded.studio
    studio.timing.wall_s_per_s = SILENT_SLOW
    studio.stop_reporting_at_pour(2)
    seen: list[dict[str, object]] = []
    with httpx.stream("GET", url + STREAM, timeout=10) as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        assert response.headers["cache-control"] == "no-cache"
        events = _events(response)
        seen.append(next(events))
        assert seen[0]["phase"] == "idle"
        started = httpx.post(
            f"{url}{API_PREFIX}/brews",
            json={"recipe_id": "r-1", "ready": READY_BODY},
            headers={**FROM_PI, "Idempotency-Key": "sse-key"},
            timeout=10,
        )
        assert started.status_code == 202
        for event in events:
            seen.append(event)
            if event["stale"]:
                studio.resume_reporting()
            if event["phase"] == "finished":
                break

    stale = [event for event in seen if event["stale"]]
    assert stale, "the stream never said the machine stopped reporting"
    assert all(
        (event["pour"], event["water_ml"], event["seconds_left"]) == (None, None, None)
        for event in stale
    )
    after = seen[seen.index(stale[-1]) + 1 :]
    assert after
    assert after[0]["stale"] is False
    assert after[0]["grams"] is not None
    assert seen[-1]["phase"] == "finished"
    assert httpx.get(f"{url}{API_PREFIX}/live-brew", timeout=10).json()["phase"] == "finished"


# --- Unit: the live status from driver events ---------------------------------


def _record(
    brew_id: int = 7, status: BrewStatus = BrewStatus.STARTED, **extra: object
) -> BrewRecord:
    fields: dict[str, object] = {
        "id": brew_id,
        "profile": "hakim",
        "account_recipe_id": "r-1",
        "recipe_name": "House omni",
        "status": status,
        "failure": None,
        "stop_reason": None,
        "message": None,
        "machine_reasons": (),
        "water_needed_ml": None,
        "grams": None,
        "seconds": None,
        "firmware_version": None,
        "requested_at": NOW,
        "started_at": NOW,
        "ended_at": None,
    }
    fields.update(extra)
    return BrewRecord(**fields)  # type: ignore[arg-type]


def _event(kind: EventKind, **detail: object) -> MachineEvent:
    return MachineEvent(kind, detail)


def _live(**kwargs: object) -> LiveBrew:
    return LiveBrew(None, clock=lambda: NOW, **kwargs)  # type: ignore[arg-type]


def test_the_status_knows_the_recipes_pours_and_when_the_grinder_is_done() -> None:
    recipe = {"grind": 50, "pours": [{"water_ml": 30.0}, {"water_ml": 60}]}

    async def run() -> None:
        live = _live()
        live.begin(_record(recipe=recipe))
        assert (live.status().pours_ml, live.status().grinding) == ((30.0, 60.0), True)
        live.hear(_event(EventKind.GRINDER_RAN, seconds=9))
        assert live.status().grinding is False
        # The machine can report before the hub hears of the start.
        early = _live()
        early.hear(_event(EventKind.POUR, pour=1, pours=2))
        assert early.status().grinding is False
        early.begin(_record(recipe=recipe))
        assert (early.status().pours_ml, early.status().grinding) == ((30.0, 60.0), False)
        unknown = _live()
        unknown.hear(_event(EventKind.WEIGHT, grams=1))
        assert unknown.status().grinding is None
        unknown.begin(_record(recipe={**recipe, "grind": 0}))
        assert unknown.status().grinding is False
        for one in (live, early, unknown):
            await one.close()

    asyncio.run(run())


def test_readings_fill_in_the_status_as_the_machine_reports_them() -> None:
    async def run() -> None:
        live = _live()
        live.begin(_record(), (93, "boiling point"))
        status = live.status()
        assert (status.phase, status.brew_id, status.pours, status.pour) == (
            LivePhase.BREWING,
            7,
            2,
            None,
        )
        assert status.last_report_at == NOW
        live.hear(_event(EventKind.POUR, pour=1, pours=2))
        assert live.status().target_temperature == 93.0
        live.hear(_event(EventKind.POUR, pour=2, pours=2, target_temperature="boiling point"))
        live.hear(_event(EventKind.WEIGHT, grams=120.5))
        live.hear(_event(EventKind.TIME_LEFT, seconds=42, estimated=True))
        status = live.status()
        assert (status.pour, status.target_temperature, status.grams) == (
            2,
            "boiling point",
            120.5,
        )
        assert (status.seconds_left, status.seconds_left_estimated) == (42.0, True)
        await live.close()

    asyncio.run(run())


def test_readings_before_the_hub_hears_of_the_start_belong_to_the_brew() -> None:
    async def run() -> None:
        live = _live()
        live.hear(_event(EventKind.POUR, pour=1, pours=3))
        live.hear(_event(EventKind.WEIGHT, grams=10))
        early = live.status()
        assert (early.phase, early.brew_id, early.target_temperature) == (
            LivePhase.BREWING,
            None,
            None,
        )
        live.begin(_record(), (91, 92, 93))
        status = live.status()
        assert (status.brew_id, status.pour, status.grams, status.pours) == (7, 1, 10.0, 3)
        assert status.target_temperature == 91.0
        await live.close()

    asyncio.run(run())


def test_a_brew_that_ends_before_the_hub_hears_of_its_start_keeps_its_end() -> None:
    async def run() -> None:
        live = _live()
        live.hear(_event(EventKind.WEIGHT, grams=200))
        live.hear(_event(EventKind.BREW_FINISHED, grams=210.0, seconds=120))
        live.begin(_record(), ())
        status = live.status()
        assert (status.phase, status.brew_id, status.grams) == (LivePhase.FINISHED, 7, 210.0)
        live.end(_record(status=BrewStatus.FINISHED, grams=210.0))
        assert live.status().phase is LivePhase.FINISHED
        await live.close()

    asyncio.run(run())


def test_a_fault_ends_the_status_with_history_s_message() -> None:
    async def run() -> None:
        live = _live()
        live.begin(_record(), ())
        live.hear(_event(EventKind.BREW_ERROR, reason="no_beans", pour=0))
        assert live.status().phase is LivePhase.FAILED
        live.end(_record(status=BrewStatus.FAILED, message="No beans."))
        assert live.status().message == "No beans."
        await live.close()

    asyncio.run(run())


def test_a_dropped_link_ends_the_status_from_history() -> None:
    async def run() -> None:
        live = _live()
        live.begin(_record(), ())
        live.hear(_event(EventKind.LINK_LOST))
        assert live.status().phase is LivePhase.BREWING
        live.end(_record(status=BrewStatus.FAILED, message="The link dropped."))
        status = live.status()
        assert (status.phase, status.message) == (LivePhase.FAILED, "The link dropped.")
        await live.close()

    asyncio.run(run())


def test_the_end_of_another_brew_and_unknown_readings_change_nothing() -> None:
    async def run() -> None:
        live = _live()
        live.hear(_event(EventKind.BREW_FINISHED, grams=1.0))  # no brew running
        live.hear(_event(EventKind.CONNECTED))
        assert live.status() == IDLE
        live.begin(_record(), ())
        before = live.status()
        live.end(_record(brew_id=99, status=BrewStatus.FINISHED))
        live.end(_record(status=BrewStatus.STARTED))
        live.hear(_event(EventKind.POUR, pour=0))
        live.hear(_event(EventKind.WEIGHT, grams="heavy"))
        live.hear(_event(EventKind.TIME_LEFT, seconds=None))
        assert live.status() == before
        await live.close()

    asyncio.run(run())


def test_a_silent_machine_makes_the_status_stale_and_any_report_makes_it_live() -> None:
    async def run() -> None:
        live = _live(stale_after_s=0.02)
        live.begin(_record(), (93,))
        live.hear(_event(EventKind.POUR, pour=1, pours=1))
        live.hear(_event(EventKind.WEIGHT, grams=50))
        await asyncio.sleep(0.05)
        stale = live.status()
        assert stale.stale is True
        assert (stale.pour, stale.grams, stale.target_temperature) == (None, None, None)
        # The real driver passes every notification on: that counts as a report.
        live.hear(_event(EventKind.MACHINE_NOTICE, cmd=40523))
        back = live.status()
        assert back.stale is False
        assert (back.pour, back.grams, back.target_temperature) == (1, 50.0, 93.0)
        live.end(_record(status=BrewStatus.FINISHED))
        await asyncio.sleep(0.05)
        assert live.status().stale is False
        await live.close()

    asyncio.run(run())


def test_a_watcher_that_falls_behind_gets_the_newest_status() -> None:
    async def run() -> None:
        live = _live()
        statuses = live.watch()
        assert (await anext(statuses)).sequence == 0
        live.begin(_record(), ())
        for grams in range(10):
            live.hear(_event(EventKind.WEIGHT, grams=grams))
        newest = await anext(statuses)
        assert newest.grams == 9.0
        assert newest == live.status()
        await live.close()

    asyncio.run(run())


def test_the_hub_hears_the_driver_only_once() -> None:
    async def run() -> None:
        driver = SimulatedDriver(SimulatedStudio())
        live = LiveBrew(driver)
        live.listen()
        live.listen()
        assert len(driver._events._subscriptions) == 1
        await live.close()
        await asyncio.sleep(0)
        assert driver._events._subscriptions == []

    asyncio.run(run())


# --- The simulator's silent machine -------------------------------------------


def test_the_simulator_sends_nothing_while_it_isnt_reporting() -> None:
    studio = SimulatedStudio()
    heard: list[MachineEvent] = []
    studio.open_link(studio, heard.append, lambda: None)
    studio.stop_reporting()
    studio.water_low = True
    assert heard == []
    assert studio.emitted == []
    studio.resume_reporting()
    studio.water_low = False
    assert [event.kind for event in heard] == [EventKind.WATER_LEVEL]


def test_a_report_that_changes_nothing_keeps_the_status_live_without_a_new_one() -> None:
    async def run() -> None:
        live = _live(stale_after_s=0.05)
        live.begin(_record(), ())
        live.hear(_event(EventKind.WEIGHT, grams=5))
        before = live.status()
        for _ in range(4):
            await asyncio.sleep(0.02)
            live.hear(_event(EventKind.MACHINE_NOTICE, cmd=40523))
        assert live.status() == before
        await live.close()

    asyncio.run(run())
