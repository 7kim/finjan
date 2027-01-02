"""Guest mode on the Pi (#38, FR-06, Q-03): a short menu Hakim picks, with no history shown.

The hub side, through core and the API on the simulated xBloom Studio: Hakim
puts some of his own recipes on the guest menu from the Pi; a guest brews one
of them after the ready check; the brew goes to the activity log and counts in
nobody's history. The screen itself is in ``tests/screen/screen.test.mjs``.
All values are fake, and nothing reaches xBloom or a machine.
"""

import asyncio
from collections.abc import Iterator

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import Engine, inspect

from finjan.api.app import API_PREFIX, PHONE_COOKIE, create_app
from finjan.api.models import RecipeSummary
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
from finjan.core.errors import (
    ErrorCode,
    GuestMenuFullError,
    NameTapOnlyOnThePiError,
    NotOnGuestMenuError,
    OwnerOnlyError,
)
from finjan.core.guest import GUEST_MENU_SIZE, brewing_profile_for, guest_menu
from finjan.core.profiles import BROTHER, GUEST, HAKIM
from finjan.core.recipes.sort import RecipeSort
from finjan.core.storage import current_revision, migrate
from finjan.core.storage.database import alembic_config
from finjan.core.sync import LocalRecipeNotFoundError, RecipeNotBrewableError
from tests.fake_hub import FROM_PI, PI, READY, READY_BODY, SeededHub, seeded_hub
from tests.test_profiles import keep_copy

FROM_IPHONE = {"Finjan-Surface": "iphone"}
THE_PI = ("127.0.0.1", 50000)
OVER_TAILNET = ("100.101.102.103", 50000)
MENU = f"{API_PREFIX}/guest/menu"
GUEST_BREWS = f"{API_PREFIX}/profiles/guest/brews"
OVERRIDE_BODY = {"said_by": "person", "override": True}
MCP = ActivitySource(surface=Surface.MCP, ai=AiName.CLAUDE)
IPHONE = ActivitySource(surface=Surface.IPHONE)


def menu_item(recipe_id: str, profile: str = HAKIM) -> str:
    return f"{API_PREFIX}/profiles/{profile}/guest-menu/{recipe_id}"


def key(value: str) -> dict[str, str]:
    return {"Idempotency-Key": value}


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    """Hakim has his synced r-1 (brewable) and r-2 (not); the brother has one of his own."""
    seeded = seeded_hub(engine)
    keep_copy(engine, BROTHER, "b-1")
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


def on_menu(client: TestClient) -> list[str]:
    return [recipe["id"] for recipe in client.get(MENU).json()["recipes"]]


# --- Hakim picks the guest menu, in settings on the Pi ---------------------------


def test_the_guest_menu_starts_empty(client: TestClient) -> None:
    assert client.get(MENU).json() == {"recipes": [], "most": GUEST_MENU_SIZE}


def test_hakim_puts_his_recipes_on_the_guest_menu_in_order(
    seeded: SeededHub, client: TestClient, engine: Engine
) -> None:
    keep_copy(engine, HAKIM, "r-3")
    assert client.put(menu_item("r-3")).status_code == 200
    answer = client.put(menu_item("r-1"))
    assert answer.status_code == 200
    assert [recipe["id"] for recipe in answer.json()["recipes"]] == ["r-3", "r-1"]
    # Twice is harmless, and keeps its place.
    assert client.put(menu_item("r-3")).status_code == 200
    assert on_menu(client) == ["r-3", "r-1"]
    first = client.get(MENU).json()["recipes"][1]
    assert (first["name"], first["brewable"]) == ("House omni", True)

    log = [(e.action, e.profile, e.recipe_id, e.source, e.outcome) for e in entries(engine)]
    assert log == [
        (ActivityAction.GUEST_MENU_ADDED, HAKIM, "r-3", PI, DONE),
        (ActivityAction.GUEST_MENU_ADDED, HAKIM, "r-1", PI, DONE),
        (ActivityAction.GUEST_MENU_ADDED, HAKIM, "r-3", PI, DONE),
    ]


def test_hakim_takes_a_recipe_off_the_guest_menu(client: TestClient, engine: Engine) -> None:
    client.put(menu_item("r-1"))
    answer = client.delete(menu_item("r-1"))
    assert (answer.status_code, answer.json()["recipes"]) == (200, [])
    # Taking off one that isn't on it is harmless.
    assert client.delete(menu_item("r-1")).status_code == 200
    assert [e.action for e in entries(engine)][-1] is ActivityAction.GUEST_MENU_REMOVED


def test_only_a_brewable_recipe_of_hakims_own_goes_on_the_menu(
    client: TestClient, engine: Engine
) -> None:
    refused = client.put(menu_item("r-2"))
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "recipe_not_brewable")
    # The brother's recipe isn't one of Hakim's.
    unknown = client.put(menu_item("b-1"))
    assert (unknown.status_code, unknown.json()["error"]["code"]) == (404, "recipe_not_found")
    assert on_menu(client) == []


def test_only_hakim_picks_the_guest_menu(client: TestClient, engine: Engine) -> None:
    for profile in (BROTHER, GUEST):
        answer = client.put(menu_item("r-1", profile))
        assert (answer.status_code, answer.json()["error"]["code"]) == (403, "owner_only")
        answer = client.delete(menu_item("r-1", profile))
        assert (answer.status_code, answer.json()["error"]["code"]) == (403, "owner_only")
    assert on_menu(client) == []
    # Each refusal is in the log, for the profile that tried.
    assert {(e.profile, e.outcome) for e in entries(engine)} == {
        (BROTHER, ErrorCode.OWNER_ONLY),
        (GUEST, ErrorCode.OWNER_ONLY),
    }


def test_the_guest_menu_is_a_short_menu(seeded: SeededHub, engine: Engine) -> None:
    for number in range(GUEST_MENU_SIZE + 1):
        keep_copy(engine, HAKIM, f"g-{number}")
    for number in range(GUEST_MENU_SIZE):
        seeded.hub.add_to_guest_menu(HAKIM, f"g-{number}", source=PI)
    with pytest.raises(GuestMenuFullError):
        seeded.hub.add_to_guest_menu(HAKIM, f"g-{GUEST_MENU_SIZE}", source=PI)
    assert len(guest_menu(engine)) == GUEST_MENU_SIZE
    # One already on it is still harmless when the menu is full.
    seeded.hub.add_to_guest_menu(HAKIM, "g-0", source=PI)


@pytest.mark.parametrize("source", [MCP, IPHONE], ids=["mcp", "iphone"])
def test_the_guest_menu_is_picked_only_on_the_pi(
    seeded: SeededHub, engine: Engine, source: ActivitySource
) -> None:
    with pytest.raises(NameTapOnlyOnThePiError):
        seeded.hub.add_to_guest_menu(HAKIM, "r-1", source=source)
    with pytest.raises(NameTapOnlyOnThePiError):
        seeded.hub.remove_from_guest_menu(HAKIM, "r-1", source=source)
    assert guest_menu(engine) == []
    assert entries(engine) == []


def test_a_phone_cant_change_the_guest_menu(phone: TestClient) -> None:
    for answer in (phone.put(menu_item("r-1")), phone.delete(menu_item("r-1"))):
        assert (answer.status_code, answer.json()["error"]["code"]) == (403, "pi_only")


def test_only_the_owners_phone_changes_the_guest_menu(
    phone: TestClient, seeded: SeededHub, engine: Engine
) -> None:
    item = f"{API_PREFIX}/phone/guest-menu/r-1"
    for who, status in (("brother", 403), ("hakim", 200)):
        code = seeded.hub.make_phone_code(who, source=PI)
        phone.cookies.set(PHONE_COOKIE, seeded.hub.sign_in_phone(code.code, source=IPHONE).secret)
        answer = phone.put(item, headers=FROM_IPHONE)
        assert answer.status_code == status
        assert on_menu(phone) == (["r-1"] if status == 200 else [])
    newest = entries(engine)[-1]
    assert (newest.action, newest.profile) == (ActivityAction.GUEST_MENU_ADDED, HAKIM)
    assert newest.source == IPHONE
    assert phone.delete(item, headers=FROM_IPHONE).json()["recipes"] == []


def test_a_recipe_hakim_lost_drops_off_the_menu(seeded: SeededHub, engine: Engine) -> None:
    seeded.hub.add_to_guest_menu(HAKIM, "r-1", source=PI)
    with pytest.raises(OwnerOnlyError):
        seeded.hub.add_to_guest_menu(BROTHER, "b-1", source=PI)
    with pytest.raises(RecipeNotBrewableError):
        seeded.hub.add_to_guest_menu(HAKIM, "r-2", source=PI)
    with pytest.raises(LocalRecipeNotFoundError):
        seeded.hub.add_to_guest_menu(HAKIM, "gone", source=PI)
    assert [recipe.account_recipe_id for recipe in seeded.hub.guest_menu()] == ["r-1"]


# --- A guest brews from the menu --------------------------------------------------


def test_a_guest_brew_passes_the_ready_check_and_goes_to_the_log(
    client: TestClient, engine: Engine
) -> None:
    client.put(menu_item("r-1"))
    answer = client.post(
        GUEST_BREWS, json={"recipe_id": "r-1", "ready": READY_BODY}, headers=key("g")
    )
    assert answer.status_code == 202, answer.text
    assert (answer.json()["profile"], answer.json()["recipe_id"]) == (GUEST, "r-1")
    assert answer.json()["brew"]["status"] in ("started", "finished")
    wait_until_idle(client)

    (brew,) = list_brews(engine)
    assert (brew.profile, brew.account_recipe_id, brew.recipe_name) == (GUEST, "r-1", "House omni")
    entry = entries(engine)[-1]
    assert (entry.action, entry.profile, entry.recipe_id, entry.source, entry.outcome) == (
        ActivityAction.BREW_REQUESTED,
        GUEST,
        "r-1",
        PI,
        DONE,
    )
    assert entry.brew_id == brew.id
    guests = client.get(f"{API_PREFIX}/activity", params={"profile": GUEST}).json()["entries"]
    assert [e["action"] for e in guests] == ["brew_requested"]


def test_a_guest_brew_counts_in_nobodys_history(
    seeded: SeededHub, client: TestClient, engine: Engine
) -> None:
    client.put(menu_item("r-1"))
    client.post(GUEST_BREWS, json={"recipe_id": "r-1", "ready": READY_BODY}, headers=key("g"))
    wait_until_idle(client)

    assert client.get(f"{API_PREFIX}/profiles/hakim/brews").json()["brews"] == []
    assert client.get(f"{API_PREFIX}/profiles/brother/brews").json()["brews"] == []
    nothing = client.get(f"{API_PREFIX}/profiles/guest/brews")
    assert (nothing.status_code, nothing.json()["error"]["code"]) == (409, "profile_keeps_nothing")
    # Hakim's own "most used" and "recent" sorts don't count the guest's cups.
    stats = seeded.hub.profile_recipes(HAKIM, RecipeSort.MOST_USED).stats
    assert stats.get("r-1") is None or stats["r-1"].brews == 0


def test_a_guest_brew_with_no_ready_check_doesnt_start(client: TestClient, engine: Engine) -> None:
    client.put(menu_item("r-1"))
    answer = client.post(GUEST_BREWS, json={"recipe_id": "r-1"}, headers=key("unchecked"))
    assert (answer.status_code, answer.json()["error"]["code"]) == (409, "not_ready")
    (brew,) = list_brews(engine)
    assert (brew.profile, brew.started_at) == (GUEST, None)


def test_a_guest_can_say_its_ready_for_one_brew(client: TestClient, engine: Engine) -> None:
    client.put(menu_item("r-1"))
    answer = client.post(
        GUEST_BREWS, json={"recipe_id": "r-1", "ready": OVERRIDE_BODY}, headers=key("o")
    )
    assert answer.status_code == 202, answer.text
    wait_until_idle(client)
    entry = entries(engine)[-1]
    assert (entry.profile, entry.outcome) == (GUEST, DONE)
    assert entry.detail is not None


def test_a_guest_brews_only_from_the_menu(client: TestClient, engine: Engine) -> None:
    # r-1 is Hakim's, but not on the menu yet.
    answer = client.post(
        GUEST_BREWS, json={"recipe_id": "r-1", "ready": READY_BODY}, headers=key("a")
    )
    assert (answer.status_code, answer.json()["error"]["code"]) == (404, "not_on_guest_menu")
    # The brother's recipe is never on it.
    answer = client.post(
        GUEST_BREWS, json={"recipe_id": "b-1", "ready": READY_BODY}, headers=key("b")
    )
    assert (answer.status_code, answer.json()["error"]["code"]) == (404, "not_on_guest_menu")
    assert list_brews(engine) == []
    assert [e.action for e in entries(engine)] == []


@pytest.mark.parametrize("source", [MCP, IPHONE], ids=["mcp", "iphone"])
def test_only_the_pi_brews_for_the_guest(
    seeded: SeededHub, engine: Engine, source: ActivitySource
) -> None:
    seeded.hub.add_to_guest_menu(HAKIM, "r-1", source=PI)
    with pytest.raises(NameTapOnlyOnThePiError):
        asyncio.run(seeded.hub.start_brew_at_the_pi(GUEST, "r-1", "k", source=source, ready=READY))
    assert list_brews(engine) == []


def test_a_recipe_taken_off_the_menu_while_queued_doesnt_brew_for_the_guest(
    seeded: SeededHub, engine: Engine
) -> None:
    seeded.hub.add_to_guest_menu(HAKIM, "r-1", source=PI)
    assert brewing_profile_for(engine, GUEST, "r-1") == HAKIM
    seeded.hub.remove_from_guest_menu(HAKIM, "r-1", source=PI)
    # The brew action looks for the guest's own copy, which never exists.
    assert brewing_profile_for(engine, GUEST, "r-1") == GUEST
    with pytest.raises(NotOnGuestMenuError):
        asyncio.run(seeded.hub.start_brew_at_the_pi(GUEST, "r-1", "k", source=PI, ready=READY))
    # A person's brew always brews their own copy.
    assert brewing_profile_for(engine, BROTHER, "r-1") == BROTHER


# --- Nothing personal shows ------------------------------------------------------


def test_the_guest_menu_shows_no_profile_history_or_setting(client: TestClient) -> None:
    client.put(menu_item("r-1"))
    body = client.get(MENU).json()
    assert set(body) == {"recipes", "most"}
    # Each recipe is a plain summary: none of a profile's own favourites, brews or ratings.
    (recipe,) = body["recipes"]
    assert set(recipe) == set(RecipeSummary.model_fields)
    assert not set(recipe) & {"profile", "favourite", "brews", "last_brewed_at", "rating"}


# --- The table and migration 0024 --------------------------------------------------


def test_migration_0024_adds_the_guest_menu_and_takes_it_away(engine: Engine) -> None:
    migrate(engine, "0027")
    assert "guest_menu" not in inspect(engine).get_table_names()
    migrate(engine, "0024")
    assert current_revision(engine) == "0024"
    columns = {column["name"] for column in inspect(engine).get_columns("guest_menu")}
    assert columns == {"id", "recipe_profile", "account_recipe_id", "added_at"}
    (foreign,) = inspect(engine).get_foreign_keys("guest_menu")
    assert (foreign["referred_table"], foreign["referred_columns"]) == ("profiles", ["id"])
    command.downgrade(alembic_config(engine), "0027")
    assert "guest_menu" not in inspect(engine).get_table_names()
