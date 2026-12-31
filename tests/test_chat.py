"""The chat with Gahwaji (#69), with a fake AI. Nothing here reaches a real one."""

import asyncio
import json
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from finjan.api.app import API_PREFIX, create_app
from finjan.core.activity import AiName
from finjan.core.ai import AiConnections, AiMessage, AiReply, AiTool
from finjan.core.ai.connections import Builders
from finjan.core.ai.gahwaji import Gahwaji
from finjan.core.beans import BagDraft
from finjan.core.profiles import BROTHER, HAKIM, Language
from finjan.core.recipes.sort import RecipeSort
from finjan.core.secrets import load_secrets, uninstall_log_redaction
from tests.fake_hub import PI, FakeAi, SeededHub, seeded_hub
from tests.test_cup_ratings import a_brew
from tests.test_owner_setup import send_as
from tests.test_phones import TAILNET_PHONE

CHAT = f"{API_PREFIX}/phone/chat"
HI = {"messages": [{"role": "user", "text": "Hi"}]}


@pytest.fixture
def seeded(engine: Engine, tmp_path: Path) -> Iterator[SeededHub]:
    path = tmp_path / "secrets.toml"
    path.write_text("")
    path.chmod(0o600)
    FakeAi.told.clear()
    yield seeded_hub(engine, secrets_path=path)
    uninstall_log_redaction()


def client(seeded: SeededHub) -> TestClient:
    return TestClient(create_app(seeded.hub, run_background=False), client=TAILNET_PHONE)


def secret_for(seeded: SeededHub, profile_id: str) -> str:
    code = seeded.hub.make_phone_code(profile_id, source=PI)
    return seeded.hub.sign_in_phone(code.code, source=PI).secret


def connect(seeded: SeededHub) -> None:
    owner = secret_for(seeded, HAKIM)
    asyncio.run(seeded.hub.connect_ai(owner, AiName.GEMINI, "fake-key", source=PI))


def told() -> tuple[str, dict[str, Any]]:
    """What the AI was last told: the instructions, and the data after them."""
    system = FakeAi.told[-1]
    assert system is not None
    rules, data = system.rsplit("\n", 1)
    return rules, json.loads(data)


def ask(seeded: SeededHub, secret: str, text: str = "Hi") -> str:
    return asyncio.run(Gahwaji(seeded.hub).chat(secret, [AiMessage("user", text)])).text


def test_the_ai_is_told_this_persons_data_and_the_shared_beans(seeded: SeededHub) -> None:
    connect(seeded)
    hub = seeded.hub
    hub.add_bean_bag(BagDraft(name="Ethiopia Guji", weight_g=250, price=60), source=PI)
    assert ask(seeded, secret_for(seeded, HAKIM), "Which beans?") == "Heard: Which beans?"
    rules, data = told()
    names = [local.recipe.name for local in hub.profile_recipes(HAKIM, RecipeSort.NAME).recipes]
    assert names
    assert [recipe["name"] for recipe in data["recipes"]] == names
    assert any("cannot_brew_because" in recipe for recipe in data["recipes"])
    assert data["shared_bean_bags"][0]["name"] == "Ethiopia Guji"
    assert [total["period"] for total in data["totals"]] == [
        "week",
        "month",
        "three_months",
        "last_week",
    ]
    assert "only their tap on Confirm does it" in rules
    assert "use English" in rules


def test_another_persons_data_names_and_logins_never_go(seeded: SeededHub, engine: Engine) -> None:
    connect(seeded)
    a_brew(engine, HAKIM)
    hub = seeded.hub
    hub.set_language(BROTHER, Language.ARABIC, source=PI)
    ask(seeded, secret_for(seeded, BROTHER))
    rules, data = told()
    assert data["recipes"] == []
    assert data["newest_brews"] == []
    assert "use Arabic" in rules
    system = FakeAi.told[-1] or ""
    for profile in hub.profiles():
        assert profile.xbloom_login is None or profile.xbloom_login not in system
        assert f'"{profile.name}"' not in system


def test_a_brew_goes_with_its_result_and_rating(seeded: SeededHub, engine: Engine) -> None:
    connect(seeded)
    seeded.hub.rate_brew(a_brew(engine, HAKIM), 4, source=PI)
    ask(seeded, secret_for(seeded, HAKIM))
    brew = told()[1]["newest_brews"][0]
    assert (brew["result"], brew["rating_of_5"]) == ("finished", 4)


def test_nothing_is_logged_or_changed(seeded: SeededHub) -> None:
    connect(seeded)
    secret = secret_for(seeded, HAKIM)
    before = seeded.hub.activity()
    ask(seeded, secret, "a private question")
    assert seeded.hub.activity() == before


def test_a_slow_ai_gets_a_clear_answer(
    engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Slow(FakeAi):
        async def reply(
            self,
            messages: Sequence[AiMessage],
            *,
            system: str | None = None,
            tools: Sequence[AiTool] = (),
        ) -> AiReply:
            await asyncio.sleep(5)
            return await super().reply(messages, system=system, tools=tools)

    path = tmp_path / "secrets.toml"
    path.write_text('[ai]\ngemini_api_key = "fake-key"\n')
    path.chmod(0o600)
    seeded = seeded_hub(engine, secrets_path=path)
    build: Builders = {AiName.GEMINI: Slow, AiName.CLAUDE: Slow}
    monkeypatch.setattr(seeded.hub, "_ai", AiConnections(load_secrets(path), path, build))
    monkeypatch.setattr("finjan.core.ai.gahwaji.CHAT_TIMEOUT_S", 0.01)
    with client(seeded) as phone:
        send_as(phone, seeded.hub, HAKIM)
        answer = phone.post(CHAT, json=HI)
    assert (answer.status_code, answer.json()["error"]["code"]) == (502, "ai_unavailable")


@pytest.mark.parametrize(
    "roles", [[], ["assistant"], ["user", "assistant"], ["user", "user", "user"], ["user"] * 23]
)
def test_the_person_and_gahwaji_take_turns(seeded: SeededHub, roles: list[str]) -> None:
    connect(seeded)
    body = {"messages": [{"role": role, "text": "Hi"} for role in roles]}
    with client(seeded) as phone:
        send_as(phone, seeded.hub, HAKIM)
        answer = phone.post(CHAT, json=body)
    assert answer.status_code == 422


def test_the_pi_shows_no_chat() -> None:
    screen = Path("src/finjan/api/pi_screen")
    for page in [*screen.glob("*.js"), *screen.glob("*.html")]:
        assert "/phone/chat" not in page.read_text()
        assert "chat." not in page.read_text()
