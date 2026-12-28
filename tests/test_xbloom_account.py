"""The xBloom account reader in the driver (#14). Every answer is canned and fake."""

import asyncio
import math
from typing import Any

import aiohttp
import pytest

from finjan.core.recipes import DripperType, PourPattern, SpecialTemperature
from finjan.driver.account import (
    BOILING_POINT,
    ROOM_TEMPERATURE,
    AccountPartlyReadError,
    AccountRecipe,
    AccountSignInError,
    AccountUnavailableError,
)
from finjan.driver.xbloom_account import XBloomAccount, account_recipe
from tests.fake_xbloom_http import (
    FAKE_EMAIL,
    FAKE_PASSWORD,
    FakeXBloomHttp,
    canned,
    canned_answers,
    fake_account,
)


def fetch(http: FakeXBloomHttp, timeout_s: float = 5.0) -> list[AccountRecipe]:
    return asyncio.run(fake_account(http, timeout_s).fetch_recipes(FAKE_EMAIL, FAKE_PASSWORD))


def by_id(recipes: list[AccountRecipe]) -> dict[str, AccountRecipe]:
    return {recipe.account_id: recipe for recipe in recipes}


def test_signs_in_and_reads_both_recipe_lists() -> None:
    http = FakeXBloomHttp(canned_answers())
    recipes = by_id(fetch(http))
    assert set(recipes) == {"101", "102", "103", "104", "201"}
    assert http.calls == [
        "tMemberLogin.thtml",
        "tuMyTeaRecipeCreated.tuhtml",
        "tuMyRecipeShared.tuhtml",
    ]
    assert http.login_bodies[0]["email"] == FAKE_EMAIL
    assert http.login_bodies[0]["password"] == FAKE_PASSWORD
    assert http.closed


def test_recipe_comes_through_under_finjans_names() -> None:
    recipe = by_id(fetch(FakeXBloomHttp(canned_answers())))["101"]
    assert recipe.name == "Morning omni"
    assert recipe.dripper == "omni"
    assert (recipe.dose_g, recipe.ratio, recipe.grind, recipe.grinder_speed_rpm) == (
        15.0,
        16.0,
        50.0,
        100.0,
    )
    bloom, second, third = recipe.pours
    assert (bloom.water_ml, bloom.temperature, bloom.pattern) == (40.0, 93.0, "spiral")
    assert (bloom.flow_ml_s, bloom.pause_s) == (3.0, 30.0)
    assert (bloom.agitate_before, bloom.agitate_after) == (False, True)
    assert second.pattern == "ring"
    assert (third.pattern, third.temperature) == ("center", BOILING_POINT)
    assert recipe.bypass_water_ml is None
    assert recipe.problems == ()


def test_grinder_off_room_temperature_and_bypass() -> None:
    recipe = by_id(fetch(FakeXBloomHttp(canned_answers())))["103"]
    assert recipe.dripper == "other"
    assert recipe.grind == 0
    assert recipe.pours[0].temperature == ROOM_TEMPERATURE
    assert (recipe.bypass_water_ml, recipe.bypass_temperature) == (50.0, 90.0)


def test_driver_names_match_core() -> None:
    """The driver can't import core, so its names are checked against core here."""
    recipes = fetch(FakeXBloomHttp(canned_answers()))
    assert {recipe.dripper for recipe in recipes} <= {d.value for d in DripperType}
    patterns = {pour.pattern for recipe in recipes for pour in recipe.pours}
    assert patterns == {p.value for p in PourPattern}
    assert {ROOM_TEMPERATURE, BOILING_POINT} == {t.value for t in SpecialTemperature}


def test_refused_login_is_a_sign_in_error() -> None:
    answers = canned_answers()
    answers["tMemberLogin.thtml"] = {"result": "fail", "info": "wrong email or password"}
    with pytest.raises(AccountSignInError, match="refused the sign-in"):
        fetch(FakeXBloomHttp(answers))


def test_password_is_not_in_the_error() -> None:
    answers = canned_answers()
    answers["tMemberLogin.thtml"] = {"result": "fail", "info": "wrong email or password"}
    with pytest.raises(AccountSignInError) as raised:
        fetch(FakeXBloomHttp(answers))
    assert FAKE_PASSWORD not in str(raised.value)


def test_expired_session_mid_list_is_unavailable() -> None:
    answers = canned_answers()
    answers["tuMyTeaRecipeCreated.tuhtml"] = {"result": "fail", "code": 10001}
    with pytest.raises(AccountUnavailableError, match="ended the session"):
        fetch(FakeXBloomHttp(answers))


@pytest.mark.parametrize(
    "answer",
    [
        aiohttp.ClientConnectionError("connection refused"),
        OSError("network is unreachable"),
    ],
)
def test_network_failure_is_unavailable(answer: BaseException) -> None:
    answers = canned_answers()
    answers["tMemberLogin.thtml"] = answer
    with pytest.raises(AccountUnavailableError, match="couldn't be reached"):
        fetch(FakeXBloomHttp(answers))


def test_server_error_on_the_recipe_list_is_unavailable() -> None:
    answers = canned_answers()
    answers["tuMyTeaRecipeCreated.tuhtml"] = {"result": "fail", "info": "server busy"}
    with pytest.raises(AccountUnavailableError, match="server busy"):
        fetch(FakeXBloomHttp(answers))


def test_login_answer_without_a_token_is_a_sign_in_error() -> None:
    answers = canned_answers()
    answers["tMemberLogin.thtml"] = {"result": "success", "member": {}}
    with pytest.raises(AccountSignInError):
        fetch(FakeXBloomHttp(answers))


def test_unreadable_login_answer_is_unavailable() -> None:
    answers = canned_answers()
    answers["tMemberLogin.thtml"] = {"result": "success", "token": "x", "member": {"tableId": "a"}}
    with pytest.raises(AccountUnavailableError, match="can't read"):
        fetch(FakeXBloomHttp(answers))


def test_no_answer_times_out() -> None:
    answers = canned_answers()
    answers["tuMyTeaRecipeCreated.tuhtml"] = None
    with pytest.raises(AccountUnavailableError, match=r"didn't answer within 0\.05 seconds"):
        fetch(FakeXBloomHttp(answers), timeout_s=0.05)


# --- Only part of the account could be read (#120) --------------------------


@pytest.mark.parametrize(
    ("answer", "why"),
    [
        ({"result": "fail", "info": "server busy"}, "server busy"),
        (aiohttp.ClientConnectionError("connection reset"), "connection reset"),
    ],
)
def test_shared_list_failure_says_so_and_keeps_the_own_recipes(answer: Any, why: str) -> None:  # noqa: ANN401 - an answer or an error
    # xbloom-py leaves out the shared list when only that call fails.
    answers = canned_answers()
    answers["tuMyRecipeShared.tuhtml"] = answer
    with pytest.raises(AccountPartlyReadError, match=f"saved from share links.*{why}") as raised:
        fetch(FakeXBloomHttp(answers))
    assert set(by_id(list(raised.value.recipes))) == {"101", "102", "103", "104"}


def test_a_recipe_xbloom_py_skips_is_a_partly_read_account() -> None:
    answers = canned_answers()
    created = canned("tuMyTeaRecipeCreated.tuhtml")
    created["list"][0] = {"tableId": 101}  # nothing else of it
    answers["tuMyTeaRecipeCreated.tuhtml"] = created
    with pytest.raises(AccountPartlyReadError, match="1 recipe") as raised:
        fetch(FakeXBloomHttp(answers))
    assert set(by_id(list(raised.value.recipes))) == {"102", "103", "104", "201"}


@pytest.mark.parametrize(("count", "whole"), [(99, True), (100, False)])
def test_a_full_page_may_have_more_behind_it(count: int, whole: bool) -> None:
    answers = canned_answers()
    created = canned("tuMyTeaRecipeCreated.tuhtml")
    created["list"] = [{**created["list"][0], "tableId": 1000 + n} for n in range(count)]
    answers["tuMyTeaRecipeCreated.tuhtml"] = created
    http = FakeXBloomHttp(answers)
    if whole:
        assert len(fetch(http)) == count + 1
        return
    with pytest.raises(AccountPartlyReadError, match="first 100") as raised:
        fetch(http)
    assert len(raised.value.recipes) == count + 1


def test_the_real_session_is_refused_in_tests() -> None:
    with pytest.raises(AssertionError, match="must not open a real HTTP session"):
        asyncio.run(XBloomAccount().fetch_recipes(FAKE_EMAIL, FAKE_PASSWORD))


# --- Odd values in a recipe -------------------------------------------------


def parsed(**changes: Any) -> dict[str, Any]:  # noqa: ANN401 - JSON values
    """A recipe as xbloom-py parses it, with ``changes`` applied."""
    recipe: dict[str, Any] = {
        "id": "9",
        "name": "Odd",
        "dose_g": 15.0,
        "water_ratio": 16.0,
        "grinder_size": 50.0,
        "grinder_size_enabled": 1,
        "rpm": 100,
        "pours": [
            {
                "volume_ml": 240.0,
                "temperature_c": 93.0,
                "pattern": 2,
                "flow_rate": 3.0,
                "pause_s": 0,
                "agitate_before": 2,
                "agitate_after": 2,
            }
        ],
        "cup_type": 2,
        "bypass_water_enabled": 2,
    }
    recipe.update(changes)
    return recipe


def test_unknown_codes_come_through_as_named_values() -> None:
    pour = parsed()["pours"][0] | {"pattern": 7}
    recipe = account_recipe(parsed(cup_type=9, pours=[pour]))
    assert recipe.dripper == "cup type 9"
    assert recipe.pours[0].pattern == "pattern 7"


def test_unknown_flags_are_problems() -> None:
    pour = parsed()["pours"][0] | {"agitate_before": 5}
    recipe = account_recipe(parsed(grinder_size_enabled=0, bypass_water_enabled=3, pours=[pour]))
    assert recipe.problems == (
        "grinder has the unknown setting 0",
        "pour 1 agitation has the unknown setting 5",
        "bypass has the unknown setting 3",
    )
    assert recipe.grind == 0


def test_bypass_on_without_values_is_a_problem() -> None:
    recipe = account_recipe(parsed(bypass_water_enabled=1))
    assert recipe.bypass_water_ml is None
    assert recipe.problems == (
        "bypass is on, but the account gives no bypass water or temperature",
    )


def test_missing_numbers_are_nan_and_bad_pours_are_problems() -> None:
    recipe = account_recipe(parsed(dose_g=None, rpm="fast", pours=[None]))
    assert math.isnan(recipe.dose_g)
    assert math.isnan(recipe.grinder_speed_rpm)
    assert recipe.pours == ()
    assert recipe.problems == ("pour 1 can't be read",)


def test_pours_that_are_not_a_list_give_no_pours() -> None:
    assert account_recipe(parsed(pours="none")).pours == ()
