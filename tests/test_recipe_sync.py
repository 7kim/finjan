"""Recipe sync (#14): local copies, the limits check, failures, the timer and on demand.

Every login is fake, and no test reaches xBloom: the account is either a fake
that returns recipes directly, or the real driver talking to canned answers.
"""

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from finjan.core.recipes import (
    Bypass,
    CheckPoint,
    DripperType,
    Pour,
    PourPattern,
    Recipe,
    RecipeRefusedError,
    RecipeSource,
    SpecialTemperature,
)
from finjan.core.secrets import Secret, Secrets, XBloomLogin
from finjan.core.storage import SyncedRecipeRow, migrate
from finjan.core.sync import (
    SYNC_INTERVAL,
    LocalRecipeNotFoundError,
    RecipeNotBrewableError,
    RecipeSyncer,
    SyncResult,
    SyncTrigger,
    get_local_recipe,
    last_sync_run,
    list_local_recipes,
    recipe_for_brewing,
)
from finjan.core.sync.local import recipe_from_json, recipe_to_json
from finjan.driver.account import (
    BOILING_POINT,
    ROOM_TEMPERATURE,
    AccountPour,
    AccountRecipe,
    AccountSignInError,
    AccountUnavailableError,
)
from tests.fake_xbloom_http import (
    FAKE_EMAIL,
    FAKE_PASSWORD,
    FakeXBloomHttp,
    canned,
    canned_answers,
    fake_account,
)

SECRETS = Secrets(xbloom={"hakim": XBloomLogin(FAKE_EMAIL, Secret(FAKE_PASSWORD))})
T0 = datetime(2026, 12, 27, 6, 0, tzinfo=UTC)

GOOD_POUR = AccountPour(
    water_ml=240.0,
    temperature=93.0,
    pattern="spiral",
    flow_ml_s=3.0,
    pause_s=0.0,
    agitate_before=False,
    agitate_after=False,
)
GOOD = AccountRecipe(
    account_id="1",
    name="House omni",
    dripper="omni",
    dose_g=15.0,
    ratio=16.0,
    grind=50.0,
    grinder_speed_rpm=100.0,
    pours=(GOOD_POUR,),
)


class FakeAccount:
    """Returns the recipes it holds, or raises the error it holds. Never reaches xBloom."""

    def __init__(
        self, recipes: Sequence[AccountRecipe] = (), error: Exception | None = None
    ) -> None:
        self.recipes = list(recipes)
        self.error = error
        self.logins: list[tuple[str, str]] = []

    async def fetch_recipes(self, email: str, password: str) -> list[AccountRecipe]:
        self.logins.append((email, password))
        if self.error is not None:
            raise self.error
        return list(self.recipes)


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def db(engine: Engine) -> Engine:
    migrate(engine)
    return engine


def syncer(
    db: Engine, account: FakeAccount, clock: Clock | None = None, secrets: Secrets = SECRETS
) -> RecipeSyncer:
    return RecipeSyncer(db, secrets, account, now=clock or Clock())


def sync(db: Engine, account: FakeAccount, clock: Clock | None = None) -> SyncResult:
    return asyncio.run(syncer(db, account, clock).sync_now())


def naive_utc(moment: datetime) -> datetime:
    # SQLite gives times back without a zone; they are stored in UTC.
    return moment.astimezone(UTC).replace(tzinfo=None)


# --- One sync ---------------------------------------------------------------


def test_signs_in_with_the_login_from_the_secrets_file(db: Engine) -> None:
    account = FakeAccount([GOOD])
    sync(db, account)
    assert account.logins == [(FAKE_EMAIL, FAKE_PASSWORD)]


def test_keeps_a_local_copy_of_each_recipe(db: Engine) -> None:
    result = sync(db, FakeAccount([GOOD, replace(GOOD, account_id="2", name="Second")]))
    assert (result.ok, result.fetched, result.added) == (True, 2, 2)
    local = list_local_recipes(db)
    assert [recipe.name for recipe in local] == ["House omni", "Second"]
    first = get_local_recipe(db, "1")
    assert first.brewable
    assert first.in_account
    assert first.not_brewable_reason is None
    assert first.recipe == Recipe(
        name="House omni",
        dripper=DripperType.OMNI,
        dose_g=15.0,
        ratio=16.0,
        grind=50,
        grinder_speed_rpm=100,
        pours=(
            Pour(
                water_ml=240.0,
                temperature=93,
                pattern=PourPattern.SPIRAL,
                flow_ml_s=3.0,
                pause_s=0,
            ),
        ),
    )


def test_recipe_outside_the_limits_is_kept_as_not_brewable(db: Engine) -> None:
    strong = replace(GOOD, account_id="2", name="Too strong", dose_g=20.0)
    result = sync(db, FakeAccount([GOOD, strong]))
    assert (result.ok, result.not_brewable) == (True, 1)
    local = get_local_recipe(db, "2")
    assert not local.brewable
    assert local.not_brewable_reason == (
        "dose for the omni dripper is 20 g; allowed 5 to 18 g, whole numbers"
    )


def test_every_failed_setting_is_in_the_reason(db: Engine) -> None:
    bad_pour = replace(GOOD_POUR, pattern="ring", agitate_after=True, flow_ml_s=5.0)
    bad = replace(GOOD, grind=12.5, pours=(bad_pour,))
    sync(db, FakeAccount([bad]))
    reason = get_local_recipe(db, "1").not_brewable_reason
    assert reason is not None
    assert "grind is 12.5" in reason
    assert "pour 1 flow is 5 ml/s" in reason
    assert "pour 1 agitation is on with the ring pattern" in reason


def test_unknown_codes_and_problems_are_reasons(db: Engine) -> None:
    odd_pour = replace(GOOD_POUR, pattern="pattern 7")
    odd = replace(
        GOOD,
        dripper="cup type 9",
        pours=(odd_pour,),
        problems=("grinder has the unknown setting 0",),
    )
    sync(db, FakeAccount([odd]))
    local = get_local_recipe(db, "1")
    assert not local.brewable
    reason = local.not_brewable_reason or ""
    assert reason.startswith("grinder has the unknown setting 0; ")
    assert "dripper is 'cup type 9'" in reason
    assert "pour 1 pattern is 'pattern 7'" in reason


def test_unreadable_numbers_are_kept_and_not_brewable(db: Engine) -> None:
    sync(db, FakeAccount([replace(GOOD, dose_g=float("nan"))]))
    local = get_local_recipe(db, "1")
    assert not local.brewable
    assert "dose for the omni dripper is nan g" in (local.not_brewable_reason or "")
    # Unchanged on the next sync, though NaN never equals itself.
    assert sync(db, FakeAccount([replace(GOOD, dose_g=float("nan"))])).unchanged == 1


def test_a_recipe_set_in_fahrenheit_is_rounded_to_whole_degrees(db: Engine) -> None:
    pours = (replace(GOOD_POUR, temperature=92.22),)  # 198 °F
    fahrenheit = replace(GOOD, pours=pours, bypass_water_ml=50.0, bypass_temperature=87.78)
    sync(db, FakeAccount([fahrenheit]))
    local = get_local_recipe(db, "1")
    assert local.brewable
    assert local.recipe.pours[0].temperature == 92
    assert local.recipe.bypass == Bypass(water_ml=50.0, temperature=88)
    # Too hot is still refused, and a number that can't be read stops no sync.
    for wrong in (98.89, float("nan")):
        sync(db, FakeAccount([replace(GOOD, pours=(replace(GOOD_POUR, temperature=wrong),))]))
        assert not get_local_recipe(db, "1").brewable


def test_special_temperatures_and_bypass_are_kept(db: Engine) -> None:
    pours = (
        replace(GOOD_POUR, water_ml=120.0, temperature=ROOM_TEMPERATURE),
        replace(GOOD_POUR, water_ml=120.0, temperature=BOILING_POINT),
    )
    recipe = replace(GOOD, pours=pours, bypass_water_ml=50.0, bypass_temperature=ROOM_TEMPERATURE)
    sync(db, FakeAccount([recipe]))
    local = get_local_recipe(db, "1").recipe
    assert [pour.temperature for pour in local.pours] == [
        SpecialTemperature.ROOM,
        SpecialTemperature.BOILING,
    ]
    assert local.bypass == Bypass(water_ml=50.0, temperature=SpecialTemperature.ROOM)


def test_second_sync_counts_changes(db: Engine) -> None:
    clock = Clock()
    sync(db, FakeAccount([GOOD, replace(GOOD, account_id="2")]), clock)
    clock.now = T0 + timedelta(minutes=30)
    changed = replace(GOOD, account_id="2", name="Renamed")
    result = sync(db, FakeAccount([GOOD, changed, replace(GOOD, account_id="3")]), clock)
    assert (result.added, result.updated, result.unchanged) == (1, 1, 1)
    local = get_local_recipe(db, "2")
    assert local.name == "Renamed"
    assert local.changed_at == naive_utc(clock.now)
    assert get_local_recipe(db, "1").changed_at == naive_utc(T0)
    assert get_local_recipe(db, "1").last_seen_at == naive_utc(clock.now)


def test_recipe_that_leaves_the_account_is_kept_and_still_brewable(db: Engine) -> None:
    clock = Clock()
    sync(db, FakeAccount([GOOD, replace(GOOD, account_id="2")]), clock)
    clock.now = T0 + timedelta(minutes=30)
    result = sync(db, FakeAccount([GOOD]), clock)
    assert result.gone_from_account == 1
    gone = get_local_recipe(db, "2")
    assert not gone.in_account
    assert gone.brewable
    assert recipe_for_brewing(db, "2").recipe == gone.recipe
    # It comes back if the account lists it again.
    assert sync(db, FakeAccount([GOOD, replace(GOOD, account_id="2")]), clock).updated == 1
    assert get_local_recipe(db, "2").in_account


def test_recipe_listed_twice_is_saved_once(db: Engine) -> None:
    result = sync(db, FakeAccount([GOOD, replace(GOOD, name="Later copy")]))
    assert (result.fetched, result.added) == (1, 1)
    assert get_local_recipe(db, "1").name == "Later copy"


def test_profiles_are_kept_apart(db: Engine) -> None:
    sync(db, FakeAccount([GOOD]))
    assert list_local_recipes(db, profile="brother") == []
    with pytest.raises(LocalRecipeNotFoundError):
        get_local_recipe(db, "1", profile="brother")


def test_each_run_is_recorded(db: Engine) -> None:
    assert last_sync_run(db) is None
    sync(db, FakeAccount([GOOD]))
    run = last_sync_run(db)
    assert run is not None
    assert (run.ok, run.trigger, run.fetched, run.added, run.error) == (
        True,
        "on demand",
        1,
        1,
        None,
    )


# --- When the sync fails ----------------------------------------------------


@pytest.mark.parametrize(
    "error",
    [
        AccountSignInError("xBloom refused the sign-in (login failed)."),
        AccountUnavailableError("xBloom didn't answer within 30 seconds."),
        RuntimeError("a bug in the driver"),
    ],
)
def test_failed_sync_leaves_the_local_copies_usable(
    db: Engine, error: Exception, caplog: pytest.LogCaptureFixture
) -> None:
    sync(db, FakeAccount([GOOD]))
    before = list_local_recipes(db)
    with caplog.at_level(logging.WARNING, logger="finjan.core.sync"):
        result = sync(db, FakeAccount(error=error))
    assert not result.ok
    assert result.error
    assert list_local_recipes(db) == before
    assert recipe_for_brewing(db, "1").recipe == before[0].recipe
    assert "The local copies are unchanged" in caplog.text
    run = last_sync_run(db)
    assert run is not None
    assert (run.ok, run.error) == (False, result.error)


def test_a_partly_read_account_marks_nothing_as_gone(
    db: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    """The shared list fails while the account's own list works (#120)."""
    clock = Clock()
    answers = canned_answers()

    def run() -> SyncResult:
        account = fake_account(FakeXBloomHttp(answers))
        return asyncio.run(RecipeSyncer(db, SECRETS, account, now=clock).sync_now())

    assert run().ok
    saved_tea = get_local_recipe(db, "201")

    shared = answers.pop("tuMyRecipeShared.tuhtml")
    created = canned("tuMyTeaRecipeCreated.tuhtml")
    created["list"][0]["theName"] = "Renamed"
    answers["tuMyTeaRecipeCreated.tuhtml"] = created
    clock.now = T0 + timedelta(minutes=30)
    with caplog.at_level(logging.WARNING, logger="finjan.core.sync"):
        result = run()

    assert get_local_recipe(db, "201") == saved_tea  # still in the account, not touched
    assert get_local_recipe(db, "101").name == "Renamed"  # what was read is saved
    assert not result.ok
    assert "saved from share links" in (result.error or "")
    assert (result.fetched, result.updated, result.gone_from_account) == (4, 1, 0)
    recorded = last_sync_run(db)
    assert recorded is not None
    assert (recorded.ok, recorded.error, recorded.fetched) == (False, result.error, 4)
    assert "saved from share links" in caplog.text

    # The next whole sync still notices a recipe that really left.
    assert isinstance(shared, dict)
    answers["tuMyRecipeShared.tuhtml"] = {**shared, "list": []}
    assert run().gone_from_account == 1
    assert not get_local_recipe(db, "201").in_account


def test_missing_login_fails_with_a_clear_message(db: Engine) -> None:
    account = FakeAccount([GOOD])
    result = asyncio.run(syncer(db, account, secrets=Secrets()).sync_now())
    assert not result.ok
    assert result.error == (
        "The secrets file has no xBloom login hakim for hakim. "
        "Add an [xbloom.hakim] table with the email and password, then restart the hub."
    )
    assert account.logins == []


def test_database_failure_is_logged_and_changes_nothing(
    db: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    sync(db, FakeAccount([GOOD]))
    before = list_local_recipes(db)
    # A changed recipe and one the database refuses (no name), in the same run.
    renamed = replace(GOOD, name="Renamed")
    broken = replace(GOOD, account_id="2", name=None)  # type: ignore[arg-type]
    result = sync(db, FakeAccount([renamed, broken]))
    assert not result.ok
    assert "couldn't be saved" in (result.error or "")
    assert list_local_recipes(db) == before
    assert "the local copies couldn't be saved" in caplog.text


def test_password_never_reaches_the_log(db: Engine, caplog: pytest.LogCaptureFixture) -> None:
    error = AccountSignInError("xBloom refused the sign-in (login failed).")
    with caplog.at_level(logging.DEBUG):
        sync(db, FakeAccount([GOOD]))
        sync(db, FakeAccount(error=error))
    assert FAKE_PASSWORD not in caplog.text


# --- Brewing from the local copy --------------------------------------------


def test_brewing_uses_the_local_copy_and_checks_it_again(db: Engine) -> None:
    sync(db, FakeAccount([GOOD]))
    checked = recipe_for_brewing(db, "1")
    assert checked.checkpoint is CheckPoint.SEND
    assert checked.source is RecipeSource.SYNC
    assert checked.recipe == get_local_recipe(db, "1").recipe


def test_not_brewable_copy_is_refused_with_its_reason(db: Engine) -> None:
    sync(db, FakeAccount([replace(GOOD, dose_g=20.0)]))
    with pytest.raises(RecipeNotBrewableError, match="dose for the omni dripper is 20 g"):
        recipe_for_brewing(db, "1")


def test_copy_that_now_fails_the_limits_is_refused(db: Engine) -> None:
    sync(db, FakeAccount([GOOD]))
    # As if the limits file had changed since the sync: the saved copy no longer passes.
    with Session(db) as session, session.begin():
        row = session.query(SyncedRecipeRow).one()
        row.recipe = recipe_to_json(replace(recipe_from_json(row.recipe), dose_g=30.0))
    with pytest.raises(RecipeRefusedError):
        recipe_for_brewing(db, "1")


def test_unknown_recipe_is_not_found(db: Engine) -> None:
    with pytest.raises(LocalRecipeNotFoundError):
        recipe_for_brewing(db, "nope")


# --- Timer and on demand ----------------------------------------------------


class StopTimerError(Exception):
    pass


def test_timer_syncs_at_once_then_every_interval(db: Engine) -> None:
    account = FakeAccount([GOOD])
    sleeps: list[float] = []

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 3:
            raise StopTimerError

    timed = RecipeSyncer(db, SECRETS, account, sleep=sleep, now=Clock())
    with pytest.raises(StopTimerError):
        asyncio.run(timed.run_on_timer())
    assert len(account.logins) == 3
    assert sleeps == [SYNC_INTERVAL.total_seconds()] * 3
    run = last_sync_run(db)
    assert run is not None
    assert run.trigger == SyncTrigger.TIMER


def test_sync_interval_is_thirty_minutes() -> None:
    assert timedelta(minutes=30) == SYNC_INTERVAL


def test_timer_keeps_going_after_a_failure(
    db: Engine, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    account = FakeAccount([GOOD])
    sleeps: list[float] = []
    timed = RecipeSyncer(db, SECRETS, account, sleep=lambda s: _count(sleeps, s), now=Clock())
    calls = 0
    real_sync_once = timed.sync_once

    async def flaky(trigger: SyncTrigger) -> SyncResult:
        nonlocal calls
        calls += 1
        if calls == 1:
            msg = "boom"
            raise RuntimeError(msg)
        return await real_sync_once(trigger)

    monkeypatch.setattr(timed, "sync_once", flaky)
    with pytest.raises(StopTimerError):
        asyncio.run(timed.run_on_timer())
    assert calls == 2
    assert "the timed run failed" in caplog.text
    assert len(list_local_recipes(db)) == 1


async def _count(sleeps: list[float], seconds: float) -> None:
    sleeps.append(seconds)
    if len(sleeps) == 2:
        raise StopTimerError


def test_on_demand_sync_waits_for_a_running_one(db: Engine) -> None:
    started = asyncio.Event()
    release = asyncio.Event()
    order: list[str] = []

    class SlowAccount(FakeAccount):
        async def fetch_recipes(self, email: str, password: str) -> list[AccountRecipe]:
            order.append("start")
            started.set()
            await release.wait()
            order.append("end")
            return await super().fetch_recipes(email, password)

    async def scenario() -> tuple[SyncResult, SyncResult]:
        both = syncer(db, SlowAccount([GOOD]))
        first = asyncio.create_task(both.sync_once(SyncTrigger.TIMER))
        await started.wait()
        second = asyncio.create_task(both.sync_now())
        await asyncio.sleep(0)
        release.set()
        return await first, await second

    first, second = asyncio.run(scenario())
    assert order == ["start", "end", "start", "end"]
    assert (first.trigger, first.added) == (SyncTrigger.TIMER, 1)
    assert (second.trigger, second.unchanged) == (SyncTrigger.ON_DEMAND, 1)


# --- With the real driver and canned answers --------------------------------


def test_sync_from_canned_account_answers(db: Engine) -> None:
    """The driver, the check and the local copies together, with no real xBloom."""
    http = FakeXBloomHttp(canned_answers())
    result = asyncio.run(RecipeSyncer(db, SECRETS, fake_account(http), now=Clock()).sync_now())
    assert (result.ok, result.fetched, result.added, result.not_brewable) == (True, 5, 5, 2)
    assert http.login_bodies[0]["password"] == FAKE_PASSWORD
    brewable = {recipe.name: recipe.brewable for recipe in list_local_recipes(db)}
    assert brewable == {
        "Iced with bypass": True,
        "Morning omni": True,
        "Saved tea": True,
        "Shaken ring": False,
        "Too strong": False,
    }
    assert get_local_recipe(db, "104").not_brewable_reason == (
        "pour 1 agitation is on with the ring pattern; allowed only with the spiral pattern"
    )
    morning = recipe_for_brewing(db, "101").recipe
    assert [pour.pattern for pour in morning.pours] == [
        PourPattern.SPIRAL,
        PourPattern.RING,
        PourPattern.CENTER,
    ]
    assert morning.pours[2].temperature is SpecialTemperature.BOILING
    iced = get_local_recipe(db, "103").recipe
    assert (iced.dripper, iced.grind) == (DripperType.OTHER, 0)
    assert iced.pours[0].temperature is SpecialTemperature.ROOM
    assert iced.bypass == Bypass(water_ml=50.0, temperature=90)
    assert get_local_recipe(db, "201").recipe.dripper is DripperType.TEA


def test_canned_account_outage_keeps_the_copies(db: Engine) -> None:
    sync_ok = RecipeSyncer(db, SECRETS, fake_account(FakeXBloomHttp(canned_answers())), now=Clock())
    asyncio.run(sync_ok.sync_now())
    down = FakeXBloomHttp({})  # every call fails to connect
    result = asyncio.run(RecipeSyncer(db, SECRETS, fake_account(down), now=Clock()).sync_now())
    assert not result.ok
    assert "couldn't be reached" in (result.error or "")
    assert len(list_local_recipes(db)) == 5
    assert recipe_for_brewing(db, "101").recipe.name == "Morning omni"
