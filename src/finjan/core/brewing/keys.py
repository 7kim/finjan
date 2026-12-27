"""Idempotency keys for brew requests (#19, FR-48).

Every brew request from a surface carries a key the surface made up, such as
a UUID. The first request with a key asks the queue for a brew; a retry with
the same key, from the same profile, gets that same request back and never
asks for a second brew. The keys are kept in the database, so a retry after a
hub restart still finds what it asked for.

A key is kept for :data:`KEY_LIFETIME`. After that, the same key asks for a
new brew, as a key is meant for retries, not for reuse a day later.

See ``docs/decisions/0016-brew-queue-history-api.md``.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine, delete, func, select, update
from sqlalchemy.orm import Session

from finjan.core.storage import BrewRequestKeyRow

KEY_LIFETIME = timedelta(hours=24)
"""How long a key keeps its request. A working default (decision 0016)."""


@dataclass(frozen=True)
class BrewKey:
    """One idempotency key, and the request it made."""

    profile: str
    key: str
    account_recipe_id: str
    request_id: int
    brew_id: int | None
    """The brew in history once the request's turn came, as last saved."""
    created_at: datetime


def _utc(moment: datetime) -> datetime:
    # SQLite keeps no time zone; every time Finjan writes is UTC.
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _key(row: BrewRequestKeyRow) -> BrewKey:
    return BrewKey(
        profile=row.profile,
        key=row.idempotency_key,
        account_recipe_id=row.account_recipe_id,
        request_id=row.request_id,
        brew_id=row.brew_id,
        created_at=_utc(row.created_at),
    )


def find_key(engine: Engine, profile: str, key: str, now: datetime) -> BrewKey | None:
    """The request ``key`` made for ``profile``, or None if it is new or has expired."""
    with Session(engine) as session:
        row = session.scalars(
            select(BrewRequestKeyRow).where(
                BrewRequestKeyRow.profile == profile,
                BrewRequestKeyRow.idempotency_key == key,
            )
        ).one_or_none()
        if row is None or _utc(row.created_at) <= now - KEY_LIFETIME:
            return None
        return _key(row)


def save_key(  # noqa: PLR0913, PLR0917 - one value for each column of the key
    engine: Engine,
    profile: str,
    key: str,
    account_recipe_id: str,
    request_id: int,
    now: datetime,
) -> BrewKey:
    """Keep ``key`` for the request it just made. Expired keys are dropped first."""
    with Session(engine) as session:
        session.execute(
            delete(BrewRequestKeyRow).where(BrewRequestKeyRow.created_at <= now - KEY_LIFETIME)
        )
        row = BrewRequestKeyRow(
            profile=profile,
            idempotency_key=key,
            account_recipe_id=account_recipe_id,
            request_id=request_id,
            brew_id=None,
            created_at=now,
        )
        session.add(row)
        session.commit()
        return _key(row)


def save_brew_id(engine: Engine, request_id: int, brew_id: int) -> None:
    """Note the brew a keyed request got, once its turn came."""
    with Session(engine) as session:
        session.execute(
            update(BrewRequestKeyRow)
            .where(BrewRequestKeyRow.request_id == request_id)
            .values(brew_id=brew_id)
        )
        session.commit()


def next_request_id(engine: Engine) -> int:
    """The first request id a new queue may use: above every id a kept key holds.

    The queue's ids start again with each hub run, so this keeps an id from an
    earlier run from naming a new request.
    """
    with Session(engine) as session:
        highest = session.scalar(select(func.max(BrewRequestKeyRow.request_id)))
    return 1 if highest is None else highest + 1
