"""Recipes made in Finjan are written to the maker's own xBloom account (#44, FR-13).

A recipe made or changed in Finjan goes to the xBloom account of the profile
that made it at that profile's next sync, which a save starts at once, and the
same run brings it back as a synced copy on that profile's brew list. A write
that fails leaves the recipe in Finjan, is logged, is kept on the recipe and is
tried again at the next sync. Every login and answer is fake: the accounts are
fakes, or the real driver talking to canned answers. Nothing reaches xBloom.
"""

import asyncio
import json
import logging
from collections.abc import Callable, Iterator, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import xbloom.client as xbloom_client
import xbloom.cloud as xbloom_cloud
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import Engine, inspect
from sqlalchemy.orm import Session

from finjan.api.app import API_PREFIX, create_app
from finjan.core.activity import ActivitySource, Surface
from finjan.core.hub import Hub
from finjan.core.machine import NoMachineDriver
from finjan.core.made_recipes import (
    XBloomState,
    change_recipe,
    get_made_recipe,
    list_made_recipes,
    make_recipe,
    restore_version,
)
from finjan.core.profiles import BROTHER, HAKIM, ProfileSyncs, set_xbloom_login
from finjan.core.recipes import (
    Bypass,
    DripperType,
    Pour,
    PourPattern,
    Recipe,
    RecipeSource,
    SpecialTemperature,
    check_before_save,
)
from finjan.core.secrets import (
    Secret,
    Secrets,
    XBloomLogin,
    install_log_redaction,
    uninstall_log_redaction,
)
from finjan.core.storage import MadeRecipeRow, current_revision, migrate
from finjan.core.storage.database import alembic_config
from finjan.core.sync import SyncTrigger, last_sync_run, list_local_recipes
from finjan.core.sync.convert import account_recipe_from, recipe_from_account
from finjan.driver.account import (
    AccountRecipe,
    AccountSignInError,
    AccountUnavailableError,
    RecipeToWrite,
    WriteOutcome,
)
from finjan.driver.xbloom_account import account_recipe, cloud_recipe
from tests.fake_hub import FAKE_INFO
from tests.fake_xbloom_http import (
    FAKE_EMAIL,
    FAKE_PASSWORD,
    FakeXBloomHttp,
    canned_answers,
    fake_account,
)

HAKIM_EMAIL = "hakim@example.invalid"
HAKIM_PASSWORD = "fake-xbloom-pass-0001"
BROTHER_EMAIL = "brother@example.invalid"
BROTHER_PASSWORD = "fake-xbloom-pass-0002"
BOTH = Secrets(
    xbloom={
        "hakim": XBloomLogin(HAKIM_EMAIL, Secret(HAKIM_PASSWORD)),
        "brother": XBloomLogin(BROTHER_EMAIL, Secret(BROTHER_PASSWORD)),
    }
)
T0 = datetime(2026, 12, 27, 7, 0, tzinfo=UTC)
FROM_IPHONE = {"Finjan-Surface": "iphone"}
IPHONE = ActivitySource(Surface.IPHONE)

RECIPE = Recipe(
    name="Finjan omni",
    dripper=DripperType.OMNI,
    dose_g=15.0,
    ratio=16.0,
    grind=60,
    grinder_speed_rpm=100,
    pours=(
        Pour(
            water_ml=40.0,
            temperature=93,
            pattern=PourPattern.SPIRAL,
            flow_ml_s=3.0,
            pause_s=30,
            agitate_after=True,
        ),
        Pour(
            water_ml=200.0,
            temperature=SpecialTemperature.BOILING,
            pattern=PourPattern.RING,
            flow_ml_s=3.2,
        ),
    ),
)
OTHER = replace(RECIPE, name="Second one", dose_g=16.0, ratio=15.0)


class FakeAccounts:
    """Each fake login has its own recipes, which writes add to or change. Never reaches xBloom."""

    def __init__(self) -> None:
        self.recipes: dict[str, dict[str, AccountRecipe]] = {HAKIM_EMAIL: {}, BROTHER_EMAIL: {}}
        self.passwords = {HAKIM_EMAIL: HAKIM_PASSWORD, BROTHER_EMAIL: BROTHER_PASSWORD}
        self.fetch_error: Exception | None = None
        self.write_error: Exception | None = None
        """Raised by the next writes, as a refused sign-in or xBloom being down."""
        self.refuse: set[str] = set()
        """Names of recipes xBloom won't take."""
        self.during_write: Callable[[], None] | None = None
        self.writes: list[tuple[str, str | None, str]] = []
        """(email, the id it changed or None for a new one, the recipe's name)."""
        self._next = 100

    async def fetch_recipes(self, email: str, password: str) -> list[AccountRecipe]:
        assert self.passwords[email] == password
        if self.fetch_error is not None:
            raise self.fetch_error
        return list(self.recipes[email].values())

    async def write_recipes(
        self, email: str, password: str, writes: Sequence[RecipeToWrite]
    ) -> list[WriteOutcome]:
        assert self.passwords[email] == password
        if self.write_error is not None:
            raise self.write_error
        if self.during_write is not None:
            self.during_write()
        outcomes = []
        for write in writes:
            self.writes.append((email, write.account_id, write.recipe.name))
            if write.recipe.name in self.refuse:
                outcomes.append(WriteOutcome(write.key, write.account_id, "xBloom said no."))
                continue
            account_id = write.account_id
            if account_id is None:
                self._next += 1
                account_id = str(self._next)
            elif account_id not in self.recipes[email]:
                outcomes.append(WriteOutcome(write.key, account_id, "No such recipe."))
                continue
            self.recipes[email][account_id] = replace(write.recipe, account_id=account_id)
            outcomes.append(WriteOutcome(write.key, account_id))
        return outcomes


@pytest.fixture
def db(engine: Engine) -> Engine:
    migrate(engine)
    return engine


@pytest.fixture
def accounts() -> FakeAccounts:
    return FakeAccounts()


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now

    def tick(self) -> datetime:
        self.now += timedelta(minutes=1)
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


def syncs(db: Engine, accounts: FakeAccounts, clock: Clock, *, writer: bool = True) -> ProfileSyncs:
    return ProfileSyncs(db, BOTH, accounts, writer=accounts if writer else None, now=clock)


def saved(recipe: Recipe = RECIPE) -> Any:  # noqa: ANN401 - a CheckedRecipe
    return check_before_save(recipe, RecipeSource.BUTTON)


def make(db: Engine, clock: Clock, profile: str = HAKIM, recipe: Recipe = RECIPE) -> int:
    clock.tick()
    return make_recipe(db, profile, saved(recipe), source=IPHONE, clock=clock).id


def sync(db: Engine, accounts: FakeAccounts, clock: Clock, profile: str = HAKIM) -> Any:  # noqa: ANN401
    clock.tick()
    return asyncio.run(syncs(db, accounts, clock).sync_now(profile))


# --- Written to the maker's account, and back on the brew list ---------------------


def test_a_new_recipe_is_written_to_the_makers_account_and_comes_back_brewable(
    db: Engine, accounts: FakeAccounts, clock: Clock
) -> None:
    recipe_id = make(db, clock)
    assert get_made_recipe(db, HAKIM, recipe_id).xbloom.state is XBloomState.WAITING

    result = sync(db, accounts, clock)

    assert (result.ok, result.written, result.write_failed) == (True, 1, 0)
    assert accounts.writes == [(HAKIM_EMAIL, None, "Finjan omni")]
    (in_account,) = accounts.recipes[HAKIM_EMAIL].values()
    assert recipe_from_account(in_account) == RECIPE
    made = get_made_recipe(db, HAKIM, recipe_id)
    assert made.xbloom.state is XBloomState.WRITTEN
    assert made.xbloom.account_recipe_id == in_account.account_id
    assert made.xbloom.written_at is not None
    assert made.recipe == RECIPE  # Finjan's own copy is untouched
    # The same run read it back, so it is on the brew list now.
    (local,) = list_local_recipes(db, HAKIM)
    assert (local.account_recipe_id, local.brewable, local.recipe) == (
        in_account.account_id,
        True,
        RECIPE,
    )
    run = last_sync_run(db, HAKIM)
    assert run is not None
    assert run.ok


def test_the_ice_xbloom_has_no_place_for_comes_back_with_the_recipe(
    db: Engine, accounts: FakeAccounts, clock: Clock
) -> None:
    iced = replace(RECIPE, ice_g=96.0)
    recipe_id = make_recipe(db, HAKIM, saved(iced), source=IPHONE, clock=clock).id
    sync(db, accounts, clock)
    (local,) = list_local_recipes(db, HAKIM)
    assert local.recipe == iced
    assert sync(db, accounts, clock).unchanged == 1
    change_recipe(db, HAKIM, recipe_id, saved(RECIPE), source=IPHONE, clock=clock)
    sync(db, accounts, clock)
    assert list_local_recipes(db, HAKIM)[0].recipe == RECIPE


def test_a_change_is_written_over_the_same_recipe_in_the_account(
    db: Engine, accounts: FakeAccounts, clock: Clock
) -> None:
    recipe_id = make(db, clock)
    sync(db, accounts, clock)
    account_id = get_made_recipe(db, HAKIM, recipe_id).xbloom.account_recipe_id

    clock.tick()
    change_recipe(db, HAKIM, recipe_id, saved(OTHER), source=IPHONE, clock=clock)
    assert get_made_recipe(db, HAKIM, recipe_id).xbloom.state is XBloomState.WAITING
    sync(db, accounts, clock)

    assert accounts.writes[-1] == (HAKIM_EMAIL, account_id, "Second one")
    assert list(accounts.recipes[HAKIM_EMAIL]) == [account_id]  # no second copy
    assert get_made_recipe(db, HAKIM, recipe_id).xbloom.state is XBloomState.WRITTEN
    (local,) = list_local_recipes(db, HAKIM)
    assert local.recipe == OTHER


def test_a_restored_version_is_written_over_the_same_recipe_too(
    db: Engine, accounts: FakeAccounts, clock: Clock
) -> None:
    recipe_id = make(db, clock)
    sync(db, accounts, clock)
    account_id = get_made_recipe(db, HAKIM, recipe_id).xbloom.account_recipe_id
    clock.tick()
    change_recipe(db, HAKIM, recipe_id, saved(OTHER), source=IPHONE, clock=clock)
    sync(db, accounts, clock)

    # Restoring version 1 (#43) is a save like any other, so it goes to xBloom too.
    clock.tick()
    restore_version(db, HAKIM, recipe_id, 1, saved(RECIPE), source=IPHONE, clock=clock)
    assert get_made_recipe(db, HAKIM, recipe_id).xbloom.state is XBloomState.WAITING
    sync(db, accounts, clock)

    assert accounts.writes[-1] == (HAKIM_EMAIL, account_id, "Finjan omni")
    assert list(accounts.recipes[HAKIM_EMAIL]) == [account_id]  # no second copy
    assert get_made_recipe(db, HAKIM, recipe_id).xbloom.state is XBloomState.WRITTEN


def test_a_written_recipe_is_not_written_again(
    db: Engine, accounts: FakeAccounts, clock: Clock
) -> None:
    make(db, clock)
    sync(db, accounts, clock)
    result = sync(db, accounts, clock)
    assert (result.written, result.write_failed) == (0, 0)
    assert len(accounts.writes) == 1


def test_each_profiles_recipe_goes_to_its_own_account(
    db: Engine, accounts: FakeAccounts, clock: Clock
) -> None:
    make(db, clock, HAKIM, RECIPE)
    make(db, clock, BROTHER, OTHER)

    results = asyncio.run(syncs(db, accounts, clock).sync_all(SyncTrigger.TIMER))

    assert sorted((r.profile, r.written) for r in results) == [(BROTHER, 1), (HAKIM, 1)]
    assert [r.name for r in accounts.recipes[HAKIM_EMAIL].values()] == ["Finjan omni"]
    assert [r.name for r in accounts.recipes[BROTHER_EMAIL].values()] == ["Second one"]
    assert [local.name for local in list_local_recipes(db, BROTHER)] == ["Second one"]
    assert [local.name for local in list_local_recipes(db, HAKIM)] == ["Finjan omni"]


# --- A write that fails ----------------------------------------------------------------


@pytest.mark.parametrize(
    "error",
    [
        AccountSignInError("xBloom refused the sign-in (fake)."),
        AccountUnavailableError("xBloom couldn't be reached (fake)."),
    ],
)
def test_a_failed_write_keeps_the_recipe_logs_it_and_tries_again_next_sync(
    db: Engine,
    accounts: FakeAccounts,
    clock: Clock,
    caplog: pytest.LogCaptureFixture,
    error: Exception,
) -> None:
    recipe_id = make(db, clock)
    accounts.write_error = error

    with caplog.at_level(logging.WARNING):
        result = sync(db, accounts, clock)

    assert (result.written, result.write_failed) == (0, 1)
    assert result.ok  # the pull still ran: the recipes already synced are fresh
    made = get_made_recipe(db, HAKIM, recipe_id)
    assert made.recipe == RECIPE
    assert made.xbloom.state is XBloomState.FAILED
    assert made.xbloom.error == str(error)
    assert made.xbloom.failed_at is not None
    assert "couldn't be written to the xBloom account of hakim" in caplog.text
    assert "tried again at the next sync" in caplog.text
    assert HAKIM_PASSWORD not in caplog.text
    assert accounts.recipes[HAKIM_EMAIL] == {}

    accounts.write_error = None
    result = sync(db, accounts, clock)

    assert (result.written, result.write_failed) == (1, 0)
    made = get_made_recipe(db, HAKIM, recipe_id)
    assert made.xbloom.state is XBloomState.WRITTEN
    assert (made.xbloom.error, made.xbloom.failed_at) == (None, None)
    assert [local.name for local in list_local_recipes(db, HAKIM)] == ["Finjan omni"]


def test_one_recipe_failing_doesnt_stop_another(
    db: Engine, accounts: FakeAccounts, clock: Clock
) -> None:
    good = make(db, clock, recipe=RECIPE)
    refused = make(db, clock, recipe=OTHER)
    accounts.refuse = {"Second one"}

    result = sync(db, accounts, clock)

    assert (result.written, result.write_failed) == (1, 1)
    assert get_made_recipe(db, HAKIM, good).xbloom.state is XBloomState.WRITTEN
    failed = get_made_recipe(db, HAKIM, refused).xbloom
    assert (failed.state, failed.error) == (XBloomState.FAILED, "xBloom said no.")


def test_a_save_after_a_failure_clears_it_and_waits_again(
    db: Engine, accounts: FakeAccounts, clock: Clock
) -> None:
    recipe_id = make(db, clock)
    accounts.write_error = AccountUnavailableError("down")
    sync(db, accounts, clock)
    clock.tick()
    change_recipe(db, HAKIM, recipe_id, saved(OTHER), source=IPHONE, clock=clock)
    copy = get_made_recipe(db, HAKIM, recipe_id).xbloom
    assert (copy.state, copy.error) == (XBloomState.WAITING, None)


def test_a_failed_pull_still_counts_the_writes(
    db: Engine, accounts: FakeAccounts, clock: Clock
) -> None:
    make(db, clock)

    accounts.fetch_error = AccountUnavailableError("xBloom couldn't be reached (fake).")
    result = sync(db, accounts, clock)
    assert (result.ok, result.written) == (False, 1)
    run = last_sync_run(db, HAKIM)
    assert run is not None
    assert not run.ok


def test_a_recipe_changed_during_its_write_waits_and_keeps_its_xbloom_id(
    db: Engine, accounts: FakeAccounts, clock: Clock
) -> None:
    recipe_id = make(db, clock)

    def change_meanwhile() -> None:
        clock.tick()
        change_recipe(db, HAKIM, recipe_id, saved(OTHER), source=IPHONE, clock=clock)

    accounts.during_write = change_meanwhile
    sync(db, accounts, clock)
    accounts.during_write = None

    copy = get_made_recipe(db, HAKIM, recipe_id).xbloom
    assert copy.state is XBloomState.WAITING
    assert copy.account_recipe_id is not None
    sync(db, accounts, clock)
    assert accounts.writes[-1] == (HAKIM_EMAIL, copy.account_recipe_id, "Second one")
    assert len(accounts.recipes[HAKIM_EMAIL]) == 1


def test_a_recipe_deleted_in_the_xbloom_app_is_added_again_at_its_next_change(
    db: Engine, accounts: FakeAccounts, clock: Clock
) -> None:
    recipe_id = make(db, clock)
    sync(db, accounts, clock)
    old_id = get_made_recipe(db, HAKIM, recipe_id).xbloom.account_recipe_id
    accounts.recipes[HAKIM_EMAIL].clear()  # deleted in the xBloom app
    sync(db, accounts, clock)  # the pull sees it gone; nothing is written
    assert len(accounts.writes) == 1

    clock.tick()
    change_recipe(db, HAKIM, recipe_id, saved(OTHER), source=IPHONE, clock=clock)
    sync(db, accounts, clock)

    assert accounts.writes[-1] == (HAKIM_EMAIL, None, "Second one")
    new_id = get_made_recipe(db, HAKIM, recipe_id).xbloom.account_recipe_id
    assert new_id not in (None, old_id)


def test_a_profile_with_no_account_keeps_its_recipes_waiting_for_one(
    db: Engine, accounts: FakeAccounts, clock: Clock
) -> None:
    set_xbloom_login(db, BROTHER, None)
    recipe_id = make(db, clock, BROTHER)
    assert get_made_recipe(db, BROTHER, recipe_id).xbloom.state is XBloomState.NO_ACCOUNT
    asyncio.run(syncs(db, accounts, clock).sync_all())
    assert accounts.recipes[BROTHER_EMAIL] == {}

    set_xbloom_login(db, BROTHER, "brother")
    assert get_made_recipe(db, BROTHER, recipe_id).xbloom.state is XBloomState.WAITING
    sync(db, accounts, clock, BROTHER)
    assert get_made_recipe(db, BROTHER, recipe_id).xbloom.state is XBloomState.WRITTEN


def test_with_no_writer_recipes_wait(db: Engine, accounts: FakeAccounts, clock: Clock) -> None:
    make(db, clock)
    clock.tick()
    result = asyncio.run(syncs(db, accounts, clock, writer=False).sync_now(HAKIM))
    assert (result.ok, result.written) == (True, 0)
    assert accounts.writes == []
    assert list_made_recipes(db, HAKIM)[0].xbloom.state is XBloomState.WAITING


# --- Finjan's recipe in the account's shape --------------------------------------------


def test_every_setting_comes_back_the_same_from_the_account() -> None:
    with_bypass = replace(
        RECIPE,
        grind=0,
        pours=(
            Pour(
                water_ml=100.0,
                temperature=SpecialTemperature.ROOM,
                pattern=PourPattern.CENTER,
                flow_ml_s=3.5,
                agitate_before=True,
            ),
        ),
        bypass=Bypass(water_ml=50.0, temperature=90),
        dripper=DripperType.OTHER,
    )
    for recipe in (RECIPE, with_bypass):
        account = account_recipe_from(recipe)
        assert account.account_id == ""
        assert recipe_from_account(account) == recipe


# --- On the iPhone, through the API -------------------------------------------------------


@pytest.fixture
def client(db: Engine, accounts: FakeAccounts, clock: Clock) -> Iterator[TestClient]:
    hub = Hub(
        db, syncs(db, accounts, clock), NoMachineDriver(), about=lambda: FAKE_INFO, clock=clock
    )
    with TestClient(create_app(hub, run_background=False), headers=FROM_IPHONE) as test_client:
        yield test_client


BODY: dict[str, Any] = {
    "name": "Finjan omni",
    "dripper": "omni",
    "dose_g": 15,
    "ratio": 16,
    "grind": 60,
    "grinder_speed_rpm": 100,
    "pours": [{"water_ml": 240, "temperature": 93, "pattern": "spiral", "flow_ml_s": 3.0}],
    "bypass": None,
}
MADE = f"{API_PREFIX}/profiles/hakim/made-recipes"


def test_a_save_on_the_iphone_starts_the_write_at_once(
    client: TestClient, accounts: FakeAccounts
) -> None:
    made = client.post(MADE, json=BODY)
    assert made.status_code == 201
    assert made.json()["xbloom"]["state"] == "waiting"  # the answer comes before the write
    recipe_id = made.json()["id"]

    read = client.get(f"{MADE}/{recipe_id}").json()
    assert read["xbloom"]["state"] == "written"
    account_id = read["xbloom"]["account_recipe_id"]
    assert list(accounts.recipes[HAKIM_EMAIL]) == [account_id]
    listed = client.get(f"{API_PREFIX}/profiles/hakim/recipes").json()
    assert [r["id"] for r in listed["recipes"]] == [account_id]

    changed = client.put(f"{MADE}/{recipe_id}", json={**BODY, "name": "Renamed"})
    assert changed.status_code == 200
    assert accounts.writes[-1] == (HAKIM_EMAIL, account_id, "Renamed")
    assert HAKIM_PASSWORD not in made.text + changed.text


def test_a_failed_write_shows_on_the_recipe(client: TestClient, accounts: FakeAccounts) -> None:
    accounts.write_error = AccountUnavailableError("xBloom couldn't be reached (fake).")
    recipe_id = client.post(MADE, json=BODY).json()["id"]
    xbloom = client.get(f"{MADE}/{recipe_id}").json()["xbloom"]
    assert xbloom["state"] == "failed"
    assert xbloom["error"] == "xBloom couldn't be reached (fake)."
    assert xbloom["failed_at"] is not None


def test_the_sync_answer_counts_the_writes(client: TestClient, accounts: FakeAccounts) -> None:
    accounts.write_error = AccountUnavailableError("down")
    client.post(MADE, json=BODY)
    accounts.write_error = None
    synced = client.post(
        f"{API_PREFIX}/profiles/hakim/recipes/sync", headers={"Finjan-Surface": "pi"}
    )
    assert synced.status_code == 200
    assert (synced.json()["written"], synced.json()["write_failed"]) == (1, 0)


def test_the_guest_and_a_hub_with_no_sync_never_fail_a_save(db: Engine, clock: Clock) -> None:
    class Broken:
        async def sync_now(self, profile: str = HAKIM) -> Any:  # noqa: ANN401
            raise RuntimeError(profile)

        async def run_on_timer(self) -> Any:  # noqa: ANN401
            raise RuntimeError

    hub = Hub(db, Broken(), NoMachineDriver(), about=lambda: FAKE_INFO, clock=clock)
    assert asyncio.run(hub.write_to_xbloom(HAKIM)) is None
    with TestClient(create_app(hub, run_background=False), headers=FROM_IPHONE) as client:
        assert client.post(MADE, json=BODY).status_code == 201


# --- The migration -------------------------------------------------------------------------


def test_migration_0027_adds_and_removes_the_xbloom_columns(db: Engine, clock: Clock) -> None:
    config = alembic_config(db)
    make(db, clock)  # before the downgrade: the code reads the newest profile columns
    command.downgrade(config, "0027")  # undo any later migration, such as 0024 (#38) and 0029 (#51)
    assert current_revision(db) == "0027"
    columns = {column["name"] for column in inspect(db).get_columns("made_recipes")}
    assert {"saves", "xbloom_recipe_id", "xbloom_written_save", "xbloom_write_error"} <= columns
    command.downgrade(config, "0026")
    columns = {column["name"] for column in inspect(db).get_columns("made_recipes")}
    assert "xbloom_recipe_id" not in columns
    runs = {column["name"] for column in inspect(db).get_columns("recipe_sync_runs")}
    assert "written" not in runs
    command.upgrade(config, "head")
    with Session(db) as session:
        (row,) = session.query(MadeRecipeRow).all()
        assert (row.name, row.xbloom_recipe_id) == ("Finjan omni", None)
    assert list_made_recipes(db, HAKIM)[0].xbloom.state is XBloomState.WAITING


# --- The real driver, writing to canned answers ------------------------------------------

ADDED = {"result": "success", "tableId": "9001"}
CHANGED = {"result": "success"}


@pytest.fixture
def plain_bodies(monkeypatch: pytest.MonkeyPatch) -> None:
    """Send the recipe calls' bodies as plain JSON, so a test can read what was sent."""
    monkeypatch.setattr(xbloom_cloud, "_rsa_encrypt", lambda payload: payload)


def sent(http: FakeXBloomHttp, endpoint: str) -> list[dict[str, Any]]:
    return [json.loads(data) for called, data in http.bodies if called == endpoint]


def write(http: FakeXBloomHttp, *writes: RecipeToWrite) -> list[WriteOutcome]:
    return asyncio.run(fake_account(http).write_recipes(FAKE_EMAIL, FAKE_PASSWORD, list(writes)))


def test_the_driver_adds_a_new_recipe_and_changes_a_written_one(plain_bodies: None) -> None:
    http = FakeXBloomHttp(
        {**canned_answers(), "tuRecipeAdd.tuhtml": ADDED, "tuRecipeUpdate.tuhtml": CHANGED}
    )
    new = RecipeToWrite(key=1, recipe=account_recipe_from(RECIPE))
    known = RecipeToWrite(key=2, recipe=account_recipe_from(OTHER), account_id="77")

    outcomes = write(http, new, known)

    assert outcomes == [WriteOutcome(1, "9001"), WriteOutcome(2, "77")]
    assert http.calls == ["tMemberLogin.thtml", "tuRecipeAdd.tuhtml", "tuRecipeUpdate.tuhtml"]
    assert http.closed
    (added,) = sent(http, "tuRecipeAdd.tuhtml")
    (changed,) = sent(http, "tuRecipeUpdate.tuhtml")
    assert added["theName"] == "Finjan omni"
    assert "tableId" not in added
    assert (changed["theName"], changed["tableId"]) == ("Second one", "77")
    assert added["token"] == "not-a-real-token"


def test_what_the_driver_sends_reads_back_as_the_same_recipe(plain_bodies: None) -> None:
    """Through xbloom-py's own body builder and its own parser, both ways."""
    http = FakeXBloomHttp({**canned_answers(), "tuRecipeAdd.tuhtml": ADDED})
    with_bypass = replace(
        RECIPE,
        grind=0,
        dripper=DripperType.TEA,
        pours=(
            Pour(
                water_ml=100.0,
                temperature=SpecialTemperature.ROOM,
                pattern=PourPattern.CENTER,
                flow_ml_s=3.5,
                pause_s=5,
                agitate_before=True,
            ),
        ),
        bypass=Bypass(water_ml=50.0, temperature=SpecialTemperature.BOILING),
    )
    for number, recipe in enumerate((RECIPE, with_bypass)):
        write(http, RecipeToWrite(key=number, recipe=account_recipe_from(recipe)))
        body = sent(http, "tuRecipeAdd.tuhtml")[-1]
        pours = json.loads(body["pourDataJSONStr"])
        answer = {
            **body,
            "tableId": "9001",
            "pourCount": len(pours),
            "cupTypeName": "",
            "pourList": [
                {**pour, "tableId": index, "recipeId": 9001} for index, pour in enumerate(pours)
            ],
        }
        back = recipe_from_account(account_recipe(xbloom_client._parse_recipe(answer)))
        assert back == recipe


def test_one_recipe_xbloom_refuses_doesnt_stop_the_next(plain_bodies: None) -> None:
    refused = {"result": "fail", "msg": "name too long"}
    http = FakeXBloomHttp(
        {**canned_answers(), "tuRecipeAdd.tuhtml": refused, "tuRecipeUpdate.tuhtml": CHANGED}
    )
    outcomes = write(
        http,
        RecipeToWrite(key=1, recipe=account_recipe_from(RECIPE)),
        RecipeToWrite(key=2, recipe=account_recipe_from(OTHER), account_id="77"),
    )
    assert outcomes[0].account_id is None
    assert outcomes[0].error is not None
    assert "name too long" in outcomes[0].error
    assert outcomes[1] == WriteOutcome(2, "77")


def test_an_added_recipe_with_no_id_is_a_failure(plain_bodies: None) -> None:
    http = FakeXBloomHttp({**canned_answers(), "tuRecipeAdd.tuhtml": {"result": "success"}})
    (outcome,) = write(http, RecipeToWrite(key=1, recipe=account_recipe_from(RECIPE)))
    assert (outcome.ok, outcome.account_id) == (False, None)


def test_a_write_that_cant_reach_xbloom_or_hangs_fails_alone(plain_bodies: None) -> None:
    http = FakeXBloomHttp(canned_answers())  # no answer for the add: the connection fails
    (outcome,) = write(http, RecipeToWrite(key=1, recipe=account_recipe_from(RECIPE)))
    assert outcome.error is not None
    assert "didn't take the recipe" in outcome.error

    hangs = FakeXBloomHttp({**canned_answers(), "tuRecipeUpdate.tuhtml": None})
    (outcome,) = asyncio.run(
        fake_account(hangs, timeout_s=0.05).write_recipes(
            FAKE_EMAIL,
            FAKE_PASSWORD,
            [RecipeToWrite(key=1, recipe=account_recipe_from(RECIPE), account_id="77")],
        )
    )
    assert (outcome.account_id, outcome.ok) == ("77", False)
    assert "didn't answer" in (outcome.error or "")


def test_a_refused_sign_in_writes_nothing() -> None:
    refused = {"result": "fail", "msg": "wrong password"}
    http = FakeXBloomHttp({"tMemberLogin.thtml": refused})
    with pytest.raises(AccountSignInError):
        write(http, RecipeToWrite(key=1, recipe=account_recipe_from(RECIPE)))
    assert http.calls == ["tMemberLogin.thtml"]


def test_a_sign_in_that_cant_reach_xbloom_writes_nothing() -> None:
    with pytest.raises(AccountUnavailableError):
        write(FakeXBloomHttp({}), RecipeToWrite(key=1, recipe=account_recipe_from(RECIPE)))


def test_nothing_to_write_signs_in_to_nothing() -> None:
    http = FakeXBloomHttp(canned_answers())
    assert write(http) == []
    assert http.calls == []


def test_a_value_xbloom_has_no_code_for_fails_that_recipe(plain_bodies: None) -> None:
    http = FakeXBloomHttp(canned_answers())
    odd = replace(account_recipe_from(RECIPE), dripper="cup type 9")
    (outcome,) = write(http, RecipeToWrite(key=1, recipe=odd))
    assert "xBloom's shape" in (outcome.error or "")
    hot = replace(
        account_recipe_from(RECIPE),
        pours=(replace(account_recipe_from(RECIPE).pours[0], temperature="lukewarm"),),
    )
    with pytest.raises(ValueError, match="temperature"):
        cloud_recipe(hot)


def test_a_write_error_never_keeps_the_login(
    db: Engine, accounts: FakeAccounts, clock: Clock
) -> None:
    recipe_id = make(db, clock)
    accounts.write_error = AccountUnavailableError(f"Refused {HAKIM_EMAIL} {HAKIM_PASSWORD}.")
    install_log_redaction(BOTH)
    try:
        sync(db, accounts, clock)
    finally:
        uninstall_log_redaction()
    error = get_made_recipe(db, HAKIM, recipe_id).xbloom.error
    assert error == "Refused [redacted] [redacted]."
