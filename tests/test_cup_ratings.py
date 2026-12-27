"""Rate a cup in one tap after it brews, or skip (#55, FR-29, decision 0034).

After each brew the person gives the cup a score from 1 to 5, or skips. A
rating belongs to the brew's own profile and feeds that profile's rating sort
(#46); a skip writes nothing and never holds up the next brew. The brew tests
run on the simulated xBloom Studio, through the API from the Pi and from a
signed-in iPhone, as the ticket's "How to test" asks. Every value is fake, and
nothing reaches xBloom or a machine.
"""

import time
from collections.abc import Iterator, Mapping
from datetime import timedelta

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import Engine, inspect
from sqlalchemy.orm import Session

from finjan.api.app import API_PREFIX, PHONE_COOKIE, SURFACE_HEADER, create_app
from finjan.core.activity import DONE, ActivityAction, ActivitySource, Surface, list_activity
from finjan.core.brewing import BrewStatus
from finjan.core.errors import (
    BrewNotFoundError,
    BrewNotRateableError,
    ErrorCode,
    NotYourBrewError,
    PhoneNotSignedInError,
    ProfileKeepsNothingError,
    RatingOutOfRangeError,
)
from finjan.core.hub import Hub
from finjan.core.machine import NoMachineDriver
from finjan.core.profiles import BROTHER, GUEST, HAKIM
from finjan.core.ratings import get_rating, profile_ratings, rate_brew
from finjan.core.recipes.sort import NO_RATINGS_NOTE, RecipeSort
from finjan.core.storage import BrewRow, current_revision, head_revision, migrate
from finjan.core.storage.database import alembic_config
from finjan.core.sync import SyncResult, SyncTrigger
from tests.fake_hub import FROM_PI, PI, READY_BODY, FakeSync, SeededHub, seeded_hub
from tests.test_recipe_sort import NOW, keep_copies, names

IPHONE = ActivitySource(Surface.IPHONE)
TAILNET_PHONE = ("100.101.102.103", 50000)
FROM_IPHONE = {SURFACE_HEADER: "iphone"}


def a_brew(
    engine: Engine,
    profile: str,
    recipe_id: str = "a",
    *,
    started: bool = True,
    status: BrewStatus = BrewStatus.FINISHED,
) -> int:
    """One brew in history, an hour ago, and its id. ``started=False`` never reached the
    machine; a ``STARTED`` brew is still running."""
    asked = NOW - timedelta(hours=1)
    running = status is BrewStatus.STARTED
    with Session(engine) as session:
        row = BrewRow(
            profile=profile,
            account_recipe_id=recipe_id,
            recipe_name=None,
            status=status.value if started else BrewStatus.FAILED.value,
            requested_at=asked,
            started_at=asked + timedelta(seconds=5) if started else None,
            ended_at=None if running else asked + timedelta(minutes=4),
        )
        session.add(row)
        session.commit()
        return row.id


@pytest.fixture
def db(engine: Engine) -> Engine:
    """Hakim and his brother, each with their own copies of the same four recipes."""
    migrate(engine)
    keep_copies(engine, HAKIM)
    keep_copies(engine, BROTHER)
    return engine


@pytest.fixture
def hub(db: Engine) -> Hub:
    return Hub(db, FakeSync(SyncResult(HAKIM, SyncTrigger.ON_DEMAND, ok=True)), NoMachineDriver())


# --- Core: what can be rated, and by whom ---------------------------------------


def test_migration_0020_adds_and_removes_the_table(engine: Engine) -> None:
    migrate(engine)
    assert current_revision(engine) == head_revision() == "0020"
    assert "cup_ratings" in inspect(engine).get_table_names()
    config = alembic_config(engine)
    command.downgrade(config, "0019")
    assert "cup_ratings" not in inspect(engine).get_table_names()
    command.upgrade(config, "head")
    assert "cup_ratings" in inspect(engine).get_table_names()


def test_a_finished_cup_is_rated_for_the_brews_own_profile(db: Engine) -> None:
    brew_id = a_brew(db, BROTHER)
    rated = rate_brew(db, brew_id, 4, clock=lambda: NOW)
    assert (rated.brew_id, rated.profile, rated.account_recipe_id, rated.score) == (
        brew_id,
        BROTHER,
        "a",
        4,
    )
    assert rated.rated_at == NOW
    assert get_rating(db, brew_id) == rated


def test_a_second_score_replaces_the_first(db: Engine) -> None:
    brew_id = a_brew(db, HAKIM)
    rate_brew(db, brew_id, 2, clock=lambda: NOW)
    again = rate_brew(db, brew_id, 5, clock=lambda: NOW + timedelta(minutes=1))
    assert (again.score, again.rated_at) == (5, NOW + timedelta(minutes=1))
    assert profile_ratings(db, HAKIM) == {"a": 5.0}


@pytest.mark.parametrize("status", [BrewStatus.STOPPED, BrewStatus.INTERRUPTED])
def test_a_brew_that_started_and_ended_another_way_can_still_be_rated(
    db: Engine, status: BrewStatus
) -> None:
    # A stopped or interrupted brew may still have left a cup in the cup.
    assert rate_brew(db, a_brew(db, HAKIM, status=status), 3).score == 3


def test_a_brew_that_never_started_has_no_cup_to_rate(db: Engine) -> None:
    brew_id = a_brew(db, HAKIM, started=False)
    with pytest.raises(BrewNotRateableError, match="never started"):
        rate_brew(db, brew_id, 3)
    assert get_rating(db, brew_id) is None


def test_a_running_brew_is_rated_once_it_has_ended(db: Engine) -> None:
    brew_id = a_brew(db, HAKIM, status=BrewStatus.STARTED)
    with pytest.raises(BrewNotRateableError, match="hasn't ended") as raised:
        rate_brew(db, brew_id, 3)
    assert raised.value.code is ErrorCode.BREW_NOT_RATEABLE


def test_the_guest_keeps_no_ratings(db: Engine) -> None:
    with pytest.raises(ProfileKeepsNothingError):
        rate_brew(db, a_brew(db, GUEST), 5)
    assert profile_ratings(db, GUEST) == {}


def test_an_unknown_brew_is_not_found(db: Engine) -> None:
    with pytest.raises(BrewNotFoundError):
        rate_brew(db, 999_999, 3)


@pytest.mark.parametrize("score", [0, 6, -1, 3.5, True])
def test_a_score_is_a_whole_number_from_1_to_5(db: Engine, score: int) -> None:
    with pytest.raises(RatingOutOfRangeError) as raised:
        rate_brew(db, a_brew(db, HAKIM), score)
    assert raised.value.code is ErrorCode.RATING_OUT_OF_RANGE


def test_each_profile_sees_the_mean_of_its_own_cups_only(db: Engine) -> None:
    for score in (5, 4, 4):
        rate_brew(db, a_brew(db, HAKIM, "c"), score)
    rate_brew(db, a_brew(db, HAKIM, "b"), 2)
    rate_brew(db, a_brew(db, BROTHER, "b"), 5)
    assert profile_ratings(db, HAKIM) == {"c": 4.3, "b": 2.0}
    assert profile_ratings(db, BROTHER) == {"b": 5.0}


# --- The rating sort (#46) now uses them -----------------------------------------


def test_the_rating_sort_puts_each_profiles_own_best_cups_first(hub: Hub, db: Engine) -> None:
    rate_brew(db, a_brew(db, HAKIM, "c"), 5)
    rate_brew(db, a_brew(db, HAKIM, "a"), 2)
    rate_brew(db, a_brew(db, HAKIM, "a"), 3)
    rate_brew(db, a_brew(db, BROTHER, "d"), 5)
    rate_brew(db, a_brew(db, BROTHER, "a"), 1)

    hakims = hub.profile_recipes(HAKIM, RecipeSort.RATING)
    assert [local.name for local in hakims.recipes] == ["Chelbesa", "Ardi", "Bensa", "Duromina"]
    assert (hakims.stats["c"].rating, hakims.stats["a"].rating) == (5.0, 2.5)
    assert hakims.sort_note is None
    assert names(hub, BROTHER, RecipeSort.RATING) == ["Duromina", "Ardi", "Bensa", "Chelbesa"]
    # The stage 1 list is Hakim's, and sorts by his ratings too.
    assert [local.name for local in hub.recipes(RecipeSort.RATING).recipes][:2] == [
        "Chelbesa",
        "Ardi",
    ]


def test_a_profile_with_no_ratings_still_says_so(hub: Hub, db: Engine) -> None:
    rate_brew(db, a_brew(db, HAKIM, "c"), 5)
    assert hub.profile_recipes(BROTHER, RecipeSort.RATING).sort_note == NO_RATINGS_NOTE


# --- The hub: one log entry, for the brew's owner ---------------------------------


def test_a_rating_writes_one_log_entry_for_the_brews_owner(hub: Hub, db: Engine) -> None:
    brew_id = a_brew(db, BROTHER, "b")
    hub.rate_brew(brew_id, 4, source=PI)
    entry = list_activity(db, limit=1)[0]
    assert (entry.action, entry.profile, entry.outcome) == (
        ActivityAction.CUP_RATED,
        BROTHER,
        DONE,
    )
    assert (entry.recipe_id, entry.brew_id, entry.detail, entry.source) == (
        "b",
        brew_id,
        "score 4",
        PI,
    )


def test_a_refused_rating_is_logged_with_its_code(hub: Hub, db: Engine) -> None:
    brew_id = a_brew(db, HAKIM, started=False)
    with pytest.raises(BrewNotRateableError):
        hub.rate_brew(brew_id, 4, source=PI)
    assert list_activity(db, limit=1)[0].outcome == ErrorCode.BREW_NOT_RATEABLE


def test_rating_a_brew_not_in_history_writes_nothing(hub: Hub, db: Engine) -> None:
    before = len(list_activity(db, limit=500))
    with pytest.raises(BrewNotFoundError):
        hub.rate_brew(999_999, 4, source=PI)
    assert len(list_activity(db, limit=500)) == before


def test_a_phone_rates_only_its_own_profiles_cups(hub: Hub, db: Engine) -> None:
    made = hub.make_phone_code(HAKIM, source=PI)
    secret = hub.sign_in_phone(made.code, source=IPHONE).secret
    mine, theirs = a_brew(db, HAKIM, "a"), a_brew(db, BROTHER, "a")

    assert hub.rate_brew_from_phone(secret, mine, 5, source=IPHONE).profile == HAKIM
    with pytest.raises(NotYourBrewError):
        hub.rate_brew_from_phone(secret, theirs, 1, source=IPHONE)
    assert get_rating(db, theirs) is None
    refused = list_activity(db, limit=1)[0]
    assert (refused.profile, refused.outcome) == (HAKIM, ErrorCode.NOT_YOUR_BREW)
    with pytest.raises(PhoneNotSignedInError):
        hub.rate_brew_from_phone(None, mine, 1, source=IPHONE)


# --- Through the API, on the simulated machine ("How to test") -------------------


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    return seeded_hub(engine)


@pytest.fixture
def pi(seeded: SeededHub) -> Iterator[TestClient]:
    app = create_app(seeded.hub, run_background=False)
    with TestClient(app, headers=FROM_PI) as client:
        yield client


@pytest.fixture
def phone(seeded: SeededHub) -> Iterator[TestClient]:
    made = seeded.hub.make_phone_code(HAKIM, source=PI)
    secret = seeded.hub.sign_in_phone(made.code, source=IPHONE).secret
    seeded.hub.set_usual(HAKIM, "r-1", source=PI)
    app = create_app(seeded.hub, run_background=False)
    with TestClient(app, client=TAILNET_PHONE, headers=FROM_IPHONE) as client:
        client.cookies.set(PHONE_COOKIE, secret)
        yield client


def brew_to_the_end(client: TestClient, path: str, key: str, body: Mapping[str, object]) -> int:
    """Ask for a brew, then read its request until the brew has finished. Its brew id."""
    started = client.post(path, json=dict(body), headers={"Idempotency-Key": key})
    assert started.status_code == 202, started.text
    request_id = started.json()["request_id"]
    for _ in range(500):
        read = client.get(f"{API_PREFIX}/queue/{request_id}").json()
        if read["status"] == "done" and read["brew"]["status"] == "finished":
            return int(read["brew"]["id"])
        time.sleep(0.01)
    pytest.fail("the brew didn't finish")


def wait_until_idle(client: TestClient) -> None:
    for _ in range(500):
        if not client.get(f"{API_PREFIX}/queue").json()["busy"]:
            return
        time.sleep(0.01)
    pytest.fail("the queue didn't empty")


def test_on_the_pi_rate_one_cup_skip_the_next_and_sort_by_rating(pi: TestClient) -> None:
    body = {"recipe_id": "r-1", "ready": READY_BODY}
    first = brew_to_the_end(pi, f"{API_PREFIX}/brews", "rate-me", body)
    rated = pi.put(f"{API_PREFIX}/brews/{first}/rating", json={"score": 4})
    assert rated.status_code == 200, rated.text
    assert rated.json() | {"rated_at": None} == {
        "brew_id": first,
        "profile": HAKIM,
        "recipe_id": "r-1",
        "score": 4,
        "rated_at": None,
    }

    # Skipping is no call at all, and the next brew starts as if nothing were owed.
    wait_until_idle(pi)
    second = brew_to_the_end(pi, f"{API_PREFIX}/brews", "skip-me", body)
    wait_until_idle(pi)
    third = brew_to_the_end(pi, f"{API_PREFIX}/brews", "after-a-skip", body)
    assert len({first, second, third}) == 3

    listed = pi.get(f"{API_PREFIX}/recipes", params={"sort": "rating"}).json()
    assert listed["sort_note"] is None
    assert [(r["id"], r["rating"]) for r in listed["recipes"]] == [("r-1", 4.0), ("r-2", None)]


def test_on_the_iphone_rate_the_usual_and_never_someone_elses(
    phone: TestClient, seeded: SeededHub
) -> None:
    mine = brew_to_the_end(
        phone, f"{API_PREFIX}/phone/usual/brews", "phone-cup", {"ready": READY_BODY}
    )
    rated = phone.put(f"{API_PREFIX}/phone/brews/{mine}/rating", json={"score": 5})
    assert rated.status_code == 200, rated.text
    assert (rated.json()["profile"], rated.json()["score"]) == (HAKIM, 5)

    engine = seeded.hub._engine
    theirs = a_brew(engine, BROTHER, "r-1")
    refused = phone.put(f"{API_PREFIX}/phone/brews/{theirs}/rating", json={"score": 1})
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "not_your_brew"

    listed = phone.get(f"{API_PREFIX}/profiles/{HAKIM}/recipes", params={"sort": "rating"})
    assert listed.json()["recipes"][0]["rating"] == 5.0
    assert profile_ratings(engine, BROTHER) == {}


def test_a_score_out_of_range_is_an_invalid_request(pi: TestClient, seeded: SeededHub) -> None:
    brew_id = a_brew(seeded.hub._engine, HAKIM, "r-1")
    for score in (0, 6, 2.5, "four"):
        answer = pi.put(f"{API_PREFIX}/brews/{brew_id}/rating", json={"score": score})
        assert answer.status_code == 422
        assert answer.json()["error"]["code"] == "invalid_request"
    assert get_rating(seeded.hub._engine, brew_id) is None


def test_a_rating_needs_the_surface_header(seeded: SeededHub) -> None:
    brew_id = a_brew(seeded.hub._engine, HAKIM, "r-1")
    with TestClient(create_app(seeded.hub, run_background=False)) as bare:
        answer = bare.put(f"{API_PREFIX}/brews/{brew_id}/rating", json={"score": 3})
    assert answer.status_code == 422
    assert get_rating(seeded.hub._engine, brew_id) is None
