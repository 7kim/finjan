"""The brother's xBloom login and his recipes, beside Hakim's (#41, FR-13, R-05).

Two accounts in one hub: each profile signs in with its own login from the
secrets file and keeps its recipes in its own list, and one account's failure
never stops the other's. Every login and answer is fake, and no test reaches
xBloom: the accounts are fakes, or the real driver talking to canned answers.
"""

import asyncio
import copy
import json
import logging
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, NoReturn, cast

import aiohttp
import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from finjan.api.app import API_PREFIX, create_app
from finjan.core.errors import (
    NoXBloomAccountError,
    ProfileKeepsNothingError,
    ProfileNotFoundError,
    SyncFailedError,
)
from finjan.core.hub import Hub
from finjan.core.machine import NoMachineDriver
from finjan.core.profiles import (
    BROTHER,
    GUEST,
    HAKIM,
    ProfileSyncs,
    get_profile,
    linked_xbloom_logins,
    rename_profile,
    set_xbloom_login,
)
from finjan.core.secrets import Secret, Secrets, XBloomLogin
from finjan.core.storage import ProfileRow, SyncedRecipeRow, migrate
from finjan.core.storage.database import alembic_config
from finjan.core.sync import RecipeSyncer, SyncTrigger, last_sync_run, list_local_recipes
from finjan.driver.account import AccountRecipe, AccountSignInError, AccountUnavailableError
from finjan.driver.xbloom_account import XBloomAccount
from finjan.main import BROTHER_NAME_ENV, brother_name, name_the_brother
from tests.fake_hub import FAKE_INFO, FROM_PI, PI, POUR, SECRETS
from tests.fake_xbloom_http import Answer, FakeXBloomHttp, canned_answers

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


def recipe(account_id: str, name: str) -> AccountRecipe:
    return AccountRecipe(
        account_id=account_id,
        name=name,
        dripper="omni",
        dose_g=15.0,
        ratio=16.0,
        grind=50.0,
        grinder_speed_rpm=100.0,
        pours=(POUR,),
    )


class TwoAccounts:
    """Each fake login has its own recipes, or its own error. Never reaches xBloom."""

    def __init__(self) -> None:
        self.recipes: dict[str, list[AccountRecipe]] = {
            HAKIM_EMAIL: [recipe("1", "Hakim's omni"), recipe("7", "Shared pick")],
            BROTHER_EMAIL: [recipe("7", "Shared pick"), recipe("9", "Brother's tea")],
        }
        self.passwords = {HAKIM_EMAIL: HAKIM_PASSWORD, BROTHER_EMAIL: BROTHER_PASSWORD}
        self.errors: dict[str, Exception] = {}
        self.hang: set[str] = set()
        self.logins: list[str] = []

    async def fetch_recipes(self, email: str, password: str) -> list[AccountRecipe]:
        self.logins.append(email)
        assert self.passwords[email] == password
        if email in self.hang:
            await asyncio.Event().wait()
        if email in self.errors:
            raise self.errors[email]
        return list(self.recipes[email])


@pytest.fixture
def db(engine: Engine) -> Engine:
    migrate(engine)
    return engine


def syncs(db: Engine, account: object, secrets: Secrets = BOTH) -> ProfileSyncs:
    return ProfileSyncs(db, secrets, cast("Any", account), now=lambda: T0)


def names(db: Engine, profile: str) -> list[str]:
    return [local.name for local in list_local_recipes(db, profile)]


# --- The brother's login on his profile --------------------------------------


def test_the_brothers_profile_names_his_own_login_in_the_secrets_file(db: Engine) -> None:
    assert get_profile(db, BROTHER).xbloom_login == "brother"
    assert get_profile(db, BROTHER).has_xbloom_account
    assert linked_xbloom_logins(db) == {HAKIM: "hakim", BROTHER: "brother"}


def test_only_the_name_of_the_login_is_in_the_database(db: Engine) -> None:
    with db.connect() as connection:
        dump = "\n".join(connection.connection.driver_connection.iterdump())  # type: ignore[union-attr]
    assert BROTHER_EMAIL not in dump
    assert BROTHER_PASSWORD not in dump


def test_one_login_belongs_to_one_profile(db: Engine) -> None:
    with pytest.raises(ValueError, match="already linked to Hakim"):
        set_xbloom_login(db, BROTHER, "hakim")
    assert get_profile(db, BROTHER).xbloom_login == "brother"


def test_the_database_refuses_a_login_linked_twice(db: Engine) -> None:
    with Session(db) as session:
        session.get_one(ProfileRow, BROTHER).xbloom_login = "hakim"
        with pytest.raises(IntegrityError):
            session.commit()


def test_a_sync_row_must_belong_to_a_profile(db: Engine) -> None:
    with Session(db) as session:
        session.add(
            SyncedRecipeRow(
                profile="cousin",
                account_recipe_id="1",
                name="Nobody's",
                recipe={},
                brewable=True,
                not_brewable_reason=None,
                in_account=True,
                first_synced_at=T0,
                last_seen_at=T0,
                changed_at=T0,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()


# --- His recipes sync like Hakim's, into his own list ---------------------------


def test_each_profile_signs_in_with_its_own_login(db: Engine) -> None:
    account = TwoAccounts()
    results = asyncio.run(syncs(db, account).sync_all())
    assert sorted(account.logins) == [BROTHER_EMAIL, HAKIM_EMAIL]
    assert [(r.profile, r.ok, r.added) for r in results] == [(HAKIM, True, 2), (BROTHER, True, 2)]


def test_each_profiles_recipes_go_into_its_own_list(db: Engine) -> None:
    asyncio.run(syncs(db, TwoAccounts()).sync_all())
    assert names(db, HAKIM) == ["Hakim's omni", "Shared pick"]
    assert names(db, BROTHER) == ["Brother's tea", "Shared pick"]
    # A recipe both accounts have is kept once in each list, not shared.
    assert {local.profile for local in list_local_recipes(db, BROTHER)} == {BROTHER}


def test_syncing_the_brother_on_demand_leaves_hakims_list_alone(db: Engine) -> None:
    account = TwoAccounts()
    result = asyncio.run(syncs(db, account).sync_now(BROTHER))
    assert (result.profile, result.trigger, result.added) == (BROTHER, SyncTrigger.ON_DEMAND, 2)
    assert account.logins == [BROTHER_EMAIL]
    assert names(db, HAKIM) == []


def test_a_recipe_that_leaves_his_account_is_kept_in_his_list_only(db: Engine) -> None:
    account = TwoAccounts()
    asyncio.run(syncs(db, account).sync_all())
    account.recipes[BROTHER_EMAIL] = [recipe("9", "Brother's tea")]
    asyncio.run(syncs(db, account).sync_all())
    in_account = {local.name: local.in_account for local in list_local_recipes(db, BROTHER)}
    assert in_account == {"Brother's tea": True, "Shared pick": False}
    assert all(local.in_account for local in list_local_recipes(db, HAKIM))


def test_each_profile_has_its_own_sync_runs(db: Engine) -> None:
    account = TwoAccounts()
    account.errors[BROTHER_EMAIL] = AccountSignInError("xBloom refused the email or password.")
    asyncio.run(syncs(db, account).sync_all())
    hakims, brothers = last_sync_run(db, HAKIM), last_sync_run(db, BROTHER)
    assert hakims is not None
    assert brothers is not None
    assert (hakims.ok, brothers.ok) == (True, False)
    assert brothers.error == "xBloom refused the email or password."


# --- Each account's failure is its own -------------------------------------------


@pytest.mark.parametrize("failing", [HAKIM_EMAIL, BROTHER_EMAIL])
def test_one_account_failing_doesnt_stop_the_other(
    db: Engine, failing: str, caplog: pytest.LogCaptureFixture
) -> None:
    account = TwoAccounts()
    account.errors[failing] = AccountUnavailableError("xBloom couldn't be reached.")
    with caplog.at_level(logging.WARNING):
        results = asyncio.run(syncs(db, account).sync_all())
    by_profile = {result.profile: result for result in results}
    failed = HAKIM if failing == HAKIM_EMAIL else BROTHER
    worked = BROTHER if failed == HAKIM else HAKIM
    assert not by_profile[failed].ok
    assert by_profile[worked].ok
    assert names(db, failed) == []
    assert len(names(db, worked)) == 2
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert warnings == [
        f"Recipe sync for {failed} failed: xBloom couldn't be reached. "
        "The local copies are unchanged and still brewable."
    ]


def test_an_unexpected_error_in_one_account_is_logged_on_its_own(
    db: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    account = TwoAccounts()
    account.errors[HAKIM_EMAIL] = RuntimeError("odd answer")
    with caplog.at_level(logging.WARNING):
        results = asyncio.run(syncs(db, account).sync_all())
    assert [(r.profile, r.ok) for r in results] == [(HAKIM, False), (BROTHER, True)]
    logged = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert logged
    assert all(r.getMessage().startswith("Recipe sync for hakim") for r in logged)


def test_a_hanging_account_doesnt_hold_up_the_other(db: Engine) -> None:
    account = TwoAccounts()
    account.hang.add(HAKIM_EMAIL)

    async def scenario() -> None:
        run = asyncio.create_task(syncs(db, account).sync_all())
        async with asyncio.timeout(5):
            while not names(db, BROTHER):
                await asyncio.sleep(0.005)
        run.cancel()
        with pytest.raises(asyncio.CancelledError):
            await run

    asyncio.run(scenario())
    assert names(db, BROTHER) == ["Brother's tea", "Shared pick"]
    assert names(db, HAKIM) == []


def test_a_failure_while_one_run_records_doesnt_stop_the_others(
    db: Engine, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Even a run that raises, which a run never should, is logged for its own profile."""
    profile_syncs = syncs(db, TwoAccounts())
    hakims = profile_syncs._syncer(HAKIM, "hakim")

    async def broken(trigger: SyncTrigger) -> NoReturn:
        raise RuntimeError(trigger)

    monkeypatch.setattr(hakims, "sync_once", broken)
    with caplog.at_level(logging.ERROR):
        results = asyncio.run(profile_syncs.sync_all())
    assert [(r.profile, r.ok) for r in results] == [(BROTHER, True)]
    assert caplog.records[-1].getMessage() == "Recipe sync for hakim: the run failed: RuntimeError"


def test_no_profiles_to_read_logs_and_syncs_nothing(
    engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    # No migration: there is no profiles table.
    with caplog.at_level(logging.ERROR):
        assert asyncio.run(syncs(engine, TwoAccounts()).sync_all()) == []
    assert "the profiles couldn't be read" in caplog.text


# --- His login not on the Pi yet ---------------------------------------------------


def test_with_no_brother_login_on_the_pi_the_timer_syncs_hakim_and_warns_once(
    db: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    account = TwoAccounts()
    only_hakim = syncs(db, account, SECRETS)
    with caplog.at_level(logging.WARNING):
        first = asyncio.run(only_hakim.sync_all())
        second = asyncio.run(only_hakim.sync_all())
    assert [r.profile for r in first] == [HAKIM]
    assert [r.profile for r in second] == [HAKIM]
    assert BROTHER_EMAIL not in account.logins
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert warnings == [
        "Recipe sync for Brother is off: the secrets file has no [xbloom.brother] login. "
        "Add it with the email and password, then restart the hub."
    ]
    assert last_sync_run(db, BROTHER) is None


def test_asking_for_his_sync_with_no_login_on_the_pi_records_why(db: Engine) -> None:
    result = asyncio.run(syncs(db, TwoAccounts(), SECRETS).sync_now(BROTHER))
    assert not result.ok
    assert result.error == (
        "The secrets file has no xBloom login brother for brother. "
        "Add an [xbloom.brother] table with the email and password, then restart the hub."
    )
    run = last_sync_run(db, BROTHER)
    assert run is not None
    assert not run.ok


@pytest.mark.parametrize(
    ("profile", "error"),
    [(GUEST, ProfileKeepsNothingError), ("cousin", ProfileNotFoundError)],
)
def test_the_guest_and_unknown_profiles_cant_sync(
    db: Engine, profile: str, error: type[Exception]
) -> None:
    account = TwoAccounts()
    with pytest.raises(error):
        asyncio.run(syncs(db, account).sync_now(profile))
    assert account.logins == []


def test_a_profile_with_no_account_linked_cant_sync(db: Engine) -> None:
    set_xbloom_login(db, BROTHER, None)
    account = TwoAccounts()
    with pytest.raises(NoXBloomAccountError, match="Brother profile has no xBloom account"):
        asyncio.run(syncs(db, account).sync_now(BROTHER))
    assert [r.profile for r in asyncio.run(syncs(db, account).sync_all())] == [HAKIM]


def test_a_link_changed_while_the_hub_runs_counts_at_the_next_run(db: Engine) -> None:
    account = TwoAccounts()
    profile_syncs = syncs(db, account)
    set_xbloom_login(db, BROTHER, None)
    assert [r.profile for r in asyncio.run(profile_syncs.sync_all())] == [HAKIM]
    set_xbloom_login(db, BROTHER, "brother")
    assert [r.profile for r in asyncio.run(profile_syncs.sync_all())] == [HAKIM, BROTHER]


# --- The timer ----------------------------------------------------------------------


def test_the_timer_syncs_every_profile_each_time_and_keeps_going(db: Engine) -> None:
    account = TwoAccounts()
    account.errors[BROTHER_EMAIL] = AccountUnavailableError("xBloom couldn't be reached.")
    sleeps: list[float] = []

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 2:
            raise asyncio.CancelledError

    async def scenario() -> None:
        profile_syncs = ProfileSyncs(db, BOTH, cast("Any", account), sleep=sleep, now=lambda: T0)
        with pytest.raises(asyncio.CancelledError):
            await profile_syncs.run_on_timer()

    asyncio.run(scenario())
    assert sleeps == [1800.0, 1800.0]
    assert sorted(account.logins) == [BROTHER_EMAIL] * 2 + [HAKIM_EMAIL] * 2


def test_the_timer_keeps_going_when_a_whole_run_fails(
    db: Engine, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    sleeps: list[float] = []

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 2:
            raise asyncio.CancelledError

    profile_syncs = ProfileSyncs(db, BOTH, cast("Any", TwoAccounts()), sleep=sleep)

    async def broken(trigger: SyncTrigger) -> NoReturn:
        raise RuntimeError(trigger)

    monkeypatch.setattr(profile_syncs, "sync_all", broken)

    async def scenario() -> None:
        with pytest.raises(asyncio.CancelledError):
            await profile_syncs.run_on_timer()

    with caplog.at_level(logging.ERROR):
        asyncio.run(scenario())
    assert len(sleeps) == 2
    assert "the timed run failed" in caplog.text


# --- Through the hub and the API -----------------------------------------------------


def two_account_hub(db: Engine, account: TwoAccounts) -> Hub:
    return Hub(db, syncs(db, account), NoMachineDriver(), about=lambda: FAKE_INFO)


def test_the_hub_syncs_and_lists_each_profiles_own_recipes(db: Engine) -> None:
    hub = two_account_hub(db, TwoAccounts())
    assert asyncio.run(hub.sync_now(BROTHER, source=PI)).added == 2
    assert [local.name for local in hub.profile_recipes(BROTHER).recipes] == [
        "Brother's tea",
        "Shared pick",
    ]
    assert hub.profile_recipes(HAKIM).recipes == []
    assert hub.recipes().recipes == []  # the stage 1 list is still Hakim's


def test_the_hub_says_why_his_sync_failed(db: Engine) -> None:
    account = TwoAccounts()
    account.errors[BROTHER_EMAIL] = AccountSignInError("xBloom refused the email or password.")
    hub = two_account_hub(db, account)
    with pytest.raises(SyncFailedError) as raised:
        asyncio.run(hub.sync_now(BROTHER, source=PI))
    assert raised.value.details == ("xBloom refused the email or password.",)
    assert asyncio.run(hub.sync_now(source=PI)).ok  # Hakim's still works


def test_the_api_lists_and_syncs_the_brothers_recipes(db: Engine) -> None:
    account = TwoAccounts()
    with TestClient(
        create_app(two_account_hub(db, account), run_background=False), headers=FROM_PI
    ) as client:
        synced = client.post(f"{API_PREFIX}/profiles/brother/recipes/sync")
        listed = client.get(f"{API_PREFIX}/profiles/brother/recipes")
        hakims = client.get(f"{API_PREFIX}/profiles/hakim/recipes")
    assert synced.status_code == 200
    assert synced.json()["added"] == 2
    assert [r["name"] for r in listed.json()["recipes"]] == ["Brother's tea", "Shared pick"]
    assert listed.json()["last_sync"]["ok"] is True
    empty = hakims.json()
    assert empty.pop("today")
    assert empty == {"recipes": [], "last_sync": None, "sort": "name", "sort_note": None}
    assert account.logins == [BROTHER_EMAIL]
    assert BROTHER_PASSWORD not in listed.text + synced.text


def test_the_api_says_when_a_profile_has_no_account(db: Engine) -> None:
    set_xbloom_login(db, BROTHER, None)
    with TestClient(
        create_app(two_account_hub(db, TwoAccounts()), run_background=False), headers=FROM_PI
    ) as client:
        response = client.post(f"{API_PREFIX}/profiles/brother/recipes/sync")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "no_xbloom_account"


# --- Two canned accounts through the real driver ----------------------------------------


def brothers_answers() -> dict[str, Answer]:
    """Hakim's canned answers, made into a second account: other names, one recipe fewer."""
    answers = copy.deepcopy(canned_answers())
    created = cast("dict[str, Any]", answers["tuMyTeaRecipeCreated.tuhtml"])
    created["list"] = [
        {**item, "theName": f"Brother's {item['theName']}"} for item in created["list"][:2]
    ]
    login = cast("dict[str, Any]", answers["tMemberLogin.thtml"])
    login["token"] = "not-a-real-token-2"
    login["member"] = {"tableId": 556}
    return answers


class TwoCannedAccounts:
    """One fake HTTP session per sign-in, answering for whichever fake login signed in."""

    def __init__(self, field: str, answers_by_email: Mapping[str, Mapping[str, Answer]]) -> None:
        self.field = field
        self.answers_by_email = answers_by_email
        self.sessions: list[FakeXBloomHttp] = []

    def __call__(self) -> aiohttp.ClientSession:
        accounts = self

        class Session(FakeXBloomHttp):
            def post(self, url: str, *, data: str, headers: Mapping[str, str]) -> Any:  # noqa: ANN401
                if url.endswith("/tMemberLogin.thtml"):
                    email = json.loads(data).get(accounts.field, "")
                    self.answers = dict(accounts.answers_by_email.get(email, {}))
                return super().post(url, data=data, headers=headers)

        session = Session({})
        self.sessions.append(session)
        return cast("aiohttp.ClientSession", session)


def login_email_field() -> str:
    """The field xbloom-py puts the email in when it signs in."""
    session = FakeXBloomHttp(canned_answers())
    account = XBloomAccount(session_factory=lambda: cast("aiohttp.ClientSession", session))
    asyncio.run(account.fetch_recipes(HAKIM_EMAIL, HAKIM_PASSWORD))
    body = session.login_bodies[0]
    (field,) = [key for key, value in body.items() if value == HAKIM_EMAIL]
    return field


def test_two_canned_accounts_sync_into_their_own_lists(db: Engine) -> None:
    """The driver, the check and both lists together, with no real xBloom."""
    field = login_email_field()
    factory = TwoCannedAccounts(
        field, {HAKIM_EMAIL: canned_answers(), BROTHER_EMAIL: brothers_answers()}
    )
    account = XBloomAccount(session_factory=factory)
    results = asyncio.run(ProfileSyncs(db, BOTH, account, now=lambda: T0).sync_all())
    assert [(r.profile, r.ok, r.fetched) for r in results] == [
        (HAKIM, True, 5),
        (BROTHER, True, 3),
    ]
    assert names(db, BROTHER) == ["Brother's Morning omni", "Brother's Too strong", "Saved tea"]
    assert "Morning omni" in names(db, HAKIM)
    assert not any(name.startswith("Brother's") for name in names(db, HAKIM))
    passwords = sorted(
        str(body.get("password")) for session in factory.sessions for body in session.login_bodies
    )
    assert passwords == [HAKIM_PASSWORD, BROTHER_PASSWORD]


def test_one_canned_account_down_leaves_the_other_synced(db: Engine) -> None:
    field = login_email_field()

    class Down(FakeXBloomHttp):
        def post(self, url: str, *, data: str, headers: Mapping[str, str]) -> Any:  # noqa: ANN401
            if url.endswith("/tMemberLogin.thtml") and json.loads(data).get(field) == BROTHER_EMAIL:
                self.answers = {}
            else:
                self.answers = canned_answers()
            return super().post(url, data=data, headers=headers)

    def factory() -> aiohttp.ClientSession:
        return cast("aiohttp.ClientSession", Down({}))

    results = asyncio.run(
        ProfileSyncs(db, BOTH, XBloomAccount(session_factory=factory), now=lambda: T0).sync_all()
    )
    assert [(r.profile, r.ok) for r in results] == [(HAKIM, True), (BROTHER, False)]
    assert len(names(db, HAKIM)) == 5
    assert names(db, BROTHER) == []


# --- The migration ------------------------------------------------------------------------


def test_the_migration_keeps_stage_1_sync_rows_as_hakims_and_goes_back_down(
    engine: Engine,
) -> None:
    # The rows are written at the newest schema, which is all the hub's code runs on.
    migrate(engine)
    stage_1 = RecipeSyncer(engine, BOTH, cast("Any", TwoAccounts()), now=lambda: T0)
    asyncio.run(stage_1.sync_now())
    command.downgrade(alembic_config(engine), "0006")
    with engine.connect() as connection:
        assert (
            connection.scalar(text("SELECT xbloom_login FROM profiles WHERE id = 'brother'"))
            is None
        )
    migrate(engine)
    assert names(engine, HAKIM) == ["Hakim's omni", "Shared pick"]
    assert get_profile(engine, BROTHER).xbloom_login == "brother"
    command.downgrade(alembic_config(engine), "0006")
    with engine.connect() as connection:
        assert (
            connection.scalar(text("SELECT xbloom_login FROM profiles WHERE id = 'brother'"))
            is None
        )
    assert names(engine, HAKIM) == ["Hakim's omni", "Shared pick"]


# --- His name, from the hub's settings -------------------------------------------------------


def test_the_brothers_name_is_a_placeholder_until_it_is_set(db: Engine) -> None:
    name_the_brother(db, {})
    assert get_profile(db, BROTHER).name == "Brother"


def test_the_brothers_name_comes_from_the_setting(db: Engine) -> None:
    name_the_brother(db, {BROTHER_NAME_ENV: "  Placeholder Name  "})
    assert get_profile(db, BROTHER).name == "Placeholder Name"
    name_the_brother(db, {BROTHER_NAME_ENV: "Placeholder Name"})  # the same name: no change
    assert get_profile(db, BROTHER).name == "Placeholder Name"


def test_a_too_long_name_stops_the_hub(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        brother_name({BROTHER_NAME_ENV: "x" * 65})
    assert stopped.value.code == 78
    assert BROTHER_NAME_ENV in capsys.readouterr().err


def test_a_profile_name_must_have_one_to_64_characters(db: Engine) -> None:
    for bad in ("", "   ", "x" * 65):
        with pytest.raises(ValueError, match="1 to 64 characters"):
            rename_profile(db, BROTHER, bad)
    assert rename_profile(db, HAKIM, "Hakim").name == "Hakim"
