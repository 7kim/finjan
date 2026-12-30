""" "Save it and brew it" (#76): save, sync, ready check, brew, stopping at the first failure."""

import asyncio
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine

from finjan.core.ai.gahwaji import Card, Confirmed, Gahwaji
from finjan.core.errors import CardClosedError, CoreError, ErrorCode, UndoTooLateError
from finjan.core.made_recipes import XBloomState
from finjan.core.profiles import HAKIM, ProfileSyncs
from finjan.core.ready import ReadyAnswer, SaidBy
from finjan.core.secrets import uninstall_log_redaction
from tests.fake_hub import PI, READY, SeededHub, seeded_hub
from tests.test_ai_tools import recipe
from tests.test_cards import IPHONE, offer
from tests.test_chat import connect, secret_for
from tests.test_write_to_xbloom import BOTH, FakeAccounts


@pytest.fixture
def accounts() -> FakeAccounts:
    return FakeAccounts()


@pytest.fixture
def seeded(
    engine: Engine, tmp_path: Path, accounts: FakeAccounts, monkeypatch: pytest.MonkeyPatch
) -> Iterator[SeededHub]:
    path = tmp_path / "secrets.toml"
    path.write_text("")
    path.chmod(0o600)
    seeded = seeded_hub(engine, secrets_path=path)
    connect(seeded)
    syncs = ProfileSyncs(engine, BOTH, accounts, writer=accounts)
    monkeypatch.setattr(seeded.hub, "_sync", syncs)
    yield seeded
    uninstall_log_redaction()


@pytest.fixture
def secret(seeded: SeededHub) -> str:
    return secret_for(seeded, HAKIM)


@pytest.fixture
def gahwaji(seeded: SeededHub) -> Gahwaji:
    return Gahwaji(seeded.hub)


def ask(seeded: SeededHub, gahwaji: Gahwaji, secret: str, **more: object) -> Card:
    given = {"recipe": recipe(seeded, name="Morning"), "then_brew": True, **more}
    return offer(gahwaji, secret, "save_recipe", given)


def confirm(
    gahwaji: Gahwaji, secret: str, card: Card, ready: ReadyAnswer | None = None, tap: str = "tap"
) -> Confirmed:
    return asyncio.run(gahwaji.confirm(secret, card.id, f"{tap}-{card.id}", ready))


def test_the_full_run_goes_in_order(
    seeded: SeededHub, gahwaji: Gahwaji, secret: str, accounts: FakeAccounts
) -> None:
    hub = seeded.hub
    card = ask(seeded, gahwaji, secret)
    assert card.then_brew
    assert (hub.made_recipes(HAKIM), accounts.writes, hub.brews()) == ([], [], [])

    # Confirm saves and syncs. Nothing brews before the ready check, whatever is sent with it.
    done = confirm(gahwaji, secret, card, READY)
    [made] = hub.made_recipes(HAKIM)
    assert made.xbloom.state is XBloomState.WRITTEN
    assert hub.brews() == []
    brew = done.next
    assert brew is not None
    assert (brew.tool, brew.recipe_id) == ("brew", made.xbloom.account_recipe_id)
    assert brew.recipe == made.recipe
    # A repeated tap gives the same brew card and saves nothing twice.
    assert confirm(gahwaji, secret, card).next is brew
    assert len(accounts.writes) == len(hub.made_recipes(HAKIM)) == 1

    # The ready check can't be missed or skipped.
    for tap, ready in ("1", None), ("2", ReadyAnswer(SaidBy.PERSON, override=True)):
        with pytest.raises(CoreError) as refused:
            confirm(gahwaji, secret, brew, ready, tap)
        assert refused.value.code in {ErrorCode.NOT_READY, ErrorCode.READY_CHECK_NEEDS_A_PERSON}
    assert all(brew.failure for brew in hub.brews())
    started = confirm(gahwaji, secret, brew, READY).brew
    assert started is not None
    assert started.request.account_recipe_id == made.xbloom.account_recipe_id
    assert hub.brews(limit=1)[0].failure is None
    with pytest.raises(UndoTooLateError):  # it is in xBloom now, so it stays
        asyncio.run(gahwaji.undo(secret, card.id, source=IPHONE))


def write_fails(accounts: FakeAccounts) -> None:
    accounts.write_error = RuntimeError("xBloom is down")


def refuses_it(accounts: FakeAccounts) -> None:
    accounts.refuse.add("Morning")


def read_back_fails(accounts: FakeAccounts) -> None:
    accounts.fetch_error = RuntimeError("xBloom is down")


@pytest.mark.parametrize("fail", [write_fails, refuses_it, read_back_fails])
def test_a_failed_sync_stops_the_brew(
    seeded: SeededHub,
    gahwaji: Gahwaji,
    secret: str,
    accounts: FakeAccounts,
    fail: Callable[[FakeAccounts], None],
) -> None:
    fail(accounts)
    card = ask(seeded, gahwaji, secret)
    done = confirm(gahwaji, secret, card, READY)
    assert (done.brew, done.next, done.can_undo) == (None, None, True)
    assert len(seeded.hub.made_recipes(HAKIM)) == 1  # saved, and written at a later sync
    assert seeded.hub.brews() == []
    # Trying the same card again once xBloom is back goes on from there.
    accounts.write_error = accounts.fetch_error = None
    accounts.refuse.clear()
    assert confirm(gahwaji, secret, card).next is not None
    assert len(seeded.hub.made_recipes(HAKIM)) == 1


def test_a_failed_save_stops_the_sync_and_the_brew(
    seeded: SeededHub, gahwaji: Gahwaji, secret: str, accounts: FakeAccounts
) -> None:
    made = seeded.hub.make_recipe(HAKIM, seeded.hub.recipe("r-1").recipe, source=PI)
    card = ask(seeded, gahwaji, secret, made_id=made.id)
    seeded.hub.undo_made_recipe(HAKIM, made.id, source=PI)
    with pytest.raises(CoreError):
        confirm(gahwaji, secret, card, READY)
    assert (accounts.writes, seeded.hub.brews()) == ([], [])


def test_a_changed_recipe_never_brews_its_old_settings(
    seeded: SeededHub, gahwaji: Gahwaji, secret: str, accounts: FakeAccounts
) -> None:
    hub = seeded.hub
    made = hub.make_recipe(HAKIM, hub.recipe("r-1").recipe, source=PI)
    asyncio.run(hub.write_to_xbloom(HAKIM))
    card = ask(seeded, gahwaji, secret, made_id=made.id)
    read_back_fails(accounts)  # the change is written, but the hub's copy is still the old one
    assert confirm(gahwaji, secret, card).next is None
    accounts.fetch_error = None
    brew = confirm(gahwaji, secret, card).next
    assert brew is not None
    assert brew.recipe is not None
    assert brew.recipe.name == "Morning"


def test_a_plain_save_never_goes_on_to_brew(
    seeded: SeededHub, gahwaji: Gahwaji, secret: str
) -> None:
    card = ask(seeded, gahwaji, secret, then_brew=False)
    assert confirm(gahwaji, secret, card, READY) == Confirmed(can_undo=True)
    with pytest.raises(CardClosedError):
        asyncio.run(gahwaji.confirm(secret, card.id, "another", READY))
    assert seeded.hub.brews() == []
