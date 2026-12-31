"""Hub API v1 (#18): the one error format, the models, and the background timer.

The contract tests in ``test_api_contract.py`` check the running API against
the OpenAPI document. These check the rest in-process. All values are fake.
"""

import asyncio
import logging
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from finjan.api.app import API_PREFIX, create_app
from finjan.api.errors import HTTP_STATUS, documented, install_error_handlers
from finjan.api.models import RecipeSummary, SyncRunSummary
from finjan.core.beans import BeanBagInvalidError, BeanBagNotFoundError
from finjan.core.brewing.brew import BrewNotRunningError, BrewNotStoppedError
from finjan.core.brewing.queue import (
    NotYourBrewToStopError,
    NotYourRequestError,
    RequestNotFoundError,
    RequestNotWaitingError,
    RequestStatus,
)
from finjan.core.care import CareInvalidError
from finjan.core.errors import (
    AiKeyRefusedError,
    AiLimitReachedError,
    AiNotConnectedError,
    AiUnavailableError,
    BlindTestNotNowError,
    BrewNotFoundError,
    BrewNotRateableError,
    BrewNotStartedError,
    CardClosedError,
    ConfirmNeededError,
    CoreError,
    DialInNotNowError,
    ErrorCode,
    FieldProblem,
    GuestMenuFullError,
    IdempotencyKeyReusedError,
    InvalidActivitySourceError,
    LowWaterError,
    MachineHeldError,
    NameTapOnlyOnThePiError,
    NoMachineError,
    NotOnGuestMenuError,
    NotOnStandbyError,
    NotOverTailscaleError,
    NotYourBrewError,
    NoUsualError,
    NoXBloomAccountError,
    OwnerOnlyError,
    OwnerSetupInvalidError,
    PhoneNotFoundError,
    PhoneNotSignedInError,
    PiOnlyError,
    ProfileKeepsNothingError,
    ProfileNotFoundError,
    QrCodeUnreadableError,
    RatingOutOfRangeError,
    ReadyCheckNeedsAPersonError,
    ReadyCheckNotAskedError,
    RecipeChangedError,
    SentRecipeGoneError,
    SharedRecipeNotFoundError,
    SharedRecipeUnreadableError,
    ShareLinkInvalidError,
    SignInCodeWrongError,
    SyncFailedError,
    ToolInputInvalidError,
    UndoTooLateError,
    XBloomUnavailableError,
)
from finjan.core.hub import Hub
from finjan.core.machine import DriverMachineStatus, MachineStatus, NoMachineDriver
from finjan.core.made_recipes import MadeRecipeNotFoundError, MadeRecipeVersionNotFoundError
from finjan.core.recipes import (
    CheckPoint,
    DripperType,
    LimitViolation,
    Pour,
    PourPattern,
    Recipe,
    RecipeRefusedError,
    RecipeSource,
)
from finjan.core.rinse import RinseNotNowError, WaterTestNotNowError
from finjan.core.supplies import SupplyChangedError
from finjan.core.sync import (
    LocalRecipe,
    LocalRecipeNotFoundError,
    RecipeNotBrewableError,
    SyncResult,
    SyncRun,
    SyncTrigger,
)
from finjan.core.taste import TasteNoteInvalidError, TasteNoteNotFoundError
from finjan.core.waters import WaterInvalidError, WaterNotFoundError
from finjan.driver.firmware import TESTED_FIRMWARE
from finjan.driver.simulator import SimulatedDriver
from tests.fake_hub import FAKE_INFO, FAKE_PASSWORD, FROM_PI, FakeSync, seeded_hub

RECIPE = Recipe(
    name="House omni",
    dripper=DripperType.OMNI,
    dose_g=20.0,
    ratio=16.0,
    grind=50,
    grinder_speed_rpm=100,
    pours=(Pour(water_ml=240.0, temperature=93, pattern=PourPattern.SPIRAL, flow_ml_s=3.0),),
)
REFUSED = RecipeRefusedError(
    RECIPE,
    (LimitViolation("dose for the omni dripper", "20 g", "5 to 18 g, whole numbers"),),
    CheckPoint.SEND,
    RecipeSource.BUTTON,
)

# Every core error, as a core action would raise it, with the code and status it gets.
CORE_ERRORS: list[tuple[CoreError, ErrorCode, int]] = [
    (REFUSED, ErrorCode.RECIPE_OUTSIDE_LIMITS, 422),
    (RecipeNotBrewableError("Odd one", "grind is 12.5"), ErrorCode.RECIPE_NOT_BREWABLE, 409),
    (LocalRecipeNotFoundError("There is no local copy."), ErrorCode.RECIPE_NOT_FOUND, 404),
    (MadeRecipeNotFoundError("hakim", 4), ErrorCode.RECIPE_NOT_FOUND, 404),
    (MadeRecipeVersionNotFoundError(4, 9), ErrorCode.RECIPE_VERSION_NOT_FOUND, 404),
    (NotOnStandbyError(), ErrorCode.NOT_ON_STANDBY, 409),
    (MachineHeldError(), ErrorCode.MACHINE_HELD, 409),
    (LowWaterError(320.0), ErrorCode.LOW_WATER, 409),
    (SyncFailedError("xBloom couldn't be reached."), ErrorCode.SYNC_FAILED, 502),
    (RequestNotFoundError(7), ErrorCode.BREW_REQUEST_NOT_FOUND, 404),
    (NotYourRequestError(7), ErrorCode.NOT_YOUR_BREW_REQUEST, 403),
    (
        RequestNotWaitingError(7, RequestStatus.RUNNING),
        ErrorCode.BREW_REQUEST_NOT_WAITING,
        409,
    ),
    (
        BrewNotStartedError(ErrorCode.LOW_WATER, "The water tank is low.", ("no_water",), 7),
        ErrorCode.LOW_WATER,
        409,
    ),
    (NoMachineError(), ErrorCode.MACHINE_UNAVAILABLE, 503),
    (IdempotencyKeyReusedError("r-2"), ErrorCode.IDEMPOTENCY_KEY_REUSED, 422),
    (BrewNotFoundError(9), ErrorCode.BREW_NOT_FOUND, 404),
    (ProfileNotFoundError("cousin"), ErrorCode.PROFILE_NOT_FOUND, 404),
    (ProfileKeepsNothingError("Guest"), ErrorCode.PROFILE_KEEPS_NOTHING, 409),
    (InvalidActivitySourceError("mcp names no AI."), ErrorCode.INVALID_ACTIVITY_SOURCE, 422),
    (NoXBloomAccountError("Brother"), ErrorCode.NO_XBLOOM_ACCOUNT, 409),
    (
        ReadyCheckNeedsAPersonError("An AI decided it alone."),
        ErrorCode.READY_CHECK_NEEDS_A_PERSON,
        403,
    ),
    (ReadyCheckNotAskedError(4), ErrorCode.READY_CHECK_NOT_ASKED, 409),
    (PhoneNotSignedInError(), ErrorCode.PHONE_NOT_SIGNED_IN, 401),
    (SignInCodeWrongError("hakim"), ErrorCode.SIGN_IN_CODE_WRONG, 403),
    (PhoneNotFoundError(7), ErrorCode.PHONE_NOT_FOUND, 404),
    (PiOnlyError(), ErrorCode.PI_ONLY, 403),
    (NameTapOnlyOnThePiError(), ErrorCode.PI_ONLY, 403),
    (NotOverTailscaleError(), ErrorCode.NOT_OVER_TAILSCALE, 403),
    (NoUsualError("Hakim"), ErrorCode.NO_USUAL, 409),
    (BrewNotRunningError(7), ErrorCode.BREW_NOT_RUNNING, 409),
    (NotYourBrewToStopError(7), ErrorCode.NOT_YOUR_BREW_TO_STOP, 403),
    (BrewNotStoppedError(7, "The machine didn't answer."), ErrorCode.BREW_NOT_STOPPED, 502),
    (BeanBagNotFoundError(7), ErrorCode.BEAN_BAG_NOT_FOUND, 404),
    (
        BeanBagInvalidError((FieldProblem("weight_g", "must be more than 0 g"),)),
        ErrorCode.BEAN_BAG_INVALID,
        422,
    ),
    (CareInvalidError("days", "must be from 1 to 30"), ErrorCode.CARE_INVALID, 422),
    (SupplyChangedError(), ErrorCode.SUPPLY_CHANGED, 409),
    (RinseNotNowError("It is off."), ErrorCode.RINSE_NOT_NOW, 409),
    (WaterTestNotNowError("It brews."), ErrorCode.MACHINE_BUSY, 409),
    (WaterNotFoundError(7), ErrorCode.WATER_NOT_FOUND, 404),
    (WaterInvalidError("is already on the list"), ErrorCode.WATER_INVALID, 422),
    (ShareLinkInvalidError("Not a share link."), ErrorCode.SHARE_LINK_INVALID, 422),
    (SharedRecipeNotFoundError("No recipe there."), ErrorCode.SHARED_RECIPE_NOT_FOUND, 404),
    (XBloomUnavailableError("xBloom is down."), ErrorCode.XBLOOM_UNAVAILABLE, 502),
    (QrCodeUnreadableError(), ErrorCode.QR_CODE_UNREADABLE, 422),
    (SharedRecipeUnreadableError(("pour 1",)), ErrorCode.SHARED_RECIPE_UNREADABLE, 422),
    (BrewNotRateableError(7, started=True), ErrorCode.BREW_NOT_RATEABLE, 409),
    (BrewNotRateableError(7, started=False), ErrorCode.BREW_NOT_RATEABLE, 409),
    (NotYourBrewError(7), ErrorCode.NOT_YOUR_BREW, 403),
    (RatingOutOfRangeError(9, 1, 5), ErrorCode.RATING_OUT_OF_RANGE, 422),
    (NotOnGuestMenuError("r-9"), ErrorCode.NOT_ON_GUEST_MENU, 404),
    (GuestMenuFullError(6), ErrorCode.GUEST_MENU_FULL, 409),
    (OwnerOnlyError(), ErrorCode.OWNER_ONLY, 403),
    (OwnerSetupInvalidError("Not saved."), ErrorCode.OWNER_SETUP_INVALID, 422),
    (TasteNoteNotFoundError(7), ErrorCode.TASTE_NOTE_NOT_FOUND, 404),
    (TasteNoteInvalidError("is empty"), ErrorCode.TASTE_NOTE_INVALID, 422),
    (ConfirmNeededError(), ErrorCode.CONFIRM_NEEDED, 403),
    (CardClosedError(), ErrorCode.CARD_CLOSED, 409),
    (UndoTooLateError(), ErrorCode.UNDO_TOO_LATE, 409),
    (DialInNotNowError("Rate it first."), ErrorCode.DIAL_IN_NOT_NOW, 409),
    (BlindTestNotNowError("Not now."), ErrorCode.BLIND_TEST_NOT_NOW, 409),
    (RecipeChangedError(), ErrorCode.RECIPE_CHANGED, 409),
    (SentRecipeGoneError(), ErrorCode.SENT_RECIPE_GONE, 409),
    (AiNotConnectedError(), ErrorCode.AI_NOT_CONNECTED, 409),
    (
        ToolInputInvalidError([FieldProblem("recipe_id", "Field required")]),
        ErrorCode.INVALID_REQUEST,
        422,
    ),
    (AiKeyRefusedError(), ErrorCode.AI_KEY_REFUSED, 422),
    (AiLimitReachedError(), ErrorCode.AI_LIMIT_REACHED, 502),
    (AiUnavailableError(), ErrorCode.AI_UNAVAILABLE, 502),
]


def app_raising(error: BaseException) -> FastAPI:
    """A bare app whose one route raises ``error``, with the API's error handlers."""
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/boom")
    def boom() -> None:
        raise error

    return app


@pytest.fixture
def client(engine: Engine) -> Iterator[TestClient]:
    seeded = seeded_hub(engine)
    with TestClient(create_app(seeded.hub, run_background=False), headers=FROM_PI) as test_client:
        yield test_client


# --- One error format -------------------------------------------------------


@pytest.mark.parametrize(
    ("error", "code", "status"), CORE_ERRORS, ids=[str(c) for _, c, _ in CORE_ERRORS]
)
def test_each_core_error_keeps_its_code_and_message(
    error: CoreError, code: ErrorCode, status: int
) -> None:
    response = TestClient(app_raising(error)).get("/boom")
    assert response.status_code == status
    expected: dict[str, object] = {
        "code": code,
        "message": error.message,
        "details": list(error.details),
    }
    if error.fields:
        expected["fields"] = [{"field": f.field, "message": f.message} for f in error.fields]
    assert response.json() == {"error": expected}


def test_limits_error_lists_each_failed_setting() -> None:
    body = TestClient(app_raising(REFUSED)).get("/boom").json()
    assert body["error"]["details"] == [
        "dose for the omni dripper is 20 g; allowed 5 to 18 g, whole numbers"
    ]


def test_low_water_message_says_how_much_water_is_needed() -> None:
    assert "needs 320 ml" in LowWaterError(320.0).message


def test_every_code_has_an_http_status() -> None:
    assert set(HTTP_STATUS) == set(ErrorCode)


def test_every_core_error_class_has_a_code() -> None:
    def subclasses(cls: type[CoreError]) -> list[type[CoreError]]:
        found: list[type[CoreError]] = []
        for sub in cls.__subclasses__():
            found += [sub, *subclasses(sub)]
        return found

    classes = subclasses(CoreError)
    assert {type(error) for error, _, _ in CORE_ERRORS} == set(classes)
    for cls in classes:
        assert isinstance(cls.code, ErrorCode), cls.__name__


def test_unexpected_error_is_internal_and_hides_the_details(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = TestClient(
        app_raising(RuntimeError(f"leaked {FAKE_PASSWORD}")), raise_server_exceptions=False
    )
    with caplog.at_level(logging.ERROR):
        response = client.get("/boom")
    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "internal_error"
    assert body["error"]["details"] == []
    assert FAKE_PASSWORD not in response.text
    assert "RuntimeError" not in response.text


def test_unknown_address_is_not_found(client: TestClient) -> None:
    response = client.get(f"{API_PREFIX}/nothing-here")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_wrong_method_is_not_allowed(client: TestClient) -> None:
    response = client.delete(f"{API_PREFIX}/recipes")
    assert response.status_code == 405
    assert response.json()["error"]["code"] == "method_not_allowed"
    assert "GET" in response.headers["allow"]


def test_invalid_request_names_the_field(client: TestClient) -> None:
    response = client.get(f"{API_PREFIX}/recipes/{'x' * 65}")
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "invalid_request"
    assert error["details"][0].startswith("path.recipe_id: ")


def test_documented_groups_codes_by_status() -> None:
    responses = documented(ErrorCode.MACHINE_HELD, ErrorCode.LOW_WATER)
    assert sorted(responses) == [409, 500]
    assert "`machine_held`, `low_water`" in responses[409]["description"]


# --- Routes -----------------------------------------------------------------


def test_routes_call_core_and_return_its_results(client: TestClient) -> None:
    assert client.get(f"{API_PREFIX}/health").json()["status"] == "ok"
    listed = client.get(f"{API_PREFIX}/recipes").json()
    assert [r["id"] for r in listed["recipes"]] == ["r-1", "r-2"]
    detail = client.get(f"{API_PREFIX}/recipes/r-1").json()
    assert detail["settings"]["pours"][0] == {
        "water_ml": 150.0,
        "temperature": 93,
        "pattern": "spiral",
        "flow_ml_s": 3.0,
        "pause_s": 0,
        "agitate_before": False,
        "agitate_after": False,
    }


def test_times_are_utc(client: TestClient) -> None:
    recipe = client.get(f"{API_PREFIX}/recipes").json()["recipes"][0]
    assert datetime.fromisoformat(recipe["changed_at"]).utcoffset() is not None


def test_naive_database_times_are_read_as_utc() -> None:
    naive = datetime(2026, 12, 27, 6, 0)
    run = SyncRun("hakim", "timer", naive, naive, True, None, 1, 1, 0, 0, 0, 0)
    assert SyncRunSummary.from_core(run).started_at == naive.replace(tzinfo=UTC)
    local = LocalRecipe("hakim", "r-1", RECIPE, True, None, True, naive, naive)
    assert RecipeSummary.from_core(local).changed_at.tzinfo == UTC


def test_sync_failure_is_sync_failed(engine: Engine) -> None:
    seeded = seeded_hub(engine)
    seeded.account.go_offline()
    with TestClient(create_app(seeded.hub, run_background=False), headers=FROM_PI) as test_client:
        response = test_client.post(f"{API_PREFIX}/recipes/sync")
    assert response.status_code == 502
    error = response.json()["error"]
    assert error["code"] == "sync_failed"
    assert error["details"] == ["xBloom couldn't be reached. Check the internet."]
    # The local copies are still there.
    with TestClient(create_app(seeded.hub, run_background=False), headers=FROM_PI) as test_client:
        assert len(test_client.get(f"{API_PREFIX}/recipes").json()["recipes"]) == 2


def test_machine_status_before_the_driver_is_wired(engine: Engine) -> None:
    hub = Hub(
        engine, FakeSync(SyncResult("hakim", SyncTrigger.ON_DEMAND, ok=True)), NoMachineDriver()
    )
    with TestClient(create_app(hub, run_background=False)) as test_client:
        assert test_client.get(f"{API_PREFIX}/machine").json() == {
            "connected": False,
            "firmware": None,
            "firmware_warning": None,
            "link": None,
            "busy": False,
            "water_low": None,
            "water_left_when_low_ml": 270,
        }


def test_machine_status_comes_from_core(engine: Engine) -> None:
    seeded = seeded_hub(engine)
    seeded.machine.status = MachineStatus(connected=True, firmware="V12.0D.600", busy=True)
    with TestClient(create_app(seeded.hub, run_background=False), headers=FROM_PI) as test_client:
        assert test_client.get(f"{API_PREFIX}/machine").json() == {
            "connected": True,
            "firmware": "V12.0D.600",
            "firmware_warning": (
                "The machine runs firmware V12.0D.600. Finjan was tested on V12.0D.500, so a "
                "brew may be refused or behave differently. You don't need to change the firmware."
            ),
            "link": None,
            "busy": True,
            "water_low": None,
            "water_left_when_low_ml": 270,
        }


# --- The background timer ---------------------------------------------------


def test_the_app_runs_the_sync_timer_while_it_runs(engine: Engine) -> None:
    sync = FakeSync(SyncResult("hakim", SyncTrigger.ON_DEMAND, ok=True))
    hub = Hub(engine, sync, NoMachineDriver(), about=lambda: FAKE_INFO)
    with TestClient(create_app(hub)) as test_client:
        assert test_client.get(f"{API_PREFIX}/health").status_code == 200
        assert test_client.portal is not None
        test_client.portal.call(asyncio.sleep, 0)
        assert sync.timer_started.is_set()
    assert sync.timer_cancelled


def test_the_timer_can_be_left_off(engine: Engine) -> None:
    sync = FakeSync(SyncResult("hakim", SyncTrigger.ON_DEMAND, ok=True))
    hub = Hub(engine, sync, NoMachineDriver(), about=lambda: FAKE_INFO)
    with TestClient(create_app(hub, run_background=False)) as test_client:
        assert test_client.portal is not None
        test_client.portal.call(asyncio.sleep, 0)
    assert not sync.timer_started.is_set()


def test_machine_status_from_the_simulator(engine: Engine) -> None:
    driver = SimulatedDriver()
    sync = FakeSync(SyncResult("hakim", SyncTrigger.ON_DEMAND, ok=True))
    hub = Hub(engine, sync, DriverMachineStatus(driver), about=lambda: FAKE_INFO)
    with TestClient(create_app(hub, run_background=False)) as test_client:
        assert test_client.get(f"{API_PREFIX}/machine").json()["connected"] is False
        assert test_client.portal is not None
        test_client.portal.call(driver.connect)
        assert test_client.get(f"{API_PREFIX}/machine").json() == {
            "connected": True,
            "firmware": TESTED_FIRMWARE,
            "firmware_warning": None,
            "link": "connected",
            "busy": False,
            "water_low": False,
            "water_left_when_low_ml": 270,
        }
        driver.studio.water_low = True
        assert test_client.get(f"{API_PREFIX}/machine").json()["water_low"] is True
        test_client.portal.call(driver.disconnect)
