"""Estimated caffeine and cost (#57, FR-30). Every value is fake."""

import asyncio

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from finjan.api.app import API_PREFIX, create_app
from finjan.core.beans import BagDraft
from finjan.core.errors import BrewNotStartedError
from finjan.core.estimates import caffeine_mg, cost
from finjan.core.insights import EstimateTotal, InsightPeriod
from tests.fake_hub import PI, seeded_hub
from tests.test_insights import _brew


@pytest.mark.parametrize(
    ("dripper", "expected"), [("omni", 135.0), ("other", 135.0), ("xpod", 135.0), ("tea", None)]
)
def test_caffeine_is_9_mg_for_each_gram_of_coffee(dripper: str, expected: float | None) -> None:
    assert caffeine_mg({"dripper": dripper, "dose_g": 15.0}) == expected
    assert caffeine_mg(None) is None


def test_cost_is_the_doses_share_of_the_bags_price() -> None:
    assert cost(15.0, 65.0, 250.0) == pytest.approx(3.90)  # 0.26 a gram
    assert cost(15.0, 0.0, 250.0) == 0.0  # a gift, not an unknown price
    assert cost(15.0, None, 250.0) is None
    assert cost(None, None, None) is None


def test_each_cup_and_the_period_show_estimates_worked_out_by_hand(engine: Engine) -> None:
    seeded = seeded_hub(engine)
    hub = seeded.hub
    _brew(seeded, "hakim")  # 15 g, with no bag
    for bag in (
        BagDraft(name="Guji", weight_g=250.0, price=65.0),
        BagDraft(name="Huila", weight_g=200.0, price=50.0),
        BagDraft(name="A gift", weight_g=100.0),
    ):
        hub.use_bean_bag(hub.add_bean_bag(bag, source=PI).id, source=PI)
        _brew(seeded, "hakim")
    with pytest.raises(BrewNotStartedError):
        asyncio.run(hub.start_brew("r-1", "not-ready", source=PI))

    with TestClient(create_app(hub, run_background=False)) as client:
        brews = client.get(f"{API_PREFIX}/brews").json()["brews"]
        week = client.get(f"{API_PREFIX}/profiles/hakim/insights").json()
    shown = [(brew["estimated_caffeine_mg"], brew["estimated_cost"]) for brew in brews]
    # 15 g of 250 g for 65 is 3.90, and 15 g of 200 g for 50 is 3.75.
    assert shown == [(None, None), (135, None), (135, 3.75), (135, 3.9), (135, None)]
    assert (week["estimated_caffeine_mg"], week["caffeine_cups"]) == (540, 4)
    assert (week["estimated_cost"], week["cost_cups"], week["cups"]) == (7.65, 2, 4)


def test_a_period_with_no_cups_has_no_estimates(engine: Engine) -> None:
    found = seeded_hub(engine).hub.insights("hakim", InsightPeriod.WEEK)
    assert found.caffeine_mg == found.cost == EstimateTotal(None, 0)
