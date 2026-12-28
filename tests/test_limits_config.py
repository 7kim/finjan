"""The machine limits come from limits.toml, match spec section 9, and are marked unverified."""

import math

import pytest
from xbloom import spec as xbloom_spec

from finjan.core.recipes import DripperType, Limit, machine_limits, parse_limits

# Spec section 9 (27 Dec 2026), as (min, max, step), with doses in whole grams (#119).
SPEC_SECTION_9: dict[str, tuple[float, float, float | None]] = {
    "dose.omni": (5, 18, 1),
    "dose.other": (5, 25, 1),
    "dose.xpod": (15, 15, None),
    "dose.tea": (1, 5, 1),
    "ratio": (5, 25, 0.5),
    "grind": (1, 80, 1),
    "grinder_speed": (60, 120, 10),
    "pours": (1, 9, 1),
    "pour_water": (1, 240, None),
    "temperature": (40, 95, 1),
    "flow": (3.0, 3.5, 0.1),
    "pause": (0, 59, 1),
    "bypass_water": (5, 100, None),
}


def test_shipped_limits_match_spec_section_9() -> None:
    shipped = {
        name: (limit.min, limit.max, limit.step)
        for name, limit in machine_limits().all_limits().items()
    }
    assert shipped == SPEC_SECTION_9


def test_every_limit_is_still_to_be_verified_on_the_machine() -> None:
    # Q-01 / #7: when a limit is tested on Hakim's xBloom Studio, set its
    # `verified` to true in limits.toml and take it out of this list.
    unverified = [
        name for name, limit in machine_limits().all_limits().items() if not limit.verified
    ]
    assert unverified == list(SPEC_SECTION_9)


# The pinned xbloom-py (spec section 10 reuse) is where these numbers came
# from. If an update of the pin changes one, this test says which, so the
# change is a decision and not an accident (R-12).
XBLOOM_PY_SAME = {
    "dose.omni": xbloom_spec.CUP_DOSE[2],
    "dose.other": xbloom_spec.CUP_DOSE[3],
    "dose.xpod": xbloom_spec.CUP_DOSE[1],
    "dose.tea": xbloom_spec.CUP_DOSE[4],
    "ratio": xbloom_spec.RATIO_DENOM,
    "grind": xbloom_spec.FIELDS["grind_size"],
    "grinder_speed": xbloom_spec.FIELDS["grinder_speed_rpm"],
    "pours": xbloom_spec.FIELDS["pour_count"],
    "flow": xbloom_spec.FIELDS["pour_flow_rate"],
    "pause": xbloom_spec.FIELDS["pour_pause_s"],
    "bypass_water": xbloom_spec.FIELDS["bypass_volume_ml"],
}


@pytest.mark.parametrize("name", list(XBLOOM_PY_SAME))
def test_limits_agree_with_the_pinned_xbloom_py(name: str) -> None:
    ours = machine_limits().all_limits()[name]
    theirs = XBLOOM_PY_SAME[name]
    assert (ours.min, ours.max) == (theirs.min, theirs.max)


def test_known_differences_from_xbloom_py() -> None:
    limits = machine_limits()
    # Spec section 9 starts a pour at 1 ml; xbloom-py allows 0.
    assert xbloom_spec.FIELDS["pour_volume_ml"].min == 0
    assert limits.pour_water.min == 1
    # xbloom-py stores room temperature and boiling point as 20 and 98 °C;
    # Finjan keeps them as named settings and allows 40 to 95 °C in between.
    assert (limits.temperature.min, limits.temperature.max) == xbloom_spec.BREW_TEMP_DEGREES_C


# --- Loading the file ---------------------------------------------------------

MINIMAL = """
[dose.omni]
min = 5
max = 18
[dose.other]
min = 5
max = 25
[dose.xpod]
min = 15
max = 15
[dose.tea]
min = 1
max = 5
[ratio]
min = 5
max = 25
[grind]
min = 1
max = 80
[grinder_speed]
min = 60
max = 120
[pours]
min = 1
max = 9
[pour_water]
min = 1
max = 240
[temperature]
min = 40
max = 95
[flow]
min = 3
max = 3.5
[pause]
min = 0
max = 59
[bypass_water]
min = 5
max = 100
"""


def test_a_minimal_file_loads_with_defaults() -> None:
    limits = parse_limits(MINIMAL)
    assert limits.dose[DripperType.TEA] == Limit(min=1, max=5)
    assert limits.ratio.step is None
    assert not limits.ratio.verified


def test_a_changed_limit_changes_the_check() -> None:
    limits = parse_limits(MINIMAL.replace("max = 240", "max = 200"))
    assert limits.pour_water.allows(200)
    assert not limits.pour_water.allows(201)


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        (MINIMAL.replace("[dose.tea]\nmin = 1\nmax = 5\n", ""), "no dose limit for"),
        (MINIMAL.replace("[pause]\nmin = 0\nmax = 59\n", ""), "no [pause] limit"),
        (MINIMAL.replace("[ratio]\nmin = 5\n", "[ratio]\nmin = 50\n"), "above max"),
        (MINIMAL.replace("[ratio]\nmin = 5\n", "[ratio]\nstep = 0\nmin = 5\n"), "above 0"),
        (MINIMAL.replace("[ratio]\nmin = 5\n", "[ratio]\nmaxx = 5\nmin = 5\n"), "unknown keys"),
        (MINIMAL.replace("[ratio]\nmin = 5\n", "[ratio]\n"), "needs 'min'"),
        ("ratio = 5\n" + MINIMAL.replace("[ratio]\nmin = 5\nmax = 25\n", ""), "must be a table"),
    ],
)
def test_a_broken_file_is_refused(text: str, problem: str) -> None:
    with pytest.raises(ValueError, match=r"limits\.toml") as error:
        parse_limits(text)
    assert problem in str(error.value)


def test_limit_steps_count_from_the_minimum() -> None:
    limit = Limit(min=3.0, max=3.5, step=0.1)
    assert all(limit.allows(3.0 + tenth / 10) for tenth in range(6))
    assert not limit.allows(3.05)
    assert not limit.allows(math.inf)
