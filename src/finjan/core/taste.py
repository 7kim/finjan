"""What each person likes, as Gahwaji remembers it (#74, FR-41).

A note belongs to one profile. Only that person's phone reads or deletes it, and only their
own chats are told it. See ``docs/decisions/0061-taste-memory.md``.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from finjan.core.errors import CoreError, ErrorCode, FieldProblem
from finjan.core.profiles import require_profile_with_data
from finjan.core.storage import TasteNoteRow

MAX_NOTE = 200
"""The longest note, in characters."""
MAX_NOTES = 50
"""The most one person keeps, because every chat is told them all."""


class TasteNoteNotFoundError(CoreError, LookupError):
    """This person has no such note. Someone else's reads the same."""

    code = ErrorCode.TASTE_NOTE_NOT_FOUND

    def __init__(self, note_id: int) -> None:
        super().__init__(f"There is no taste note number {note_id}.")


class TasteNoteInvalidError(CoreError, ValueError):
    """The note can't be saved. Nothing was."""

    code = ErrorCode.TASTE_NOTE_INVALID

    def __init__(self, message: str) -> None:
        super().__init__(
            f"The taste note can't be saved: it {message}.",
            details=(f"note: {message}",),
            fields=(FieldProblem("note", message),),
        )


@dataclass(frozen=True)
class TasteNote:
    """One thing a person likes or doesn't."""

    id: int
    note: str
    saved_at: datetime


def list_taste_notes(engine: Engine, profile_id: str) -> list[TasteNote]:
    """This person's notes, oldest first. The guest has none."""
    require_profile_with_data(engine, profile_id)
    with Session(engine) as session:
        rows = session.scalars(
            select(TasteNoteRow).where(TasteNoteRow.profile == profile_id).order_by(TasteNoteRow.id)
        )
        return [TasteNote(row.id, row.note, row.saved_at) for row in rows]


def check_taste_note(engine: Engine, profile_id: str, note: str) -> str:
    """The note as it would be saved. Raises :class:`TasteNoteInvalidError`."""
    note = " ".join(note.split())
    if not 1 <= len(note) <= MAX_NOTE:
        raise TasteNoteInvalidError(f"must be 1 to {MAX_NOTE} characters")
    with Session(engine) as session:
        kept = session.scalar(select(func.count()).where(TasteNoteRow.profile == profile_id))
    if (kept or 0) >= MAX_NOTES:
        raise TasteNoteInvalidError(f"would be over the {MAX_NOTES} kept. Delete one first")
    return note


def add_taste_note(
    engine: Engine, profile_id: str, note: str, *, clock: Callable[[], datetime]
) -> TasteNote:
    """Save a note for this person."""
    require_profile_with_data(engine, profile_id)
    note = check_taste_note(engine, profile_id, note)
    with Session(engine) as session, session.begin():
        row = TasteNoteRow(profile=profile_id, note=note, saved_at=clock())
        session.add(row)
        session.flush()
        return TasteNote(row.id, row.note, row.saved_at)


def delete_taste_note(engine: Engine, profile_id: str, note_id: int) -> None:
    """Delete one of this person's own notes for good."""
    with Session(engine) as session, session.begin():
        row = session.get(TasteNoteRow, note_id)
        if row is None or row.profile != profile_id:
            raise TasteNoteNotFoundError(note_id)
        session.delete(row)
