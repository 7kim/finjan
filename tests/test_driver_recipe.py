"""Reading a recipe in Finjan's field names and turning it into the machine's (#11, #12)."""

from collections.abc import Mapping

import pytest
from xbloom import spec

from finjan.driver.interface import RecipeFormatError, RecipeNotSupportedError
from finjan.driver.recipe import (
    BOILING_POINT,
    ROOM_TEMPERATURE,
    PlannedPour,
    plan_as_recipe,
    plan_recipe,
    to_xbloom_recipe,
    wire_temperature,
)
from tests.sim_helpers import NO_GRIND_RECIPE, RECIPE

# The recipe as core's model (#12) gives it, every field filled in.
FULL: Mapping[str, object] = {
    "name": "Ethiopia light",
    "dripper": "omni",
    "dose_g": 16.0,
    "ratio": 15.5,
    "grind": 42,
    "grinder_speed_rpm": 90,
    "pours": [
        {
            "water_ml": 50.0,
            "temperature": BOILING_POINT,
            "pattern": "center",
            "flow_ml_s": 3.5,
            "pause_s": 35,
            "agitate_before": True,
            "agitate_after": False,
        },
        {
            "water_ml": 198.0,
            "temperature": 92,
            "pattern": "ring",
            "flow_ml_s": 3.0,
            "pause_s": 0,
            "agitate_before": False,
            "agitate_after": True,
        },
    ],
    "bypass": None,
}


def test_a_full_recipe_is_read_in_finjans_field_names() -> None:
    plan = plan_recipe(FULL)
    assert plan.name == "Ethiopia light"
    assert plan.dripper == "omni"
    assert plan.grinds
    assert plan.grinder_speed_rpm == 90
    assert plan.water_ml == 248.0
    assert plan.pours[0] == PlannedPour(
        water_ml=50.0,
        flow_ml_s=3.5,
        pause_s=35,
        temperature=BOILING_POINT,
        pattern="center",
        agitate_before=True,
    )
    assert plan.pours[1].pour_s == 66.0


def test_the_defaults_fill_what_a_short_recipe_leaves_out() -> None:
    plan = plan_recipe(
        {"dose_g": 15, "grind": 0, "pours": [{"water_ml": 90, "flow_ml_s": 3, "temperature": 93}]}
    )
    assert plan.name == ""
    assert plan.dripper == "other"
    assert not plan.grinds
    assert plan.grinder_speed_rpm == 0
    assert plan.pours[0].pattern == "spiral"
    assert plan.pours[0].pause_s == 0


def test_the_machines_field_names() -> None:
    assert to_xbloom_recipe(plan_recipe(FULL)) == {
        "name": "Ethiopia light",
        "dose_g": 16.0,
        "grinder_size": 42,
        "grinder_size_enabled": 1,
        "rpm": 90,
        "cup_type": 2,
        "pours": [
            {
                "volume_ml": 50.0,
                "temperature_c": 98,
                "pattern": 1,
                "flow_rate": 3.5,
                "pause_s": 35,
                "agitate_before": 1,
                "agitate_after": 2,
            },
            {
                "volume_ml": 198.0,
                "temperature_c": 92,
                "pattern": 3,
                "flow_rate": 3.0,
                "pause_s": 0,
                "agitate_before": 2,
                "agitate_after": 1,
            },
        ],
    }


def test_a_recipe_that_doesnt_grind_switches_the_grinder_off() -> None:
    machine = to_xbloom_recipe(plan_recipe(NO_GRIND_RECIPE))
    assert machine["grinder_size_enabled"] == 2
    assert machine["rpm"] == 0


def test_the_copied_codes_still_match_the_pinned_xbloom_py() -> None:
    assert wire_temperature(ROOM_TEMPERATURE) == spec.ROOM_TEMP_C
    assert wire_temperature(BOILING_POINT) == spec.BOILING_POINT_C
    assert wire_temperature(92.6) == 93
    assert spec.PATTERN_NAME_TO_API == {"centered": 1, "spiral": 2, "circular": 3}
    cups = {cup.label: cup.api for cup in spec.CUP_TYPES}
    assert cups == {"xPod": 1, "Omni dripper": 2, "Other": 3, "Tea": 4}
    drippers = {
        d: to_xbloom_recipe(plan_recipe({**RECIPE, "dripper": d}))["cup_type"]
        for d in ("xpod", "omni", "other", "tea")
    }
    assert drippers == {"xpod": 1, "omni": 2, "other": 3, "tea": 4}


def test_a_plan_reads_back_as_the_same_recipe() -> None:
    plan = plan_recipe(FULL)
    assert plan_recipe(plan_as_recipe(plan)) == plan


def test_bypass_water_is_not_sent_without_it() -> None:
    with pytest.raises(RecipeNotSupportedError, match="bypass"):
        plan_recipe({**FULL, "bypass": {"water_ml": 50.0, "temperature": 93}})


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"dose_g": None}, "dose"),
        ({"dose_g": 0}, "dose"),
        ({"dose_g": 15.5}, "dose as a whole number"),
        ({"dose_g": True}, "dose"),
        ({"dose_g": float("nan")}, "dose"),
        ({"grind": 4.5}, "grind"),
        ({"grind": -1}, "grind"),
        ({"grinder_speed_rpm": None}, "grinder speed"),
        ({"dripper": "mug"}, "dripper"),
        ({"pours": []}, "no pours"),
        ({"pours": "two"}, "no pours"),
        ({"pours": [42]}, "Pour 1"),
        ({"pours": [{"water_ml": 0, "flow_ml_s": 3, "temperature": 93}]}, "water of pour 1"),
        ({"pours": [{"water_ml": 9, "flow_ml_s": 0, "temperature": 93}]}, "flow rate of pour 1"),
        ({"pours": [{"water_ml": 9, "flow_ml_s": 3}]}, "temperature for pour 1"),
        ({"pours": [{"water_ml": 9, "flow_ml_s": 3, "temperature": "warm"}]}, "temperature"),
        (
            {"pours": [{"water_ml": 9, "flow_ml_s": 3, "temperature": 93, "pause_s": -2}]},
            "pause after pour 1",
        ),
        (
            {"pours": [{"water_ml": 9, "flow_ml_s": 3, "temperature": 93, "pattern": "zigzag"}]},
            "pattern",
        ),
        (
            {"pours": [{"water_ml": 9, "flow_ml_s": 3, "temperature": 93, "agitate_after": 1}]},
            "agitate_after",
        ),
    ],
)
def test_a_malformed_recipe_is_refused_with_what_is_wrong(
    change: Mapping[str, object], message: str
) -> None:
    with pytest.raises(RecipeFormatError, match=message):
        plan_recipe({**FULL, **change})
