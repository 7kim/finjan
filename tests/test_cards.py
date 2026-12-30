"""Gahwaji's cards (#71): nothing changes until a person confirms it. Nothing here reaches an AI."""

import asyncio
import json
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, update
from sqlalchemy.orm import Session

from finjan.api.app import API_PREFIX, create_app
from finjan.core.activity import ActivityAction, ActivitySource, AiName, Surface
from finjan.core.ai import AiCall, AiMessage, AiReply, AiTool
from finjan.core.ai.gahwaji import CARD_LASTS, Card, Gahwaji
from finjan.core.ai.tools import TOOLS, ToolCaller, run_tool
from finjan.core.beans import BagDraft
from finjan.core.errors import (
    CardClosedError,
    ConfirmNeededError,
    CoreError,
    ErrorCode,
    UndoTooLateError,
)
from finjan.core.profiles import BROTHER, HAKIM
from finjan.core.ready import ReadyAnswer, SaidBy
from finjan.core.secrets import uninstall_log_redaction
from finjan.core.storage import MadeRecipeRow
from tests.fake_hub import PI, READY, FakeAi, SeededHub, seeded_hub
from tests.test_ai_tools import BAG, GAHWAJI, recipe
from tests.test_chat import connect, secret_for
from tests.test_owner_setup import send_as
from tests.test_phones import TAILNET_PHONE

IPHONE = ActivitySource(Surface.IPHONE)
CARDS = f"{API_PREFIX}/phone/cards"
READY_JSON = {"said_by": "person", "in_place": ["beans", "filter", "water", "cup"]}


@pytest.fixture
def seeded(engine: Engine, tmp_path: Path) -> Iterator[SeededHub]:
    path = tmp_path / "secrets.toml"
    path.write_text("")
    path.chmod(0o600)
    seeded = seeded_hub(engine, secrets_path=path)
    connect(seeded)
    yield seeded
    uninstall_log_redaction()


@pytest.fixture
def secret(seeded: SeededHub) -> str:
    return secret_for(seeded, HAKIM)


@pytest.fixture
def gahwaji(seeded: SeededHub) -> Gahwaji:
    return Gahwaji(seeded.hub)


def offer(gahwaji: Gahwaji, secret: str, tool: str, given: Mapping[str, Any]) -> Card:
    """What the fake AI asks for when the question is this tool call."""
    asked = AiMessage("user", json.dumps({"tool": tool, "given": given}))
    card = asyncio.run(gahwaji.chat(secret, [asked])).card
    assert card is not None
    return card


def state(seeded: SeededHub) -> tuple[object, ...]:
    hub = seeded.hub
    return (
        hub.brews(),
        hub.made_recipes(HAKIM),
        hub.bean_stock().bags,
        hub.taste_notes(HAKIM),
        hub.activity(),
    )


GIVEN: dict[str, dict[str, Any]] = {
    "brew": {"recipe_id": "r-1"},
    "save_recipe": {},
    "adjust_recipe": {"recipe_id": "r-1", "complaint": "sour", "setting": "grind", "step": 3},
    "add_beans": {"bag": BAG},
    "remember_taste": {"note": "Likes light coffee"},
}


def given_for(seeded: SeededHub, tool: str) -> dict[str, Any]:
    return GIVEN[tool] or {"recipe": recipe(seeded, name="Morning")}


@pytest.mark.parametrize("tool", GIVEN)
def test_nothing_happens_before_confirm_and_then_once(
    seeded: SeededHub, gahwaji: Gahwaji, secret: str, tool: str
) -> None:
    assert {name for name, found in TOOLS.items() if found.changes} == set(GIVEN)
    before = state(seeded)
    card = offer(gahwaji, secret, tool, given_for(seeded, tool))
    assert state(seeded) == before

    async def twice() -> None:
        for _ in range(2):
            done = await gahwaji.confirm(secret, card.id, "tap", READY)
            assert done.can_undo is (tool != "brew")
            assert (done.brew is None) is (tool != "brew")

    asyncio.run(twice())
    after = state(seeded)
    assert sum(len(part) for part in after[:4]) == 1  # type: ignore[misc, arg-type]
    entry = seeded.hub.activity(limit=1)[0]
    assert (entry.source, entry.profile) == (GAHWAJI, HAKIM)
    with pytest.raises(CardClosedError):
        asyncio.run(gahwaji.confirm(secret, card.id, "another-tap", READY))
    assert state(seeded) == after


@pytest.mark.parametrize("tool", GIVEN)
def test_an_ai_cant_change_anything_by_itself(seeded: SeededHub, tool: str) -> None:
    before = state(seeded)
    caller = ToolCaller(HAKIM, GAHWAJI, "alone", READY)
    with pytest.raises(ConfirmNeededError):
        asyncio.run(run_tool(seeded.hub, caller, tool, given_for(seeded, tool)))
    assert state(seeded) == before


@pytest.mark.parametrize(
    "source",
    [
        GAHWAJI,
        ActivitySource(Surface.MCP, AiName.CLAUDE),
        ActivitySource(Surface.ALEXA, AiName.OPENAI),
    ],
    ids=lambda source: source.surface.value,
)
def test_the_hub_refuses_an_unconfirmed_brew_through_an_ai(
    seeded: SeededHub, source: ActivitySource
) -> None:
    assert source.ai is not None
    with TestClient(create_app(seeded.hub, run_background=False)) as client:
        answer = client.post(
            f"{API_PREFIX}/brews",
            json={"recipe_id": "r-1", "ready": READY_JSON},
            headers={
                "Idempotency-Key": "k",
                "Finjan-Surface": source.surface.value,
                "Finjan-AI": source.ai.value,
            },
        )
    assert (answer.status_code, answer.json()["error"]["code"]) == (403, "confirm_needed")
    assert seeded.hub.brews() == []
    assert seeded.hub.activity(limit=1)[0].outcome == ErrorCode.CONFIRM_NEEDED


def test_confirm_doesnt_replace_the_ready_check(
    seeded: SeededHub, gahwaji: Gahwaji, secret: str
) -> None:
    card = offer(gahwaji, secret, "brew", {"recipe_id": "r-1", "dose_g": 16, "ratio": 15})
    assert card.recipe is not None
    assert (card.recipe.dose_g, card.recipe.ratio) == (16, 15)
    for number, ready in enumerate(
        (None, ReadyAnswer(SaidBy.PERSON, override=True), ReadyAnswer(SaidBy.AI, READY.in_place))
    ):
        with pytest.raises(CoreError) as refused:
            asyncio.run(gahwaji.confirm(secret, card.id, f"tap-{number}", ready))
        assert refused.value.code in {ErrorCode.NOT_READY, ErrorCode.READY_CHECK_NEEDS_A_PERSON}
    # A refused Confirm leaves the card open, for when the cup is in place.
    done = asyncio.run(gahwaji.confirm(secret, card.id, "tap-last", READY))
    assert done.brew is not None
    assert done.brew.request.account_recipe_id == "r-1"
    with pytest.raises(CardClosedError):
        asyncio.run(gahwaji.undo(secret, card.id, source=IPHONE))


def test_a_card_is_its_own_persons_and_ends(
    seeded: SeededHub, gahwaji: Gahwaji, secret: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = offer(gahwaji, secret, "add_beans", GIVEN["add_beans"])
    before = state(seeded)
    with pytest.raises(CardClosedError):
        asyncio.run(gahwaji.confirm(secret_for(seeded, BROTHER), card.id, "tap"))
    with pytest.raises(CardClosedError):
        asyncio.run(gahwaji.confirm(secret, "unknown", "tap"))
    monkeypatch.setattr(seeded.hub, "_clock", lambda: datetime.now(UTC) + CARD_LASTS)
    with pytest.raises(CardClosedError):
        asyncio.run(gahwaji.confirm(secret, card.id, "tap"))
    assert state(seeded)[:4] == before[:4]


def test_undo_takes_back_a_new_recipe_and_a_new_bag(
    seeded: SeededHub, gahwaji: Gahwaji, secret: str
) -> None:
    for tool, action in (
        ("save_recipe", ActivityAction.RECIPE_UNDONE),
        ("adjust_recipe", ActivityAction.RECIPE_UNDONE),
        ("add_beans", ActivityAction.BEAN_BAG_UNDONE),
        ("remember_taste", ActivityAction.TASTE_NOTE_DELETED),
    ):
        before = state(seeded)[:4], seeded.hub.bean_stock()
        card = offer(gahwaji, secret, tool, given_for(seeded, tool))
        with pytest.raises(CardClosedError):  # nothing to undo yet
            asyncio.run(gahwaji.undo(secret, card.id, source=IPHONE))
        asyncio.run(gahwaji.confirm(secret, card.id, "tap"))
        assert state(seeded)[:4] != before[0]
        asyncio.run(gahwaji.undo(secret, card.id, source=IPHONE))
        assert (state(seeded)[:4], seeded.hub.bean_stock()) == before
        entry = seeded.hub.activity(limit=1)[0]
        assert (entry.action, entry.source, entry.profile) == (action, IPHONE, HAKIM)
        with pytest.raises(CardClosedError):
            asyncio.run(gahwaji.undo(secret, card.id, source=IPHONE))


def test_undo_restores_an_edited_recipe(seeded: SeededHub, gahwaji: Gahwaji, secret: str) -> None:
    hub = seeded.hub
    made = hub.make_recipe(HAKIM, hub.recipe("r-1").recipe, source=PI)
    change = {"recipe": recipe(seeded, name="Softer"), "made_id": made.id}
    card = offer(gahwaji, secret, "save_recipe", change)
    assert card.changes == hub.made_recipe(HAKIM, made.id)
    asyncio.run(gahwaji.confirm(secret, card.id, "tap"))
    assert hub.made_recipe(HAKIM, made.id).recipe.name == "Softer"
    asyncio.run(gahwaji.undo(secret, card.id, source=IPHONE))
    restored = hub.made_recipe(HAKIM, made.id)
    assert (restored.recipe, restored.version) == (made.recipe, 3)


def test_undo_never_takes_back_what_was_used_since(
    seeded: SeededHub, gahwaji: Gahwaji, secret: str
) -> None:
    hub = seeded.hub
    new = offer(gahwaji, secret, "save_recipe", given_for(seeded, "save_recipe"))
    asyncio.run(gahwaji.confirm(secret, new.id, "tap"))
    [made] = hub.made_recipes(HAKIM)
    edit = offer(
        gahwaji,
        secret,
        "save_recipe",
        {"recipe": recipe(seeded, name="Softer"), "made_id": made.id},
    )
    asyncio.run(gahwaji.confirm(secret, edit.id, "tap-2"))
    hub.change_recipe(HAKIM, made.id, replace(made.recipe, name="Mine"), source=PI)
    for card in (new, edit):
        with pytest.raises(UndoTooLateError):
            asyncio.run(gahwaji.undo(secret, card.id, source=IPHONE))
    assert hub.made_recipe(HAKIM, made.id).recipe.name == "Mine"

    bag = offer(gahwaji, secret, "add_beans", GIVEN["add_beans"])
    asyncio.run(gahwaji.confirm(secret, bag.id, "tap-3"))
    [added] = hub.bean_stock().bags
    hub.add_bean_bag(BagDraft("Another", 250), source=PI)
    hub.use_bean_bag(added.id, source=PI)
    with pytest.raises(UndoTooLateError):
        asyncio.run(gahwaji.undo(secret, bag.id, source=IPHONE))
    assert len(hub.bean_stock().bags) == 2


def test_a_new_recipe_already_in_xbloom_stays(
    seeded: SeededHub, gahwaji: Gahwaji, secret: str, engine: Engine
) -> None:
    card = offer(gahwaji, secret, "save_recipe", given_for(seeded, "save_recipe"))
    asyncio.run(gahwaji.confirm(secret, card.id, "tap"))
    with Session(engine) as session, session.begin():
        session.execute(update(MadeRecipeRow).values(xbloom_recipe_id="x-1"))
    with pytest.raises(UndoTooLateError):
        asyncio.run(gahwaji.undo(secret, card.id, source=IPHONE))
    assert len(seeded.hub.made_recipes(HAKIM)) == 1


def test_a_new_recipe_waits_a_minute_before_xbloom_and_an_edit_doesnt(
    seeded: SeededHub, gahwaji: Gahwaji, secret: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    written: list[str] = []

    async def write(profile: str) -> None:
        written.append(profile)

    monkeypatch.setattr(seeded.hub, "write_to_xbloom", write)
    made = seeded.hub.make_recipe(HAKIM, seeded.hub.recipe("r-1").recipe, source=PI)
    change = {"recipe": recipe(seeded, name="Softer"), "made_id": made.id}

    async def confirm(card: Card) -> None:
        await gahwaji.confirm(secret, card.id, "tap")
        await asyncio.sleep(0.05)

    asyncio.run(confirm(offer(gahwaji, secret, "save_recipe", given_for(seeded, "save_recipe"))))
    assert written == []
    monkeypatch.setattr("finjan.core.ai.gahwaji.WRITE_AFTER_S", 0.01)
    asyncio.run(confirm(offer(gahwaji, secret, "save_recipe", given_for(seeded, "save_recipe"))))
    assert written == [HAKIM]
    monkeypatch.setattr("finjan.core.ai.gahwaji.WRITE_AFTER_S", 60)
    asyncio.run(confirm(offer(gahwaji, secret, "save_recipe", change)))
    assert written == [HAKIM, HAKIM]


def test_a_card_for_a_recipe_changed_since_is_refused(
    seeded: SeededHub, gahwaji: Gahwaji, secret: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    hub = seeded.hub
    made = hub.make_recipe(HAKIM, hub.recipe("r-1").recipe, source=PI)
    change = {"recipe": recipe(seeded, name="Softer"), "made_id": made.id}
    card = offer(gahwaji, secret, "save_recipe", change)
    monkeypatch.setattr(hub, "_clock", lambda: datetime.now(UTC) + timedelta(seconds=5))
    hub.change_recipe(HAKIM, made.id, replace(made.recipe, name="Mine"), source=PI)
    with pytest.raises(CardClosedError):
        asyncio.run(gahwaji.confirm(secret, card.id, "tap"))
    assert hub.made_recipe(HAKIM, made.id).recipe.name == "Mine"


def test_what_the_hub_would_refuse_goes_back_to_the_ai_and_is_never_a_card(
    seeded: SeededHub, gahwaji: Gahwaji, secret: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    heard: list[Sequence[AiMessage]] = []
    asks = [
        AiCall("save_recipe", {"recipe": recipe(seeded, dose_g=90)}),
        AiCall("brew", {"recipe_id": "someone-elses"}),
    ]

    async def reply(
        _: FakeAi,
        messages: Sequence[AiMessage],
        *,
        system: str | None = None,
        tools: Sequence[AiTool] = (),
    ) -> AiReply:
        assert system
        assert {tool.name for tool in tools} == set(GIVEN)
        heard.append(list(messages))
        if len(heard) in {1, 3, 4}:
            return AiReply("", asks[min(len(heard), 2) - 1])
        return AiReply("18 g is the most.")

    monkeypatch.setattr(FakeAi, "reply", reply)
    before = state(seeded)
    question = [AiMessage("user", "Make it 90 g")]
    answer = asyncio.run(gahwaji.chat(secret, question))
    assert (answer.text, answer.card) == ("18 g is the most.", None)
    assert [turn.role for turn in heard[1]] == ["user", "assistant", "user"]
    assert "dose" in heard[1][-1].text
    with pytest.raises(CoreError) as gave_up:
        asyncio.run(gahwaji.chat(secret, question))
    assert gave_up.value.code == ErrorCode.AI_UNAVAILABLE
    assert len(heard) == 4
    assert state(seeded) == before


def test_the_whole_way_over_the_api(seeded: SeededHub) -> None:
    app = create_app(seeded.hub, run_background=False)
    iphone = {"Finjan-Surface": "iphone"}
    with TestClient(app, client=TAILNET_PHONE) as phone:
        send_as(phone, seeded.hub, HAKIM)

        def ask(tool: str) -> dict[str, Any]:
            text = json.dumps({"tool": tool, "given": given_for(seeded, tool)})
            answer = phone.post(
                f"{API_PREFIX}/phone/chat", json={"messages": [{"role": "user", "text": text}]}
            )
            card: dict[str, Any] = answer.json()["card"]
            return card

        card = ask("brew")
        assert (card["action"], card["recipe_id"], card["one_time"]) == ("brew", "r-1", None)
        assert card["recipe"]["pours"]
        brewed = phone.post(
            f"{CARDS}/{card['id']}/confirm",
            json={"ready": READY_JSON},
            headers={"Idempotency-Key": "tap"},
        ).json()
        assert (brewed["brew"]["recipe_id"], brewed["can_undo"]) == ("r-1", False)
        card = ask("add_beans")
        assert card["bag"]["roast_date"] == "2026-12-01"
        saved = phone.post(
            f"{CARDS}/{card['id']}/confirm", json={}, headers={"Idempotency-Key": "tap-2"}
        )
        assert saved.json() == {"brew": None, "can_undo": True, "next": None}
        undone = phone.post(f"{CARDS}/{card['id']}/undo", headers=iphone)
        assert undone.json() == {"brew": None, "can_undo": False, "next": None}
    assert seeded.hub.bean_stock().bags == ()
