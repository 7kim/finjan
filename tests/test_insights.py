"""Each person's own coffee over a period (#56, FR-28). Every value is fake.

The week of brews goes through the real brew action, on the simulated xBloom
Studio, and only its times are moved afterwards.
"""

import asyncio
import time
from collections import Counter
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import Engine, update
from sqlalchemy.orm import Session

from finjan.core.activity import DONE, ActivityAction
from finjan.core.beans import BagDraft
from finjan.core.errors import BrewNotStartedError, ProfileKeepsNothingError
from finjan.core.insights import CupGroup, InsightPeriod, Insights, insights
from finjan.core.storage import ActivityRow, BrewRow
from tests.fake_hub import PI, READY, SeededHub, seeded_hub
from tests.test_profiles import keep_copy


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    return seeded_hub(engine)


def _brew(seeded: SeededHub, profile: str, recipe: str = "r-1") -> int:
    key = f"cup-{len(seeded.hub.brews(200))}"

    async def run() -> None:
        await seeded.hub.start_brew(recipe, key, profile, source=PI, ready=READY)
        await seeded.studio.wait_until_idle()
        async with asyncio.timeout(5):
            while seeded.hub.brew_queue().busy:
                await asyncio.sleep(0.005)

    asyncio.run(run())
    return seeded.hub.brews(1)[0].id


def _move(engine: Engine, brew_id: int, when: datetime) -> None:
    with Session(engine) as session, session.begin():
        session.execute(update(BrewRow).where(BrewRow.id == brew_id).values(started_at=when))
        session.execute(update(ActivityRow).where(ActivityRow.brew_id == brew_id).values(at=when))


def _bag(seeded: SeededHub, name: str) -> None:
    bag = seeded.hub.add_bean_bag(BagDraft(name=name, weight_g=250), source=PI)
    seeded.hub.use_bean_bag(bag.id, source=PI)


def test_a_week_of_brews_for_two_people_matches_the_log(seeded: SeededHub, engine: Engine) -> None:
    hub = seeded.hub
    for profile, recipe in (("hakim", "r-9"), ("brother", "r-1")):
        keep_copy(engine, profile, recipe)
    now = datetime.now(UTC)
    for day in range(6, -1, -1):
        for profile, recipe in (("hakim", "r-1"), ("hakim", "r-9"), ("brother", "r-1")):
            if day % 2 and recipe == "r-9":
                continue
            _move(engine, _brew(seeded, profile, recipe), now - timedelta(days=day))
    with pytest.raises(BrewNotStartedError):  # logged, but no cup
        asyncio.run(hub.start_brew("r-1", "not-ready", source=PI))
    _brew(seeded, "hakim")

    for profile, cups in (("hakim", 12), ("brother", 7)):
        logged = Counter(
            entry.recipe_id
            for entry in hub.activity(profile=profile, limit=200)
            if entry.action is ActivityAction.BREW_REQUESTED and entry.outcome == DONE
        )
        week = hub.insights(profile, InsightPeriod.WEEK)
        assert week.cups == logged.total() == cups
        assert sorted(group.cups for group in week.by_recipe) == sorted(logged.values())


def test_cups_group_by_recipe_and_bean_with_their_ratings_and_filter_by_water(
    seeded: SeededHub, engine: Engine
) -> None:
    hub = seeded.hub
    keep_copy(engine, "brother", "r-1")
    first = _brew(seeded, "hakim")  # before any bag or water
    _bag(seeded, "Guji")
    jug = hub.add_water("Filter jug", source=PI)[0]
    second = _brew(seeded, "hakim")
    _bag(seeded, "guji")  # another bag of the same coffee
    bottled = hub.add_water("Bottled", source=PI)[1]
    hub.use_water(bottled.id, source=PI)
    _brew(seeded, "hakim")
    _brew(seeded, "brother")
    hub.rate_brew(first, 5, source=PI)
    hub.rate_brew(second, 4, source=PI)

    def look(water_id: int | None = None, profile: str = "hakim") -> Insights:
        return hub.insights(profile, InsightPeriod.WEEK, water_id)

    assert look().by_recipe == (CupGroup("House omni", 3, 4.5),)
    assert look().by_bean == (CupGroup("guji", 2, 4.0), CupGroup(None, 1, 5.0))
    assert look().waters == ((jug.id, "Filter jug"), (bottled.id, "Bottled"))
    assert look(jug.id).by_bean == (CupGroup("Guji", 1, 4.0),)
    assert look(bottled.id).by_bean == (CupGroup("guji", 1, None),)
    assert (look(99).cups, look(99).by_recipe) == (0, ())
    assert (look(profile="brother").cups, look(profile="brother").waters) == (
        1,
        ((bottled.id, "Bottled"),),
    )
    hub.remove_water(jug.id, source=PI)
    assert look(jug.id).cups == 1  # off the list, still in the past


def test_the_guest_has_none(seeded: SeededHub) -> None:
    with pytest.raises(ProfileKeepsNothingError):
        seeded.hub.insights("guest", InsightPeriod.WEEK)


@pytest.fixture
def dubai_time(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("TZ", "Asia/Dubai")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.mark.usefixtures("dubai_time")
@pytest.mark.parametrize(
    ("now", "monday"),
    [
        (datetime(2026, 12, 27, 19, 59, tzinfo=UTC), date(2026, 12, 14)),  # Sunday, 23:59
        (datetime(2026, 12, 27, 20, 0, tzinfo=UTC), date(2026, 12, 21)),  # Monday, 00:00
        (datetime(2026, 12, 31, 9, 0, tzinfo=UTC), date(2026, 12, 21)),
    ],
)
def test_the_weekly_report_is_the_last_full_week(
    seeded: SeededHub, engine: Engine, now: datetime, monday: date
) -> None:
    start = datetime(monday.year, monday.month, monday.day, tzinfo=UTC) - timedelta(hours=4)
    end = start + timedelta(days=7)
    keep_copy(engine, "brother", "r-1")
    second = timedelta(seconds=1)
    for profile, when, score in (
        ("hakim", start - second, 1),
        ("hakim", start, 5),
        ("hakim", start + timedelta(days=3), None),
        ("hakim", end - second, 4),
        ("hakim", end, 1),
        ("brother", start, 2),
    ):
        brew = _brew(seeded, profile)
        if score is not None:
            seeded.hub.rate_brew(brew, score, source=PI)
        _move(engine, brew, when)

    found = insights(engine, "hakim", InsightPeriod.LAST_WEEK, now)
    assert (found.first_day, found.last_day) == (monday, monday + timedelta(days=6))
    assert (found.cups, found.rating, found.rated_cups) == (3, 4.5, 2)
    other = insights(engine, "brother", InsightPeriod.LAST_WEEK, now)
    assert (other.cups, other.rating) == (1, 2.0)


@pytest.mark.usefixtures("dubai_time")
@pytest.mark.parametrize(
    ("period", "first_day"),
    [
        (InsightPeriod.WEEK, date(2026, 12, 25)),
        (InsightPeriod.MONTH, date(2026, 12, 2)),
        (InsightPeriod.THREE_MONTHS, date(2026, 10, 3)),
    ],
)
def test_a_period_starts_at_midnight_at_home(
    seeded: SeededHub, engine: Engine, period: InsightPeriod, first_day: date
) -> None:
    now = datetime(2026, 12, 30, 21, 0, tzinfo=UTC)  # already 31 Dec in Dubai (UTC+4)
    brew = _brew(seeded, "hakim")
    midnight = datetime(first_day.year, first_day.month, first_day.day, tzinfo=UTC) - timedelta(
        hours=4
    )
    for when, cups in ((midnight, 1), (midnight - timedelta(seconds=1), 0)):
        _move(engine, brew, when)
        found = insights(engine, "hakim", period, now)
        assert (found.first_day, found.last_day) == (first_day, date(2026, 12, 31))
        assert found.cups == cups
