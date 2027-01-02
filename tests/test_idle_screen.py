"""The Pi's idle screen (#37, FR-05): the next scheduled brew and the beans left.

The clock is the Pi's own, so the hub gives only the other two, each from a
source that the morning schedule (#65) and bean bags (#51) will plug in. Until
they do, nothing is scheduled and beans aren't counted. The screen itself is
tested in ``tests/screen/``. All values are fake.
"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from finjan.api.app import API_PREFIX, create_app
from finjan.core.activity import list_activity
from finjan.core.hub import Hub
from finjan.core.idle import (
    NO_BEAN_STOCK,
    NO_SCHEDULE,
    BeansLeft,
    IdleScreen,
    NextBrew,
    ScheduledBrew,
)
from finjan.core.machine import NoMachineDriver
from finjan.core.profiles import BROTHER, HAKIM
from finjan.core.screensaver import ScreensaverMode
from finjan.core.storage import migrate
from finjan.core.sync import SyncResult, SyncTrigger
from finjan.core.tank import Tank
from tests.fake_hub import FAKE_INFO, FakeSync

NOW = datetime(2026, 12, 27, 21, 30, tzinfo=UTC)
TOMORROW_7 = datetime(2026, 12, 28, 3, 0, tzinfo=UTC)  # 7:00 in Dubai

NO_CHOICE = {"mode": "both", "bag": None}
NO_WATER_NOTED = {"low": False, "left_ml": None, "cups": None, "cup_ml": 240}


class Schedule:
    """A schedule that always has the same next brew, and notes when it was asked."""

    def __init__(self, brew: ScheduledBrew | None) -> None:
        self.brew = brew
        self.asked: list[datetime] = []

    def next_brew(self, now: datetime) -> ScheduledBrew | None:
        self.asked.append(now)
        return self.brew


class Beans:
    def __init__(self, beans: BeansLeft | None) -> None:
        self.beans = beans

    def beans_left(self) -> BeansLeft | None:
        return self.beans


def make_hub(engine: Engine, schedule: Schedule | None = None, beans: Beans | None = None) -> Hub:
    migrate(engine)
    return Hub(
        engine,
        FakeSync(SyncResult(HAKIM, SyncTrigger.ON_DEMAND, ok=True)),
        NoMachineDriver(),
        about=lambda: FAKE_INFO,
        clock=lambda: NOW,
        schedule=schedule or NO_SCHEDULE,
        beans=beans or NO_BEAN_STOCK,
    )


def brew_at(at: datetime, profile: str = HAKIM) -> ScheduledBrew:
    return ScheduledBrew(at=at, profile_id=profile, recipe_id="r-1", recipe_name="House omni")


# --- Core ---------------------------------------------------------------------


def test_until_the_schedule_and_bean_bags_arrive_nothing_is_scheduled_or_counted(
    engine: Engine,
) -> None:
    assert make_hub(engine).idle_screen() == IdleScreen(
        next_brew=None, beans=None, tank=Tank(), screensaver=ScreensaverMode.BOTH
    )


def test_the_next_brew_comes_from_the_schedule_with_the_persons_name(engine: Engine) -> None:
    schedule = Schedule(brew_at(TOMORROW_7, BROTHER))
    idle = make_hub(engine, schedule).idle_screen()
    assert schedule.asked == [NOW]
    assert idle.next_brew == NextBrew(
        at=TOMORROW_7,
        profile_id=BROTHER,
        profile_name="Brother",
        recipe_id="r-1",
        recipe_name="House omni",
    )


def test_a_brew_already_past_is_not_the_next_one(engine: Engine) -> None:
    idle = make_hub(engine, Schedule(brew_at(NOW - timedelta(minutes=1)))).idle_screen()
    assert idle.next_brew is None


def test_a_brew_due_now_is_still_the_next_one(engine: Engine) -> None:
    idle = make_hub(engine, Schedule(brew_at(NOW))).idle_screen()
    assert idle.next_brew is not None
    assert idle.next_brew.at == NOW


def test_a_brew_for_a_profile_the_hub_does_not_have_is_left_out(engine: Engine) -> None:
    idle = make_hub(engine, Schedule(brew_at(TOMORROW_7, "nobody"))).idle_screen()
    assert idle.next_brew is None


def test_the_beans_left_come_from_bean_stock(engine: Engine) -> None:
    beans = BeansLeft(grams=182.5, low=False)
    assert make_hub(engine, beans=Beans(beans)).idle_screen().beans == beans


# --- The API ------------------------------------------------------------------


@pytest.fixture
def client(engine: Engine) -> Iterator[TestClient]:
    hub = make_hub(
        engine,
        Schedule(brew_at(TOMORROW_7)),
        Beans(BeansLeft(grams=-3, low=True)),
    )
    with TestClient(create_app(hub, run_background=False)) as test_client:
        yield test_client


def test_the_api_gives_the_next_brew_and_the_beans_left(client: TestClient) -> None:
    answer = client.get(f"{API_PREFIX}/idle")
    assert answer.status_code == 200
    assert answer.json() == {
        "next_brew": {
            "at": "2026-12-28T03:00:00Z",
            "profile_id": HAKIM,
            "profile_name": "Hakim",
            "recipe_id": "r-1",
            "recipe_name": "House omni",
        },
        # A count below zero never shows as one.
        "beans": {"grams": 0.0, "low": True},
        "care": [],
        "supplies_low": [],
        "tank": NO_WATER_NOTED,
        "screensaver": NO_CHOICE,
    }


def test_reading_the_idle_screen_needs_no_surface_and_logs_nothing(
    client: TestClient, engine: Engine
) -> None:
    for _ in range(3):
        assert client.get(f"{API_PREFIX}/idle").status_code == 200
    assert list_activity(engine) == []


def test_the_api_says_nothing_scheduled_and_no_beans_by_default(engine: Engine) -> None:
    with TestClient(create_app(make_hub(engine), run_background=False)) as test_client:
        idle = test_client.get(f"{API_PREFIX}/idle").json()
        assert idle == {
            "next_brew": None,
            "beans": None,
            "care": [],
            "supplies_low": [],
            "tank": NO_WATER_NOTED,
            "screensaver": NO_CHOICE,
        }
