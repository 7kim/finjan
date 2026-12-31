"""The machine's notifications during a brew, turned into brew events (#11)."""

from collections.abc import Mapping

from finjan.driver.brew_events import BrewTracker
from finjan.driver.interface import EventKind, MachineEvent
from finjan.driver.recipe import plan_recipe
from tests.sim_helpers import NO_GRIND_RECIPE, RECIPE


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def tracker(recipe: Mapping[str, object] = RECIPE) -> tuple[BrewTracker, Clock]:
    clock = Clock()
    brew = BrewTracker(clock)
    brew.begin(plan_recipe(recipe))
    return brew, clock


def feed(brew: BrewTracker, *notes: Mapping[str, object]) -> list[MachineEvent]:
    events: list[MachineEvent] = []
    for note in notes:
        events.extend(brew.feed(note))
    return events


def kinds(events: list[MachineEvent]) -> list[EventKind]:
    return [event.kind for event in events]


def test_nothing_is_tracked_before_a_start() -> None:
    brew = BrewTracker()
    assert not brew.active
    assert feed(brew, {"cmd": 40510, "pour_index": 0}, {"cmd": 40512}) == []
    assert brew.stopped() == []


def test_a_whole_brew_in_the_machines_order() -> None:
    brew, clock = tracker()
    clock.now += 7.5
    events = feed(brew, {"cmd": 40507})
    assert events == [MachineEvent(EventKind.GRINDER_RAN, {"seconds": 7.5})]

    events = feed(brew, {"cmd": 40510, "pour_index": 0})
    assert events == [
        MachineEvent(EventKind.WATERING_STARTED),
        MachineEvent(EventKind.POUR, {"pour": 1, "pours": 3, "target_temperature": 93.0}),
    ]
    events = feed(brew, {"cmd": 40510, "pour_index": 1}, {"cmd": 40510, "pour_index": 2})
    assert [event.detail["pour"] for event in events] == [2, 3]

    feed(brew, {"cmd": 20501, "weight_g": 224.96})
    clock.now += 115.0
    events = feed(brew, {"cmd": 40512})
    assert events == [MachineEvent(EventKind.BREW_FINISHED, {"grams": 225.0, "seconds": 122.5})]
    assert not brew.active


def test_the_whole_bean_path_shows_watering_before_the_grinder_ran() -> None:
    # The machine can pour onto whole beans and grind afterwards (#16 stops it).
    brew, _ = tracker()
    events = feed(
        brew,
        {"cmd": 40523, "water_ml": 0.0},
        {"cmd": 40523, "water_ml": 5.0},
        {"cmd": 40507},
    )
    order = [kind for kind in kinds(events) if kind not in (EventKind.WATER, EventKind.TIME_LEFT)]
    assert order == [EventKind.WATERING_STARTED, EventKind.GRINDER_RAN]


def test_a_grinder_pause_is_not_the_grinder_finishing() -> None:
    brew, _ = tracker()
    assert feed(brew, {"cmd": 9009}, {"cmd": 40507}) == []
    assert kinds(feed(brew, {"cmd": 9011}, {"cmd": 40507})) == [EventKind.GRINDER_RAN]
    assert feed(brew, {"cmd": 40507}) == []


def test_pours_count_once_each_and_stay_within_the_recipe() -> None:
    brew, _ = tracker()
    feed(brew, {"cmd": 40510, "pour_index": 0})
    assert feed(brew, {"cmd": 40510, "pour_index": 0}) == []
    events = feed(brew, {"cmd": 40510, "pour_index": 9})
    assert [event.detail["pour"] for event in events] == [3]
    assert feed(brew, {"cmd": 40510, "pour_index": -1}, {"cmd": 40510, "pour_index": "2"}) == []


def test_weight_is_passed_on_when_it_moves() -> None:
    brew, _ = tracker()
    events = feed(
        brew,
        {"cmd": 20501, "weight_g": 10.0},
        {"cmd": 10507, "weight_g": 10.04},
        {"cmd": 20501, "weight_g": 10.2},
        {"cmd": 20501, "weight_g": "heavy"},
        {"cmd": 20501, "weight_g": True},
    )
    assert [event.detail for event in events] == [{"grams": 10.0}, {"grams": 10.2}]


def test_time_left_is_estimated_from_the_water_poured() -> None:
    brew, clock = tracker()
    # Pours of 45, 90 and 90 ml at 3 ml/s, with 30 s and 10 s pauses: 115 s in all.
    first = feed(brew, {"cmd": 40523, "water_ml": 0.0})
    assert first == [
        MachineEvent(EventKind.WATER, {"ml": 0, "of_ml": 225.0}),
        MachineEvent(EventKind.TIME_LEFT, {"seconds": 115, "estimated": True}),
    ]
    assert feed(brew, {"cmd": 40523, "water_ml": 0.0}) == []
    # Half of pour 1 poured.
    assert feed(brew, {"cmd": 40523, "water_ml": 22.5})[-1].detail["seconds"] == 108
    # Pour 1 done: its 30 s pause runs on the clock.
    assert feed(brew, {"cmd": 40523, "water_ml": 45.0})[-1].detail["seconds"] == 100
    clock.now += 20
    assert feed(brew, {"cmd": 40523, "water_ml": 45.0})[-1].detail["seconds"] == 80
    clock.now += 60
    assert feed(brew, {"cmd": 40523, "water_ml": 45.0})[-1].detail["seconds"] == 70
    # Pour 2 started: no pause of pour 1 left.
    assert feed(brew, {"cmd": 40523, "water_ml": 75.0})[-1].detail["seconds"] == 60
    # All poured.
    assert feed(brew, {"cmd": 40523, "water_ml": 225.0})[-1].detail["seconds"] == 0
    assert feed(brew, {"cmd": 40523, "water_ml": "lots"}) == []


def test_water_poured_is_passed_on_in_whole_ml() -> None:
    brew, _ = tracker()
    # 500 ml is the last brew's: this one starts from nothing.
    readings = (500.0, 500.0, 0.0, 30.2, 30.4, 31.0)
    events = feed(brew, *({"cmd": 40523, "water_ml": ml} for ml in readings))
    water = [event.detail["ml"] for event in events if event.kind is EventKind.WATER]
    assert water == [0, 30, 31]


def test_the_water_count_left_from_the_last_brew_is_its_zero() -> None:
    brew, _ = tracker()
    # The machine still reports the last brew's 500 ml until this one pours.
    feed(brew, {"cmd": 40523, "water_ml": 500.0})
    assert EventKind.WATERING_STARTED not in kinds(feed(brew, {"cmd": 40523, "water_ml": 500.0}))
    # Then it starts this brew's count from nothing.
    events = feed(brew, {"cmd": 40523, "water_ml": 3.0})
    assert EventKind.WATERING_STARTED in kinds(events)
    assert events[-1].detail["seconds"] == 114


def test_the_machines_faults_end_the_brew_with_its_reason() -> None:
    for note, reason in (
        ({"cmd": 40517}, "no_beans"),
        ({"cmd": 8204}, "dose_water_error"),
        ({"cmd": 8203}, "gear_position_error"),
        ({"cmd": 40522, "water_enough": 0}, "no_water"),
    ):
        brew, _ = tracker()
        feed(brew, {"cmd": 40510, "pour_index": 1})
        assert feed(brew, note) == [
            MachineEvent(EventKind.BREW_ERROR, {"reason": reason, "pour": 2})
        ]
        assert not brew.active


def test_a_fault_while_grinding_is_at_pour_zero() -> None:
    brew, _ = tracker()
    assert feed(brew, {"cmd": 40517})[0].detail == {"reason": "no_beans", "pour": 0}


def test_water_coming_back_is_not_a_fault() -> None:
    brew, _ = tracker()
    assert feed(brew, {"cmd": 40522, "water_enough": 1}) == []
    assert brew.active


def test_a_brew_left_at_the_machine_is_stopped_by_the_machine() -> None:
    brew, _ = tracker(NO_GRIND_RECIPE)
    feed(brew, {"cmd": 40510, "pour_index": 0})
    assert feed(brew, {"cmd": 40513}) == [
        MachineEvent(EventKind.BREW_STOPPED, {"pour": 1, "by": "machine"})
    ]


def test_finjans_stop_ends_the_brew() -> None:
    brew, _ = tracker()
    assert brew.stopped() == [MachineEvent(EventKind.BREW_STOPPED, {"pour": 0, "by": "finjan"})]
    assert brew.stopped() == []


def test_a_forgotten_brew_hears_nothing_more() -> None:
    brew, _ = tracker()
    brew.forget()
    assert feed(brew, {"cmd": 40512}) == []


def test_other_notifications_mean_nothing_for_the_brew() -> None:
    brew, _ = tracker()
    assert feed(brew, {"cmd": 8023, "activity": 34}, {"cmd": 8108, "temperature_c": 80}) == []
    assert feed(brew, {"no": "cmd"}) == []
