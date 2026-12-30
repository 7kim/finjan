"""Reminders to look after the machine (#58, FR-07). Every value is fake.

The clock is the test's own, on a Pi in Dubai, so days start at 20:00 UTC.
"""

import time
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from finjan.core.activity import ActivityAction, ActivitySource, Surface, list_activity
from finjan.core.care import (
    CareInvalidError,
    CareState,
    CareStatus,
    CareTask,
    add_months,
    care_tasks,
    mark_done,
    set_care_rule,
    snooze,
)
from finjan.core.storage import BrewRow, migrate
from tests.fake_hub import PI, seeded_hub

IPHONE = ActivitySource(Surface.IPHONE)

NOON = datetime(2027, 1, 31, 8, 0, tzinfo=UTC)  # 12:00 in Dubai
TODAY = date(2027, 1, 31)
GROUND = {"dripper": "omni", "dose_g": 20.0, "grind": 50}


@pytest.fixture(autouse=True)
def _in_dubai(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("TZ", "Asia/Dubai")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.fixture
def db(engine: Engine) -> Engine:
    migrate(engine)
    return engine


def _brews(
    engine: Engine, count: int, at: datetime = NOON, recipe: dict[str, Any] | None = None
) -> None:
    with Session(engine) as session, session.begin():
        session.add_all(
            BrewRow(
                profile="hakim",
                account_recipe_id="r-1",
                recipe=GROUND if recipe is None else recipe,
                status="finished",
                requested_at=at,
                started_at=at,
            )
            for _ in range(count)
        )


def _task(engine: Engine, task: CareTask, now: datetime = NOON) -> CareStatus:
    [found] = [status for status in care_tasks(engine, clock=lambda: now) if status.task is task]
    return found


def _done(engine: Engine, task: CareTask, day: date | None = None, now: datetime = NOON) -> None:
    mark_done(engine, task, day, "hakim", clock=lambda: now)


@pytest.mark.parametrize(
    ("day", "months", "expected"),
    [
        (date(2027, 1, 31), 1, date(2027, 2, 28)),
        (date(2028, 1, 31), 1, date(2028, 2, 29)),  # a leap year
        (date(2028, 2, 29), 12, date(2029, 2, 28)),
        (date(2026, 11, 30), 3, date(2027, 2, 28)),
        (date(2026, 12, 15), 1, date(2027, 1, 15)),
        (date(2027, 3, 31), 24, date(2029, 3, 31)),
    ],
)
def test_calendar_months_end_on_a_day_that_exists(day: date, months: int, expected: date) -> None:
    assert add_months(day, months) == expected


def test_nothing_is_known_before_anyone_says(db: Engine) -> None:
    assert [
        (status.state, status.done_on, status.next_due, status.reminds)
        for status in care_tasks(db, clock=lambda: NOON)
    ] == [(CareState.UNKNOWN, None, None, False)] * 4


def test_300_brews_ask_for_descaling_and_done_starts_again(db: Engine) -> None:
    _brews(db, 299)
    assert _task(db, CareTask.DESCALE).state is CareState.UNKNOWN
    _brews(db, 1)
    due = _task(db, CareTask.DESCALE)
    assert (due.state, due.counted, due.next_due, due.reminds) == (CareState.DUE, 300, TODAY, True)
    _done(db, CareTask.DESCALE)
    again = _task(db, CareTask.DESCALE)
    assert (again.state, again.counted) == (CareState.UP_TO_DATE, 0)
    assert (again.done_on, again.next_due) == (TODAY, date(2027, 4, 30))
    _brews(db, 1, NOON + timedelta(minutes=1))
    assert _task(db, CareTask.DESCALE).counted == 1


def test_a_kilogram_through_the_grinder_asks_for_tablets(db: Engine) -> None:
    _brews(db, 49)
    # None of these grind the household's beans.
    _brews(db, 9, recipe={**GROUND, "grind": 0})
    _brews(db, 9, recipe={**GROUND, "dripper": "xpod"})
    _brews(db, 9, recipe={**GROUND, "dripper": "tea"})
    assert _task(db, CareTask.CLEANING_TABLETS).counted == 980
    _brews(db, 1)
    due = _task(db, CareTask.CLEANING_TABLETS)
    assert (due.state, due.counted) == (CareState.DUE, 1000)
    _done(db, CareTask.CLEANING_TABLETS)
    again = _task(db, CareTask.CLEANING_TABLETS)
    assert (again.state, again.counted, again.next_due) == (CareState.UP_TO_DATE, 0, None)


def test_a_brew_that_never_started_is_not_counted(db: Engine) -> None:
    _brews(db, 1)
    with Session(db) as session, session.begin():
        session.query(BrewRow).one().started_at = None
    assert _task(db, CareTask.DESCALE).counted == 0


def test_descaling_is_due_at_whichever_comes_first(db: Engine) -> None:
    _done(db, CareTask.DESCALE, date(2026, 11, 30))
    before = _task(db, CareTask.DESCALE)
    assert (before.state, before.next_due) == (CareState.UP_TO_DATE, date(2027, 2, 28))
    on_the_day = NOON + timedelta(days=28)
    assert _task(db, CareTask.DESCALE, on_the_day).state is CareState.DUE
    _brews(db, 300, NOON - timedelta(days=3))  # the count gets there before the date
    assert _task(db, CareTask.DESCALE).next_due == TODAY - timedelta(days=3)


def test_a_week_late_is_overdue(db: Engine) -> None:
    _done(db, CareTask.CLEAN_TANK, date(2026, 10, 25))  # due on 25 January
    assert _task(db, CareTask.CLEAN_TANK).state is CareState.DUE
    assert _task(db, CareTask.CLEAN_TANK, NOON + timedelta(days=1)).state is CareState.OVERDUE


def test_the_grinder_is_brushed_only_in_weeks_it_ran(db: Engine) -> None:
    _done(db, CareTask.BRUSH_GRINDER, TODAY - timedelta(days=20))
    idle = _task(db, CareTask.BRUSH_GRINDER)
    assert (idle.state, idle.next_due) == (CareState.UP_TO_DATE, None)
    _brews(db, 1, recipe={**GROUND, "dripper": "xpod"})
    assert _task(db, CareTask.BRUSH_GRINDER).next_due is None
    _brews(db, 1)
    ran = _task(db, CareTask.BRUSH_GRINDER)
    assert (ran.state, ran.next_due) == (CareState.DUE, TODAY)
    _done(db, CareTask.BRUSH_GRINDER, TODAY - timedelta(days=2))
    assert _task(db, CareTask.BRUSH_GRINDER).next_due == TODAY + timedelta(days=5)


def test_a_past_date_can_be_entered_and_corrected(db: Engine) -> None:
    ago = NOON - timedelta(days=10)
    _brews(db, 2, ago)
    _brews(db, 3, ago + timedelta(days=1))
    _done(db, CareTask.DESCALE, ago.date())
    # Brews on the day itself count as before it.
    assert _task(db, CareTask.DESCALE).counted == 3
    _done(db, CareTask.DESCALE, ago.date() - timedelta(days=1))
    assert _task(db, CareTask.DESCALE).counted == 5
    for wrong in (TODAY + timedelta(days=1), date(1999, 12, 31)):
        with pytest.raises(CareInvalidError):
            _done(db, CareTask.DESCALE, wrong)
    assert _task(db, CareTask.DESCALE).done_on == ago.date() - timedelta(days=1)


def test_today_is_the_households_day_not_utcs(db: Engine) -> None:
    late = datetime(2027, 1, 31, 21, 0, tzinfo=UTC)  # 01:00 on 1 February in Dubai
    _done(db, CareTask.CLEAN_TANK, date(2027, 2, 1), late)
    assert _task(db, CareTask.CLEAN_TANK, late).done_on == date(2027, 2, 1)


def test_a_snooze_quiets_the_reminder_and_leaves_it_due(db: Engine) -> None:
    with pytest.raises(CareInvalidError):  # nothing is due yet
        snooze(db, CareTask.DESCALE, 3, "hakim", clock=lambda: NOON)
    _brews(db, 300)
    for days in (0, 31):
        with pytest.raises(CareInvalidError):
            snooze(db, CareTask.DESCALE, days, "hakim", clock=lambda: NOON)
    snooze(db, CareTask.DESCALE, 3, "hakim", clock=lambda: NOON)
    quiet = _task(db, CareTask.DESCALE)
    assert (quiet.state, quiet.reminds, quiet.done_on) == (CareState.DUE, False, None)
    assert _task(db, CareTask.DESCALE, NOON + timedelta(days=2)).reminds is False
    assert _task(db, CareTask.DESCALE, NOON + timedelta(days=3)).reminds is True


def test_each_number_can_be_changed(db: Engine) -> None:
    _done(db, CareTask.DESCALE)
    set_care_rule(db, CareTask.DESCALE, None, 1, "hakim")  # the monthly reminder
    assert _task(db, CareTask.DESCALE).next_due == date(2027, 2, 28)
    assert _task(db, CareTask.DESCALE).rule.count == 300
    set_care_rule(db, CareTask.DESCALE, 2, None, "hakim")
    _brews(db, 2, NOON + timedelta(minutes=1))
    assert _task(db, CareTask.DESCALE).state is CareState.DUE
    assert _task(db, CareTask.DESCALE).rule.interval == 1
    wrong: list[tuple[CareTask, int | None, int | None]] = [
        (CareTask.DESCALE, 0, None),
        (CareTask.DESCALE, 100_001, None),
        (CareTask.DESCALE, None, 25),
        (CareTask.BRUSH_GRINDER, None, 366),
        (CareTask.CLEAN_TANK, 5, None),
        (CareTask.CLEANING_TABLETS, None, 5),
    ]
    for task, count, interval in wrong:
        with pytest.raises(CareInvalidError):
            set_care_rule(db, task, count, interval, "hakim")


def test_changes_are_shared_and_logged_and_never_touch_the_machine(engine: Engine) -> None:
    hub = seeded_hub(engine).hub
    _brews(engine, 300, datetime.now(UTC) - timedelta(minutes=1))
    assert hub.idle_screen().care == (CareTask.CLEANING_TABLETS, CareTask.DESCALE)
    hub.snooze_care(CareTask.CLEANING_TABLETS, 3, "brother", source=IPHONE)
    assert hub.idle_screen().care == (CareTask.DESCALE,)
    hub.care_done(CareTask.DESCALE, date(2026, 1, 2), "brother", source=IPHONE)
    hub.care_done(CareTask.DESCALE, date(2026, 1, 3), "hakim", source=PI)
    hub.set_care_rule(CareTask.DESCALE, None, 1, "hakim", source=PI)
    with pytest.raises(CareInvalidError):
        hub.care_done(CareTask.DESCALE, date(2999, 1, 1), "hakim", source=PI)
    logged = [
        (entry.action, entry.profile, entry.detail, entry.ok)
        for entry in list_activity(engine)
        if entry.action.startswith("care")
    ]
    assert [(action, who, ok) for action, who, _, ok in logged] == [
        (ActivityAction.CARE_DONE, "hakim", False),
        (ActivityAction.CARE_RULE_SET, "hakim", True),
        (ActivityAction.CARE_DONE, "hakim", True),
        (ActivityAction.CARE_DONE, "brother", True),
        (ActivityAction.CARE_SNOOZED, "brother", True),
    ]
    assert logged[2][2] == "descale 2026-01-03, was 2026-01-02"
    assert not any(e.action is ActivityAction.BREW_REQUESTED for e in list_activity(engine))
