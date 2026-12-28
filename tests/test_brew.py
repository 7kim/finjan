"""Brew a synced recipe (FR-01, #15), against the simulated xBloom Studio.

Each test puts a local copy of a recipe in a fresh database, as a sync would,
and brews it through the simulated driver, or through the real xBloom driver
on a simulated link where the machine's own refusal matters.
"""

import asyncio
import socket
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from finjan.core.brewing import (
    GO_TO_HOME_SCREEN,
    Brewer,
    BrewFailure,
    BrewRecord,
    BrewRequest,
    BrewRun,
    BrewStatus,
    NotReadyError,
    get_brew,
    list_brews,
)
from finjan.core.recipes import Bypass, DripperType, Pour, PourPattern, Recipe
from finjan.core.storage import BrewRow, SyncedRecipeRow, migrate
from finjan.core.sync.local import DEFAULT_PROFILE, recipe_to_json
from finjan.driver.interface import BrewErrorReason, CommandRefusal, MachineDriver
from finjan.driver.link import NotificationHandler
from finjan.driver.recipe import BrewPlan
from finjan.driver.simulator import (
    BrewTiming,
    SimulatedDriver,
    SimulatedLink,
    SimulatedStudio,
    simulated_link_factory,
)
from finjan.driver.xbloom_driver import XBloomDriver

RECIPE_ID = "acct-1"
NOW = datetime(2026, 12, 27, 7, 0, tzinfo=UTC)

USUAL = Recipe(
    name="Morning Omni",
    dripper=DripperType.OMNI,
    dose_g=15,
    ratio=16,
    grind=40,
    grinder_speed_rpm=90,
    pours=(
        Pour(water_ml=45, temperature=92, pattern=PourPattern.SPIRAL, flow_ml_s=3.0, pause_s=10),
        Pour(water_ml=95, temperature=92, pattern=PourPattern.SPIRAL, flow_ml_s=3.0, pause_s=10),
        Pour(water_ml=100, temperature=92, pattern=PourPattern.SPIRAL, flow_ml_s=3.0),
    ),
)
USUAL_WATER_ML = 240


@pytest.fixture
def db(engine: Engine) -> Engine:
    migrate(engine)
    return engine


def keep_local_copy(
    engine: Engine,
    recipe: Recipe = USUAL,
    *,
    recipe_id: str = RECIPE_ID,
    brewable: bool = True,
    reason: str | None = None,
) -> None:
    """Save a local copy of ``recipe``, as the sync (#14) does."""
    with Session(engine) as session:
        session.add(
            SyncedRecipeRow(
                profile=DEFAULT_PROFILE,
                account_recipe_id=recipe_id,
                name=recipe.name,
                recipe=recipe_to_json(recipe),
                brewable=brewable,
                not_brewable_reason=reason,
                in_account=True,
                first_synced_at=NOW,
                last_seen_at=NOW,
                changed_at=NOW,
            )
        )
        session.commit()


def brewer(engine: Engine, driver: MachineDriver, **kwargs: object) -> Brewer:
    return Brewer(engine, driver, clock=lambda: NOW, **kwargs)  # type: ignore[arg-type]


def brew_to_the_end(
    engine: Engine, driver: MachineDriver, recipe_id: str = RECIPE_ID
) -> tuple[BrewRun, BrewRecord]:
    async def scenario() -> tuple[BrewRun, BrewRecord]:
        run = await brewer(engine, driver).brew(recipe_id)
        async with asyncio.timeout(5):
            return run, await run.ended()

    return asyncio.run(scenario())


def real_driver(studio: SimulatedStudio) -> XBloomDriver:
    return XBloomDriver(simulated_link_factory(studio))


# --- A good brew --------------------------------------------------------------


@pytest.mark.parametrize("which", ["simulated", "real on a simulated link"])
def test_a_good_brew_starts_finishes_and_is_saved(db: Engine, which: str) -> None:
    keep_local_copy(db)
    studio = SimulatedStudio()
    driver = SimulatedDriver(studio) if which == "simulated" else real_driver(studio)

    run, ended = brew_to_the_end(db, driver)

    assert run.started.status is BrewStatus.STARTED
    assert run.started.ok
    assert run.started.started_at == NOW
    assert run.started.ended_at is None
    assert ended.status is BrewStatus.FINISHED
    assert ended.ok
    assert ended.failure is None
    assert ended.message is None
    assert ended.grams is not None
    assert ended.grams > 0
    # The real driver times the brew by the clock, and the simulator runs it at once.
    assert ended.seconds is not None
    assert ended.ended_at == NOW
    assert ended.recipe_name == "Morning Omni"
    assert ended.firmware_version == studio.firmware_version
    # Load and start, as two steps, each once.
    assert studio.received == ["load_recipe", "start"]
    assert not studio.link_open
    assert get_brew(db, run.brew_id) == ended
    assert list_brews(db) == [ended]


def test_the_recipe_sent_is_the_checked_local_copy(db: Engine) -> None:
    keep_local_copy(db)
    studio = SimulatedStudio()

    run, _ = brew_to_the_end(db, SimulatedDriver(studio))

    with Session(db) as session:
        assert session.get_one(BrewRow, run.brew_id).recipe == recipe_to_json(USUAL)


class SlowLink(SimulatedLink):
    """A simulated link that waits for each answer, as the real one does."""

    def __init__(self, studio: SimulatedStudio, on_notification: NotificationHandler) -> None:
        super().__init__(studio, on_notification)
        self.names: list[str] = []
        """The recipes sent over this link, in order."""

    async def send_recipe(self, plan: BrewPlan, timeout_s: float) -> None:
        self.names.append(plan.name)
        await asyncio.sleep(0.02)
        await super().send_recipe(plan, timeout_s)

    async def send_start(self, timeout_s: float) -> None:
        await asyncio.sleep(0.02)
        await super().send_start(timeout_s)


def test_two_brews_at_once_brew_the_one_history_names(db: Engine) -> None:
    """The second gets the busy refusal and the first is followed to its end (#116)."""
    small = replace(USUAL, name="Small cup", pours=(replace(USUAL.pours[0], water_ml=240),))
    keep_local_copy(db)
    keep_local_copy(db, small, recipe_id="acct-2")
    # Slow enough that the first brew still runs when the second asks.
    studio = SimulatedStudio(timing=BrewTiming(wall_s_per_s=0.005))
    links: list[SlowLink] = []

    def make(on_notification: NotificationHandler) -> SlowLink:
        links.append(SlowLink(studio, on_notification))
        return links[-1]

    async def scenario() -> tuple[BrewRecord, BrewRecord]:
        both = brewer(db, XBloomDriver(make))
        first, second = await asyncio.gather(both.brew(RECIPE_ID), both.brew("acct-2"))
        assert studio.brewing
        assert studio.has_link(links[0])
        async with asyncio.timeout(5):
            return await first.ended(), await second.ended()

    first, second = asyncio.run(scenario())
    assert first.status is BrewStatus.FINISHED
    assert second.status is BrewStatus.FAILED
    assert second.failure is BrewFailure.MACHINE_BUSY
    assert studio.received == ["load_recipe", "start"]
    assert links[0].names == [first.recipe_name] == [USUAL.name]


def test_history_lists_newest_first_and_by_profile(db: Engine) -> None:
    keep_local_copy(db)
    first, _ = brew_to_the_end(db, SimulatedDriver())
    second, _ = brew_to_the_end(db, SimulatedDriver())

    assert [record.id for record in list_brews(db)] == [second.brew_id, first.brew_id]
    assert [record.id for record in list_brews(db, profile=DEFAULT_PROFILE, limit=1)] == [
        second.brew_id
    ]
    assert list_brews(db, profile="brother") == []


# --- Not on standby -----------------------------------------------------------


def test_not_on_standby_asks_to_go_back_to_the_home_screen(db: Engine) -> None:
    keep_local_copy(db)
    studio = SimulatedStudio()
    studio.leave_standby()

    run, ended = brew_to_the_end(db, SimulatedDriver(studio))

    assert run.started.status is BrewStatus.FAILED
    assert run.started.failure is BrewFailure.NOT_ON_STANDBY
    assert run.started.message == GO_TO_HOME_SCREEN
    assert "home screen" in GO_TO_HOME_SCREEN
    assert ended == run.started
    # Checked before anything was sent.
    assert studio.received == []
    assert not studio.link_open


def test_a_refusal_for_the_screen_gets_the_same_message(db: Engine) -> None:
    # The real driver can't see the screen before sending, so the machine's
    # own refusal of the recipe is the standby check.
    keep_local_copy(db)
    studio = SimulatedStudio()
    studio.leave_standby()

    run, _ = brew_to_the_end(db, real_driver(studio))

    assert run.started.failure is BrewFailure.NOT_ON_STANDBY
    assert run.started.message == GO_TO_HOME_SCREEN
    assert run.started.machine_reasons == ("not_on_home_screen",)
    assert studio.received == ["load_recipe"]
    assert studio.accepted == []


def test_a_busy_machine_is_not_sent_anything(db: Engine) -> None:
    keep_local_copy(db)
    studio = SimulatedStudio()
    studio.busy_elsewhere = True

    run, _ = brew_to_the_end(db, SimulatedDriver(studio))

    assert run.started.failure is BrewFailure.MACHINE_BUSY
    assert run.started.message is not None
    assert "busy" in run.started.message
    assert studio.received == []


# --- Low water ----------------------------------------------------------------


@pytest.mark.parametrize("which", ["simulated", "real on a simulated link"])
def test_low_water_shows_the_refusal_with_the_water_needed(db: Engine, which: str) -> None:
    keep_local_copy(db)
    studio = SimulatedStudio()
    studio.water_low = True
    driver = SimulatedDriver(studio) if which == "simulated" else real_driver(studio)

    run, ended = brew_to_the_end(db, driver)

    assert ended == run.started
    assert ended.status is BrewStatus.FAILED
    assert ended.failure is BrewFailure.LOW_WATER
    assert ended.water_needed_ml == USUAL_WATER_ML
    assert ended.machine_reasons == ("no_water",)
    assert ended.message is not None
    assert f"needs {USUAL_WATER_ML} ml" in ended.message
    assert "270 ml" in ended.message
    # Refused at load: no start was sent, and the load wasn't sent again.
    assert studio.received == ["load_recipe"]


def test_low_water_off_standby_gives_both_reasons(db: Engine) -> None:
    keep_local_copy(db)
    studio = SimulatedStudio()
    studio.water_low = True
    studio.leave_standby()

    run, _ = brew_to_the_end(db, real_driver(studio))

    assert run.started.failure is BrewFailure.NOT_ON_STANDBY
    assert set(run.started.machine_reasons) == {"no_water", "not_on_home_screen"}
    assert run.started.message is not None
    assert GO_TO_HOME_SCREEN in run.started.message
    assert f"needs {USUAL_WATER_ML} ml" in run.started.message


# --- Machine problems: stop and report, never retry -----------------------------


@pytest.mark.parametrize("which", ["simulated", "real on a simulated link"])
def test_a_machine_fault_is_saved_and_not_retried(db: Engine, which: str) -> None:
    keep_local_copy(db)
    studio = SimulatedStudio()
    studio.fault_at_pour(2, BrewErrorReason.NO_BEANS)
    driver = SimulatedDriver(studio) if which == "simulated" else real_driver(studio)

    async def scenario() -> tuple[BrewRun, BrewRecord]:
        run = await brewer(db, driver).brew(RECIPE_ID)
        async with asyncio.timeout(5):
            ended = await run.ended()
        await asyncio.sleep(0.05)  # time for any retry to show
        return run, ended

    run, ended = asyncio.run(scenario())

    assert run.started.status is BrewStatus.STARTED
    assert ended.status is BrewStatus.FAILED
    assert ended.failure is BrewFailure.MACHINE_ERROR
    assert ended.machine_reasons == ("no_beans",)
    assert ended.message is not None
    assert "no beans" in ended.message
    assert "won't try again" in ended.message
    assert studio.received == ["load_recipe", "start"]


@pytest.mark.parametrize("command", ["load_recipe", "start"])
def test_no_answer_is_reported_and_not_sent_again(db: Engine, command: str) -> None:
    keep_local_copy(db)
    studio = SimulatedStudio()
    studio.stay_silent_next(command)

    run, ended = brew_to_the_end(db, real_driver(studio))

    assert ended == run.started
    assert ended.failure is BrewFailure.NO_REPLY
    assert ended.message is not None
    assert "didn't answer" in ended.message
    assert studio.received.count(command) == 1
    assert studio.received[-1] == command


def test_another_refusal_is_reported(db: Engine) -> None:
    keep_local_copy(db)
    studio = SimulatedStudio()
    studio.refuse_next(CommandRefusal.NOT_READY, "start")

    run, _ = brew_to_the_end(db, SimulatedDriver(studio))

    assert run.started.failure is BrewFailure.MACHINE_REFUSED
    assert run.started.machine_reasons == ("not_ready",)
    assert studio.received == ["load_recipe", "start"]


def test_a_held_link_is_reported(db: Engine) -> None:
    keep_local_copy(db)
    studio = SimulatedStudio()
    studio.hold_link()

    run, _ = brew_to_the_end(db, SimulatedDriver(studio))

    assert run.started.failure is BrewFailure.MACHINE_HELD
    assert run.started.message is not None
    assert "held by another device" in run.started.message
    assert studio.received == []


def test_a_dropped_link_during_the_brew_is_reported(db: Engine) -> None:
    keep_local_copy(db)
    studio = SimulatedStudio()
    studio.at_pour(2, lambda machine: machine.drop_link())

    run, ended = brew_to_the_end(db, SimulatedDriver(studio))

    assert run.started.status is BrewStatus.STARTED
    assert ended.status is BrewStatus.FAILED
    assert ended.failure is BrewFailure.LINK_LOST
    assert studio.received == ["load_recipe", "start"]


def test_a_brew_stopped_by_finjan_is_saved_as_stopped(db: Engine) -> None:
    keep_local_copy(db)
    studio = SimulatedStudio()
    driver = SimulatedDriver(studio)

    async def scenario() -> BrewRecord:
        run = await brewer(db, driver).brew(RECIPE_ID)
        await driver.stop()
        async with asyncio.timeout(5):
            return await run.ended()

    ended = asyncio.run(scenario())

    assert ended.status is BrewStatus.STOPPED
    assert ended.message == "Finjan stopped the brew."
    assert not ended.ok


def test_a_recipe_the_driver_cant_send_yet_is_reported(db: Engine) -> None:
    keep_local_copy(db, replace(USUAL, bypass=Bypass(water_ml=50, temperature=92)))
    studio = SimulatedStudio()

    run, _ = brew_to_the_end(db, real_driver(studio))

    assert run.started.failure is BrewFailure.RECIPE_NOT_SUPPORTED
    assert studio.received == []


# --- The recipe and its limits ------------------------------------------------


def test_no_local_copy_is_reported(db: Engine) -> None:
    studio = SimulatedStudio()

    run, _ = brew_to_the_end(db, SimulatedDriver(studio), recipe_id="missing")

    assert run.started.failure is BrewFailure.NO_LOCAL_COPY
    assert run.started.recipe_name is None
    assert studio.link_opens == 0


def test_a_copy_that_failed_the_check_at_sync_is_not_sent(db: Engine) -> None:
    keep_local_copy(db, brewable=False, reason="grind is 99; allowed 1 to 80")
    studio = SimulatedStudio()

    run, _ = brew_to_the_end(db, SimulatedDriver(studio))

    assert run.started.failure is BrewFailure.NOT_BREWABLE
    assert run.started.message is not None
    assert "grind is 99" in run.started.message
    assert studio.link_opens == 0


def test_the_limits_check_runs_again_before_sending(db: Engine) -> None:
    # Brewable at sync, outside the limits now (as after a limits change).
    keep_local_copy(db, replace(USUAL, dose_g=500))
    studio = SimulatedStudio()

    run, _ = brew_to_the_end(db, SimulatedDriver(studio))

    assert run.started.failure is BrewFailure.LIMITS
    assert run.started.message is not None
    assert "wasn't sent" in run.started.message
    assert "dose" in run.started.message
    assert studio.link_opens == 0


# --- The ready check's place (stage 2, #28) -------------------------------------


def test_a_ready_check_can_stop_the_brew_before_the_machine(db: Engine) -> None:
    keep_local_copy(db)
    studio = SimulatedStudio()
    seen: list[BrewRequest] = []

    async def not_ready(request: BrewRequest) -> None:
        seen.append(request)
        msg = "Put a cup under the dripper."
        raise NotReadyError(msg)

    async def scenario() -> BrewRun:
        return await brewer(db, SimulatedDriver(studio), ready_check=not_ready).brew(RECIPE_ID)

    run = asyncio.run(scenario())

    assert run.started.failure is BrewFailure.NOT_READY
    assert run.started.message == "Put a cup under the dripper."
    assert seen[0].recipe.recipe == USUAL
    assert seen[0].brew_id == run.brew_id
    assert studio.link_opens == 0


def test_a_ready_check_that_passes_lets_the_brew_go_on(db: Engine) -> None:
    keep_local_copy(db)
    calls: list[str] = []

    async def ready(request: BrewRequest) -> None:
        calls.append(request.account_recipe_id)

    async def scenario() -> BrewRecord:
        run = await brewer(db, SimulatedDriver(), ready_check=ready).brew(RECIPE_ID)
        async with asyncio.timeout(5):
            return await run.ended()

    assert asyncio.run(scenario()).status is BrewStatus.FINISHED
    assert calls == [RECIPE_ID]


# --- Offline (NFR-06) -----------------------------------------------------------


@pytest.fixture
def no_internet(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unplug the internet: no name lookups and no outgoing connections."""

    def unplugged(*_args: object, **_kwargs: object) -> None:
        msg = "the internet is unplugged"
        raise OSError(msg)

    monkeypatch.setattr(socket, "getaddrinfo", unplugged)
    monkeypatch.setattr(socket, "create_connection", unplugged)
    monkeypatch.setattr(socket.socket, "connect", unplugged)
    monkeypatch.setattr(socket.socket, "connect_ex", unplugged)


@pytest.mark.usefixtures("no_internet")
def test_brewing_works_with_the_internet_unplugged(db: Engine) -> None:
    with pytest.raises(OSError, match="unplugged"):
        socket.create_connection(("example.com", 443))
    keep_local_copy(db)
    studio = SimulatedStudio()

    run, ended = brew_to_the_end(db, real_driver(studio))

    assert run.started.status is BrewStatus.STARTED
    assert ended.status is BrewStatus.FINISHED
