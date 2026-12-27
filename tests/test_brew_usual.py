"""Brew my usual from the iPhone, with the ready check (#34, FR-49, FR-03, decision 0030).

A signed-in phone brews its own profile's usual in one tap. The profile comes
from the phone's cookie, never from the request, so the brew, its history and
its log entry are that person's. The ready check (decision 0024) comes before
the brew starts, as for every brew: the phone's answer, or a person's override
from the phone's own buttons, counts when the turn comes at once, and a queued
brew asks again at its turn. The integration tests go through the API on the
simulated xBloom Studio, from a tailnet address, as the ticket's "How to test"
asks for the simulator. Every value is fake, and nothing reaches xBloom or a
machine.
"""

import asyncio
from collections.abc import Iterator
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from finjan.api.app import API_PREFIX, PHONE_COOKIE, SURFACE_HEADER, create_app
from finjan.core.activity import (
    DONE,
    ActivityAction,
    ActivityEntry,
    ActivitySource,
    AiName,
    Surface,
    list_activity,
)
from finjan.core.brewing import BrewFailure, list_brews
from finjan.core.brewing.queue import RequestStatus
from finjan.core.errors import (
    BrewNotStartedError,
    ErrorCode,
    NoUsualError,
    PhoneNotSignedInError,
    ReadyCheckNeedsAPersonError,
)
from finjan.core.profiles import BROTHER, HAKIM, ProfileSyncs
from finjan.core.ready import ReadyAnswer, ReadyGate, SaidBy
from finjan.core.secrets import Secret, Secrets, XBloomLogin
from finjan.driver.account import AccountRecipe
from tests.fake_hub import (
    BREWABLE,
    FAKE_EMAIL,
    FAKE_PASSWORD,
    PI,
    READY,
    READY_BODY,
    SeededHub,
    seeded_hub,
    until_asked,
)

IPHONE = ActivitySource(Surface.IPHONE)
GAHWAJI = ActivitySource(Surface.GAHWAJI, AiName.GEMINI)
OVERRIDE = ReadyAnswer(SaidBy.PERSON, override=True)
USUAL_BREWS = f"{API_PREFIX}/phone/usual/brews"
THIS_PHONE = f"{API_PREFIX}/phone"
TAILNET_PHONE = ("100.101.102.103", 50000)
HOME_WIFI = ("192.168.1.20", 50000)
FROM_IPHONE = {SURFACE_HEADER: "iphone"}

BROTHER_EMAIL = "brother@example.invalid"
BROTHER_PASSWORD = "fake-xbloom-pass-0002"
BROTHERS_RECIPE = AccountRecipe(
    account_id="b-9",
    name="Brother's omni",
    dripper=BREWABLE.dripper,
    dose_g=BREWABLE.dose_g,
    ratio=BREWABLE.ratio,
    grind=BREWABLE.grind,
    grinder_speed_rpm=BREWABLE.grinder_speed_rpm,
    pours=BREWABLE.pours,
)


class BrothersAccount:
    """The brother's fake xBloom account: one brewable recipe. Never reaches xBloom."""

    async def fetch_recipes(self, email: str, password: str) -> list[AccountRecipe]:
        assert (email, password) == (BROTHER_EMAIL, BROTHER_PASSWORD)
        return [BROTHERS_RECIPE]


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    """Hakim's recipes synced, and the brother's synced from his own fake account."""
    hub = seeded_hub(engine, ready=ReadyGate(answer_within=timedelta(seconds=0.3)))
    both = Secrets(
        xbloom={
            HAKIM: XBloomLogin(FAKE_EMAIL, Secret(FAKE_PASSWORD)),
            BROTHER: XBloomLogin(BROTHER_EMAIL, Secret(BROTHER_PASSWORD)),
        }
    )
    synced = asyncio.run(ProfileSyncs(engine, both, BrothersAccount()).sync_now(BROTHER))
    assert synced.ok, synced.error
    return hub


def sign_in(seeded: SeededHub, profile: str) -> str:
    """Sign a phone in to ``profile`` the way the Pi and the phone do. Returns its secret."""
    code = seeded.hub.make_phone_code(profile, source=PI).code
    return seeded.hub.sign_in_phone(code, source=IPHONE).secret


def entries(engine: Engine) -> list[ActivityEntry]:
    """Every entry, oldest first."""
    return list_activity(engine, limit=200)[::-1]


def brew_requests(engine: Engine) -> list[ActivityEntry]:
    return [entry for entry in entries(engine) if entry.action is ActivityAction.BREW_REQUESTED]


@pytest.fixture
def phone(seeded: SeededHub) -> Iterator[TestClient]:
    """Hakim's phone, signed in, over the tailnet. Hakim's usual is the brewable recipe."""
    seeded.hub.set_usual(HAKIM, "r-1", source=PI)
    secret = sign_in(seeded, HAKIM)
    app = create_app(seeded.hub, run_background=False)
    with TestClient(app, client=TAILNET_PHONE, headers=FROM_IPHONE) as client:
        client.cookies.set(PHONE_COOKIE, secret)
        yield client


# --- The integration tests (#34 "How to test", on the simulator) -------------


def test_the_phone_shows_its_profiles_usual(phone: TestClient) -> None:
    response = phone.get(THIS_PHONE)

    assert response.status_code == 200
    body = response.json()
    assert body["profile"]["id"] == "hakim"
    assert (body["usual"]["id"], body["usual"]["name"]) == ("r-1", "House omni")
    assert body["usual"]["brewable"] is True


def test_a_phone_with_no_usual_says_so(seeded: SeededHub) -> None:
    secret = sign_in(seeded, BROTHER)
    app = create_app(seeded.hub, run_background=False)
    with TestClient(app, client=TAILNET_PHONE, headers=FROM_IPHONE) as client:
        client.cookies.set(PHONE_COOKIE, secret)
        response = client.get(THIS_PHONE)

    assert response.json()["usual"] is None


def test_one_tap_with_the_check_passed_brews_the_usual_for_the_phones_profile(
    seeded: SeededHub, phone: TestClient, engine: Engine
) -> None:
    response = phone.post(USUAL_BREWS, json={"ready": READY_BODY}, headers={"Idempotency-Key": "a"})

    assert response.status_code == 202, response.text
    body = response.json()
    assert (body["profile"], body["recipe_id"]) == ("hakim", "r-1")
    assert body["brew"]["status"] in ("started", "finished")
    assert seeded.studio.accepted == ["load_recipe", "start"]
    (brew,) = list_brews(engine)
    assert (brew.profile, brew.account_recipe_id) == ("hakim", "r-1")
    (entry,) = brew_requests(engine)
    assert (entry.profile, entry.source, entry.outcome) == ("hakim", IPHONE, DONE)
    assert entry.recipe_id == "r-1"
    assert entry.detail == "beans, filter, water and cup in place, said by a person"


def test_the_brew_counts_for_the_brothers_profile_on_his_phone(
    seeded: SeededHub, engine: Engine
) -> None:
    seeded.hub.set_usual(BROTHER, "b-9", source=PI)
    secret = sign_in(seeded, BROTHER)
    app = create_app(seeded.hub, run_background=False)
    with TestClient(app, client=TAILNET_PHONE, headers=FROM_IPHONE) as client:
        client.cookies.set(PHONE_COOKIE, secret)
        response = client.post(
            USUAL_BREWS, json={"ready": READY_BODY}, headers={"Idempotency-Key": "b"}
        )

    assert response.status_code == 202, response.text
    assert (response.json()["profile"], response.json()["recipe_id"]) == ("brother", "b-9")
    (brew,) = list_brews(engine)
    assert (brew.profile, brew.recipe_name) == ("brother", "Brother's omni")
    assert seeded.hub.profile_brews(BROTHER) == [brew]
    assert seeded.hub.profile_brews(HAKIM) == []
    (entry,) = brew_requests(engine)
    assert (entry.profile, entry.source) == ("brother", IPHONE)


@pytest.mark.parametrize(
    "ready",
    [None, {"said_by": "person", "in_place": ["beans", "filter", "water"]}],
    ids=["no answer", "no cup"],
)
def test_the_ready_check_comes_before_the_brew_starts(
    seeded: SeededHub, phone: TestClient, engine: Engine, ready: dict[str, object] | None
) -> None:
    body = {} if ready is None else {"ready": ready}
    response = phone.post(USUAL_BREWS, json=body, headers={"Idempotency-Key": "c"})

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "not_ready"
    assert seeded.studio.accepted == []
    (brew,) = list_brews(engine)
    assert (brew.profile, brew.failure) == ("hakim", BrewFailure.NOT_READY)
    (entry,) = brew_requests(engine)
    assert (entry.profile, entry.outcome) == ("hakim", ErrorCode.NOT_READY)


def test_an_override_from_the_phones_own_button_brews_and_is_logged(
    seeded: SeededHub, phone: TestClient, engine: Engine
) -> None:
    response = phone.post(
        USUAL_BREWS,
        json={"ready": {"said_by": "person", "override": True}},
        headers={"Idempotency-Key": "skip"},
    )

    assert response.status_code == 202, response.text
    assert seeded.studio.accepted == ["load_recipe", "start"]
    (entry,) = brew_requests(engine)
    assert (entry.profile, entry.source, entry.outcome) == ("hakim", IPHONE, DONE)
    assert entry.detail == "override for this brew, said by a person"


def test_a_queued_usual_asks_again_at_its_turn_and_the_phone_answers(
    seeded: SeededHub, phone: TestClient
) -> None:
    seeded.studio.timing.wall_s_per_s = 0.01
    first = phone.post(
        f"{API_PREFIX}/brews",
        json={"recipe_id": "r-1", "ready": READY_BODY},
        headers={"Idempotency-Key": "first", SURFACE_HEADER: "pi"},
    )
    assert first.status_code == 202, first.text
    waiting = phone.post(
        USUAL_BREWS, json={"ready": READY_BODY}, headers={"Idempotency-Key": "next"}
    ).json()
    assert (waiting["status"], waiting["profile"]) == ("waiting", "hakim")
    seeded.studio.timing.wall_s_per_s = 0.0

    path = f"{API_PREFIX}/queue/{waiting['request_id']}"
    for _ in range(500):
        request = phone.get(path).json()
        if request["ready_check_answer_by"]:
            break
        asyncio.run(asyncio.sleep(0.005))
    assert request["status"] == "running"
    assert request["brew"] is None

    answered = phone.post(f"{path}/ready", json={"said_by": "person", "override": True})
    assert answered.status_code == 200, answered.text
    assert answered.json()["brew"]["status"] in ("started", "finished")
    assert answered.json()["brew"]["profile"] == "hakim"


def test_a_retry_with_its_key_never_brews_twice(seeded: SeededHub, phone: TestClient) -> None:
    first = phone.post(USUAL_BREWS, json={"ready": READY_BODY}, headers={"Idempotency-Key": "k"})
    again = phone.post(USUAL_BREWS, json={"ready": READY_BODY}, headers={"Idempotency-Key": "k"})

    assert again.status_code == 202
    assert again.headers["Idempotent-Replayed"] == "true"
    assert again.json()["request_id"] == first.json()["request_id"]
    assert seeded.studio.accepted.count("start") == 1


# --- The profile comes from the phone alone ---------------------------------


def test_the_request_cant_name_another_recipe_or_profile(phone: TestClient) -> None:
    response = phone.post(
        USUAL_BREWS,
        json={"ready": READY_BODY, "recipe_id": "r-2", "profile": "brother"},
        headers={"Idempotency-Key": "sneaky"},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"


def test_a_phone_that_isnt_signed_in_brews_nothing(seeded: SeededHub, engine: Engine) -> None:
    app = create_app(seeded.hub, run_background=False)
    with TestClient(app, client=TAILNET_PHONE, headers=FROM_IPHONE) as client:
        response = client.post(
            USUAL_BREWS, json={"ready": READY_BODY}, headers={"Idempotency-Key": "x"}
        )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "phone_not_signed_in"
    assert seeded.studio.accepted == []
    assert list_brews(engine) == []


def test_a_phone_without_tailscale_brews_nothing(seeded: SeededHub) -> None:
    seeded.hub.set_usual(HAKIM, "r-1", source=PI)
    secret = sign_in(seeded, HAKIM)
    app = create_app(seeded.hub, run_background=False)
    with TestClient(app, client=HOME_WIFI, headers=FROM_IPHONE) as client:
        client.cookies.set(PHONE_COOKIE, secret)
        response = client.post(
            USUAL_BREWS, json={"ready": READY_BODY}, headers={"Idempotency-Key": "x"}
        )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "not_over_tailscale"
    assert seeded.studio.accepted == []


def test_a_signed_out_phone_brews_nothing(seeded: SeededHub, phone: TestClient) -> None:
    phone.delete(THIS_PHONE)
    response = phone.post(
        USUAL_BREWS, json={"ready": READY_BODY}, headers={"Idempotency-Key": "late"}
    )

    assert response.status_code == 401
    assert seeded.studio.accepted == []


# --- In core ------------------------------------------------------------------


def test_with_no_usual_nothing_brews_and_the_failure_is_logged(
    seeded: SeededHub, engine: Engine
) -> None:
    secret = sign_in(seeded, BROTHER)

    with pytest.raises(NoUsualError) as raised:
        asyncio.run(seeded.hub.brew_usual(secret, "k", source=IPHONE, ready=READY))

    assert "Brother hasn't picked a usual yet" in raised.value.message
    assert seeded.studio.accepted == []
    assert list_brews(engine) == []
    (entry,) = brew_requests(engine)
    assert (entry.profile, entry.source, entry.outcome) == ("brother", IPHONE, ErrorCode.NO_USUAL)


def test_core_refuses_a_secret_no_phone_holds(seeded: SeededHub) -> None:
    with pytest.raises(PhoneNotSignedInError):
        asyncio.run(seeded.hub.brew_usual("not-a-secret", "k", source=IPHONE, ready=READY))
    with pytest.raises(PhoneNotSignedInError):
        asyncio.run(seeded.hub.brew_usual(None, "k", source=IPHONE, ready=READY))
    assert seeded.studio.accepted == []


def test_an_override_through_an_ai_on_the_phone_is_refused(
    seeded: SeededHub, engine: Engine
) -> None:
    seeded.hub.set_usual(HAKIM, "r-1", source=PI)
    secret = sign_in(seeded, HAKIM)

    with pytest.raises(ReadyCheckNeedsAPersonError):
        asyncio.run(seeded.hub.brew_usual(secret, "k", source=GAHWAJI, ready=OVERRIDE))

    assert seeded.studio.accepted == []
    assert list_brews(engine) == []


def test_a_retry_after_the_usual_changed_gets_the_first_request_back(
    seeded: SeededHub, engine: Engine
) -> None:
    seeded.hub.set_usual(HAKIM, "r-1", source=PI)
    secret = sign_in(seeded, HAKIM)

    async def run() -> tuple[int, int]:
        first = await seeded.hub.brew_usual(secret, "k", source=IPHONE, ready=READY)
        await seeded.studio.wait_until_idle()
        seeded.hub.clear_usual(HAKIM, source=PI)
        again = await seeded.hub.brew_usual(secret, "k", source=IPHONE, ready=READY)
        assert again.replayed
        return first.view.request.request_id, again.view.request.request_id

    first_id, again_id = asyncio.run(run())
    assert first_id == again_id
    assert seeded.studio.accepted.count("start") == 1
    assert len(list_brews(engine)) == 1


def test_a_usual_that_no_longer_brews_fails_with_its_reason(
    seeded: SeededHub, engine: Engine
) -> None:
    # A usual that failed the limits check at a later sync still names its recipe,
    # and the brew says why it can't brew.
    seeded.hub.set_usual(HAKIM, "r-1", source=PI)
    seeded.account.recipes = (AccountRecipe(**{**BREWABLE.__dict__, "dose_g": float("nan")}),)
    assert asyncio.run(seeded.hub.sync_now(source=PI)).ok
    secret = sign_in(seeded, HAKIM)

    assert seeded.hub.usual_recipe(HAKIM) is not None
    with pytest.raises(BrewNotStartedError) as raised:
        asyncio.run(seeded.hub.brew_usual(secret, "k", source=IPHONE, ready=READY))

    assert raised.value.code is ErrorCode.RECIPE_NOT_BREWABLE
    assert seeded.studio.accepted == []
    (brew,) = list_brews(engine)
    assert brew.profile == "hakim"


def test_a_queued_usual_is_the_phones_profiles_in_core(seeded: SeededHub) -> None:
    seeded.hub.set_usual(HAKIM, "r-1", source=PI)
    secret = sign_in(seeded, HAKIM)

    async def run() -> None:
        seeded.studio.timing.wall_s_per_s = 0.01
        await seeded.hub.start_brew("r-1", "first", source=PI, ready=READY)
        waiting = await seeded.hub.brew_usual(secret, "next", source=IPHONE, ready=READY)
        assert waiting.view.request.status is RequestStatus.WAITING
        assert waiting.view.request.profile == "hakim"
        seeded.studio.timing.wall_s_per_s = 0.0
        await until_asked(seeded.hub, waiting.view.request.request_id)
        view = await seeded.hub.answer_ready_check(
            waiting.view.request.request_id, READY, source=IPHONE
        )
        assert view.brew is not None
        assert view.brew.profile == "hakim"
        await seeded.studio.wait_until_idle()

    asyncio.run(run())
    assert seeded.studio.accepted.count("start") == 2
