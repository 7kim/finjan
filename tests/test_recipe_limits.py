"""The limits check (NFR-01, #12): every edge from spec section 9, inside and just outside.

The edge tables below repeat spec section 9 on purpose, so a change to
``limits.toml`` fails here until someone updates both. When the machine test
(#7, Q-01) moves a limit, change ``limits.toml`` and the matching rows here.
"""

from dataclasses import replace
from typing import Any

import pytest
from xbloom.ble import _gate_consistent_volumes

from finjan.core.recipes import (
    NO_GRINDING,
    Bypass,
    CheckedRecipe,
    CheckPoint,
    DripperType,
    LimitViolation,
    Pour,
    PourPattern,
    Recipe,
    RecipeRefusedError,
    RecipeSource,
    SpecialTemperature,
    check_before_save,
    check_before_send,
    check_on_sync_import,
    check_recipe,
)
from finjan.core.sync.local import recipe_to_json
from finjan.driver.link import load_frames
from finjan.driver.recipe import plan_recipe


def a_pour(**changes: Any) -> Pour:  # noqa: ANN401  (tests pass wrong types on purpose)
    pour = Pour(
        water_ml=60,
        temperature=92,
        pattern=PourPattern.SPIRAL,
        flow_ml_s=3.0,
        pause_s=10,
    )
    return replace(pour, **changes)


def a_recipe(**changes: Any) -> Recipe:  # noqa: ANN401  (tests pass wrong types on purpose)
    recipe = Recipe(
        name="Morning V60",
        dripper=DripperType.OMNI,
        dose_g=15,
        ratio=16,
        grind=40,
        grinder_speed_rpm=90,
        pours=(a_pour(water_ml=45), a_pour(water_ml=95), a_pour(water_ml=100, pause_s=0)),
    )
    return replace(recipe, **changes)


def one_pour(**changes: Any) -> Recipe:  # noqa: ANN401  (tests pass wrong types on purpose)
    return a_recipe(pours=(a_pour(**{"water_ml": 240, **changes}),))


def adding_up(recipe: Recipe) -> Recipe:
    """``recipe`` with two equal pours that add up to its dose times its ratio (#118)."""
    half = a_pour(water_ml=recipe.dose_g * recipe.ratio / 2)
    return replace(recipe, pours=(half, half))


def settings_that_failed(recipe: Recipe) -> list[str]:
    return [violation.setting for violation in check_recipe(recipe)]


# --- A valid recipe ---------------------------------------------------------


def test_a_valid_recipe_passes() -> None:
    assert check_recipe(a_recipe()) == ()


def test_a_valid_recipe_with_bypass_passes() -> None:
    recipe = a_recipe(bypass=Bypass(water_ml=30, temperature=SpecialTemperature.ROOM))
    assert check_recipe(recipe) == ()


# --- Every edge, inside and just outside ------------------------------------

DOSE_EDGES = [
    # Omni: 5 to 18 g in whole grams (#119), and the stricter 5 g, not xbloom-ble's 1 g.
    (DripperType.OMNI, 5, True),
    (DripperType.OMNI, 6, True),
    (DripperType.OMNI, 5.5, False),
    (DripperType.OMNI, 18, True),
    (DripperType.OMNI, 4.5, False),
    (DripperType.OMNI, 1, False),
    (DripperType.OMNI, 18.5, False),
    (DripperType.OMNI, 12.25, False),
    # Other dripper: 5 to 25 g.
    (DripperType.OTHER, 5, True),
    (DripperType.OTHER, 25, True),
    (DripperType.OTHER, 15.5, False),
    (DripperType.OTHER, 4.9, False),
    (DripperType.OTHER, 25.1, False),
    # xPod: 15 g fixed.
    (DripperType.XPOD, 15, True),
    (DripperType.XPOD, 14.5, False),
    (DripperType.XPOD, 15.5, False),
    # Tea: 1 to 5 g.
    (DripperType.TEA, 1, True),
    (DripperType.TEA, 5, True),
    (DripperType.TEA, 2.5, False),
    (DripperType.TEA, 0.5, False),
    (DripperType.TEA, 5.5, False),
]


@pytest.mark.parametrize(("dripper", "dose", "allowed"), DOSE_EDGES)
def test_dose_edges(dripper: DripperType, dose: float, allowed: bool) -> None:
    failed = settings_that_failed(adding_up(a_recipe(dripper=dripper, dose_g=dose)))
    assert failed == ([] if allowed else [f"dose for the {dripper} dripper"])


RECIPE_EDGES = [
    # Ratio 1:5 to 1:25 in 0.5 steps.
    ("ratio", 5, True),
    ("ratio", 25, True),
    ("ratio", 16.5, True),
    ("ratio", 4.5, False),
    ("ratio", 25.5, False),
    ("ratio", 16.25, False),
    # Grind 1 to 80, or 0 for no grinding.
    ("grind", NO_GRINDING, True),
    ("grind", 1, True),
    ("grind", 80, True),
    ("grind", -1, False),
    ("grind", 81, False),
    # Grinder speed 60 to 120 RPM in 10 RPM steps.
    ("grinder_speed_rpm", 60, True),
    ("grinder_speed_rpm", 120, True),
    ("grinder_speed_rpm", 50, False),
    ("grinder_speed_rpm", 130, False),
    ("grinder_speed_rpm", 95, False),
]

RECIPE_SETTING_NAMES = {
    "ratio": "ratio",
    "grind": "grind",
    "grinder_speed_rpm": "grinder speed",
}


@pytest.mark.parametrize(("field", "value", "allowed"), RECIPE_EDGES)
def test_recipe_setting_edges(field: str, value: float, allowed: bool) -> None:
    failed = settings_that_failed(adding_up(a_recipe(**{field: value})))
    assert failed == ([] if allowed else [RECIPE_SETTING_NAMES[field]])


@pytest.mark.parametrize(("count", "allowed"), [(1, True), (9, True), (0, False), (10, False)])
def test_number_of_pours_edges(count: int, allowed: bool) -> None:
    pours = tuple(a_pour(water_ml=240 / count) for _ in range(count))
    failed = settings_that_failed(a_recipe(pours=pours))
    assert failed == ([] if allowed else ["number of pours"])


POUR_EDGES = [
    # Water per pour 1 to 240 ml.
    ("water_ml", 1, True),
    ("water_ml", 240, True),
    ("water_ml", 0, False),
    ("water_ml", 241, False),
    # Temperature 40 to 95 °C, plus room temperature and boiling point.
    ("temperature", 40, True),
    ("temperature", 95, True),
    ("temperature", SpecialTemperature.ROOM, True),
    ("temperature", SpecialTemperature.BOILING, True),
    ("temperature", 39, False),
    ("temperature", 96, False),
    ("temperature", 92.5, False),
    # Flow 3.0 to 3.5 ml/s in 0.1 steps.
    ("flow_ml_s", 3.0, True),
    ("flow_ml_s", 3.1, True),
    ("flow_ml_s", 3.3, True),
    ("flow_ml_s", 3.5, True),
    ("flow_ml_s", 2.9, False),
    ("flow_ml_s", 3.6, False),
    ("flow_ml_s", 3.05, False),
    # Pause after a pour 0 to 59 s.
    ("pause_s", 0, True),
    ("pause_s", 59, True),
    ("pause_s", -1, False),
    ("pause_s", 60, False),
]

POUR_SETTING_NAMES = {
    "water_ml": "water",
    "temperature": "temperature",
    "flow_ml_s": "flow",
    "pause_s": "pause",
}


@pytest.mark.parametrize(("field", "value", "allowed"), POUR_EDGES)
def test_pour_setting_edges(field: str, value: object, allowed: bool) -> None:
    recipe = one_pour(**{field: value})
    if value == 1 and field == "water_ml":  # the rest of the water, in a second pour
        recipe = replace(recipe, pours=(*recipe.pours, a_pour(water_ml=239)))
    failed = settings_that_failed(recipe)
    assert failed == ([] if allowed else [f"pour 1 {POUR_SETTING_NAMES[field]}"])


BYPASS_EDGES = [
    (5, 92, True),
    (100, 92, True),
    (4, 92, False),
    (101, 92, False),
    (30, SpecialTemperature.BOILING, True),
    (30, 96, False),
]


@pytest.mark.parametrize(("water", "temperature", "allowed"), BYPASS_EDGES)
def test_bypass_edges(water: float, temperature: object, allowed: bool) -> None:
    recipe = a_recipe(bypass=Bypass(water_ml=water, temperature=temperature))  # type: ignore[arg-type]
    failed = settings_that_failed(recipe)
    if allowed:
        assert failed == []
    else:
        assert len(failed) == 1
        assert failed[0] in {"bypass water", "bypass temperature"}


# --- The pours make the ratio (#118) ------------------------------------------


def tea(dose_g: float, ratio: float, *water: float) -> Recipe:
    pours = tuple(a_pour(water_ml=ml) for ml in water)
    return a_recipe(
        name="Tea", dripper=DripperType.TEA, dose_g=dose_g, ratio=ratio, grind=0, pours=pours
    )


@pytest.mark.parametrize(
    ("recipe", "message"),
    [
        (
            tea(3, 15, 120, 120),
            "ratio is 1:15, but the pours make 1:80 (240 ml for 3 g); "
            "allowed pours that add up to 45 ml",
        ),
        (
            a_recipe(dose_g=10, ratio=16, pours=(a_pour(water_ml=240), a_pour(water_ml=160))),
            "ratio is 1:16, but the pours make 1:40 (400 ml for 10 g); "
            "allowed pours that add up to 160 ml",
        ),
        (
            a_recipe(ratio=15),
            "ratio is 1:15, but the pours make 1:16 (240 ml for 15 g); "
            "allowed pours that add up to 225 ml",
        ),
    ],
)
def test_pours_that_make_another_ratio_are_refused_naming_it(recipe: Recipe, message: str) -> None:
    (violation,) = check_recipe(recipe)
    assert str(violation) == message
    assert violation.field == "ratio"
    with pytest.raises(RecipeRefusedError):
        check_before_send(recipe, RecipeSource.AI)


def test_the_pours_may_be_whole_ml_of_an_uneven_product() -> None:
    # 15 g at 1:15.5 is 232.5 ml.
    cut = a_recipe(ratio=15.5, pours=(a_pour(water_ml=32), a_pour(water_ml=200)))
    assert check_recipe(cut) == ()


def test_a_recipe_that_passes_reaches_the_machine_with_its_water() -> None:
    """What the check passes, the frame carries, at the top of the ratio."""
    for dose, dripper in ((1, DripperType.TEA), (5, DripperType.OMNI), (18, DripperType.OMNI)):
        recipe = adding_up(a_recipe(dripper=dripper, dose_g=dose, ratio=25))
        assert check_recipe(recipe) == ()
        plan = plan_recipe(recipe_to_json(recipe))
        sent, _ratio = _gate_consistent_volumes([pour.water_ml for pour in plan.pours], dose)
        assert sum(sent) == dose * 25


@pytest.mark.parametrize("dripper", list(DripperType))
def test_a_dose_that_passes_reaches_the_machine_unchanged(dripper: DripperType) -> None:
    """Every half gram from 0.5 to 25.5 g: refused, or sent as it is (#119)."""
    sent = []
    for dose in (half / 2 for half in range(1, 52)):
        recipe = adding_up(a_recipe(dripper=dripper, dose_g=dose))
        if check_recipe(recipe):
            continue
        name, frame = load_frames(plan_recipe(recipe_to_json(recipe)))[0]
        # After the 10-byte header and the two bypass numbers, before the CRC.
        assert (name, int.from_bytes(frame[18:-2], "little")) == ("bypass+dose", dose)
        sent.append(dose)
    assert sent


# --- Agitation only with the spiral pattern ---------------------------------

AGITATION_CASES = [
    (PourPattern.SPIRAL, True, False, True),
    (PourPattern.SPIRAL, False, True, True),
    (PourPattern.SPIRAL, True, True, True),
    (PourPattern.RING, False, False, True),
    (PourPattern.CENTER, False, False, True),
    (PourPattern.RING, True, False, False),
    (PourPattern.RING, False, True, False),
    (PourPattern.CENTER, True, False, False),
    (PourPattern.CENTER, False, True, False),
]


@pytest.mark.parametrize(("pattern", "before", "after", "allowed"), AGITATION_CASES)
def test_agitation_only_with_spiral(
    pattern: PourPattern, before: bool, after: bool, allowed: bool
) -> None:
    recipe = one_pour(pattern=pattern, agitate_before=before, agitate_after=after)
    assert settings_that_failed(recipe) == ([] if allowed else ["pour 1 agitation"])


# --- Values of the wrong kind -------------------------------------------------


@pytest.mark.parametrize("value", [True, float("nan"), "15", None])
def test_a_dose_that_is_not_a_number_is_refused(value: object) -> None:
    assert settings_that_failed(a_recipe(dose_g=value)) == ["dose for the omni dripper"]


def test_a_grind_of_false_is_not_no_grinding() -> None:
    assert settings_that_failed(a_recipe(grind=False)) == ["grind"]


def test_an_unknown_pattern_is_refused() -> None:
    assert settings_that_failed(one_pour(pattern="zigzag")) == ["pour 1 pattern"]


def test_an_unknown_dripper_is_refused() -> None:
    assert settings_that_failed(a_recipe(dripper="mug")) == ["dripper"]


# --- Clear error messages ----------------------------------------------------

MESSAGES = [
    (
        a_recipe(dose_g=18.5),
        "dose for the omni dripper is 18.5 g; allowed 5 to 18 g, whole numbers",
    ),
    (
        a_recipe(dripper=DripperType.XPOD, dose_g=14),
        "dose for the xpod dripper is 14 g; allowed exactly 15 g",
    ),
    (a_recipe(ratio=26), "ratio is 1:26; allowed 1:5 to 25 in 0.5 steps"),
    (a_recipe(grind=81), "grind is 81; allowed 1 to 80, whole numbers, or 0"),
    (
        a_recipe(grinder_speed_rpm=95),
        "grinder speed is 95 RPM; allowed 60 to 120 RPM in 10 RPM steps",
    ),
    (
        a_recipe(pours=(a_pour(), a_pour(water_ml=241))),
        "pour 2 water is 241 ml; allowed 1 to 240 ml",
    ),
    (
        one_pour(temperature=96),
        "pour 1 temperature is 96 °C; allowed 40 to 95 °C, whole numbers,"
        " room temperature or boiling point",
    ),
    (one_pour(flow_ml_s=3.6), "pour 1 flow is 3.6 ml/s; allowed 3 to 3.5 ml/s in 0.1 ml/s steps"),
    (one_pour(pause_s=60), "pour 1 pause is 60 s; allowed 0 to 59 s, whole numbers"),
    (
        one_pour(pattern=PourPattern.RING, agitate_after=True),
        "pour 1 agitation is on with the ring pattern; allowed only with the spiral pattern",
    ),
    (
        a_recipe(bypass=Bypass(water_ml=101, temperature=92)),
        "bypass water is 101 ml; allowed 5 to 100 ml",
    ),
]


@pytest.mark.parametrize(("recipe", "message"), MESSAGES)
def test_error_message_names_the_setting_and_the_value(recipe: Recipe, message: str) -> None:
    assert [str(violation) for violation in check_recipe(recipe)] == [message]


def test_every_failed_setting_is_reported_not_just_the_first() -> None:
    recipe = a_recipe(
        dose_g=30,
        ratio=30,
        pours=(a_pour(water_ml=300, pattern=PourPattern.CENTER, agitate_before=True),),
    )
    assert settings_that_failed(recipe) == [
        "dose for the omni dripper",
        "ratio",
        "pour 1 water",
        "pour 1 agitation",
    ]


# --- The check runs on save, on sync import and before sending ---------------

BAD_RECIPE = a_recipe(dose_g=19)


@pytest.mark.parametrize("source", list(RecipeSource))
def test_save_refuses_a_bad_recipe_from_every_source(source: RecipeSource) -> None:
    with pytest.raises(RecipeRefusedError) as refused:
        check_before_save(BAD_RECIPE, source)
    assert refused.value.checkpoint is CheckPoint.SAVE
    assert refused.value.source is source
    assert refused.value.violations == (
        LimitViolation("dose for the omni dripper", "19 g", "5 to 18 g, whole numbers", "dose_g"),
    )


def test_sync_import_refuses_a_bad_recipe() -> None:
    with pytest.raises(RecipeRefusedError) as refused:
        check_on_sync_import(BAD_RECIPE)
    assert refused.value.checkpoint is CheckPoint.SYNC_IMPORT
    assert refused.value.source is RecipeSource.SYNC


@pytest.mark.parametrize("source", list(RecipeSource))
def test_a_bad_recipe_is_never_sent(source: RecipeSource) -> None:
    sent: list[CheckedRecipe] = []

    def send_to_machine(checked: CheckedRecipe) -> None:
        sent.append(checked)

    with pytest.raises(RecipeRefusedError):
        send_to_machine(check_before_send(BAD_RECIPE, source))
    assert sent == []


def test_the_refusal_message_says_what_where_and_from_whom() -> None:
    with pytest.raises(RecipeRefusedError) as refused:
        check_before_send(BAD_RECIPE, RecipeSource.MCP)
    assert str(refused.value) == (
        "Recipe 'Morning V60' from MCP was refused at send:"
        " dose for the omni dripper is 19 g; allowed 5 to 18 g, whole numbers"
    )


@pytest.mark.parametrize(
    ("checked", "checkpoint", "source"),
    [
        (check_before_save(a_recipe(), RecipeSource.BUTTON), CheckPoint.SAVE, RecipeSource.BUTTON),
        (check_on_sync_import(a_recipe()), CheckPoint.SYNC_IMPORT, RecipeSource.SYNC),
        (check_before_send(a_recipe(), RecipeSource.AI), CheckPoint.SEND, RecipeSource.AI),
    ],
)
def test_a_good_recipe_passes_every_checkpoint(
    checked: CheckedRecipe, checkpoint: CheckPoint, source: RecipeSource
) -> None:
    assert checked.recipe == a_recipe()
    assert checked.checkpoint is checkpoint
    assert checked.source is source


def test_a_checked_recipe_cannot_be_made_without_the_check() -> None:
    with pytest.raises(TypeError, match="only from the limits check"):
        CheckedRecipe(BAD_RECIPE, CheckPoint.SEND, RecipeSource.AI, object())
