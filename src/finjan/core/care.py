"""Reminders to look after the machine, by brews, beans and time (#58, FR-07).

Core only reminds. Nothing here starts cleaning or descaling on the machine.
Counts are worked out from the brews in history each time, so there is no
counter to drift: marking a task done moves the point they are counted from.
Days are the household's, in the Pi's own time zone.

See ``docs/decisions/0050-care-reminders.md``.
"""

import calendar
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from finjan.core.beans import TAKES_BEANS
from finjan.core.errors import CoreError, ErrorCode, FieldProblem
from finjan.core.profiles import require_profile
from finjan.core.storage import IS_A_CUP, BrewRow, CareTaskRow, SupplyRow
from finjan.core.supplies import Supply, take_one


class CareTask(StrEnum):
    """One job that keeps the machine healthy."""

    BRUSH_GRINDER = "brush_grinder"
    CLEANING_TABLETS = "cleaning_tablets"
    DESCALE = "descale"
    CLEAN_TANK = "clean_tank"


class CareState(StrEnum):
    """Where a task stands today."""

    UP_TO_DATE = "up_to_date"
    DUE = "due"
    OVERDUE = "overdue"
    """Due for a week or more."""
    UNKNOWN = "unknown"
    """Nobody has said when it was last done, and no count has been reached since."""


class CountUnit(StrEnum):
    """What a task's count counts."""

    BREWS = "brews"
    GRAMS = "grams"
    """Grams of beans through the grinder."""


class IntervalUnit(StrEnum):
    """What a task's interval is in."""

    DAYS = "days"
    MONTHS = "months"
    """Calendar months: 31 January and one month is the last day of February."""


@dataclass(frozen=True)
class CareRule:
    """When a task is due again: at a count, after an interval, or whichever comes first."""

    count: int | None = None
    count_unit: CountUnit | None = None
    interval: int | None = None
    interval_unit: IntervalUnit | None = None
    only_if_ground: bool = False
    """True when it is only due once the grinder has run since the last time."""


RULES = {
    CareTask.BRUSH_GRINDER: CareRule(
        interval=7, interval_unit=IntervalUnit.DAYS, only_if_ground=True
    ),
    CareTask.CLEANING_TABLETS: CareRule(count=1000, count_unit=CountUnit.GRAMS),
    CareTask.DESCALE: CareRule(
        count=300, count_unit=CountUnit.BREWS, interval=3, interval_unit=IntervalUnit.MONTHS
    ),
    CareTask.CLEAN_TANK: CareRule(interval=3, interval_unit=IntervalUnit.MONTHS),
}
"""The defaults from the ticket. A person can change each number."""

USES = {CareTask.CLEANING_TABLETS: Supply.GRINDER_TABLETS, CareTask.DESCALE: Supply.DESCALER}
"""The supply each task can take one of (#169)."""

OVERDUE_AFTER_DAYS = 7
MAX_COUNT = 100_000
MAX_INTERVAL = {IntervalUnit.DAYS: 365, IntervalUnit.MONTHS: 24}
MAX_SNOOZE_DAYS = 30
FIRST_DATE = date(2000, 1, 1)
"""No done date may be before this, so a slip in the year is caught."""


class CareInvalidError(CoreError, ValueError):
    """A done date, a snooze or a setting can't be right. Nothing was saved."""

    code = ErrorCode.CARE_INVALID

    def __init__(self, field: str, message: str) -> None:
        super().__init__(
            f"That can't be saved: {field} {message}.",
            details=(f"{field}: {message}",),
            fields=(FieldProblem(field, message),),
        )


@dataclass(frozen=True)
class CareStatus:
    """One task as it stands today."""

    task: CareTask
    rule: CareRule
    state: CareState
    done_on: date | None
    next_due: date | None
    """The day it is or became due. None when it waits only on a count, on the grinder
    running, or on someone saying when it was last done."""
    counted: int | None
    """Brews or grams since it was last done, or since Finjan's first brew when that is
    unknown. None for a task with no count."""
    snoozed_until: date | None
    uses: Supply | None = None
    """The supply it can take one of, while there is one left (#169)."""

    @property
    def reminds(self) -> bool:
        """True when a screen should say so now: due, and not snoozed."""
        return self.state in (CareState.DUE, CareState.OVERDUE) and self.snoozed_until is None


@dataclass(frozen=True)
class _Use:
    """One started brew, as care counts it."""

    at: datetime
    ground_g: float


def add_months(day: date, months: int) -> date:
    """The same day ``months`` later, or that month's last day when it is shorter."""
    years, month = divmod(day.month - 1 + months, 12)
    year = day.year + years
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def _utc(moment: datetime) -> datetime:
    # SQLite keeps no time zone; every time Finjan writes is UTC.
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _day(moment: datetime) -> date:
    return moment.astimezone().date()


def _now() -> datetime:
    return datetime.now(UTC)


def _uses(session: Session) -> list[_Use]:
    # ponytail: reads every brew each time; keep a running count if history gets slow.
    rows = session.execute(
        select(BrewRow.started_at, BrewRow.recipe)
        .where(BrewRow.started_at.is_not(None), IS_A_CUP)
        .order_by(BrewRow.started_at)
    )
    return [
        _Use(
            _utc(at),
            float(recipe["dose_g"])
            if recipe and recipe["dripper"] in TAKES_BEANS and recipe["grind"] > 0
            else 0.0,
        )
        for at, recipe in rows
        if at is not None
    ]


def _rule(task: CareTask, row: CareTaskRow | None) -> CareRule:
    rule = RULES[task]
    if row is None:
        return rule
    return CareRule(
        count=rule.count if row.count_limit is None else row.count_limit,
        count_unit=rule.count_unit,
        interval=rule.interval if row.interval is None else row.interval,
        interval_unit=rule.interval_unit,
        only_if_ground=rule.only_if_ground,
    )


def _status(
    task: CareTask, row: CareTaskRow | None, every_use: Sequence[_Use], today: date
) -> CareStatus:
    rule = _rule(task, row)
    done_on = None if row is None else row.done_on
    start = None if row is None or row.counted_from is None else _utc(row.counted_from)
    uses = [use for use in every_use if start is None or use.at > start]
    due_days = []

    counted = None
    if rule.count is not None:
        total = 0.0
        for use in uses:
            before = total
            total += 1 if rule.count_unit is CountUnit.BREWS else use.ground_g
            if before < rule.count <= total:
                due_days.append(_day(use.at))
        counted = int(total)

    if rule.interval is not None and done_on is not None:
        if rule.interval_unit is IntervalUnit.MONTHS:
            by_time = add_months(done_on, rule.interval)
        else:
            by_time = done_on + timedelta(days=rule.interval)
        if rule.only_if_ground:
            first = next((_day(use.at) for use in uses if use.ground_g > 0), None)
            if first is not None:
                due_days.append(max(by_time, first))
        else:
            due_days.append(by_time)

    next_due = min(due_days, default=None)
    if next_due is not None and next_due <= today:
        late = (today - next_due).days >= OVERDUE_AFTER_DAYS
        state = CareState.OVERDUE if late else CareState.DUE
    else:
        state = CareState.UNKNOWN if done_on is None else CareState.UP_TO_DATE
    snoozed = None if row is None else row.snoozed_until
    return CareStatus(
        task=task,
        rule=rule,
        state=state,
        done_on=done_on,
        next_due=next_due,
        counted=counted,
        snoozed_until=snoozed if snoozed is not None and snoozed > today else None,
    )


def care_tasks(engine: Engine, *, clock: Callable[[], datetime] = _now) -> list[CareStatus]:
    """Every task as it stands today."""
    with Session(engine) as session:
        rows = {row.task: row for row in session.scalars(select(CareTaskRow))}
        uses = _uses(session)
        left = set(session.scalars(select(SupplyRow.item).where(SupplyRow.count > 0)))
        return [
            replace(
                _status(task, rows.get(task), uses, _day(clock())),
                uses=USES[task] if USES.get(task) in left else None,
            )
            for task in CareTask
        ]


def _own_row(session: Session, task: CareTask) -> CareTaskRow:
    row = session.get(CareTaskRow, task.value)
    if row is None:
        row = CareTaskRow(task=task.value)
        session.add(row)
    return row


def mark_done(  # noqa: PLR0913 - which task and when, its supply, then who
    engine: Engine,
    task: CareTask,
    done_on: date | None,
    profile_id: str,
    *,
    use_supply: bool = False,
    clock: Callable[[], datetime] = _now,
) -> tuple[date, date | None, Supply | None]:
    """Save when a task was last done: now with None, or a date a person typed.

    The counts start again: from now for today, and from the end of that day for a day
    in the past. Ends a snooze. ``use_supply`` also takes one of the task's supply, unless the
    task was already done that day, so sending it twice takes one. Gives the date saved, the
    one it replaced and the supply taken.
    """
    require_profile(engine, profile_id)
    now = clock()
    today = _day(now)
    day = today if done_on is None else done_on
    if day > today:
        raise CareInvalidError("done_on", "can't be in the future")
    if day < FIRST_DATE:
        raise CareInvalidError("done_on", f"can't be before {FIRST_DATE.year}")
    end = datetime.combine(day + timedelta(days=1), time.min).astimezone(UTC)
    with Session(engine) as session, session.begin():
        row = _own_row(session, task)
        before = row.done_on
        row.done_on, row.counted_from, row.snoozed_until = day, min(now.astimezone(UTC), end), None
        supply = USES.get(task) if use_supply and before != day else None
        took = supply if supply is not None and take_one(session, supply) else None
    return day, before, took


def snooze(
    engine: Engine,
    task: CareTask,
    days: int,
    profile_id: str,
    *,
    clock: Callable[[], datetime] = _now,
) -> date:
    """Quiet a due reminder for some days. The task stays due. Gives the day it is back."""
    require_profile(engine, profile_id)
    if not 1 <= days <= MAX_SNOOZE_DAYS:
        raise CareInvalidError("days", f"must be from 1 to {MAX_SNOOZE_DAYS}")
    [status] = [status for status in care_tasks(engine, clock=clock) if status.task is task]
    if status.state not in (CareState.DUE, CareState.OVERDUE):
        raise CareInvalidError("days", "can only quiet a reminder that is due")
    until = _day(clock()) + timedelta(days=days)
    with Session(engine) as session, session.begin():
        _own_row(session, task).snoozed_until = until
    return until


def set_care_rule(
    engine: Engine, task: CareTask, count: int | None, interval: int | None, profile_id: str
) -> None:
    """Change how often a task comes round. A number left out stays as it is."""
    require_profile(engine, profile_id)
    rule = RULES[task]
    if count is not None:
        if rule.count is None:
            raise CareInvalidError("count", "isn't used by this task")
        if not 1 <= count <= MAX_COUNT:
            raise CareInvalidError("count", f"must be from 1 to {MAX_COUNT}")
    if interval is not None:
        if rule.interval_unit is None:
            raise CareInvalidError("interval", "isn't used by this task")
        if not 1 <= interval <= MAX_INTERVAL[rule.interval_unit]:
            most = MAX_INTERVAL[rule.interval_unit]
            raise CareInvalidError("interval", f"must be from 1 to {most}")
    with Session(engine) as session, session.begin():
        row = _own_row(session, task)
        row.count_limit = row.count_limit if count is None else count
        row.interval = row.interval if interval is None else interval
