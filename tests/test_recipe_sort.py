"""Sorting recipes by favourite, rating, most recent or most used, per profile (#46, FR-15).

Two profiles, Hakim and his brother, each have the same three recipe ids in
their own synced lists, with their own favourites and brews. Each profile's
sort must use only its own. The guest's brews never count for anyone. Every
value is fake, and nothing reaches a machine.
"""

import time
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from finjan.api.app import API_PREFIX, create_app
from finjan.core.brewing import BrewStatus
from finjan.core.hub import Hub
from finjan.core.machine import NoMachineDriver
from finjan.core.profiles import BROTHER, GUEST, HAKIM, add_favourite
from finjan.core.recipes.sort import (
    NO_BREWS_NOTE,
    NO_FAVOURITES_NOTE,
    NO_RATINGS_NOTE,
    RecipeSort,
    RecipeStats,
    profile_recipe_stats,
    sort_recipes,
)
from finjan.core.storage import BrewRow, SyncedRecipeRow, migrate
from finjan.core.sync import SyncResult, SyncTrigger, list_local_recipes
from finjan.core.sync.local import recipe_to_json
from tests.fake_hub import FakeSync
from tests.test_brew import USUAL

NOW = datetime(2026, 12, 27, 7, 0, tzinfo=UTC)
NAMES = {"a": "Ardi", "b": "Bensa", "c": "Chelbesa", "d": "Duromina"}
"""Each profile's copies have the same ids and names, so only the profile's own data
can tell their orders apart."""


def keep_copies(engine: Engine, profile: str) -> None:
    with Session(engine) as session:
        for recipe_id, name in NAMES.items():
            session.add(
                SyncedRecipeRow(
                    profile=profile,
                    account_recipe_id=recipe_id,
                    name=name,
                    recipe=recipe_to_json(replace(USUAL, name=name)),
                    brewable=True,
                    not_brewable_reason=None,
                    in_account=True,
                    first_synced_at=NOW,
                    last_seen_at=NOW,
                    changed_at=NOW,
                )
            )
        session.commit()


def brew(  # noqa: PLR0913 - each is one fact about the brew
    engine: Engine,
    profile: str,
    recipe_id: str,
    hours_ago: float,
    *,
    started: bool = True,
    status: BrewStatus = BrewStatus.FINISHED,
) -> None:
    """One brew in history. ``started=False`` is a brew that failed before the machine."""
    asked = NOW - timedelta(hours=hours_ago)
    with Session(engine) as session:
        session.add(
            BrewRow(
                profile=profile,
                account_recipe_id=recipe_id,
                recipe_name=NAMES[recipe_id],
                status=status.value if started else BrewStatus.FAILED.value,
                requested_at=asked,
                started_at=asked + timedelta(seconds=5) if started else None,
                ended_at=asked + timedelta(minutes=4),
            )
        )
        session.commit()


@pytest.fixture
def db(engine: Engine) -> Engine:
    """Hakim and his brother, each with their own copies, favourites and brews.

    Hakim: favourites Duromina then Bensa. Brews: Chelbesa 3 times (newest 5 hours
    ago), Ardi twice (newest 1 hour ago), Bensa once (2 hours ago).
    Brother: favourite Ardi. Brews: Duromina 4 times, Bensa once (newest of all).
    The guest brewed Ardi 9 times, which counts for nobody.
    """
    migrate(engine)
    keep_copies(engine, HAKIM)
    keep_copies(engine, BROTHER)
    add_favourite(engine, HAKIM, "d", clock=lambda: NOW)
    add_favourite(engine, HAKIM, "b", clock=lambda: NOW + timedelta(minutes=1))
    add_favourite(engine, BROTHER, "a", clock=lambda: NOW)
    for hours in (5, 6, 7):
        brew(engine, HAKIM, "c", hours)
    brew(engine, HAKIM, "a", 1, status=BrewStatus.STOPPED)
    brew(engine, HAKIM, "a", 9, status=BrewStatus.INTERRUPTED)
    brew(engine, HAKIM, "b", 2)
    # A failed brew that never reached the machine isn't a use, however recent.
    brew(engine, HAKIM, "d", 0.1, started=False)
    brew(engine, HAKIM, "d", 0.2, started=False)
    for hours in (10, 11, 12, 13):
        brew(engine, BROTHER, "d", hours)
    brew(engine, BROTHER, "b", 0.5)
    for hours in range(9):
        brew(engine, GUEST, "a", hours)
    return engine


@pytest.fixture
def hub(db: Engine) -> Hub:
    return Hub(db, FakeSync(SyncResult(HAKIM, SyncTrigger.ON_DEMAND, ok=True)), NoMachineDriver())


def names(hub: Hub, profile: str, sort: RecipeSort) -> list[str]:
    return [local.name for local in hub.profile_recipes(profile, sort).recipes]


# --- Each sort, for each profile ---------------------------------------------


def test_by_name_is_the_default_and_the_same_for_everyone(hub: Hub) -> None:
    assert [local.name for local in hub.profile_recipes(HAKIM).recipes] == list(NAMES.values())
    assert names(hub, BROTHER, RecipeSort.NAME) == list(NAMES.values())
    assert hub.profile_recipes(HAKIM).sort is RecipeSort.NAME


def test_favourites_come_first_each_from_its_own_profile(hub: Hub) -> None:
    assert names(hub, HAKIM, RecipeSort.FAVOURITE) == ["Bensa", "Duromina", "Ardi", "Chelbesa"]
    assert names(hub, BROTHER, RecipeSort.FAVOURITE) == ["Ardi", "Bensa", "Chelbesa", "Duromina"]


def test_most_recent_uses_each_profiles_own_brews(hub: Hub) -> None:
    # Hakim's failed Duromina brews never reached the machine, so they don't count.
    assert names(hub, HAKIM, RecipeSort.RECENT) == ["Ardi", "Bensa", "Chelbesa", "Duromina"]
    assert names(hub, BROTHER, RecipeSort.RECENT) == ["Bensa", "Duromina", "Ardi", "Chelbesa"]


def test_most_used_uses_each_profiles_own_brews(hub: Hub) -> None:
    # Chelbesa 3, Ardi 2 (a stopped and an interrupted brew both count), Bensa 1.
    assert names(hub, HAKIM, RecipeSort.MOST_USED) == ["Chelbesa", "Ardi", "Bensa", "Duromina"]
    assert names(hub, BROTHER, RecipeSort.MOST_USED) == ["Duromina", "Bensa", "Ardi", "Chelbesa"]


def test_the_guests_brews_move_nobodys_list(hub: Hub) -> None:
    # The guest brewed Ardi nine times; for the brother, Ardi is still never brewed.
    assert hub.profile_recipes(BROTHER, RecipeSort.MOST_USED).stats.get("a") == RecipeStats(
        favourite=True
    )
    assert hub.profile_recipes(HAKIM, RecipeSort.MOST_USED).stats["a"].brews == 2


def test_rating_sort_says_there_are_no_ratings_yet_and_keeps_name_order(hub: Hub) -> None:
    found = hub.profile_recipes(HAKIM, RecipeSort.RATING)
    assert [local.name for local in found.recipes] == list(NAMES.values())
    assert found.sort_note == NO_RATINGS_NOTE


def test_the_stage_1_list_is_hakims_and_sorts_by_his_data(hub: Hub) -> None:
    found = hub.recipes(RecipeSort.MOST_USED)
    assert [local.name for local in found.recipes] == ["Chelbesa", "Ardi", "Bensa", "Duromina"]
    assert found.stats["c"] == RecipeStats(
        favourite=False, brews=3, last_brewed_at=NOW - timedelta(hours=5, seconds=-5)
    )


# --- The plain sort, with ratings and empty lists ----------------------------


def test_rating_sort_puts_the_highest_first_once_ratings_exist(db: Engine) -> None:
    stats = profile_recipe_stats(db, HAKIM, (), ratings={"c": 4.5, "a": 3.0, "d": 4.5})
    found = sort_recipes(list_local_recipes(db, HAKIM), RecipeSort.RATING, stats)
    # A tie keeps name order; an unrated recipe goes last.
    assert [local.name for local in found.recipes] == ["Chelbesa", "Duromina", "Ardi", "Bensa"]
    assert found.note is None


def test_a_profile_with_nothing_yet_gets_a_note_for_each_sort(engine: Engine) -> None:
    migrate(engine)
    keep_copies(engine, BROTHER)
    stats = profile_recipe_stats(engine, BROTHER, ())
    recipes = list_local_recipes(engine, BROTHER)
    notes = {sort: sort_recipes(recipes, sort, stats).note for sort in RecipeSort}
    assert notes == {
        RecipeSort.NAME: None,
        RecipeSort.FAVOURITE: NO_FAVOURITES_NOTE,
        RecipeSort.RATING: NO_RATINGS_NOTE,
        RecipeSort.RECENT: NO_BREWS_NOTE,
        RecipeSort.MOST_USED: NO_BREWS_NOTE,
    }
    for sort in RecipeSort:
        assert [r.name for r in sort_recipes(recipes, sort, stats).recipes] == list(NAMES.values())


def test_an_empty_list_has_no_note(engine: Engine) -> None:
    migrate(engine)
    for sort in RecipeSort:
        assert sort_recipes([], sort, {}).note is None


def test_most_used_ties_go_to_the_one_brewed_last(engine: Engine) -> None:
    migrate(engine)
    keep_copies(engine, HAKIM)
    brew(engine, HAKIM, "a", 8)
    brew(engine, HAKIM, "d", 2)
    found = sort_recipes(
        list_local_recipes(engine, HAKIM),
        RecipeSort.MOST_USED,
        profile_recipe_stats(engine, HAKIM, ()),
    )
    assert [local.name for local in found.recipes] == ["Duromina", "Ardi", "Bensa", "Chelbesa"]


# --- Through the API -----------------------------------------------------------


@pytest.fixture
def client(hub: Hub) -> Iterator[TestClient]:
    with TestClient(create_app(hub, run_background=False)) as client:
        yield client


def test_the_api_sorts_each_profiles_list_and_says_why(client: TestClient) -> None:
    hakims = client.get(f"{API_PREFIX}/profiles/hakim/recipes", params={"sort": "most_used"})
    brothers = client.get(f"{API_PREFIX}/profiles/brother/recipes", params={"sort": "most_used"})
    assert hakims.status_code == brothers.status_code == 200
    assert [r["name"] for r in hakims.json()["recipes"]] == [
        "Chelbesa",
        "Ardi",
        "Bensa",
        "Duromina",
    ]
    assert [r["brews"] for r in brothers.json()["recipes"]] == [4, 1, 0, 0]
    assert brothers.json()["sort"] == "most_used"
    first = hakims.json()["recipes"][0]
    assert (first["favourite"], first["last_brewed_at"], first["rating"]) == (
        False,
        "2026-12-27T02:00:05Z",
        None,
    )


def test_the_days_change_at_midnight_in_the_pis_time_zone(
    db: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 20:30 UTC on the 27th is already half past midnight on the 28th in Dubai (#253).
    hub = Hub(
        db,
        FakeSync(SyncResult(HAKIM, SyncTrigger.ON_DEMAND, ok=True)),
        NoMachineDriver(),
        clock=lambda: datetime(2026, 12, 27, 20, 30, tzinfo=UTC),
    )
    monkeypatch.setenv("TZ", "Asia/Dubai")
    time.tzset()
    try:
        with TestClient(create_app(hub, run_background=False)) as client:
            listed = client.get(f"{API_PREFIX}/recipes", params={"sort": "recent"}).json()
    finally:
        monkeypatch.undo()
        time.tzset()
    assert listed["today"] == "2026-12-28"
    days = {r["name"]: r["last_brewed_on"] for r in listed["recipes"]}
    assert days["Chelbesa"] == "2026-12-27"
    assert days["Duromina"] is None


def test_the_api_marks_each_profiles_own_favourites(client: TestClient) -> None:
    listed = client.get(f"{API_PREFIX}/recipes", params={"sort": "favourite"}).json()
    assert [(r["name"], r["favourite"]) for r in listed["recipes"]] == [
        ("Bensa", True),
        ("Duromina", True),
        ("Ardi", False),
        ("Chelbesa", False),
    ]
    assert listed["sort_note"] is None


def test_the_api_rating_sort_says_there_are_no_ratings(client: TestClient) -> None:
    listed = client.get(f"{API_PREFIX}/profiles/brother/recipes", params={"sort": "rating"})
    assert listed.json()["sort_note"] == NO_RATINGS_NOTE


def test_the_api_refuses_an_order_it_doesnt_know(client: TestClient) -> None:
    answer = client.get(f"{API_PREFIX}/recipes", params={"sort": "newest"})
    assert answer.status_code == 422
    assert answer.json()["error"]["code"] == "invalid_request"


def test_the_guest_keeps_no_list_to_sort(client: TestClient) -> None:
    answer = client.get(f"{API_PREFIX}/profiles/guest/recipes", params={"sort": "recent"})
    assert answer.status_code == 409
    assert answer.json()["error"]["code"] == "profile_keeps_nothing"
