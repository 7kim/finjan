"""Warn before a brew that needs more water than a low tank has left (#39, NFR-23).

When the tank's low-water switch trips, about 270 ml is left. The hub adds up
a recipe's water and, while the tank reads low, warns before a brew that needs
more; the person can still go ahead. Everything runs on the simulated xBloom
Studio: how the real machine behaves when its tank reads low is still to check
(decision 0039). Every value is fake.
"""

import asyncio
from collections.abc import Iterator
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from finjan.api.app import API_PREFIX, create_app
from finjan.core.activity import ActivityAction
from finjan.core.brewing import (
    LOW_WATER_LEFT_ML,
    BrewFailure,
    BrewRequest,
    BrewStatus,
    ReadyResult,
    low_water_warning,
    warns_on_low_water,
)
from finjan.core.errors import BrewNotStartedError, ErrorCode
from finjan.core.ready import ReadyAnswer
from finjan.core.recipes import Bypass, Pour, PourPattern
from finjan.core.storage import migrate
from finjan.driver.interface import BrewErrorReason, EventKind
from finjan.driver.simulator import SimulatedDriver, SimulatedStudio
from tests.fake_hub import FROM_PI, PI, READY, READY_BODY, SeededHub, seeded_hub
from tests.sim_helpers import RECIPE
from tests.test_activity import entries
from tests.test_brew import RECIPE_ID, USUAL, USUAL_WATER_ML, brewer, keep_local_copy

BIG_ID = "big-1"
BIG = replace(
    USUAL,
    name="Big mug",
    ratio=20,
    pours=(
        *USUAL.pours,
        Pour(water_ml=60, temperature=92, pattern=PourPattern.CENTER, flow_ml_s=3.0),
    ),
)
BIG_WATER_ML = USUAL_WATER_ML + 60  # 300 ml: more than a low tank has left

ANYWAY = ReadyResult(brew_on_low_water=True)


async def go_ahead(_request: BrewRequest) -> ReadyResult:
    """A ready check where the person passed it and said to brew anyway."""
    return ANYWAY


async def plain_pass(_request: BrewRequest) -> None:
    """A ready check that passes with no go-ahead for a low tank."""


@pytest.fixture
def db(engine: Engine) -> Engine:
    migrate(engine)
    keep_local_copy(engine)
    keep_local_copy(engine, BIG, recipe_id=BIG_ID)
    return engine


def low_tank(*, refuses: bool = False) -> SimulatedStudio:
    studio = SimulatedStudio()
    studio.tank_reads_low(refuses=refuses)
    return studio


# --- The hub adds up a recipe's water -----------------------------------------------


def test_a_recipes_water_is_every_pour_and_the_bypass() -> None:
    assert USUAL.water_ml == USUAL_WATER_ML
    assert BIG.water_ml == BIG_WATER_ML
    with_bypass = replace(USUAL, bypass=Bypass(water_ml=40, temperature=92))
    assert with_bypass.water_ml == USUAL_WATER_ML + 40


@pytest.mark.parametrize(
    ("water_low", "recipe_ml", "warns"),
    [
        (True, LOW_WATER_LEFT_ML + 1, True),
        (True, LOW_WATER_LEFT_ML, False),  # exactly what is left: no warning
        (True, 120, False),
        (False, 900, False),
        (None, 900, False),  # no reading yet: the machine's own refusal still says so
    ],
)
def test_the_warning_compares_the_water_with_what_a_low_tank_has_left(
    water_low: bool | None, recipe_ml: float, warns: bool
) -> None:
    recipe = replace(
        USUAL,
        pours=(
            Pour(water_ml=recipe_ml, temperature=92, pattern=PourPattern.SPIRAL, flow_ml_s=3.0),
        ),
    )
    assert warns_on_low_water(recipe, water_low) is warns


def test_the_warning_says_the_water_needed_and_what_is_left() -> None:
    text = low_water_warning(300.0)
    assert "this brew needs 300 ml" in text
    assert f"about {LOW_WATER_LEFT_ML} ml left" in text
    assert "brew it anyway" in text
    assert "needs 312.5 ml" in low_water_warning(312.46)


# --- Before the brew, on the simulated machine ----------------------------------


def test_a_large_recipe_on_a_low_tank_warns_and_nothing_reaches_the_machine(db: Engine) -> None:
    studio = low_tank()
    run = asyncio.run(brewer(db, SimulatedDriver(studio), ready_check=plain_pass).brew(BIG_ID))

    assert run.started.status is BrewStatus.FAILED
    assert run.started.failure is BrewFailure.LOW_WATER_WARNING
    assert run.started.water_needed_ml == BIG_WATER_ML
    assert run.started.message == low_water_warning(BIG_WATER_ML)
    assert studio.received == []
    assert not studio.link_open


def test_a_small_recipe_on_a_low_tank_doesnt_warn_and_brews(db: Engine) -> None:
    studio = low_tank()

    async def scenario() -> BrewStatus:
        run = await brewer(db, SimulatedDriver(studio), ready_check=plain_pass).brew(RECIPE_ID)
        assert run.started.status is BrewStatus.STARTED
        async with asyncio.timeout(5):
            return (await run.ended()).status

    assert asyncio.run(scenario()) is BrewStatus.FINISHED
    assert studio.received == ["load_recipe", "start"]
    assert studio.water_left_ml == pytest.approx(LOW_WATER_LEFT_ML - USUAL_WATER_ML)


def test_a_full_tank_never_warns(db: Engine) -> None:
    studio = SimulatedStudio()

    async def scenario() -> BrewStatus:
        run = await brewer(db, SimulatedDriver(studio), ready_check=plain_pass).brew(BIG_ID)
        async with asyncio.timeout(5):
            return (await run.ended()).status

    assert asyncio.run(scenario()) is BrewStatus.FINISHED


def test_going_ahead_brews_and_the_tank_running_out_ends_it(db: Engine) -> None:
    # The machine takes the brew while it reads low, and pours until it is empty.
    studio = low_tank(refuses=False)

    async def scenario() -> tuple[BrewStatus, BrewStatus, BrewFailure | None, list[str]]:
        run = await brewer(db, SimulatedDriver(studio), ready_check=go_ahead).brew(BIG_ID)
        async with asyncio.timeout(5):
            ended = await run.ended()
        return run.started.status, ended.status, ended.failure, list(ended.machine_reasons)

    started, ended, failure, reasons = asyncio.run(scenario())
    assert started is BrewStatus.STARTED
    assert (ended, failure, reasons) == (BrewStatus.FAILED, BrewFailure.MACHINE_ERROR, ["no_water"])
    assert studio.water_left_ml == 0


def test_going_ahead_on_a_machine_that_refuses_shows_its_refusal(db: Engine) -> None:
    # Stage 1's model of the machine: it refuses any brew while it reads low.
    studio = low_tank(refuses=True)
    run = asyncio.run(brewer(db, SimulatedDriver(studio), ready_check=go_ahead).brew(BIG_ID))
    assert run.started.failure is BrewFailure.LOW_WATER
    assert run.started.machine_reasons == ("no_water",)
    assert studio.received == ["load_recipe"]


def test_the_warning_reads_the_tank_on_this_connect(db: Engine) -> None:
    # Filled since the last reading: the reading at the brew's own connect counts.
    studio = low_tank()
    studio.fill_tank()

    async def scenario() -> BrewStatus:
        run = await brewer(db, SimulatedDriver(studio), ready_check=plain_pass).brew(BIG_ID)
        async with asyncio.timeout(5):
            return (await run.ended()).status

    assert asyncio.run(scenario()) is BrewStatus.FINISHED


def test_off_the_home_screen_comes_before_the_water(db: Engine) -> None:
    studio = low_tank()
    studio.leave_standby()
    run = asyncio.run(brewer(db, SimulatedDriver(studio), ready_check=plain_pass).brew(BIG_ID))
    assert run.started.failure is BrewFailure.NOT_ON_STANDBY


# --- The simulator's tank ---------------------------------------------------------


def test_the_simulated_tank_reads_low_with_what_is_left_and_fills_again() -> None:
    studio = SimulatedStudio()
    studio.tank_reads_low(200)
    assert tank(studio) == (True, 200, False)
    studio.fill_tank()
    assert tank(studio) == (False, None, True)
    # The machine sends its switch on each change.
    switch = [e.detail for e in studio.emitted if e.kind is EventKind.WATER_LEVEL]
    assert switch == [{"low": True}, {"low": False}]


def tank(studio: SimulatedStudio) -> tuple[bool, float | None, bool]:
    """The switch, the water left and whether the machine refuses while low."""
    return studio.water_low, studio.water_left_ml, studio.refuses_when_low


def test_a_tank_cant_hold_less_than_nothing() -> None:
    with pytest.raises(ValueError, match="less than nothing"):
        SimulatedStudio().tank_reads_low(-1)


def test_an_empty_low_tank_ends_a_brew_at_its_first_pour() -> None:
    studio = SimulatedStudio()
    studio.tank_reads_low(0)

    async def scenario() -> list[object]:
        await studio_brew(studio)
        await studio.wait_until_idle()
        return [e.detail.get("reason") for e in studio.emitted if e.kind is EventKind.BREW_ERROR]

    assert asyncio.run(scenario()) == [BrewErrorReason.NO_WATER.value]


async def studio_brew(studio: SimulatedStudio) -> None:
    driver = SimulatedDriver(studio)
    await driver.load_recipe(RECIPE)
    await driver.start()


# --- Every surface, through the API --------------------------------------------------


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    hub = seeded_hub(engine)
    hub.studio.tank_reads_low()
    return hub


@pytest.fixture
def client(seeded: SeededHub) -> Iterator[TestClient]:
    with TestClient(create_app(seeded.hub, run_background=False), headers=FROM_PI) as test_client:
        yield test_client


def brew(client: TestClient, key: str, *, anyway: bool = False) -> dict[str, object]:
    ready = {**READY_BODY, "brew_on_low_water": True} if anyway else READY_BODY
    answer = client.post(
        f"{API_PREFIX}/brews",
        json={"recipe_id": "r-1", "ready": ready},
        headers={"Idempotency-Key": key},
    )
    body: dict[str, object] = answer.json()
    body["status_code"] = answer.status_code
    return body


def test_the_api_warns_with_the_water_needed_and_lets_the_person_go_ahead(
    client: TestClient,
) -> None:
    recipe = client.get(f"{API_PREFIX}/recipes").json()["recipes"][0]
    assert recipe["water_ml"] > LOW_WATER_LEFT_ML
    machine = client.get(f"{API_PREFIX}/machine").json()
    assert machine["water_left_when_low_ml"] == LOW_WATER_LEFT_ML

    warned = brew(client, "warned")
    assert warned["status_code"] == 409
    error = warned["error"]
    assert isinstance(error, dict)
    assert error["code"] == "low_water_warning"
    assert f"needs {recipe['water_ml']:g} ml" in error["message"]

    history = client.get(f"{API_PREFIX}/brews").json()["brews"]
    assert (history[0]["failure"], history[0]["water_needed_ml"]) == (
        "low_water_warning",
        recipe["water_ml"],
    )

    anyway = brew(client, "anyway", anyway=True)
    assert anyway["status_code"] == 202
    # It reached the machine this time: no warning, whatever the tank then does.
    newest = client.get(f"{API_PREFIX}/brews").json()["brews"][0]
    assert newest["id"] != history[0]["id"]
    assert newest["failure"] in {None, "machine_error"}


def test_the_go_ahead_is_logged_with_the_ready_check_answer(seeded: SeededHub) -> None:
    answer = replace(READY, brew_on_low_water=True)
    with pytest.raises(BrewNotStartedError):
        asyncio.run(seeded.hub.start_brew("r-1", "plain", source=PI, ready=READY))

    async def go_ahead_then_wait() -> None:
        await seeded.hub.start_brew("r-1", "anyway", source=PI, ready=answer)
        await seeded.studio.wait_until_idle()

    asyncio.run(go_ahead_then_wait())
    logged = [e for e in entries(seeded.hub._engine) if e.action is ActivityAction.BREW_REQUESTED]
    assert logged[-2].outcome == ErrorCode.LOW_WATER_WARNING
    assert logged[-1].detail is not None
    assert "brew even if the tank reads low" in logged[-1].detail


def test_an_ai_cant_go_ahead_on_its_own(client: TestClient) -> None:
    answer = client.post(
        f"{API_PREFIX}/brews",
        json={
            "recipe_id": "r-1",
            "ready": {"said_by": "ai", "in_place": [], "brew_on_low_water": True},
        },
        headers={
            "Idempotency-Key": "ai-alone",
            "Finjan-Surface": "gahwaji",
            "Finjan-AI": "gemini",
        },
    )
    assert answer.status_code == 403
    assert answer.json()["error"]["code"] == "ready_check_needs_a_person"


def test_the_ready_answer_without_a_go_ahead_says_nothing_about_water() -> None:
    assert "tank" not in READY.detail
    assert ReadyAnswer(READY.said_by, READY.in_place, brew_on_low_water=True).detail.endswith(
        "brew even if the tank reads low"
    )
