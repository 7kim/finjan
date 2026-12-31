"""The MCP server (#79): Claude and Codex read, and change something only by preview and confirm.

The client is the MCP SDK's own, talking to the real app in memory. Nothing reaches the network.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Any, Literal

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult
from sqlalchemy import Engine

from finjan.api.app import create_app
from finjan.core.activity import ActivityAction, ActivitySource, AiName, Surface
from finjan.core.ai.tools import TOOLS
from finjan.core.brewing import BrewStatus
from finjan.core.profiles import BROTHER, HAKIM
from finjan.mcp import MCP_PATH, add_mcp
from tests.fake_hub import PI, SeededHub, seeded_hub
from tests.test_ai_tools import BAG, recipe
from tests.test_cards import state
from tests.test_chat import secret_for
from tests.test_phones import TAILNET_PHONE

CLAUDE = ActivitySource(Surface.MCP, AiName.CLAUDE)
ALL_FOUR = ["beans", "filter", "water", "cup"]
LIST = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
JSON = {"Accept": "application/json, text/event-stream"}


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    return seeded_hub(engine)


def app_for(seeded: SeededHub) -> FastAPI:
    app = create_app(seeded.hub, run_background=False)
    add_mcp(app, seeded.hub)
    return app


@asynccontextmanager
async def linked(
    seeded: SeededHub, *people: str, mode: Literal["auto", "legacy"] = "auto", ai: str = "claude"
) -> AsyncIterator[list[Client]]:
    """A client for each person's own link, all on one running hub."""
    app = app_for(seeded)
    async with app.router.lifespan_context(app), AsyncExitStack() as stack:
        clients = []
        for person in people:
            http = await stack.enter_async_context(
                httpx2.AsyncClient(
                    transport=httpx2.ASGITransport(app=app, client=TAILNET_PHONE),
                    headers={
                        "Authorization": f"Bearer {secret_for(seeded, person)}",
                        "Finjan-AI": ai,
                    },
                )
            )
            transport = streamable_http_client(f"http://finjan{MCP_PATH}", http_client=http)
            clients.append(await stack.enter_async_context(Client(transport, mode=mode)))
        yield clients


def said(result: CallToolResult) -> dict[str, Any]:
    assert not result.is_error, result
    found: dict[str, Any] = result.structured_content
    return found


def refused(result: CallToolResult) -> str:
    assert result.is_error
    return str(result.structured_content["error"])


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_every_tool_is_offered_with_a_typed_input(
    seeded: SeededHub, mode: Literal["auto", "legacy"]
) -> None:
    async def run() -> None:
        async with linked(seeded, HAKIM, mode=mode) as (claude,):
            tools = {tool.name: tool for tool in (await claude.list_tools()).tools}
        assert set(tools) == {*TOOLS, "confirm"}
        for tool in tools.values():
            Draft202012Validator.check_schema(tool.input_schema)
            assert tool.input_schema["type"] == "object"
            assert tool.input_schema["additionalProperties"] is False
            assert tool.description
            assert tool.annotations is not None
            # Only confirm changes anything, so it is the one a client asks its person about.
            assert tool.annotations.read_only_hint is (tool.name != "confirm")
        for name, found in TOOLS.items():
            assert ("preview only" in (tools[name].description or "")) is found.changes

    asyncio.run(run())


def test_the_usual_takes_a_preview_then_a_confirm(seeded: SeededHub) -> None:
    hub = seeded.hub
    hub.set_usual(HAKIM, "r-1", source=PI)

    async def run() -> None:
        async with linked(seeded, HAKIM) as (claude,):
            recipes = said(await claude.call_tool("read_recipes"))["recipes"]
            (usual,) = [one["id"] for one in recipes if one.get("usual")]
            before = state(seeded)
            card = said(await claude.call_tool("brew", {"recipe_id": usual}))
            assert card["recipe"]["name"] == "House omni"
            assert (card["nothing_happened_yet"], card["minutes_to_confirm"]) == (True, 15)
            assert state(seeded) == before

            # Confirm alone isn't enough: the person has to say what is in place.
            for in_place in ([], ["beans", "cup"]):
                asked = {"card_id": card["card_id"], "in_place": in_place}
                assert refused(await claude.call_tool("confirm", asked)) == "not_ready"
            assert not [one for one in hub.brews() if one.status is BrewStatus.FINISHED]

            asked = {"card_id": card["card_id"], "in_place": ALL_FOUR}
            first = said(await claude.call_tool("confirm", asked))
            assert said(await claude.call_tool("confirm", asked))["brew_id"] == first["brew_id"]
            await seeded.studio.wait_until_idle()
            async with asyncio.timeout(5):
                while hub.brew_queue().busy:
                    await asyncio.sleep(0.005)
            history = said(await claude.call_tool("read_history"))["newest_brews"]
            assert [one["result"] for one in history].count("finished") == 1

    asyncio.run(run())
    asked_for = [one for one in hub.activity() if one.action is ActivityAction.BREW_REQUESTED]
    assert {(one.source, one.profile) for one in asked_for} == {(CLAUDE, HAKIM)}


def test_a_brew_that_waits_says_who_still_has_to_answer(seeded: SeededHub) -> None:
    async def run() -> None:
        async with linked(seeded, HAKIM, BROTHER) as (his, _):
            for expected in (False, True):
                card = said(await his.call_tool("brew", {"recipe_id": "r-1"}))
                asked = {"card_id": card["card_id"], "in_place": ALL_FOUR}
                assert ("next" in said(await his.call_tool("confirm", asked))) is expected
            await seeded.studio.wait_until_idle()

    asyncio.run(run())


def test_saving_needs_a_confirm_too_and_the_log_names_codex(seeded: SeededHub) -> None:
    hub = seeded.hub

    async def run() -> None:
        async with linked(seeded, HAKIM, ai="codex") as (codex,):
            for tool, given in (
                ("add_beans", {"bag": BAG}),
                ("save_recipe", {"recipe": recipe(seeded, name="Morning")}),
                ("remember_taste", {"note": "Likes light coffee"}),
            ):
                before = state(seeded)
                card = said(await codex.call_tool(tool, given))
                assert state(seeded) == before
                asked = {"card_id": card["card_id"]}
                assert said(await codex.call_tool("confirm", asked)) == {"saved": True}

    asyncio.run(run())
    assert len(hub.bean_stock().bags) == len(hub.made_recipes(HAKIM)) == 1
    assert len(hub.taste_notes(HAKIM)) == 1
    assert {one.source.ai for one in hub.activity(limit=3)} == {AiName.CODEX}


def test_a_link_only_reaches_its_own_person(seeded: SeededHub) -> None:
    async def run() -> None:
        async with linked(seeded, HAKIM, BROTHER) as (his, brothers):
            card = said(await his.call_tool("remember_taste", {"note": "Likes light coffee"}))
            asked = {"card_id": card["card_id"]}
            assert refused(await brothers.call_tool("confirm", asked)) == "card_closed"
            assert said(await brothers.call_tool("read_recipes"))["recipes"] == []
            assert refused(await brothers.call_tool("brew", {"recipe_id": "r-1"}))

    asyncio.run(run())


def test_wrong_input_changes_nothing_and_says_why(seeded: SeededHub) -> None:
    async def run() -> None:
        async with linked(seeded, HAKIM) as (claude,):
            before = state(seeded)
            for tool, given in (
                ("nope", {}),
                ("brew", {}),
                ("brew", {"recipe_id": "r-1", "ready": True}),
                ("brew", {"recipe_id": "r-1", "dose_g": 90, "ratio": 16}),
                ("confirm", {}),
                ("confirm", {"card_id": "x", "in_place": ["everything"]}),
                ("confirm", {"card_id": "x", "override": True}),
            ):
                assert refused(await claude.call_tool(tool, given)) == "invalid_request"
            assert refused(await claude.call_tool("confirm", {"card_id": "x"})) == "card_closed"
            assert state(seeded) == before
        async with linked(seeded, HAKIM, ai="nobody") as (nobody,):
            assert refused(await nobody.call_tool("read_recipes")) == "invalid_request"

    asyncio.run(run())


def test_only_a_signed_in_computer_on_the_tailnet_gets_in(seeded: SeededHub) -> None:
    secret = secret_for(seeded, HAKIM)
    link = {**JSON, "Authorization": f"Bearer {secret}"}

    def status(host: tuple[str, int], headers: dict[str, str]) -> int:
        with TestClient(app_for(seeded), client=host) as client:
            return client.post(MCP_PATH, json=LIST, headers=headers).status_code

    assert status(TAILNET_PHONE, link) == 200
    assert status(TAILNET_PHONE, JSON) == 401
    assert status(TAILNET_PHONE, {**JSON, "Authorization": "Bearer wrong"}) == 401
    assert status(TAILNET_PHONE, {**JSON, "Authorization": f"Basic {secret}"}) == 401
    assert status(("192.168.1.20", 5000), link) == 403
    assert status(TAILNET_PHONE, {**link, "Origin": "http://finjan:8000"}) == 403
    with TestClient(app_for(seeded), client=TAILNET_PHONE) as client:
        assert client.get(MCP_PATH, headers=link).status_code == 405
        (phone,) = seeded.hub.phones()
        seeded.hub.remove_phone(phone.id, source=PI)
        assert client.post(MCP_PATH, json=LIST, headers=link).status_code == 401
