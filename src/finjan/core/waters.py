"""Which water a brew used (#54, FR-26): a short shared list, with one water in use.

As with the bag in use (decision 0043), a brew is noted with the water in use
when the machine starts it, so brewing takes no extra tap. With none in use a
brew is saved without one. A water taken off the list stays with its past brews.

See ``docs/decisions/0047-water-notes.md``.
"""

from dataclasses import dataclass

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from finjan.core.errors import CoreError, ErrorCode, FieldProblem
from finjan.core.profiles import require_profile
from finjan.core.storage import BrewWaterRow, WaterRow

MAX_NAME = 100
"""The longest name a water may have, in characters."""


class WaterNotFoundError(CoreError, LookupError):
    """The list has no water with that id."""

    code = ErrorCode.WATER_NOT_FOUND

    def __init__(self, water_id: int) -> None:
        super().__init__(f"Finjan has no water number {water_id} on its list.")


class WaterInvalidError(CoreError, ValueError):
    """A water's name can't be used. Nothing was saved."""

    code = ErrorCode.WATER_INVALID

    def __init__(self, message: str) -> None:
        problem = FieldProblem("name", message)
        super().__init__(
            f"Check the water's name: it {message}.",
            details=(f"name: {message}",),
            fields=(problem,),
        )


@dataclass(frozen=True)
class Water:
    """One water on the list."""

    id: int
    name: str
    in_use: bool


def _on_list(session: Session, water_id: int) -> WaterRow:
    row = session.get(WaterRow, water_id)
    if row is None or row.removed:
        raise WaterNotFoundError(water_id)
    return row


def _named(session: Session, name: str, but: int | None = None) -> tuple[str, WaterRow | None]:
    """The checked name, and the removed water that already has it, if any."""
    name = name.strip()
    if not 1 <= len(name) <= MAX_NAME:
        raise WaterInvalidError(f"must be 1 to {MAX_NAME} characters")
    # Compared here, because SQLite only folds the case of ASCII letters.
    same = [
        row
        for row in session.scalars(select(WaterRow))
        if row.id != but and row.name.casefold() == name.casefold()
    ]
    if any(not row.removed for row in same):
        raise WaterInvalidError("is already on the list")
    return name, same[0] if same else None


def list_waters(engine: Engine) -> list[Water]:
    """The waters on the list, in the order they were added."""
    with Session(engine) as session:
        rows = session.scalars(select(WaterRow).where(~WaterRow.removed).order_by(WaterRow.id))
        return [Water(row.id, row.name, row.in_use) for row in rows]


def add_water(engine: Engine, name: str, profile_id: str) -> list[Water]:
    """Add a water. The first on the list becomes the one in use.

    A name that was on the list before comes back as the same water, with its brews.
    """
    require_profile(engine, profile_id)
    with Session(engine) as session, session.begin():
        name, before = _named(session, name)
        first = session.scalar(select(WaterRow.id).where(~WaterRow.removed).limit(1)) is None
        if before is None:
            session.add(WaterRow(name=name, in_use=first, removed=False))
        else:
            before.name, before.in_use, before.removed = name, first, False
    return list_waters(engine)


def rename_water(engine: Engine, water_id: int, name: str, profile_id: str) -> list[Water]:
    """Give a water another name. It is still the same water, so past brews show it too."""
    require_profile(engine, profile_id)
    with Session(engine) as session, session.begin():
        row = _on_list(session, water_id)
        row.name, _ = _named(session, name, but=water_id)
    return list_waters(engine)


def remove_water(engine: Engine, water_id: int, profile_id: str) -> list[Water]:
    """Take a water off the list. If it was in use, none is. Past brews keep it."""
    require_profile(engine, profile_id)
    with Session(engine) as session, session.begin():
        row = _on_list(session, water_id)
        row.in_use, row.removed = False, True
    return list_waters(engine)


def use_water(engine: Engine, water_id: int | None, profile_id: str) -> list[Water]:
    """Note every brew from now on with this water, or with none."""
    require_profile(engine, profile_id)
    with Session(engine) as session, session.begin():
        if water_id is not None:
            _on_list(session, water_id)
        session.execute(update(WaterRow).values(in_use=WaterRow.id.is_not_distinct_from(water_id)))
    return list_waters(engine)


def note_water(engine: Engine, brew_id: int) -> None:
    """Note a started brew with the water in use, if there is one."""
    with Session(engine) as session, session.begin():
        water_id = session.scalar(select(WaterRow.id).where(WaterRow.in_use))
        if water_id is not None:
            session.add(BrewWaterRow(brew_id=brew_id, water_id=water_id))
