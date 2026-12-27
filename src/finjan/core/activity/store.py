"""Write and read the activity log in the local database (FR-51, #27).

Entries are only added. The one change is filling in a waiting brew
request's brew id once its turn comes, with :func:`note_brew`.
"""

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from finjan.core.activity.model import (
    ActivityAction,
    ActivityEntry,
    ActivitySource,
    AiName,
    Surface,
)
from finjan.core.storage import ActivityRow

MAX_ENTRIES = 200
"""The most entries one read returns."""


@dataclass(frozen=True)
class NewEntry:
    """What an action records, before the database gives it an id."""

    at: datetime
    action: ActivityAction
    profile: str
    source: ActivitySource
    outcome: str
    recipe_id: str | None = None
    request_id: int | None = None
    brew_id: int | None = None
    detail: str | None = None


def _utc(moment: datetime) -> datetime:
    # SQLite keeps no time zone; every time Finjan writes is UTC.
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _entry(row: ActivityRow) -> ActivityEntry:
    source = ActivitySource(
        surface=Surface(row.surface), ai=None if row.ai is None else AiName(row.ai)
    )
    return ActivityEntry(
        id=row.id,
        at=_utc(row.at),
        action=ActivityAction(row.action),
        profile=row.profile,
        source=source,
        outcome=row.outcome,
        recipe_id=row.recipe_id,
        request_id=row.request_id,
        brew_id=row.brew_id,
        detail=row.detail,
    )


def record_activity(engine: Engine, entry: NewEntry) -> ActivityEntry:
    """Add one entry to the log and give it back with its id."""
    with Session(engine) as session, session.begin():
        row = ActivityRow(
            at=entry.at.astimezone(UTC),
            action=entry.action.value,
            profile=entry.profile,
            surface=entry.source.surface.value,
            ai=None if entry.source.ai is None else entry.source.ai.value,
            outcome=entry.outcome,
            recipe_id=entry.recipe_id,
            request_id=entry.request_id,
            brew_id=entry.brew_id,
            detail=entry.detail,
        )
        session.add(row)
        session.flush()
        return _entry(row)


def note_brew(engine: Engine, entry_id: int, brew_id: int) -> None:
    """Fill in the brew a waiting request got, once its turn came. Never overwrites one."""
    with Session(engine) as session, session.begin():
        session.execute(
            update(ActivityRow)
            .where(ActivityRow.id == entry_id, ActivityRow.brew_id.is_(None))
            .values(brew_id=brew_id)
        )


def list_activity(
    engine: Engine,
    *,
    profile: str | None = None,
    surface: Surface | None = None,
    limit: int = 50,
) -> list[ActivityEntry]:
    """The log, newest first, for one profile or surface or both when given."""
    query = select(ActivityRow).order_by(ActivityRow.id.desc()).limit(min(limit, MAX_ENTRIES))
    if profile is not None:
        query = query.where(ActivityRow.profile == profile)
    if surface is not None:
        query = query.where(ActivityRow.surface == surface.value)
    with Session(engine) as session:
        return [_entry(row) for row in session.scalars(query)]
