"""The blind taste test (#102): two recipes in a hidden order, and nothing tells before the end.

The cups go through the real brew action, on the simulated xBloom Studio.
"""

import asyncio
import random
import re
from dataclasses import asdict, replace

import pytest
from alembic import command
from sqlalchemy import Engine, inspect, select
from sqlalchemy.orm import Session

from finjan.core.activity import ActivitySource, Surface
from finjan.core.beans import BagDraft
from finjan.core.blind_test import BlindTest
from finjan.core.brewing import BrewRecord, BrewStatus
from finjan.core.brewing.queue import RequestStatus
from finjan.core.errors import BlindTestNotNowError, BrewNotStartedError
from finjan.core.insights import InsightPeriod
from finjan.core.profiles import BROTHER, GUEST, HAKIM
from finjan.core.storage import BlindTestRow, create_db_engine, migrate
from finjan.core.storage.database import alembic_config
from finjan.core.sync import LocalRecipeNotFoundError, RecipeNotBrewableError
from tests.fake_hub import (
    BREWABLE,
    NOT_BREWABLE,
    POUR,
    READY,
    SeededHub,
    seeded_hub,
)

IPHONE = ActivitySource(Surface.IPHONE)
QUOKKA = replace(BREWABLE, account_id="q-77", name="Quokka", grind=37.0)
"""340 ml in two pours at 93 °C and boiling."""
WOMBAT = replace(
    BREWABLE,
    account_id="w-88",
    name="Wombat",
    grind=71.0,
    ratio=16.0,
    pours=tuple(replace(POUR, water_ml=80.0, temperature=81.0) for _ in range(3)),
    bypass_water_ml=None,
    bypass_temperature=None,
)
"""240 ml in three pours at 81 °C."""
HEAVY = replace(
    BREWABLE,
    account_id="h-1",
    name="Heavy",
    dose_g=16.0,
    pours=tuple(replace(POUR, water_ml=160.0) for _ in range(2)),
)


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    return hub_with_both(engine)


def hub_with_both(engine: Engine) -> SeededHub:
    seeded = seeded_hub(engine)
    seeded.account.recipes = (QUOKKA, WOMBAT, HEAVY, NOT_BREWABLE)
    assert asyncio.run(seeded.hub.sync_now(source=IPHONE)).ok
    seeded.hub.add_bean_bag(BagDraft("Ethiopia Guji", 250), source=IPHONE)
    seeded.hub.set_tank(900, added=False, source=IPHONE)
    return seeded


def start(seeded: SeededHub) -> None:
    seeded.hub.start_blind_test(HAKIM, ("q-77", "w-88"), source=IPHONE)


def now(seeded: SeededHub) -> BlindTest:
    found = seeded.hub.blind_test(HAKIM)[0]
    assert found is not None
    return found


async def idle(seeded: SeededHub) -> None:
    await seeded.studio.wait_until_idle()
    async with asyncio.timeout(5):
        while seeded.hub.brew_queue().busy:
            await asyncio.sleep(0.005)


def brew(seeded: SeededHub, key: str, seen: list[object] | None = None) -> BrewRecord:
    async def run() -> None:
        async def watch() -> None:
            async for status in seeded.live.watch():
                view = asdict(status)
                # How many reports came isn't shown anywhere.
                del view["sequence"], view["last_report_at"]
                if seen is not None and view not in seen:
                    seen.append(view)

        watching = asyncio.create_task(watch())
        await seeded.hub.brew_blind_cup(HAKIM, key, source=IPHONE, ready=READY)
        await idle(seeded)
        await asyncio.sleep(0.02)
        watching.cancel()

    asyncio.run(run())
    return seeded.hub.brews(1)[0]


def everything_shown(seeded: SeededHub) -> str:
    """All that any screen or AI can read about the cups so far, with the times left out."""
    hub = seeded.hub
    shown = [
        hub.brews(),
        hub.brew_queue(),
        seeded.live.status(),
        [entry for entry in hub.activity() if entry.action != "blind_test_started"],
        hub.insights(HAKIM, InsightPeriod.WEEK),
        hub.recent_cups(HAKIM),
        hub.tank(),
        hub.bean_stock(),
        [(one.id, one.usual_recipe_id) for one in hub.profiles()],
        hub.profile_recipes(HAKIM).stats,
        hub.blind_test(HAKIM),
    ]
    return re.sub(r"datetime\.datetime\([^)]*\)+|sequence=\d+", "", repr(shown))


def in_order(monkeypatch: pytest.MonkeyPatch, *, swapped: bool) -> None:
    def shuffle(_self: random.SystemRandom, pairs: list[object]) -> None:
        if swapped:
            pairs.reverse()

    monkeypatch.setattr(random.SystemRandom, "shuffle", shuffle)


def test_everything_shown_is_the_same_in_either_order(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    stories = []
    for swapped in (False, True):
        in_order(monkeypatch, swapped=swapped)
        seeded = hub_with_both(create_db_engine(tmp_path_factory.mktemp("db") / "finjan.sqlite3"))
        start(seeded)
        live: list[object] = []
        story = [everything_shown(seeded)]
        for key in ("one", "two"):
            done = brew(seeded, key, live)
            assert done.status is BrewStatus.FINISHED, done.message
            story.append(everything_shown(seeded))
            if key == "one":
                seeded.hub.rate_brew(done.id, 4, source=IPHONE)
                story.append(everything_shown(seeded))
        told = "\n".join([*story, repr(live)])
        for hint in ("q-77", "w-88", "37", "71", "81"):
            assert hint not in told.replace("Quokka", ""), hint
        assert len(live) > 1
        assert "Cup A" in told
        stories.append((story, live))
    assert stories[0][0] == stories[1][0]
    assert sorted(map(repr, stories[0][1])) == sorted(map(repr, stories[1][1]))


@pytest.mark.parametrize("swapped", [False, True])
def test_both_ratings_reveal_it_and_put_the_real_recipes_back(
    seeded: SeededHub, monkeypatch: pytest.MonkeyPatch, *, swapped: bool
) -> None:
    hub = seeded.hub
    in_order(monkeypatch, swapped=swapped)
    names = ["Wombat", "Quokka"] if swapped else ["Quokka", "Wombat"]
    ids = [{"Quokka": "q-77", "Wombat": "w-88"}[name] for name in names]
    start(seeded)
    assert now(seeded).recipes == ("Quokka", "Wombat")
    first, second = brew(seeded, "one"), brew(seeded, "two")
    assert now(seeded).to_brew is None
    hub.rate_brew(second.id, 5, source=IPHONE)  # in any order
    assert hub.blind_test(HAKIM) == (now(seeded), [])
    hub.rate_brew(first.id, 3, source=IPHONE)
    test, results = hub.blind_test(HAKIM)
    assert test is None
    assert [(one.recipes, one.scores) for one in results] == [(tuple(names), (3, 5))]
    brews = [hub.brew(first.id), hub.brew(second.id)]
    assert [one.recipe_name for one in brews] == names
    assert [one.account_recipe_id for one in brews] == ids
    for one in brews:
        assert one.recipe is not None
        assert one.recipe["grind"] == {"Quokka": 37, "Wombat": 71}[one.recipe_name or ""]
        assert one.grams is not None
    stats = hub.profile_recipes(HAKIM).stats
    assert [stats[one].rating for one in ids] == [3, 5]
    assert "blind-" not in repr(hub.activity())
    left = hub.tank().left_ml
    assert left == 900 - 340 - 240
    hub.rate_brew(first.id, 1, source=IPHONE)  # a later change leaves the result as it was
    assert hub.blind_test(HAKIM)[1] == results


def test_the_order_is_random(seeded: SeededHub, engine: Engine) -> None:
    for _ in range(40):
        start(seeded)
        seeded.hub.stop_blind_test(HAKIM, source=IPHONE)
    with Session(engine) as session:
        firsts = {row.recipe_ids[0] for row in session.scalars(select(BlindTestRow))}
    assert firsts == {"q-77", "w-88"}


def test_each_cup_needs_its_own_ready_check_and_the_last_brew_to_be_over(
    seeded: SeededHub,
) -> None:
    start(seeded)

    async def run() -> None:
        with pytest.raises(BrewNotStartedError):
            await seeded.hub.brew_blind_cup(HAKIM, "unready", source=IPHONE)
        assert now(seeded).to_brew == now(seeded).cups[0]
        for _ in range(2):  # a retry with the same key gives the same brew back
            await seeded.hub.brew_blind_cup(HAKIM, "one", source=IPHONE, ready=READY)
        with pytest.raises(BlindTestNotNowError):
            await seeded.hub.brew_blind_cup(HAKIM, "two", source=IPHONE, ready=READY)
        await idle(seeded)
        assert not seeded.hub.brew_queue().waiting, "nothing brews the second cup by itself"
        with pytest.raises(BrewNotStartedError):
            await seeded.hub.brew_blind_cup(HAKIM, "unready too", source=IPHONE)

    asyncio.run(run())
    assert now(seeded).to_brew == now(seeded).cups[1]


def test_a_stopped_cup_is_brewed_again(seeded: SeededHub) -> None:
    start(seeded)

    async def run() -> None:
        asked = await seeded.hub.brew_blind_cup(HAKIM, "one", source=IPHONE, ready=READY)
        assert asked.view.brew is not None
        await seeded.hub.stop_brew_at_the_pi(
            asked.view.brew.id, HAKIM, source=ActivitySource(Surface.PI)
        )
        await idle(seeded)

    asyncio.run(run())
    assert seeded.hub.brews(1)[0].status is BrewStatus.STOPPED
    assert now(seeded).to_brew == now(seeded).cups[0]


def test_stopping_the_test_takes_its_waiting_cup_out_of_the_queue(seeded: SeededHub) -> None:
    hub = seeded.hub
    hub.add_to_guest_menu(HAKIM, "q-77", source=ActivitySource(Surface.PI))
    start(seeded)

    async def run() -> None:
        await hub.start_brew("q-77", "guest", GUEST, source=IPHONE, ready=READY)
        asked = await hub.brew_blind_cup(HAKIM, "one", source=IPHONE, ready=READY)
        assert asked.view.request.status is RequestStatus.WAITING
        hub.stop_blind_test(HAKIM, source=IPHONE)
        cancelled = hub.brew_request(asked.view.request.request_id)
        assert cancelled.request.status is RequestStatus.CANCELLED
        await idle(seeded)

    asyncio.run(run())
    assert [one.profile for one in hub.brews()] == [GUEST]


def test_stopping_after_one_cup_names_it_and_never_brews_the_other(seeded: SeededHub) -> None:
    hub = seeded.hub
    start(seeded)
    done = brew(seeded, "one")
    stand_in = now(seeded).cups[1].stand_in
    hub.stop_blind_test(HAKIM, source=IPHONE)
    assert hub.blind_test(HAKIM) == (None, [])
    assert hub.brew(done.id).recipe_name in {"Quokka", "Wombat"}
    with pytest.raises(BlindTestNotNowError):
        brew(seeded, "two")
    with pytest.raises(BlindTestNotNowError):
        hub.stop_blind_test(HAKIM, source=IPHONE)

    async def by_its_stand_in() -> None:
        await hub.start_brew(stand_in, "sneaky", HAKIM, source=IPHONE, ready=READY)

    with pytest.raises(BrewNotStartedError, match="over"):
        asyncio.run(by_its_stand_in())


def test_low_water_warns_the_same_for_both_cups(
    seeded: SeededHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    in_order(monkeypatch, swapped=True)
    start(seeded)
    seeded.studio.water_low = True
    with pytest.raises(BrewNotStartedError, match="340 ml"):  # the smaller cup is next
        brew(seeded, "one")
    assert seeded.hub.brews(1)[0].water_needed_ml is None


def test_what_cant_be_compared_is_refused(seeded: SeededHub) -> None:
    hub = seeded.hub

    def compare(*recipe_ids: str) -> None:
        hub.start_blind_test(HAKIM, (recipe_ids[0], recipe_ids[1]), source=IPHONE)

    for pair in (("q-77", "q-77"), ("q-77", "h-1")):
        with pytest.raises(BlindTestNotNowError):
            compare(*pair)
    with pytest.raises(RecipeNotBrewableError):
        compare("q-77", "r-2")
    with pytest.raises(LocalRecipeNotFoundError):
        compare("q-77", "nope")
    names = {one.name for one in hub.blind_test_choices(HAKIM)}
    assert {"Quokka", "Wombat"} <= names
    assert not names & {"Heavy", "Odd one"}
    start(seeded)
    with pytest.raises(BlindTestNotNowError):
        start(seeded)
    assert hub.blind_test(BROTHER) == (None, [])


def test_migration_0041_goes_up_and_down(engine: Engine) -> None:
    migrate(engine)
    config = alembic_config(engine)
    command.downgrade(config, "0040")
    assert "blind_tests" not in inspect(engine).get_table_names()
    command.upgrade(config, "head")
    assert "blind_tests" in inspect(engine).get_table_names()
