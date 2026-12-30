"""The activity log (#27, FR-51): every core action writes exactly one entry.

The integration test ("How to test" in #27) calls each hub action through the
API on a simulated xBloom Studio and checks it wrote exactly one entry with
the right fields. The rest check the rules: the surface and the AI come with
every request and are never guessed, failures are logged with their code, a
retry with a kept key and an unknown profile write nothing, the read endpoint
filters by profile and surface, the log page on the Pi, and the migration.

All values are fake, and nothing reaches xBloom or a machine.
"""

import asyncio
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import Engine, inspect, select
from sqlalchemy.orm import Session

from finjan.api.app import AI_HEADER, API_PREFIX, SURFACE_HEADER, create_app
from finjan.api.log_view import LOG_PATH, render_log
from finjan.core.activity import (
    AI_REQUIRED,
    DONE,
    MAX_ENTRIES,
    NO_AI,
    ActivityAction,
    ActivityEntry,
    ActivitySource,
    AiName,
    NewEntry,
    Surface,
    list_activity,
    record_activity,
)
from finjan.core.brewing.queue import RequestStatus
from finjan.core.errors import (
    BrewNotStartedError,
    ErrorCode,
    InvalidActivitySourceError,
    ProfileKeepsNothingError,
    ProfileNotFoundError,
)
from finjan.core.profiles import BROTHER, GUEST, HAKIM, Language
from finjan.core.storage import ActivityRow, current_revision, migrate
from finjan.core.storage.database import alembic_config
from tests.fake_hub import FROM_PI, PI, READY, READY_BODY, SeededHub, answer_when_asked, seeded_hub
from tests.test_profiles import keep_copy

NOW = datetime(2026, 12, 27, 7, 0, tzinfo=UTC)
GAHWAJI = ActivitySource(Surface.GAHWAJI, AiName.GEMINI)
FROM_CLAUDE = {SURFACE_HEADER: "mcp", AI_HEADER: "claude"}


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    seeded = seeded_hub(engine)
    keep_copy(engine, GUEST, "r-1")  # so the guest can brew from the Pi
    return seeded


@pytest.fixture
def client(seeded: SeededHub) -> Iterator[TestClient]:
    with TestClient(create_app(seeded.hub, run_background=False)) as test_client:
        yield test_client


def entries(engine: Engine) -> list[ActivityEntry]:
    """Every entry, oldest first."""
    return list_activity(engine, limit=MAX_ENTRIES)[::-1]


def rows(engine: Engine) -> int:
    with Session(engine) as session:
        return len(session.scalars(select(ActivityRow.id)).all())


# --- The integration test (#27 "How to test") --------------------------------

PROFILE = f"{API_PREFIX}/profiles/hakim"

# (what the call does, the request, the entry it should write)
ACTIONS: list[tuple[str, Callable[[TestClient], Any], dict[str, object]]] = [
    (
        "sync now",
        lambda c: c.post(f"{API_PREFIX}/recipes/sync", headers=FROM_PI),
        {"action": ActivityAction.RECIPES_SYNCED, "outcome": DONE},
    ),
    (
        "ask for a brew",
        lambda c: c.post(
            f"{API_PREFIX}/brews",
            json={"recipe_id": "r-1", "ready": READY_BODY},
            headers={**FROM_PI, "Idempotency-Key": "one-brew"},
        ),
        {"action": ActivityAction.BREW_REQUESTED, "outcome": DONE, "recipe_id": "r-1"},
    ),
    (
        "set the usual",
        lambda c: c.put(f"{PROFILE}/usual", json={"recipe_id": "r-1"}, headers=FROM_PI),
        {"action": ActivityAction.USUAL_SET, "outcome": DONE, "recipe_id": "r-1"},
    ),
    (
        "clear the usual",
        lambda c: c.delete(f"{PROFILE}/usual", headers=FROM_PI),
        {"action": ActivityAction.USUAL_CLEARED, "outcome": DONE},
    ),
    (
        "mark a favourite",
        lambda c: c.put(f"{PROFILE}/favourites/r-2", headers=FROM_PI),
        {"action": ActivityAction.FAVOURITE_ADDED, "outcome": DONE, "recipe_id": "r-2"},
    ),
    (
        "take a favourite off",
        lambda c: c.delete(f"{PROFILE}/favourites/r-2", headers=FROM_PI),
        {"action": ActivityAction.FAVOURITE_REMOVED, "outcome": DONE, "recipe_id": "r-2"},
    ),
    (
        "set the language",
        lambda c: c.put(f"{PROFILE}/language", json={"language": "ar"}, headers=FROM_PI),
        {"action": ActivityAction.LANGUAGE_SET, "outcome": DONE, "detail": "ar"},
    ),
    (
        "cancel a request that isn't there",
        lambda c: c.delete(f"{API_PREFIX}/queue/999", headers=FROM_PI),
        {
            "action": ActivityAction.BREW_REQUEST_CANCELLED,
            "outcome": ErrorCode.BREW_REQUEST_NOT_FOUND,
            "request_id": 999,
        },
    ),
    (
        "set the guest's usual",
        lambda c: c.put(
            f"{API_PREFIX}/profiles/guest/usual",
            json={"recipe_id": "r-1"},
            headers=FROM_PI,
        ),
        {"action": ActivityAction.USUAL_SET, "outcome": ErrorCode.PROFILE_KEEPS_NOTHING},
    ),
]


@pytest.mark.parametrize(("name", "call", "expected"), ACTIONS, ids=[a[0] for a in ACTIONS])
def test_each_hub_action_writes_exactly_one_entry_with_the_right_fields(
    seeded: SeededHub,
    client: TestClient,
    name: str,
    call: Callable[[TestClient], Any],
    expected: dict[str, object],
) -> None:
    before = rows(seeded.hub._engine)
    response = call(client)
    assert response.status_code < 500, response.text
    found = entries(seeded.hub._engine)
    assert len(found) == before + 1, name
    entry = found[-1]
    profile = GUEST if "guest" in name else HAKIM
    assert (entry.profile, entry.source) == (profile, PI)
    assert entry.at.tzinfo is not None
    for field, value in expected.items():
        assert getattr(entry, field) == value, field
    assert entry.ok is (expected["outcome"] == DONE)


def test_the_brew_entry_names_its_request_and_brew(seeded: SeededHub, client: TestClient) -> None:
    answer = client.post(
        f"{API_PREFIX}/brews",
        json={"recipe_id": "r-1", "ready": READY_BODY},
        headers={SURFACE_HEADER: "iphone", "Idempotency-Key": "k-1"},
    ).json()
    entry = entries(seeded.hub._engine)[-1]
    assert (entry.request_id, entry.brew_id) == (answer["request_id"], answer["brew"]["id"])
    assert entry.source == ActivitySource(Surface.IPHONE)


# --- Brews -------------------------------------------------------------------


def test_a_retry_with_a_kept_key_writes_no_second_entry(client: TestClient) -> None:
    headers = {**FROM_PI, "Idempotency-Key": "retry-me"}
    for _ in range(3):
        client.post(
            f"{API_PREFIX}/brews", json={"recipe_id": "r-1", "ready": READY_BODY}, headers=headers
        )
    logged = client.get(f"{API_PREFIX}/activity").json()["entries"]
    assert [e["action"] for e in logged] == ["brew_requested"]


def test_a_key_reused_for_another_recipe_is_logged_as_refused(client: TestClient) -> None:
    headers = {**FROM_PI, "Idempotency-Key": "one-key"}
    client.post(
        f"{API_PREFIX}/brews", json={"recipe_id": "r-1", "ready": READY_BODY}, headers=headers
    )
    client.post(
        f"{API_PREFIX}/brews", json={"recipe_id": "r-2", "ready": READY_BODY}, headers=headers
    )
    logged = client.get(f"{API_PREFIX}/activity").json()["entries"]
    assert [(e["recipe_id"], e["outcome"]) for e in logged] == [
        ("r-2", "idempotency_key_reused"),
        ("r-1", "done"),
    ]


def test_a_brew_that_fails_before_it_starts_is_logged_with_its_code_and_brew(
    seeded: SeededHub,
) -> None:
    seeded.studio.water_low = True
    with pytest.raises(BrewNotStartedError) as caught:
        asyncio.run(seeded.hub.start_brew("r-1", "dry", source=PI, ready=READY))
    entry = entries(seeded.hub._engine)[-1]
    # r-1 needs more water than a low tank has left, so the hub warned first (#39).
    assert (entry.outcome, entry.ok) == (ErrorCode.LOW_WATER_WARNING, False)
    assert entry.brew_id == caught.value.brew_id
    assert entry.request_id is not None


def test_a_waiting_request_gets_its_brew_once_its_turn_comes(seeded: SeededHub) -> None:
    hub = seeded.hub

    async def run() -> tuple[int, int]:
        seeded.studio.timing.wall_s_per_s = 0.01
        await hub.start_brew("r-1", "first", source=PI, ready=READY)
        second = await hub.start_brew("r-1", "second", source=GAHWAJI, ready=READY, confirmed=True)
        assert second.view.request.status is RequestStatus.WAITING
        assert entries(hub._engine)[-1].brew_id is None
        request_id = second.view.request.request_id
        # Its turn asks the ready check again (#28); a person answers through Gahwaji.
        view = await answer_when_asked(hub, request_id, source=GAHWAJI)
        async with asyncio.timeout(10):
            await seeded.studio.wait_until_idle()
            await asyncio.sleep(0.01)  # let the hub note the brew
        assert view.brew is not None
        return request_id, view.brew.id

    request_id, brew_id = asyncio.run(run())
    requested = [e for e in entries(hub._engine) if e.action is ActivityAction.BREW_REQUESTED]
    entry = requested[-1]
    assert (entry.request_id, entry.brew_id, entry.source) == (request_id, brew_id, GAHWAJI)


def test_a_cancel_names_the_recipe_it_cancelled(seeded: SeededHub) -> None:
    hub = seeded.hub

    async def run() -> None:
        seeded.studio.timing.wall_s_per_s = 0.01
        await hub.start_brew("r-1", "first", source=PI, ready=READY)
        second = await hub.start_brew("r-1", "second", source=PI, ready=READY)
        hub.cancel_brew_request(second.view.request.request_id, source=PI)
        await seeded.studio.wait_until_idle()

    asyncio.run(run())
    entry = entries(hub._engine)[-1]
    assert (entry.action, entry.outcome, entry.recipe_id) == (
        ActivityAction.BREW_REQUEST_CANCELLED,
        DONE,
        "r-1",
    )


def test_the_guests_brews_go_to_the_log(seeded: SeededHub) -> None:
    asyncio.run(seeded.hub.start_brew("r-1", "visitor", GUEST, source=PI, ready=READY))
    assert [(e.profile, e.action) for e in seeded.hub.activity(profile=GUEST)] == [
        (GUEST, ActivityAction.BREW_REQUESTED)
    ]


def test_a_brew_for_an_unknown_profile_writes_nothing(seeded: SeededHub) -> None:
    with pytest.raises(ProfileNotFoundError):
        asyncio.run(seeded.hub.start_brew("r-1", "a-key", "cousin", source=PI, ready=READY))
    assert rows(seeded.hub._engine) == 0


# --- Profiles and sync ---------------------------------------------------------


def test_a_change_to_an_unknown_profile_writes_nothing(seeded: SeededHub) -> None:
    with pytest.raises(ProfileNotFoundError):
        seeded.hub.set_language("cousin", Language.ARABIC, source=PI)
    assert rows(seeded.hub._engine) == 0


def test_each_entry_is_for_the_profile_changed(seeded: SeededHub, engine: Engine) -> None:
    keep_copy(engine, BROTHER, "r-9")
    seeded.hub.add_favourite(BROTHER, "r-9", source=PI)
    with pytest.raises(ProfileKeepsNothingError):
        seeded.hub.add_favourite(GUEST, "r-1", source=PI)
    assert [(e.profile, e.outcome) for e in entries(engine)] == [
        (BROTHER, DONE),
        (GUEST, ErrorCode.PROFILE_KEEPS_NOTHING),
    ]


def test_a_failed_sync_is_logged_with_its_code(seeded: SeededHub) -> None:
    seeded.account.go_offline()
    with pytest.raises(Exception, match="are kept"):
        asyncio.run(seeded.hub.sync_now(source=GAHWAJI))
    entry = entries(seeded.hub._engine)[-1]
    assert (entry.action, entry.outcome, entry.profile, entry.source) == (
        ActivityAction.RECIPES_SYNCED,
        ErrorCode.SYNC_FAILED,
        HAKIM,
        GAHWAJI,
    )


def test_an_unexpected_failure_is_logged_as_internal(seeded: SeededHub) -> None:
    async def broken(_profile: str) -> None:
        raise RuntimeError("a made-up bug")

    seeded.hub._sync.sync_now = broken  # type: ignore[method-assign,assignment]
    with pytest.raises(RuntimeError):
        asyncio.run(seeded.hub.sync_now(source=PI))
    assert entries(seeded.hub._engine)[-1].outcome == ErrorCode.INTERNAL_ERROR


# --- Surface and AI: passed with every request, never guessed ------------------


@pytest.mark.parametrize("surface", sorted(AI_REQUIRED))
def test_a_surface_that_acts_through_an_ai_must_name_it(surface: Surface) -> None:
    with pytest.raises(InvalidActivitySourceError) as caught:
        ActivitySource(surface)
    assert caught.value.code is ErrorCode.INVALID_ACTIVITY_SOURCE
    assert ActivitySource(surface, AiName.CLAUDE).ai is AiName.CLAUDE


@pytest.mark.parametrize("surface", sorted(NO_AI))
def test_a_surface_with_no_ai_cant_name_one(surface: Surface) -> None:
    with pytest.raises(InvalidActivitySourceError):
        ActivitySource(surface, AiName.GEMINI)
    assert ActivitySource(surface).ai is None


def test_alexa_may_name_an_ai_or_not() -> None:
    assert ActivitySource(Surface.ALEXA).ai is None
    assert ActivitySource(Surface.ALEXA, AiName.CLAUDE).ai is AiName.CLAUDE


def test_every_surface_has_a_rule_or_is_alexa() -> None:
    assert set(Surface) == AI_REQUIRED | NO_AI | {Surface.ALEXA}
    assert not AI_REQUIRED & NO_AI


def test_a_change_with_no_surface_is_refused_and_writes_nothing(
    seeded: SeededHub, client: TestClient
) -> None:
    response = client.put(f"{PROFILE}/language", json={"language": "ar"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"
    assert "Finjan-Surface" in " ".join(response.json()["error"]["details"])
    assert seeded.hub.profile(HAKIM).language is Language.ENGLISH
    assert rows(seeded.hub._engine) == 0


def test_mcp_naming_no_ai_is_refused_and_writes_nothing(
    seeded: SeededHub, client: TestClient
) -> None:
    response = client.put(
        f"{PROFILE}/language", json={"language": "ar"}, headers={SURFACE_HEADER: "mcp"}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_activity_source"
    assert seeded.hub.profile(HAKIM).language is Language.ENGLISH
    assert rows(seeded.hub._engine) == 0


def test_the_ai_is_logged_as_the_request_names_it(client: TestClient) -> None:
    client.put(f"{PROFILE}/language", json={"language": "ar"}, headers=FROM_CLAUDE)
    entry = client.get(f"{API_PREFIX}/activity").json()["entries"][0]
    assert (entry["surface"], entry["ai"]) == ("mcp", "claude")


def test_reads_need_no_surface_and_write_nothing(seeded: SeededHub, client: TestClient) -> None:
    for path in ("/recipes", "/queue", "/brews", "/profiles", "/profiles/hakim", "/activity"):
        assert client.get(API_PREFIX + path).status_code == 200, path
    assert rows(seeded.hub._engine) == 0


# --- Reading the log -----------------------------------------------------------


def _log_some(engine: Engine) -> None:
    for at_minute, (profile, source) in enumerate(
        [
            (HAKIM, PI),
            (BROTHER, ActivitySource(Surface.IPHONE)),
            (HAKIM, ActivitySource(Surface.MCP, AiName.CODEX)),
            (GUEST, PI),
        ]
    ):
        record_activity(
            engine,
            NewEntry(
                at=NOW.replace(minute=at_minute),
                action=ActivityAction.LANGUAGE_SET,
                profile=profile,
                source=source,
                outcome=DONE,
            ),
        )


def test_the_endpoint_filters_by_profile_and_surface(seeded: SeededHub, client: TestClient) -> None:
    _log_some(seeded.hub._engine)
    activity = f"{API_PREFIX}/activity"

    def read(**query: str) -> list[tuple[str, str]]:
        found = client.get(activity, params=query).json()["entries"]
        return [(e["profile"], e["surface"]) for e in found]

    assert read() == [("guest", "pi"), ("hakim", "mcp"), ("brother", "iphone"), ("hakim", "pi")]
    assert read(profile="hakim") == [("hakim", "mcp"), ("hakim", "pi")]
    assert read(surface="pi") == [("guest", "pi"), ("hakim", "pi")]
    assert read(profile="hakim", surface="pi") == [("hakim", "pi")]
    assert read(profile="brother", surface="mcp") == []
    assert read(limit="1") == [("guest", "pi")]


def test_the_endpoint_refuses_unknown_filters(client: TestClient) -> None:
    activity = f"{API_PREFIX}/activity"
    assert client.get(activity, params={"profile": "cousin"}).json()["error"]["code"] == (
        "profile_not_found"
    )
    assert client.get(activity, params={"surface": "fax"}).status_code == 422
    assert client.get(activity, params={"limit": str(MAX_ENTRIES + 1)}).status_code == 422


def test_a_read_never_returns_more_than_the_most(seeded: SeededHub) -> None:
    for _ in range(MAX_ENTRIES + 5):
        record_activity(
            seeded.hub._engine,
            NewEntry(NOW, ActivityAction.USUAL_CLEARED, HAKIM, PI, DONE),
        )
    assert len(list_activity(seeded.hub._engine, limit=10_000)) == MAX_ENTRIES


# --- The log page on the Pi ----------------------------------------------------


def test_the_log_page_shows_the_entries_with_filters(seeded: SeededHub, client: TestClient) -> None:
    _log_some(seeded.hub._engine)
    page = client.get(LOG_PATH)
    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    assert page.text.count("<tr>") == 5  # the heading and four entries
    assert "2026-12-27 07:02:00 UTC" in page.text
    assert "codex" in page.text
    assert 'href="/log?profile=brother"' in page.text
    filtered = client.get(LOG_PATH, params={"profile": "hakim", "surface": "mcp"})
    assert filtered.text.count("<tr>") == 2
    assert 'href="/log?profile=hakim&amp;surface=pi"' in filtered.text


def test_the_log_page_marks_failures_and_says_when_empty(seeded: SeededHub) -> None:
    assert "Nothing logged yet." in render_log([], [HAKIM], None, None)
    failed = record_activity(
        seeded.hub._engine,
        NewEntry(NOW, ActivityAction.USUAL_SET, GUEST, PI, ErrorCode.PROFILE_KEEPS_NOTHING),
    )
    page = render_log([failed], [GUEST], GUEST, Surface.PI)
    assert '<td class="failed">failed: profile_keeps_nothing</td>' in page


def test_the_log_page_escapes_what_it_shows(seeded: SeededHub) -> None:
    entry = record_activity(
        seeded.hub._engine,
        NewEntry(
            NOW,
            ActivityAction.FAVOURITE_ADDED,
            HAKIM,
            PI,
            DONE,
            recipe_id="<script>alert(1)</script>",
        ),
    )
    page = render_log([entry], [HAKIM], None, None)
    assert "<script>" not in page
    assert "&lt;script&gt;" in page


def test_the_log_page_is_not_part_of_the_api(client: TestClient) -> None:
    document = client.get(f"{API_PREFIX}/openapi.json").json()
    assert LOG_PATH not in document["paths"]
    assert client.get(LOG_PATH, params={"profile": "cousin"}).status_code == 404


# --- The table and its migration -------------------------------------------------


def test_every_entry_points_at_a_real_profile_and_brew(engine: Engine) -> None:
    migrate(engine)
    foreign = {
        fk["constrained_columns"][0]: fk["referred_table"]
        for fk in inspect(engine).get_foreign_keys("activity_log")
    }
    assert foreign == {"profile": "profiles", "brew_id": "brews"}


def test_the_migration_goes_up_from_the_brothers_login_and_back_down(engine: Engine) -> None:
    migrate(engine, "0008")
    assert "activity_log" not in inspect(engine).get_table_names()
    migrate(engine, "0009")
    assert current_revision(engine) == "0009"
    tables = inspect(engine)
    assert "activity_log" in tables.get_table_names()
    assert {ix["name"] for ix in tables.get_indexes("activity_log")} == {
        "ix_activity_log_profile",
        "ix_activity_log_surface",
    }
    command.downgrade(alembic_config(engine), "0008")
    assert current_revision(engine) == "0008"
    assert "activity_log" not in inspect(engine).get_table_names()


def test_a_profiles_own_sync_is_logged_for_that_profile(
    seeded: SeededHub, client: TestClient
) -> None:
    sync = f"{API_PREFIX}/profiles/brother/recipes/sync"
    assert client.post(sync).status_code == 422  # no surface: refused, nothing logged
    assert rows(seeded.hub._engine) == 0
    client.post(sync, headers=FROM_PI)
    client.post(f"{API_PREFIX}/profiles/hakim/recipes/sync", headers=FROM_CLAUDE)
    found = entries(seeded.hub._engine)
    assert [(e.action, e.profile, e.source.surface, e.ok) for e in found] == [
        (ActivityAction.RECIPES_SYNCED, BROTHER, Surface.PI, False),
        (ActivityAction.RECIPES_SYNCED, HAKIM, Surface.MCP, True),
    ]
