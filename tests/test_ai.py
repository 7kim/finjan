"""Bring your own AI (#67), with fake AIs and made-up keys. Nothing here reaches one."""

import asyncio
import json
import logging
import stat
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from finjan.api.app import API_PREFIX, create_app
from finjan.core.activity import ActivityAction, AiName
from finjan.core.ai import (
    AiCall,
    AiConnections,
    AiMessage,
    AiProvider,
    AiReply,
    AiTool,
    ClaudeProvider,
    GeminiProvider,
)
from finjan.core.ai.gahwaji import OFFERED
from finjan.core.errors import (
    AiKeyRefusedError,
    AiLimitReachedError,
    AiUnavailableError,
    CoreError,
    OwnerSetupInvalidError,
)
from finjan.core.profiles import BROTHER, HAKIM
from finjan.core.secrets import Secret, load_secrets, uninstall_log_redaction
from tests.fake_hub import FAKE_AIS, FakeAi, seeded_hub
from tests.test_owner_setup import send_as
from tests.test_phones import FROM_IPHONE, TAILNET_PHONE

AI = f"{API_PREFIX}/phone/ai"
LOGIN = '[xbloom.hakim]\nemail = "h@example.invalid"\npassword = "fake-password"\n'
CLAUDE_KEY = "sk-ant-fake-claude-key"
KEY = Secret("fake-key-in-a-header")
TALK = [AiMessage("user", "Hi"), AiMessage("assistant", "Hello"), AiMessage("user", "Tea?")]
Build = Callable[[Secret, httpx2.AsyncBaseTransport], AiProvider]


@pytest.fixture
def secrets_file(tmp_path: Path) -> Iterator[Path]:
    path = tmp_path / "secrets.toml"
    path.write_text(LOGIN)
    path.chmod(0o600)
    yield path
    uninstall_log_redaction()


def connections(path: Path) -> AiConnections:
    return AiConnections(load_secrets(path), path, FAKE_AIS)


def saved(path: Path) -> list[str]:
    return load_secrets(path).ai.names_set()


def test_a_key_that_answers_is_saved_and_can_be_removed(secrets_file: Path) -> None:
    ais = connections(secrets_file)
    assert ais.provider() is None
    asyncio.run(ais.connect(AiName.CLAUDE, f"  {CLAUDE_KEY}\n"))
    assert ais.in_use() == AiName.CLAUDE
    asyncio.run(ais.connect(AiName.GEMINI, "fake-gemini-key"))
    assert ais.in_use() == AiName.GEMINI, "Gemini is the default"
    secrets = load_secrets(secrets_file)
    assert secrets.ai.claude_api_key == Secret(CLAUDE_KEY)
    assert secrets.xbloom["hakim"].password == Secret("fake-password")
    assert stat.S_IMODE(secrets_file.stat().st_mode) == 0o600

    ais.disconnect(AiName.GEMINI)
    assert saved(secrets_file) == ["claude_api_key"]
    provider = ais.provider()
    assert isinstance(provider, FakeAi)
    assert provider.key == Secret(CLAUDE_KEY)
    ais.disconnect(AiName.CLAUDE)
    ais.disconnect(AiName.CLAUDE)
    assert saved(secrets_file) == []


@pytest.mark.parametrize(
    ("key", "error"),
    [
        ("fake-refused", AiKeyRefusedError),
        ("fake-limit", AiLimitReachedError),
        ("fake-down", AiUnavailableError),
    ],
)
def test_a_key_that_fails_its_test_leaves_the_earlier_one(
    secrets_file: Path, key: str, error: type[CoreError]
) -> None:
    ais = connections(secrets_file)
    asyncio.run(ais.connect(AiName.GEMINI, "fake-good"))
    before = secrets_file.read_bytes()
    with pytest.raises(error):
        asyncio.run(ais.connect(AiName.GEMINI, key))
    assert secrets_file.read_bytes() == before


@pytest.mark.parametrize(
    ("ai", "key"),
    [
        (AiName.GEMINI, CLAUDE_KEY),  # never send one company's key to another
        (AiName.CLAUDE, "AIza-fake-gemini-key"),
        (AiName.CLAUDE, "sk-ant-oat01-fake-subscription"),  # R-09
        (AiName.GEMINI, "   "),
        (AiName.GEMINI, "two words"),
        (AiName.GEMINI, "line\nbreak"),
        (AiName.GEMINI, "مفتاح"),
    ],
)
def test_a_paste_that_cannot_be_this_key_is_never_sent(
    secrets_file: Path, ai: AiName, key: str
) -> None:
    def never(_key: Secret) -> AiProvider:
        raise AssertionError("the key was sent")

    ais = AiConnections(
        load_secrets(secrets_file), secrets_file, {AiName.GEMINI: never, AiName.CLAUDE: never}
    )
    with pytest.raises(AiKeyRefusedError):
        asyncio.run(ais.connect(ai, key))  # type: ignore[arg-type]


def test_a_slow_ai_is_given_up_on(secrets_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class Slow(FakeAi):
        async def reply(
            self,
            messages: Sequence[AiMessage],
            *,
            system: str | None = None,
            tools: Sequence[AiTool] = (),
        ) -> AiReply:
            await asyncio.sleep(60)
            return AiReply("")

    monkeypatch.setattr("finjan.core.ai.connections.TEST_TIMEOUT_S", 0.01)
    ais = AiConnections(
        load_secrets(secrets_file), secrets_file, {AiName.GEMINI: Slow, AiName.CLAUDE: Slow}
    )
    with pytest.raises(AiUnavailableError):
        asyncio.run(ais.connect(AiName.GEMINI, "fake-key"))


def test_a_file_that_cannot_be_written_keeps_the_hub_as_it_was(secrets_file: Path) -> None:
    ais = connections(secrets_file)
    secrets_file.unlink()
    with pytest.raises(OwnerSetupInvalidError):
        asyncio.run(ais.connect(AiName.GEMINI, "fake-key"))
    assert ais.in_use() is None


def test_only_the_owner_sets_keys_and_nothing_shows_them(
    engine: Engine, secrets_file: Path, caplog: pytest.LogCaptureFixture
) -> None:
    hub = seeded_hub(engine, secrets_path=secrets_file).hub
    key = "fake-private-gemini-key"
    with TestClient(create_app(hub, run_background=False), client=TAILNET_PHONE) as client:
        send_as(client, hub, BROTHER)
        for answer in (
            client.get(AI),
            client.put(f"{AI}/gemini", json={"key": key}, headers=FROM_IPHONE),
            client.delete(f"{AI}/gemini", headers=FROM_IPHONE),
        ):
            assert answer.status_code == 403
        assert saved(secrets_file) == []
        send_as(client, hub, HAKIM)
        answer = client.put(f"{AI}/gemini", json={"key": key}, headers=FROM_IPHONE)
        assert answer.json() == {
            "connections": [
                {"ai": "gemini", "connected": True, "in_use": True},
                {"ai": "claude", "connected": False, "in_use": False},
            ]
        }
        refused = client.put(f"{AI}/claude", json={"key": key}, headers=FROM_IPHONE)
        assert refused.json()["error"]["code"] == "ai_key_refused"
        logging.warning("An AI said: %s is fine", key)
        log = client.get(f"{API_PREFIX}/activity").text
        assert key not in answer.text + refused.text + client.get(AI).text + log + caplog.text
        client.delete(f"{AI}/gemini", headers=FROM_IPHONE)
        assert saved(secrets_file) == []
        actions = {
            entry["action"] for entry in client.get(f"{API_PREFIX}/activity").json()["entries"]
        }
    assert {ActivityAction.AI_KEY_SAVED, ActivityAction.AI_KEY_REMOVED} <= actions


# --- What each company is sent, and what its answers mean ---------------------


def ask(
    build: Build,
    answer: Callable[[httpx2.Request], httpx2.Response],
    tools: Sequence[AiTool] = (),
) -> AiReply:
    provider = build(KEY, httpx2.MockTransport(answer))
    return asyncio.run(provider.reply(TALK, system="Be brief.", tools=tools))


def gemini(reason: str = "STOP", text: str = "Yes.") -> dict[str, object]:
    parts = [{"text": "hidden", "thought": True}, {"text": text}]
    return {"candidates": [{"content": {"role": "model", "parts": parts}, "finishReason": reason}]}


def claude(reason: str = "end_turn", text: str = "Yes.") -> dict[str, object]:
    return {
        "id": "msg_fake",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-6",
        "content": [{"type": "text", "text": text}] if text else [],
        "stop_reason": reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 1, "output_tokens": 1},
    }


def test_gemini_gets_the_conversation_and_the_key_only_in_a_header() -> None:
    seen: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=gemini())

    assert ask(GeminiProvider, answer) == AiReply("Yes.")
    [request] = seen
    assert request.url.host == "generativelanguage.googleapis.com"
    assert KEY.reveal() not in str(request.url)
    assert request.headers["x-goog-api-key"] == KEY.reveal()
    body = json.loads(request.content)
    assert [turn["role"] for turn in body["contents"]] == ["user", "model", "user"]
    assert body["systemInstruction"] == {"parts": [{"text": "Be brief."}]}
    assert body["store"] is False
    assert "tools" not in body


def test_claude_gets_the_conversation() -> None:
    seen: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=claude())

    assert ask(ClaudeProvider, answer) == AiReply("Yes.")
    [request] = seen
    assert request.url.host == "api.anthropic.com"
    body = json.loads(request.content)
    assert body["messages"][1] == {"role": "assistant", "content": "Hello"}
    assert body["system"] == "Be brief."
    assert body["fallbacks"] == "default"
    assert not {"tools", "tool_choice"} & set(body)


CALL = AiCall("brew", {"recipe_id": "r-1"})


def gemini_call(reason: str = "STOP") -> dict[str, object]:
    part = {"functionCall": {"name": CALL.tool, "args": CALL.given}, "thoughtSignature": "x"}
    content = {"role": "model", "parts": [{"text": "Sure."}, part, part]}
    return {"candidates": [{"content": content, "finishReason": reason}]}


def claude_call(reason: str = "tool_use") -> dict[str, object]:
    block = {"type": "tool_use", "id": "toolu_fake", "name": CALL.tool, "input": CALL.given}
    return {**claude(reason), "content": [{"type": "text", "text": "Sure."}, block]}


def test_each_ai_is_offered_the_tools_and_its_first_call_comes_back() -> None:
    seen: list[dict[str, Any]] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        seen.append(json.loads(request.content))
        google = "generativelanguage" in request.url.host
        return httpx2.Response(200, json=gemini_call() if google else claude_call())

    assert ask(GeminiProvider, answer, OFFERED) == AiReply("Sure.", CALL)
    assert ask(ClaudeProvider, answer, OFFERED) == AiReply("Sure.", CALL)
    [offered] = seen[0]["tools"]
    names = [tool.name for tool in OFFERED]
    assert [one["name"] for one in offered["functionDeclarations"]] == names
    assert offered["functionDeclarations"][0]["parametersJsonSchema"] == OFFERED[0].schema
    assert [one["name"] for one in seen[1]["tools"]] == names
    assert seen[1]["tools"][0]["input_schema"] == OFFERED[0].schema
    assert seen[1]["tool_choice"] == {"type": "auto", "disable_parallel_tool_use": True}


def test_a_call_that_was_cut_off_is_dropped() -> None:
    def google(_: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=gemini_call("MAX_TOKENS"))

    def anthropic(_: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=claude_call("max_tokens"))

    assert ask(GeminiProvider, google, OFFERED) == AiReply("Sure.")
    assert ask(ClaudeProvider, anthropic, OFFERED) == AiReply("Sure.")


@pytest.mark.parametrize(
    ("build", "status", "body", "error"),
    [
        (GeminiProvider, 401, {}, AiKeyRefusedError),
        (GeminiProvider, 403, {}, AiKeyRefusedError),
        (GeminiProvider, 400, {"error": {"details": "API_KEY_INVALID"}}, AiKeyRefusedError),
        (GeminiProvider, 400, {"error": {"status": "FAILED_PRECONDITION"}}, AiLimitReachedError),
        (GeminiProvider, 400, {}, AiUnavailableError),
        (GeminiProvider, 402, {}, AiLimitReachedError),
        (GeminiProvider, 429, {}, AiLimitReachedError),
        (GeminiProvider, 503, {}, AiUnavailableError),
        (GeminiProvider, 200, {"promptFeedback": {"blockReason": "SAFETY"}}, AiUnavailableError),
        (GeminiProvider, 200, gemini("SAFETY"), AiUnavailableError),
        (GeminiProvider, 200, gemini(text=" "), AiUnavailableError),
        (ClaudeProvider, 401, {}, AiKeyRefusedError),
        (ClaudeProvider, 403, {}, AiKeyRefusedError),
        (ClaudeProvider, 400, {}, AiUnavailableError),
        (ClaudeProvider, 402, {}, AiLimitReachedError),
        (
            ClaudeProvider,
            400,
            {"type": "error", "error": {"type": "billing_error", "message": "x"}},
            AiLimitReachedError,
        ),
        (ClaudeProvider, 429, {}, AiLimitReachedError),
        (ClaudeProvider, 529, {}, AiUnavailableError),
        (ClaudeProvider, 200, claude("refusal", ""), AiUnavailableError),
    ],
)
def test_each_failure_is_told_apart(
    build: Build,
    status: int,
    body: dict[str, object],
    error: type[CoreError],
    caplog: pytest.LogCaptureFixture,
) -> None:
    quoted = {**body, "message": f"you sent {KEY.reveal()}"}

    def answer(_request: httpx2.Request) -> httpx2.Response:
        # The header stops Anthropic's library from waiting to try again.
        return httpx2.Response(status, json=quoted, headers={"x-should-retry": "false"})

    with pytest.raises(error) as raised:
        ask(build, answer)
    assert KEY.reveal() not in str(raised.value) + caplog.text


@pytest.mark.parametrize("build", [GeminiProvider, ClaudeProvider])
def test_no_connection_is_no_answer(build: Build, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "anthropic._base_client.AsyncAPIClient._calculate_retry_timeout", lambda *_a, **_k: 0
    )

    def answer(_request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("no network")

    with pytest.raises(AiUnavailableError):
        ask(build, answer)
