"""Bean bags (#51, FR-23, FR-25): add by typing, grams count down with each brew, warn when low.

The brews run through the real brew action and queue on the simulated xBloom
Studio, so a dose is taken exactly when a real brew's would be. Beans are
shared: every profile sees the same bags, and each profile's brews take from
the same bag in use. Every value is fake, and nothing reaches a machine.
"""

import asyncio
import time
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import Engine, inspect, update
from sqlalchemy.orm import Session

from finjan.api.app import API_PREFIX, create_app
from finjan.core.activity import ActivityAction, ActivitySource, Surface
from finjan.core.beans import (
    DEFAULT_LOW_BELOW_G,
    BagDraft,
    BeanBagInvalidError,
    BeanBagNotFoundError,
    BeanStockSource,
    RestStatus,
    add_bag,
    bean_stock,
    get_bag,
    set_rest,
    take_dose,
)
from finjan.core.brewing import BrewStatus
from finjan.core.brewing.history import add_brew
from finjan.core.errors import BrewNotStartedError, ErrorCode, ProfileNotFoundError
from finjan.core.hub import Hub
from finjan.core.idle import BeansLeft
from finjan.core.recipes import DripperType, Pour, PourPattern, Recipe
from finjan.core.storage import BeanBagRow, migrate
from finjan.core.storage.database import alembic_config
from tests.fake_hub import PI, READY, SeededHub, seeded_hub
from tests.test_brew import USUAL
from tests.test_profiles import keep_copy

IPHONE = ActivitySource(Surface.IPHONE)
FROM_IPHONE = {"Finjan-Surface": "iphone"}
NOW = datetime(2026, 12, 27, 7, 0, tzinfo=UTC)
GUJI = BagDraft(
    name="Ethiopia Guji",
    weight_g=250.0,
    origin="Guji, Ethiopia",
    roast_date=date(2026, 12, 20),
    price=65.5,
)
DOSE = 15.0
"""The seeded recipe's dose (``House omni`` in tests/fake_hub.py)."""


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    return seeded_hub(engine)


@pytest.fixture
def hub(seeded: SeededHub) -> Hub:
    return seeded.hub


@pytest.fixture
def client(hub: Hub) -> Iterator[TestClient]:
    with TestClient(create_app(hub, run_background=False), headers=FROM_IPHONE) as test_client:
        yield test_client


async def _until_idle(hub: Hub) -> None:
    async with asyncio.timeout(5):
        while hub.brew_queue().busy:
            await asyncio.sleep(0.005)


def _brew(seeded: SeededHub, *keys_and_profiles: tuple[str, str]) -> None:
    """Brew the seeded omni recipe once per key, for each profile, one after the other."""

    async def run() -> None:
        for key, profile in keys_and_profiles:
            await seeded.hub.start_brew("r-1", key, profile, source=PI, ready=READY)
            await seeded.studio.wait_until_idle()
            await _until_idle(seeded.hub)

    asyncio.run(run())


# --- The ticket's own test ------------------------------------------------------------


def test_three_brews_from_a_250_g_bag_then_below_the_level_warns(seeded: SeededHub) -> None:
    hub = seeded.hub
    guji = hub.add_bean_bag(GUJI, source=IPHONE)
    assert (guji.grams_left, guji.in_use, guji.low) == (250.0, True, False)

    _brew(seeded, ("cup-1", "hakim"), ("cup-2", "hakim"), ("cup-3", "hakim"))

    assert {brew.status for brew in hub.brews()} == {BrewStatus.FINISHED}
    bag = hub.bean_bag(guji.id)
    assert bag.grams_left == 250.0 - 3 * DOSE == 205.0
    assert bag.brews == 3
    assert hub.idle_screen().beans == BeansLeft(grams=205.0, low=False)

    # A nearly finished bag: one brew takes it below the 50 g level, and it warns.
    end = hub.add_bean_bag(BagDraft(name="End of the Kenya", weight_g=60.0), source=IPHONE)
    assert end.in_use is False  # a bag is already in use
    hub.use_bean_bag(end.id, source=IPHONE)
    _brew(seeded, ("cup-4", "hakim"))

    stock = hub.bean_stock()
    assert stock.in_use is not None
    assert stock.in_use.grams_left == 45.0
    assert stock.low is True
    assert stock.in_use.low is True
    assert hub.idle_screen().beans == BeansLeft(grams=45.0, low=True)
    assert hub.bean_bag(guji.id).grams_left == 205.0  # the other bag is untouched


def test_the_low_level_can_be_changed(hub: Hub) -> None:
    hub.add_bean_bag(GUJI, source=IPHONE)
    assert hub.bean_stock().low_below_g == DEFAULT_LOW_BELOW_G == 50.0
    stock = hub.set_low_beans_level(300.0, source=IPHONE)
    assert (stock.low_below_g, stock.low) == (300.0, True)
    assert hub.idle_screen().beans == BeansLeft(grams=250.0, low=True)
    stock = hub.set_low_beans_level(0.0, source=IPHONE)
    assert stock.low is False  # 0 g: never low


def test_beans_are_shared_between_the_profiles(seeded: SeededHub) -> None:
    hub = seeded.hub
    keep_copy(hub._engine, "brother", "r-1")  # the brother's own copy of the recipe
    bag = hub.add_bean_bag(GUJI, "brother", source=IPHONE)
    assert bag.added_by == "brother"
    _brew(seeded, ("hakims-cup", "hakim"), ("brothers-cup", "brother"))
    assert {brew.profile for brew in hub.brews()} == {"hakim", "brother"}
    assert hub.bean_bag(bag.id).grams_left == 250.0 - DOSE - USUAL.dose_g
    assert hub.bean_bag(bag.id).brews == 2


# --- Adding a bag by typing ---------------------------------------------------------------


def test_a_bag_needs_only_a_name_and_a_weight(engine: Engine) -> None:
    migrate(engine)
    bag = add_bag(
        engine, BagDraft(name="  House blend  ", weight_g=1000), "hakim", clock=lambda: NOW
    )
    assert (bag.name, bag.origin, bag.roast_date, bag.price) == ("House blend", None, None, None)
    assert (bag.weight_g, bag.grams_left, bag.in_use) == (1000.0, 1000.0, True)
    assert bag.added_at.replace(tzinfo=UTC) == NOW


@pytest.mark.parametrize(
    ("draft", "fields"),
    [
        (BagDraft(name="  ", weight_g=250), ["name"]),
        (BagDraft(name="x" * 201, weight_g=250), ["name"]),
        (BagDraft(name="Guji", weight_g=0), ["weight_g"]),
        (BagDraft(name="Guji", weight_g=-5), ["weight_g"]),
        (BagDraft(name="Guji", weight_g=5000.5), ["weight_g"]),
        (BagDraft(name="Guji", weight_g=float("nan")), ["weight_g"]),
        (BagDraft(name="Guji", weight_g=250, roast_date=date(2026, 12, 29)), ["roast_date"]),
        (BagDraft(name="Guji", weight_g=250, price=-1), ["price"]),
        (BagDraft(name="Guji", weight_g=250, origin="y" * 201), ["origin"]),
        (BagDraft(name="", weight_g=0, price=float("inf")), ["name", "weight_g", "price"]),
    ],
)
def test_a_bag_that_cant_be_right_is_refused_naming_each_field(
    engine: Engine, draft: BagDraft, fields: list[str]
) -> None:
    migrate(engine)
    with pytest.raises(BeanBagInvalidError) as refused:
        add_bag(engine, draft, "hakim", clock=lambda: NOW)
    assert [problem.field for problem in refused.value.fields] == fields
    assert refused.value.code is ErrorCode.BEAN_BAG_INVALID
    assert bean_stock(engine).bags == ()


def test_the_edges_of_each_field_are_taken(engine: Engine) -> None:
    migrate(engine)
    edges = BagDraft(
        name="x" * 200, weight_g=5000, roast_date=date(2026, 12, 28), price=0, origin="y" * 200
    )
    assert add_bag(engine, edges, "hakim", clock=lambda: NOW).weight_g == 5000.0
    assert add_bag(engine, BagDraft(name="Tiny", weight_g=0.5), "hakim", clock=lambda: NOW)


def test_adding_a_bag_for_an_unknown_profile_saves_nothing(hub: Hub) -> None:
    with pytest.raises(ProfileNotFoundError):
        hub.add_bean_bag(GUJI, "cousin", source=IPHONE)
    assert hub.bean_stock().bags == ()


def test_choosing_a_bag_that_isnt_there_is_refused(hub: Hub) -> None:
    hub.add_bean_bag(GUJI, source=IPHONE)
    with pytest.raises(BeanBagNotFoundError):
        hub.use_bean_bag(99, source=IPHONE)
    with pytest.raises(BeanBagNotFoundError):
        hub.bean_bag(99)


# --- When a dose is taken -------------------------------------------------------------------


def _recipe(dripper: DripperType = DripperType.OMNI, dose: float = DOSE) -> Recipe:
    return Recipe(
        name="Test",
        dripper=dripper,
        dose_g=dose,
        ratio=16.0,
        grind=50,
        grinder_speed_rpm=100,
        pours=(Pour(water_ml=240.0, temperature=93, pattern=PourPattern.SPIRAL, flow_ml_s=3.0),),
    )


def test_a_dose_is_taken_once_per_brew(engine: Engine) -> None:
    migrate(engine)
    add_bag(engine, GUJI, "hakim", clock=lambda: NOW)
    brew = add_brew(engine, "hakim", "r-1", NOW)
    assert take_dose(engine, brew.id, _recipe(), clock=lambda: NOW) == DOSE
    assert take_dose(engine, brew.id, _recipe(), clock=lambda: NOW) is None
    assert bean_stock(engine).grams_left == 235.0


@pytest.mark.parametrize("dripper", [DripperType.XPOD, DripperType.TEA])
def test_an_xpod_or_tea_brew_takes_no_beans(engine: Engine, dripper: DripperType) -> None:
    migrate(engine)
    add_bag(engine, GUJI, "hakim", clock=lambda: NOW)
    brew = add_brew(engine, "hakim", "r-1", NOW)
    assert take_dose(engine, brew.id, _recipe(dripper), clock=lambda: NOW) is None
    assert bean_stock(engine).grams_left == 250.0


def test_a_bag_never_goes_below_zero(engine: Engine) -> None:
    migrate(engine)
    add_bag(engine, BagDraft(name="Last scoop", weight_g=10), "hakim", clock=lambda: NOW)
    brew = add_brew(engine, "hakim", "r-1", NOW)
    assert take_dose(engine, brew.id, _recipe(dose=18.0), clock=lambda: NOW) == 18.0
    stock = bean_stock(engine)
    assert (stock.grams_left, stock.low) == (0.0, True)


def test_with_no_bag_a_brew_takes_nothing_and_the_idle_screen_leaves_beans_out(
    seeded: SeededHub,
) -> None:
    _brew(seeded, ("cup-1", "hakim"))
    assert seeded.hub.brews()[0].status is BrewStatus.FINISHED
    assert seeded.hub.idle_screen().beans is None
    assert BeanStockSource(seeded.hub._engine).beans_left() is None


def test_a_brew_that_never_started_takes_no_beans(seeded: SeededHub) -> None:
    hub = seeded.hub
    bag = hub.add_bean_bag(GUJI, source=IPHONE)

    async def run() -> None:
        with pytest.raises(BrewNotStartedError, match="beans, filter, water and cup"):
            await hub.start_brew("r-1", "no-check", source=PI)  # no ready check answer

    asyncio.run(run())
    assert hub.bean_bag(bag.id).grams_left == 250.0


def test_counting_beans_never_stops_a_brew(
    seeded: SeededHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    seeded.hub.add_bean_bag(GUJI, source=IPHONE)

    def broken(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("the database is busy")

    monkeypatch.setattr("finjan.core.brewing.brew.take_dose", broken)
    _brew(seeded, ("cup-1", "hakim"))
    assert seeded.hub.brews()[0].status is BrewStatus.FINISHED
    assert seeded.hub.bean_stock().grams_left == 250.0


# --- Resting and the oldest first (#52) -------------------------------------------------------


def _roasted(name: str, day: int | None, rest: tuple[int, int] | None = (7, 30)) -> BagDraft:
    return BagDraft(
        name=name,
        weight_g=250.0,
        roast_date=None if day is None else date(2026, 12, day),
        rest_from_days=rest[0] if rest else None,
        rest_to_days=rest[1] if rest else None,
    )


def test_bags_list_oldest_roast_first_and_offer_the_oldest_that_has_rested(engine: Engine) -> None:
    def now() -> datetime:
        return NOW

    migrate(engine)
    for draft in (
        _roasted("No date", None),
        _roasted("Resting", 26),
        _roasted("Ready", 18),
        _roasted("No range", 10, None),
        _roasted("Past", 1, (3, 10)),
    ):
        add_bag(engine, draft, "hakim", clock=now)
    stock = bean_stock(engine, clock=now)
    assert [(bag.name, bag.status) for bag in stock.bags] == [
        ("Past", RestStatus.PAST),
        ("No range", RestStatus.UNKNOWN),
        ("Ready", RestStatus.READY),
        ("Resting", RestStatus.RESTING),
        ("No date", RestStatus.UNKNOWN),
    ]
    assert stock.offered is not None
    assert stock.offered.name == "Past"  # it has finished resting, and it is the oldest
    assert stock.in_use is not None
    assert stock.in_use.name == "No date"  # offering changes nothing

    # An empty bag isn't offered: the next oldest is.
    with Session(engine) as session, session.begin():
        session.execute(update(BeanBagRow).where(BeanBagRow.name == "Past").values(grams_left=0))
    after = bean_stock(engine, clock=now).offered
    assert after is not None
    assert after.name == "Ready"


@pytest.fixture
def dubai_time(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("TZ", "Asia/Dubai")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.mark.usefixtures("dubai_time")
@pytest.mark.parametrize(
    ("at", "status"),
    [
        # Roasted on 20 Dec and rested 7 to 8 days: ready 27 and 28 Dec. Dubai is UTC+4.
        (datetime(2026, 12, 26, 19, 59, tzinfo=UTC), RestStatus.RESTING),
        (datetime(2026, 12, 26, 20, 0, tzinfo=UTC), RestStatus.READY),
        (datetime(2026, 12, 28, 19, 59, tzinfo=UTC), RestStatus.READY),
        (datetime(2026, 12, 28, 20, 0, tzinfo=UTC), RestStatus.PAST),
    ],
)
def test_the_status_changes_at_midnight_in_the_household(
    engine: Engine, at: datetime, status: RestStatus
) -> None:
    migrate(engine)
    bag = add_bag(engine, _roasted("Guji", 20, (7, 8)), "hakim", clock=lambda: NOW)
    assert get_bag(engine, bag.id, clock=lambda: at).status is status


def test_a_resting_range_can_be_set_changed_and_cleared_alone(engine: Engine) -> None:
    migrate(engine)
    added = add_bag(engine, GUJI, "hakim", clock=lambda: NOW)
    bag = get_bag(engine, added.id, clock=lambda: NOW)
    assert bag.status is RestStatus.UNKNOWN
    rested = set_rest(engine, bag.id, 14, 30, "brother", clock=lambda: NOW)
    assert (rested.status, rested.ready_from) == (RestStatus.RESTING, date(2027, 1, 3))
    assert replace(rested, rest_from_days=None, rest_to_days=None) == bag  # nothing else moved
    assert set_rest(engine, bag.id, None, None, "hakim", clock=lambda: NOW) == bag


@pytest.mark.parametrize(
    ("ends", "fields"),
    [
        ((7, None), ["rest_to_days"]),
        ((None, 30), ["rest_from_days"]),
        ((-1, 366), ["rest_from_days", "rest_to_days"]),
        ((10, 9), ["rest_to_days"]),
    ],
)
def test_a_range_that_cant_be_right_is_refused(
    engine: Engine, ends: tuple[int | None, int | None], fields: list[str]
) -> None:
    migrate(engine)
    added = add_bag(engine, GUJI, "hakim", clock=lambda: NOW)
    bag = get_bag(engine, added.id, clock=lambda: NOW)
    with pytest.raises(BeanBagInvalidError) as refused:
        set_rest(engine, bag.id, *ends, "hakim", clock=lambda: NOW)
    assert [problem.field for problem in refused.value.problems] == fields
    bad = replace(GUJI, rest_from_days=ends[0], rest_to_days=ends[1])
    with pytest.raises(BeanBagInvalidError):
        add_bag(engine, bad, "hakim", clock=lambda: NOW)
    assert get_bag(engine, bag.id, clock=lambda: NOW) == bag


def test_a_resting_bag_can_still_be_chosen_and_brewed(seeded: SeededHub) -> None:
    hub = seeded.hub
    today = datetime.now(UTC).date()
    hub.add_bean_bag(GUJI, source=IPHONE)
    fresh = hub.add_bean_bag(
        replace(GUJI, roast_date=today, rest_from_days=10, rest_to_days=30), source=IPHONE
    )
    assert fresh.status is RestStatus.RESTING
    hub.use_bean_bag(fresh.id, source=PI)
    _brew(seeded, ("cup-1", "hakim"))
    assert hub.bean_bag(fresh.id).grams_left == 250.0 - DOSE


# --- The activity log ------------------------------------------------------------------------


def test_each_bean_change_writes_one_log_entry(hub: Hub) -> None:
    bag = hub.add_bean_bag(GUJI, source=IPHONE)
    with pytest.raises(BeanBagInvalidError):
        hub.add_bean_bag(replace(GUJI, weight_g=0), source=IPHONE)
    hub.use_bean_bag(bag.id, "brother", source=IPHONE)
    hub.set_bag_resting(bag.id, 7, 30, "brother", source=IPHONE)
    hub.set_low_beans_level(80, source=PI)
    hakim = hub.activity(profile="hakim", limit=3)
    assert [(e.action, e.outcome) for e in hakim] == [
        (ActivityAction.LOW_BEANS_LEVEL_SET, "done"),
        (ActivityAction.BEAN_BAG_ADDED, "bean_bag_invalid"),
        (ActivityAction.BEAN_BAG_ADDED, "done"),
    ]
    assert hakim[2].detail == f"#{bag.id} Ethiopia Guji, 250 g"
    assert hakim[0].detail == "80 g"
    resting, brother = hub.activity(profile="brother", limit=2)
    assert (resting.action, resting.detail) == (
        ActivityAction.BEAN_BAG_RESTING_SET,
        f"#{bag.id} 7 to 30 days",
    )
    assert (brother.action, brother.detail) == (
        ActivityAction.BEAN_BAG_CHOSEN,
        f"#{bag.id} Ethiopia Guji",
    )


def test_reading_the_beans_logs_nothing(hub: Hub) -> None:
    hub.bean_stock()
    hub.idle_screen()
    assert hub.activity(limit=10) == []


# --- The API --------------------------------------------------------------------------------


def test_the_api_adds_a_bag_and_shows_it_counted_down(
    seeded: SeededHub, client: TestClient
) -> None:
    added = client.post(
        f"{API_PREFIX}/beans/bags",
        json={"name": "Ethiopia Guji", "weight_g": 250, "roast_date": "2026-12-20"},
    )
    assert added.status_code == 201, added.text
    assert added.json()["in_use"] is True
    _brew(seeded, ("cup-1", "hakim"))
    stock = client.get(f"{API_PREFIX}/beans").json()
    assert (stock["grams_left"], stock["low"], stock["low_below_g"]) == (235.0, False, 50.0)
    assert stock["bags"][0]["brews"] == 1
    assert client.get(f"{API_PREFIX}/idle").json()["beans"] == {"grams": 235.0, "low": False}


def test_the_api_names_each_field_that_cant_be_right(client: TestClient) -> None:
    refused = client.post(f"{API_PREFIX}/beans/bags", json={"name": "Guji", "weight_g": 0})
    assert refused.status_code == 422
    error = refused.json()["error"]
    assert error["code"] == "bean_bag_invalid"
    assert [found["field"] for found in error["fields"]] == ["weight_g"]


def test_a_change_needs_the_surface_header(hub: Hub) -> None:
    with TestClient(create_app(hub, run_background=False)) as bare:
        answer = bare.post(f"{API_PREFIX}/beans/bags", json={"name": "Guji", "weight_g": 250})
    assert answer.status_code == 422
    assert hub.bean_stock().bags == ()


# --- Migration 0029 ---------------------------------------------------------------------------


def test_migration_0029_adds_and_removes_the_tables(engine: Engine) -> None:
    migrate(engine)
    tables = set(inspect(engine).get_table_names())
    assert {"bean_bags", "bean_draws", "bean_stock"} <= tables
    assert bean_stock(engine).low_below_g == 50.0
    config = alembic_config(engine)
    command.downgrade(config, "0024")
    assert not {"bean_bags", "bean_draws", "bean_stock"} & set(inspect(engine).get_table_names())
    command.upgrade(config, "head")
    assert bean_stock(engine).bags == ()
