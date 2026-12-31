"""Paper filters, grinder tablets and descaler (#169). Every value is fake."""

import asyncio
from datetime import date

import pytest
from sqlalchemy import Engine

from finjan.core.activity import ActivityAction
from finjan.core.care import CareInvalidError, CareTask
from finjan.core.errors import ProfileNotFoundError
from finjan.core.supplies import Supply, SupplyChangedError, SupplyEdit, SupplyStatus
from tests.fake_hub import PI, READY, SeededHub, seeded_hub

FILTERS, TABLETS, DESCALER = Supply


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    return seeded_hub(engine)


def _look(seeded: SeededHub, item: Supply) -> SupplyStatus:
    [found] = [one for one in seeded.hub.supplies() if one.item is item]
    return found


def _set(seeded: SeededHub, item: Supply, was: int | None, count: int) -> None:
    seeded.hub.change_supply(item, SupplyEdit(was=was, count=count), source=PI)


def test_nothing_is_low_or_listed_until_it_is_counted(seeded: SeededHub) -> None:
    for one in seeded.hub.supplies():
        assert (one.count, one.low, one.on_list) == (None, False, False)
    assert seeded.hub.idle_screen().supplies_low == ()


def test_stock_is_low_at_its_level_and_shows_on_the_pi(seeded: SeededHub) -> None:
    _set(seeded, FILTERS, None, 11)
    assert not _look(seeded, FILTERS).low
    _set(seeded, FILTERS, 11, 10)
    assert _look(seeded, FILTERS).low
    assert seeded.hub.idle_screen().supplies_low == (FILTERS,)
    seeded.hub.change_supply(FILTERS, SupplyEdit(low_level=9), source=PI)
    assert not _look(seeded, FILTERS).low


def test_one_use_sent_twice_takes_one(seeded: SeededHub) -> None:
    _set(seeded, FILTERS, None, 5)
    _set(seeded, FILTERS, 5, 4)
    with pytest.raises(SupplyChangedError):
        _set(seeded, FILTERS, 5, 4)
    with pytest.raises(SupplyChangedError):
        _set(seeded, FILTERS, None, 50)
    assert _look(seeded, FILTERS).count == 4


def test_the_shopping_list_follows_the_level_until_a_person_changes_it(seeded: SeededHub) -> None:
    def listed(on: bool) -> None:
        seeded.hub.change_supply(DESCALER, SupplyEdit(on_list=on), source=PI)

    listed(True)  # wanted before it is counted
    assert _look(seeded, DESCALER).on_list
    _set(seeded, DESCALER, None, 1)
    listed(False)  # low, but taken off
    _set(seeded, DESCALER, 1, 0)
    assert (_look(seeded, DESCALER).low, _look(seeded, DESCALER).on_list) == (True, False)
    _set(seeded, DESCALER, 0, 3)
    _set(seeded, DESCALER, 3, 1)  # restocked, and low again
    assert _look(seeded, DESCALER).on_list


@pytest.mark.parametrize(
    ("task", "item"), [(CareTask.CLEANING_TABLETS, TABLETS), (CareTask.DESCALE, DESCALER)]
)
def test_a_care_task_takes_one_of_its_supply_once_and_only_when_asked(
    seeded: SeededHub, task: CareTask, item: Supply
) -> None:
    hub = seeded.hub
    uses = {one.task: one.uses for one in hub.care()}
    assert uses[task] is None  # none to take
    _set(seeded, item, None, 2)
    assert {one.task: one.uses for one in hub.care()}[task] is item
    hub.care_done(task, date(2026, 1, 1), source=PI)
    assert _look(seeded, item).count == 2
    for _ in range(2):
        hub.care_done(task, use_supply=True, source=PI)
    assert _look(seeded, item).count == 1
    with pytest.raises(CareInvalidError):
        hub.care_done(task, date(2999, 1, 1), use_supply=True, source=PI)
    assert _look(seeded, item).count == 1
    details = [one.detail for one in hub.activity() if one.action is ActivityAction.CARE_DONE]
    assert sum(f"used one {item}" in (detail or "") for detail in details) == 1


def test_a_care_task_never_takes_stock_below_none(seeded: SeededHub) -> None:
    _set(seeded, DESCALER, None, 0)
    seeded.hub.care_done(CareTask.DESCALE, use_supply=True, source=PI)
    assert _look(seeded, DESCALER).count == 0
    seeded.hub.care_done(CareTask.CLEAN_TANK, use_supply=True, source=PI)  # it uses nothing


def test_a_brew_takes_no_filter_and_no_filters_stop_no_brew(seeded: SeededHub) -> None:
    async def brew(key: str) -> None:
        await seeded.hub.start_brew("r-1", key, "hakim", source=PI, ready=READY)
        await seeded.studio.wait_until_idle()

    _set(seeded, FILTERS, None, 0)
    asyncio.run(brew("no-filters"))
    assert seeded.hub.brews(1)[0].started_at is not None
    assert _look(seeded, FILTERS).count == 0


def test_every_change_is_logged_with_who_made_it(seeded: SeededHub) -> None:
    edit = SupplyEdit(count=20, low_level=5, on_list=True)
    seeded.hub.change_supply(FILTERS, edit, "brother", source=PI)
    [entry] = [one for one in seeded.hub.activity() if one.action is ActivityAction.SUPPLY_CHANGED]
    assert entry.profile == "brother"
    assert entry.detail == "paper_filters: count 20, was unknown; low at 5; on the list"
    with pytest.raises(ProfileNotFoundError):
        seeded.hub.change_supply(FILTERS, edit, "cousin", source=PI)
