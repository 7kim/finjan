"""The Pi brew flow (#32, FR-49, FR-03, NFR-17): tap your name, pass the ready check, brew.

The hub side of the flow, through the API on the simulated xBloom Studio: a
person taps their name on the Pi, and the brew, its history and its activity
log entry count for them, with the ready check or its override. Only the Pi's
own touchscreen may name the profile. The taps themselves are counted in
``tests/screen/screen.test.mjs``. All values are fake, and nothing reaches
xBloom or a machine.
"""

import asyncio
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from finjan.api.app import API_PREFIX, create_app
from finjan.core.activity import (
    DONE,
    ActivityAction,
    ActivityEntry,
    ActivitySource,
    AiName,
    Surface,
    list_activity,
)
from finjan.core.brewing import list_brews
from finjan.core.errors import ErrorCode, NameTapOnlyOnThePiError
from finjan.core.profiles import BROTHER, HAKIM
from tests.fake_hub import FROM_PI, PI, READY, READY_BODY, SeededHub, seeded_hub
from tests.test_profiles import keep_copy

THE_PI = ("127.0.0.1", 50000)
"""The Pi's own touchscreen reaches the hub on the loopback address."""
OVER_TAILNET = ("100.101.102.103", 50000)
OVERRIDE_BODY = {"said_by": "person", "override": True}
BROTHERS = "acct-brother"
"""A recipe only the brother has synced."""


def brews_for(profile: str) -> str:
    return f"{API_PREFIX}/profiles/{profile}/brews"


def body(recipe_id: str, ready: dict[str, Any] | None = READY_BODY) -> dict[str, Any]:
    return {"recipe_id": recipe_id} if ready is None else {"recipe_id": recipe_id, "ready": ready}


def key(value: str) -> dict[str, str]:
    return {"Idempotency-Key": value}


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    """Hakim has his synced r-1 and r-2; the brother has his own copy of r-1 and one more."""
    seeded = seeded_hub(engine)
    keep_copy(engine, BROTHER, "r-1")
    keep_copy(engine, BROTHER, BROTHERS)
    return seeded


@pytest.fixture
def client(seeded: SeededHub) -> Iterator[TestClient]:
    app = create_app(seeded.hub, run_background=False)
    with TestClient(app, headers=FROM_PI, client=THE_PI) as test_client:
        yield test_client


@pytest.fixture
def phone(seeded: SeededHub) -> Iterator[TestClient]:
    app = create_app(seeded.hub, run_background=False)
    with TestClient(app, headers=FROM_PI, client=OVER_TAILNET) as test_client:
        yield test_client


def entries(engine: Engine) -> list[ActivityEntry]:
    """Every entry, oldest first."""
    return list_activity(engine, limit=200)[::-1]


def wait_until_idle(client: TestClient) -> None:
    for _ in range(1000):
        if not client.get(f"{API_PREFIX}/queue").json()["busy"]:
            return
        asyncio.run(asyncio.sleep(0.005))
    pytest.fail("the brew queue didn't empty")


# --- The cup counts for the person who tapped their name (FR-49) --------------


def test_the_brothers_tap_brews_into_his_own_history(
    seeded: SeededHub, client: TestClient, engine: Engine
) -> None:
    answer = client.post(brews_for(BROTHER), json=body(BROTHERS), headers=key("b-1"))
    assert answer.status_code == 202, answer.text
    assert answer.json()["brew"]["status"] in ("started", "finished")
    wait_until_idle(client)

    assert [(b.profile, b.account_recipe_id) for b in list_brews(engine)] == [(BROTHER, BROTHERS)]
    his = client.get(brews_for(BROTHER)).json()["brews"]
    assert [brew["recipe_id"] for brew in his] == [BROTHERS]
    assert client.get(brews_for(HAKIM)).json()["brews"] == []

    (entry,) = entries(engine)
    assert (entry.action, entry.profile, entry.source, entry.outcome) == (
        ActivityAction.BREW_REQUESTED,
        BROTHER,
        PI,
        DONE,
    )
    assert entry.recipe_id == BROTHERS
    assert entry.brew_id == answer.json()["brew"]["id"]


def test_hakims_usual_brews_for_hakim_after_his_name_tap(
    seeded: SeededHub, client: TestClient, engine: Engine
) -> None:
    usual = client.put(f"{API_PREFIX}/profiles/{HAKIM}/usual", json={"recipe_id": "r-1"})
    assert usual.status_code == 200, usual.text
    recipe = client.get(f"{API_PREFIX}/profiles/{HAKIM}").json()["usual_recipe_id"]

    answer = client.post(brews_for(HAKIM), json=body(recipe), headers=key("h-1"))
    assert answer.status_code == 202, answer.text
    wait_until_idle(client)

    (brew,) = list_brews(engine)
    assert (brew.profile, brew.account_recipe_id) == (HAKIM, "r-1")
    requested = entries(engine)[-1]
    assert (requested.action, requested.profile) == (ActivityAction.BREW_REQUESTED, HAKIM)


def test_the_override_from_the_pi_is_logged_for_the_person_who_tapped(
    seeded: SeededHub, client: TestClient, engine: Engine
) -> None:
    answer = client.post(
        brews_for(BROTHER), json=body("r-1", OVERRIDE_BODY), headers=key("b-override")
    )
    assert answer.status_code == 202, answer.text
    wait_until_idle(client)

    assert [b.profile for b in list_brews(engine)] == [BROTHER]
    (entry,) = entries(engine)
    assert (entry.profile, entry.source, entry.outcome) == (BROTHER, PI, DONE)
    assert entry.detail is not None
    assert "override" in entry.detail


def test_with_no_ready_check_the_tapped_brew_doesnt_start(
    seeded: SeededHub, client: TestClient, engine: Engine
) -> None:
    answer = client.post(brews_for(BROTHER), json=body("r-1", None), headers=key("b-none"))
    assert answer.status_code == 409, answer.text
    assert answer.json()["error"]["code"] == "not_ready"
    assert seeded.studio.accepted.count("start") == 0
    (entry,) = entries(engine)
    assert (entry.profile, entry.outcome) == (BROTHER, ErrorCode.NOT_READY)


def test_a_retry_with_the_same_key_never_brews_twice(
    seeded: SeededHub, client: TestClient, engine: Engine
) -> None:
    first = client.post(brews_for(BROTHER), json=body("r-1"), headers=key("b-twice"))
    again = client.post(brews_for(BROTHER), json=body("r-1"), headers=key("b-twice"))
    assert again.status_code == 202, again.text
    assert again.headers["Idempotent-Replayed"] == "true"
    assert again.json()["request_id"] == first.json()["request_id"]
    wait_until_idle(client)
    assert len(list_brews(engine)) == 1
    assert len(entries(engine)) == 1


def test_a_recipe_the_person_hasnt_synced_isnt_brewed_for_them(
    seeded: SeededHub, client: TestClient, engine: Engine
) -> None:
    # r-2 is one of Hakim's, not the brother's.
    answer = client.post(brews_for(BROTHER), json=body("r-2"), headers=key("b-r2"))
    assert answer.status_code == 404, answer.text
    assert answer.json()["error"]["code"] == "recipe_not_found"
    assert seeded.studio.accepted.count("start") == 0
    # Recorded as failed for the brother, as every refused brew is (decision 0012).
    assert [(b.profile, b.status.value) for b in list_brews(engine)] == [(BROTHER, "failed")]


def test_an_unknown_profile_is_refused_before_the_queue(
    seeded: SeededHub, client: TestClient, engine: Engine
) -> None:
    answer = client.post(brews_for("cousin"), json=body("r-1"), headers=key("c-1"))
    assert answer.status_code == 404, answer.text
    assert answer.json()["error"]["code"] == "profile_not_found"
    assert seeded.hub.brew_queue().busy is False
    assert entries(engine) == []


# --- Only the Pi's touchscreen names the profile ------------------------------


def test_a_phone_cant_brew_for_a_named_profile(
    seeded: SeededHub, phone: TestClient, engine: Engine
) -> None:
    answer = phone.post(brews_for(BROTHER), json=body("r-1"), headers=key("p-1"))
    assert answer.status_code == 403, answer.text
    assert answer.json()["error"]["code"] == "pi_only"
    assert list_brews(engine) == []
    assert entries(engine) == []


@pytest.mark.parametrize(
    "headers",
    [
        {"Finjan-Surface": "iphone"},
        {"Finjan-Surface": "mcp", "Finjan-AI": "claude"},
        {"Finjan-Surface": "gahwaji", "Finjan-AI": "gemini"},
        {"Finjan-Surface": "alexa"},
        {"Finjan-Surface": "schedule"},
    ],
    ids=["iphone", "mcp", "gahwaji", "alexa", "schedule"],
)
def test_only_the_pi_surface_can_brew_for_a_named_profile(
    seeded: SeededHub, client: TestClient, engine: Engine, headers: dict[str, str]
) -> None:
    answer = client.post(brews_for(BROTHER), json=body("r-1"), headers={**headers, **key("not-pi")})
    assert answer.status_code == 403, answer.text
    assert answer.json()["error"]["code"] == "pi_only"
    assert "taps their name" in answer.json()["error"]["message"]
    assert list_brews(engine) == []
    assert entries(engine) == []


@pytest.mark.parametrize(
    "source",
    [ActivitySource(Surface.IPHONE), ActivitySource(Surface.MCP, AiName.CODEX)],
    ids=str,
)
def test_core_refuses_a_name_tap_from_anywhere_but_the_pi(
    seeded: SeededHub, source: ActivitySource
) -> None:
    with pytest.raises(NameTapOnlyOnThePiError) as refused:
        asyncio.run(
            seeded.hub.start_brew_at_the_pi(BROTHER, "r-1", "k", source=source, ready=READY)
        )
    assert refused.value.code is ErrorCode.PI_ONLY
    with pytest.raises(NameTapOnlyOnThePiError):
        seeded.hub.cancel_brew_request_at_the_pi(1, BROTHER, source=source)


# --- Cancelling a waiting brew for the person who tapped ----------------------


def test_the_person_who_tapped_can_cancel_their_own_waiting_brew(
    seeded: SeededHub, client: TestClient, engine: Engine
) -> None:
    seeded.studio.timing.wall_s_per_s = 0.01
    client.post(brews_for(HAKIM), json=body("r-1"), headers=key("h-running"))
    waiting = client.post(brews_for(BROTHER), json=body("r-1"), headers=key("b-waiting"))
    assert waiting.json()["status"] == "waiting", waiting.text
    request_id = waiting.json()["request_id"]

    # The stage 1 cancel acts as Hakim, so it can't take the brother's brew out.
    not_his = client.delete(f"{API_PREFIX}/queue/{request_id}")
    assert not_his.status_code == 403, not_his.text
    assert not_his.json()["error"]["code"] == "not_your_brew_request"
    hakims = client.delete(f"{API_PREFIX}/profiles/{HAKIM}/queue/{request_id}")
    assert hakims.json()["error"]["code"] == "not_your_brew_request"

    cancelled = client.delete(f"{API_PREFIX}/profiles/{BROTHER}/queue/{request_id}")
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    seeded.studio.timing.wall_s_per_s = 0.0
    wait_until_idle(client)

    assert [b.profile for b in list_brews(engine)] == [HAKIM]
    last = entries(engine)[-1]
    assert (last.action, last.profile, last.outcome) == (
        ActivityAction.BREW_REQUEST_CANCELLED,
        BROTHER,
        DONE,
    )


def test_a_phone_cant_cancel_for_a_named_profile(seeded: SeededHub, phone: TestClient) -> None:
    answer = phone.delete(f"{API_PREFIX}/profiles/{BROTHER}/queue/1")
    assert answer.status_code == 403, answer.text
    assert answer.json()["error"]["code"] == "pi_only"
