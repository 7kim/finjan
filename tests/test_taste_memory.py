"""Taste memory (#74): each person's notes reach only them, and a deleted one is gone."""

import asyncio
import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from finjan.api.app import API_PREFIX, create_app
from finjan.core.ai import AiMessage
from finjan.core.ai.gahwaji import Gahwaji
from finjan.core.errors import ProfileKeepsNothingError
from finjan.core.profiles import BROTHER, GUEST, HAKIM
from finjan.core.secrets import uninstall_log_redaction
from finjan.core.taste import (
    MAX_NOTE,
    MAX_NOTES,
    TasteNoteInvalidError,
    TasteNoteNotFoundError,
)
from tests.fake_hub import PI, FakeAi, SeededHub, seeded_hub
from tests.test_chat import ask, connect, secret_for, told
from tests.test_owner_setup import send_as
from tests.test_phones import FROM_IPHONE, TAILNET_PHONE

NOTES = f"{API_PREFIX}/phone/taste-notes"
TASTES = {HAKIM: "Likes light, fruity coffee", BROTHER: "يحب القهوة القوية"}


@pytest.fixture
def seeded(engine: Engine, tmp_path: Path) -> Iterator[SeededHub]:
    path = tmp_path / "secrets.toml"
    path.write_text("")
    path.chmod(0o600)
    seeded = seeded_hub(engine, secrets_path=path)
    connect(seeded)
    yield seeded
    uninstall_log_redaction()


def remember(seeded: SeededHub, profile: str, note: str) -> None:
    """The person states a taste, and confirms the card."""
    gahwaji, secret = Gahwaji(seeded.hub), secret_for(seeded, profile)
    call = json.dumps({"tool": "remember_taste", "given": {"note": note}})
    card = asyncio.run(gahwaji.chat(secret, [AiMessage("user", call)])).card
    assert card is not None
    assert card.note == note
    asyncio.run(gahwaji.confirm(secret, card.id, "tap"))


def test_each_person_sees_only_their_own_and_a_deleted_note_is_gone(seeded: SeededHub) -> None:
    for profile, note in TASTES.items():
        remember(seeded, profile, note)
    for profile, other in ((HAKIM, BROTHER), (BROTHER, HAKIM)):
        ask(seeded, secret_for(seeded, profile))
        assert told()[1]["taste_notes"] == [TASTES[profile]]
        assert TASTES[other] not in (FakeAi.told[-1] or "")
    with TestClient(create_app(seeded.hub, run_background=False), client=TAILNET_PHONE) as phone:
        send_as(phone, seeded.hub, HAKIM)
        [mine] = phone.get(NOTES).json()["notes"]
        assert mine["note"] == TASTES[HAKIM]
        [theirs] = seeded.hub.taste_notes(BROTHER)
        refused = phone.delete(f"{NOTES}/{theirs.id}", headers=FROM_IPHONE)
        assert refused.json()["error"]["code"] == "taste_note_not_found"
        assert phone.delete(f"{NOTES}/{mine['id']}", headers=FROM_IPHONE).json() == {"notes": []}
        # The log, which the Pi shows to everyone, never holds a note's words.
        log = phone.get(f"{API_PREFIX}/activity").json()["entries"]
    assert {"taste_note_saved", "taste_note_deleted"} <= {entry["action"] for entry in log}
    assert not any(note in json.dumps(log, ensure_ascii=False) for note in TASTES.values())
    ask(seeded, secret_for(seeded, HAKIM))
    assert told()[1]["taste_notes"] == []
    assert TASTES[HAKIM] not in (FakeAi.told[-1] or "")
    assert [note.note for note in seeded.hub.taste_notes(BROTHER)] == [TASTES[BROTHER]]


def test_a_note_is_short_and_there_are_only_so_many(seeded: SeededHub) -> None:
    hub = seeded.hub
    for note in ("", "  ", "x" * (MAX_NOTE + 1)):
        with pytest.raises(TasteNoteInvalidError):
            hub.add_taste_note(HAKIM, note, source=PI)
    assert hub.add_taste_note(HAKIM, " Likes\nit  hot ", source=PI).note == "Likes it hot"
    for number in range(MAX_NOTES - 1):
        hub.add_taste_note(HAKIM, f"Note {number}", source=PI)
    with pytest.raises(TasteNoteInvalidError):
        hub.add_taste_note(HAKIM, "One more", source=PI)
    with pytest.raises(TasteNoteInvalidError):
        hub.check_taste_note(HAKIM, "One more")  # so no card is shown for it either
    hub.add_taste_note(BROTHER, "Has room", source=PI)


def test_the_guest_has_no_notes(seeded: SeededHub) -> None:
    with pytest.raises(ProfileKeepsNothingError):
        seeded.hub.add_taste_note(GUEST, "Likes it hot", source=PI)
    with pytest.raises(TasteNoteNotFoundError):
        seeded.hub.delete_taste_note(HAKIM, 1, source=PI)
