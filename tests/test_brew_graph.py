"""A brew's graph (#172): what the machine reported, kept after the brew, for its own person."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from finjan.core.activity import ActivitySource, Surface
from finjan.core.brewing.history import get_brew
from finjan.core.brewing.trace import GraphPoint, TraceRecorder, planned_water, save_trace
from finjan.core.errors import BrewNotFoundError, ProfileKeepsNothingError
from finjan.core.profiles import BROTHER, GUEST, HAKIM
from finjan.core.recipes import DripperType
from finjan.core.rinse import RINSES, rinse_id
from finjan.core.storage import BrewTraceRow
from tests.fake_hub import PI, READY, SeededHub, seeded_hub
from tests.test_blind_test import hub_with_both, start
from tests.test_cup_ratings import a_brew
from tests.test_rinse import idle

IPHONE = ActivitySource(Surface.IPHONE)
START = datetime(2026, 12, 31, 7, 0, tzinfo=UTC)


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    seeded = seeded_hub(engine)
    seeded.studio.timing.wall_s_per_s = 0.002
    return seeded


def at(seconds: float) -> datetime:
    return START + timedelta(seconds=seconds)


def kept(engine: Engine) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(BrewTraceRow)) or 0


async def saved(seeded: SeededHub, count: int) -> None:
    await idle(seeded)
    async with asyncio.timeout(5):
        while kept(seeded.hub._engine) < count:
            await asyncio.sleep(0.005)


def test_a_brew_keeps_its_weight_and_pours_for_its_own_person(seeded: SeededHub) -> None:
    async def run() -> None:
        await seeded.hub.start_brew("r-1", "one", source=PI, ready=READY)
        await saved(seeded, 1)

    asyncio.run(run())
    (cup,) = seeded.hub.recent_cups(HAKIM)
    assert cup.has_graph
    graph = seeded.hub.brew_graph(HAKIM, cup.brew_id)
    assert graph.recipe is not None
    assert len(graph.pours) == len(graph.recipe.pours)
    assert graph.pours[0] == 0.0
    assert list(graph.pours) == sorted(graph.pours)
    assert graph.weights[-1].grams == seeded.hub.brews(1)[0].grams
    with pytest.raises(BrewNotFoundError):
        seeded.hub.brew_graph(BROTHER, cup.brew_id)
    with pytest.raises(ProfileKeepsNothingError):
        seeded.hub.brew_graph(GUEST, cup.brew_id)


def test_a_stopped_brew_keeps_what_it_had_and_says_it_ended_early(seeded: SeededHub) -> None:
    seeded.studio.timing.wall_s_per_s = 0.02

    async def run() -> None:
        started = await seeded.hub.start_brew("r-1", "one", source=PI, ready=READY)
        async with asyncio.timeout(10):
            while (seeded.live.status().grams or 0) < 5:
                await asyncio.sleep(0.005)
        assert started.view.brew is not None
        await seeded.hub.stop_brew_at_the_pi(started.view.brew.id, HAKIM, source=PI)
        await saved(seeded, 1)

    asyncio.run(run())
    graph = seeded.hub.brew_graph(HAKIM, seeded.hub.brews(1)[0].id)
    assert graph.status == "stopped"
    assert graph.weights


def test_a_rinse_keeps_no_readings(seeded: SeededHub) -> None:
    seeded.hub.set_rinse(HAKIM, 60, source=IPHONE)

    async def run() -> None:
        await seeded.hub.rinse(HAKIM, "one", DripperType.OMNI, source=IPHONE)
        await idle(seeded)
        await asyncio.sleep(0.05)

    asyncio.run(run())
    assert kept(seeded.hub._engine) == 0


def test_a_blind_cup_has_no_graph_until_both_are_rated(engine: Engine) -> None:
    seeded = hub_with_both(engine)
    hub = seeded.hub
    start(seeded)

    async def run() -> None:
        for count, key in enumerate(("one", "two"), 1):
            await hub.brew_blind_cup(HAKIM, key, source=IPHONE, ready=READY)
            await saved(seeded, count)

    asyncio.run(run())
    ids = [brew.id for brew in hub.brews()]
    assert not any(cup.has_graph for cup in hub.recent_cups(HAKIM))
    for brew_id in ids:
        with pytest.raises(BrewNotFoundError):
            hub.brew_graph(HAKIM, brew_id)
    for brew_id in ids:
        hub.rate_brew(brew_id, 4, source=PI)
    assert all(hub.brew_graph(HAKIM, brew_id).weights for brew_id in ids)


def test_one_weight_a_second_is_kept_with_the_last_before_a_pause() -> None:
    trace = TraceRecorder(START)
    for tenths in range(25):
        trace.weight(at(tenths / 10), float(tenths))
    trace.weight(at(20), 30.0)
    assert trace.done().weights == [
        (0.0, 0.0),
        (1.0, 10.0),
        (2.0, 20.0),
        (2.4, 24.0),
        (20.0, 30.0),
    ]


def test_silence_is_a_gap_and_not_a_line() -> None:
    trace = TraceRecorder(START)
    trace.gap(at(0))  # nothing was heard yet, so nothing is missing
    trace.weight(at(1), 5.0)
    trace.gap(at(1.5))
    trace.gap(at(9))
    trace.weight(at(9.2), 40.0)
    assert trace.done().weights == [(1.0, 5.0), (1.5, None), (9.2, 40.0)]


def test_readings_go_after_90_days_and_an_empty_trace_is_not_kept(engine: Engine) -> None:
    seeded_hub(engine)
    brew = get_brew(engine, a_brew(engine, HAKIM))
    save_trace(engine, brew, TraceRecorder(START), START)
    assert kept(engine) == 0
    trace = TraceRecorder(START, weights=[(0.0, 1.0)])
    save_trace(engine, brew, trace, brew.requested_at + timedelta(days=89))
    assert kept(engine) == 1
    newer = get_brew(engine, a_brew(engine, HAKIM))
    save_trace(engine, newer, trace, brew.requested_at + timedelta(days=91))
    assert kept(engine) == 0


def test_a_problem_saving_never_reaches_the_brew(
    engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    seeded_hub(engine)
    brew = get_brew(engine, a_brew(engine, HAKIM))
    BrewTraceRow.__table__.drop(engine)  # type: ignore[attr-defined]
    save_trace(engine, brew, TraceRecorder(START, weights=[(0.0, 1.0)]), START)
    assert "its readings weren't saved" in caplog.text


def test_the_recipes_water_follows_its_flow_and_pauses() -> None:
    recipe = RINSES[rinse_id(60, DripperType.OMNI)]
    pour = replace(recipe.pours[0], water_ml=30.0, flow_ml_s=3.0, pause_s=5)
    points = planned_water(replace(recipe, pours=(pour, replace(pour, pause_s=0))))
    assert [(point.seconds, point.grams) for point in points] == [
        (0.0, 0.0),
        (10.0, 30.0),
        (15.0, 30.0),
        (25.0, 60.0),
    ]


def test_the_weight_from_before_the_first_pour_holds_at_its_start(engine: Engine) -> None:
    seeded = seeded_hub(engine)
    brew = get_brew(engine, a_brew(engine, HAKIM))
    trace = TraceRecorder(START, weights=[(1.0, 0.0), (4.0, 0.2), (12.0, 9.0)], pours=[10.0])
    save_trace(engine, brew, trace, brew.requested_at)
    points = seeded.hub.brew_graph(HAKIM, brew.id).weights
    assert points == (GraphPoint(0.0, 0.2), GraphPoint(2.0, 9.0))
