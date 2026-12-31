"""How many paper filters, grinder tablets and descaler are left (#169).

A person counts them and says when one is used; a brew alone takes nothing. A
low or missing supply is only shown: it never stops a brew.

See ``docs/decisions/0076-supplies.md``.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from finjan.core.errors import CoreError, ErrorCode
from finjan.core.profiles import require_profile
from finjan.core.storage import SupplyRow

MAX_SUPPLY = 9999


class Supply(StrEnum):
    """One thing that runs out. Tablets and descaler are counted in cleanings."""

    PAPER_FILTERS = "paper_filters"
    GRINDER_TABLETS = "grinder_tablets"
    DESCALER = "descaler"


class SupplyChangedError(CoreError):
    """The count isn't the one the person saw, so nothing was saved."""

    code = ErrorCode.SUPPLY_CHANGED

    def __init__(self) -> None:
        super().__init__("The count has changed since you saw it. Check it and try again.")


@dataclass(frozen=True)
class SupplyStatus:
    """One supply as it stands now."""

    item: Supply
    count: int | None
    """None until a person counts it."""
    low_level: int
    listed: bool | None

    @property
    def low(self) -> bool:
        """At its low level or below. Never before it is counted."""
        return self.count is not None and self.count <= self.low_level

    @property
    def on_list(self) -> bool:
        """On the shopping list: while it is low, unless a person said otherwise."""
        return self.low if self.listed is None else self.listed


def supplies(engine: Engine) -> list[SupplyStatus]:
    """Every supply as it stands now."""
    with Session(engine) as session:
        rows = {row.item: row for row in session.scalars(select(SupplyRow))}
        return [
            SupplyStatus(item, rows[item].count, rows[item].low_level, rows[item].listed)
            for item in Supply
        ]


@dataclass(frozen=True)
class SupplyEdit:
    """What to change about a supply. None leaves a part as it is."""

    was: int | None = None
    """The count the person saw, for a new ``count``."""
    count: int | None = None
    low_level: int | None = None
    on_list: bool | None = None

    def __str__(self) -> str:
        """In words, for the log."""
        parts = []
        if self.count is not None:
            parts.append(f"count {self.count}, was {'unknown' if self.was is None else self.was}")
        if self.low_level is not None:
            parts.append(f"low at {self.low_level}")
        if self.on_list is not None:
            parts.append("on the list" if self.on_list else "off the list")
        return "; ".join(parts)


def change_supply(engine: Engine, item: Supply, edit: SupplyEdit, profile_id: str) -> None:
    """Save the edit.

    A new count is saved only while the old one is still ``was``, so a request sent
    twice, or two people at once, never takes or adds twice. More stock puts the
    shopping list back to following the low level.
    """
    require_profile(engine, profile_id)
    values: dict[str, Any] = {}
    if edit.low_level is not None:
        values["low_level"] = edit.low_level
    if edit.count is not None:
        values["count"] = edit.count
        if edit.was is None or edit.count > edit.was:
            values["listed"] = None
    if edit.on_list is not None:
        values["listed"] = edit.on_list
    if not values:
        return
    query = update(SupplyRow).where(SupplyRow.item == item).values(**values)
    if edit.count is not None:
        query = query.where(SupplyRow.count.is_not_distinct_from(edit.was))
    with Session(engine) as session, session.begin():
        if session.execute(query.returning(SupplyRow.item)).first() is None:
            raise SupplyChangedError


def take_one(session: Session, item: Supply) -> bool:
    """Take one, in the caller's transaction. False when there is none to take."""
    query = (
        update(SupplyRow)
        .where(SupplyRow.item == item, SupplyRow.count > 0)
        .values(count=SupplyRow.count - 1)
        .returning(SupplyRow.item)
    )
    return session.execute(query).first() is not None
