"""Decaf suggested after a person's caffeine cut-off (#78, FR-31). Every value is fake."""

import asyncio
from datetime import datetime

import pytest
from sqlalchemy import Engine

from finjan.core.activity import ActivityAction, list_activity
from finjan.core.beans import BagDraft
from finjan.core.brewing import BrewStatus
from finjan.core.decaf import decaf_advice
from finjan.core.errors import ProfileKeepsNothingError
from finjan.core.insights import InsightPeriod
from finjan.core.recipes import DripperType
from tests.fake_hub import PI, READY, SeededHub, seeded_hub


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    return seeded_hub(engine)


def at(seeded: SeededHub, hour: int, monkeypatch: pytest.MonkeyPatch) -> None:
    """Set the hub's clock to an hour at home."""
    now = datetime(2026, 12, 30, hour, 30).astimezone()
    monkeypatch.setattr(seeded.hub, "_clock", lambda: now)


@pytest.mark.parametrize(
    ("cut_off", "hour", "suggest"),
    [
        (15, 14, False),
        (15, 15, True),
        (15, 23, True),
        (15, 0, True),  # still the same evening
        (15, 4, True),
        (15, 5, False),
        (None, 23, False),
    ],
)
def test_the_cut_off_holds_from_its_hour_until_morning(
    seeded: SeededHub, cut_off: int | None, hour: int, suggest: bool
) -> None:
    stock = seeded.hub.bean_stock()
    assert decaf_advice(DripperType.OMNI, stock, cut_off, hour).suggest is suggest
    assert decaf_advice(DripperType.TEA, stock, cut_off, hour).suggest is False


def test_it_names_a_decaf_bag_until_one_is_in_use(
    seeded: SeededHub, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    hub = seeded.hub
    hub.add_bean_bag(BagDraft(name="Guji", weight_g=250), source=PI)
    hub.set_caffeine_cut_off("hakim", 15, source=PI)
    at(seeded, 16, monkeypatch)
    advice = hub.decaf_advice("hakim", "r-1")
    assert (advice.suggest, advice.bag) == (True, None)

    decaf = hub.add_bean_bag(BagDraft(name="Swiss Water", weight_g=250), source=PI)
    assert hub.set_bag_decaf(decaf.id, decaf=True, source=PI).decaf is True
    offered = hub.decaf_advice("hakim", "r-1").bag
    assert offered is not None
    assert offered.id == decaf.id
    # An xPod brings its own coffee, so no bag helps.
    assert decaf_advice(DripperType.XPOD, hub.bean_stock(), 15, 16).bag is None

    hub.use_bean_bag(decaf.id, source=PI)
    assert hub.decaf_advice("hakim", "r-1").suggest is False
    # Each person's cut-off is their own.
    assert hub.profile("brother").caffeine_cut_off_hour is None
    with pytest.raises(ProfileKeepsNothingError):
        hub.set_caffeine_cut_off("guest", 15, source=PI)
    logged = [(entry.action, entry.detail) for entry in list_activity(engine)]
    assert (ActivityAction.CAFFEINE_CUT_OFF_SET, "15:00") in logged
    assert (ActivityAction.BEAN_BAG_DECAF_SET, f"#{decaf.id} decaf") in logged


def test_it_never_blocks_a_brew_and_a_decaf_cup_counts_little_caffeine(
    seeded: SeededHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    hub = seeded.hub
    bag = hub.add_bean_bag(BagDraft(name="Swiss Water", weight_g=250), source=PI)
    hub.set_caffeine_cut_off("hakim", 15, source=PI)
    at(seeded, 22, monkeypatch)
    assert hub.decaf_advice("hakim", "r-1").suggest is True

    async def run() -> None:
        await hub.start_brew("r-1", "late", source=PI, ready=READY)
        async with asyncio.timeout(5):
            while hub.brew_queue().busy:
                await asyncio.sleep(0.005)

    asyncio.run(run())
    cup = hub.brews(1)[0]
    assert (cup.status, cup.caffeine_mg) == (BrewStatus.FINISHED, 135)
    # Marking the bag corrects its past cups too.
    hub.set_bag_decaf(bag.id, decaf=True, source=PI)
    assert hub.brews(1)[0].caffeine_mg == pytest.approx(4.05)
    monkeypatch.undo()
    total = hub.insights("hakim", InsightPeriod.WEEK).caffeine_mg.total
    assert total == pytest.approx(4.05)
