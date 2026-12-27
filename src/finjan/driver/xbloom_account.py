"""The real xBloom account, on xbloom-py's cloud client (FR-12).

This is the only Finjan code that talks to the xBloom cloud. It signs in,
reads every recipe and turns each into an :class:`AccountRecipe`. Core never
imports this module (the layer check keeps xbloom-py out of core); the hub's
entry point makes an :class:`XBloomAccount` and hands it to the sync.

Tests never reach the real service: :class:`XBloomAccount` takes its HTTP
session from a factory, and the tests pass one that answers with canned
responses.
"""

import asyncio
from collections.abc import Callable, Mapping

import aiohttp
from xbloom import spec
from xbloom.cloud import XBloomAuthError, XBloomCloudClient
from xbloom.exceptions import XBloomError

from finjan.driver.account import (
    BOILING_POINT,
    ROOM_TEMPERATURE,
    AccountPour,
    AccountRecipe,
    AccountSignInError,
    AccountUnavailableError,
    Temperature,
)

# Finjan's names for the account's codes. They are the values of core's
# DripperType and PourPattern, and a test keeps the two in step.
_DRIPPERS = {1: "xpod", 2: "omni", 3: "other", 4: "tea"}
_PATTERNS = {1: "center", 2: "spiral", 3: "ring"}

# The account's yes and no.
_ON = 1
_OFF = 2

DEFAULT_TIMEOUT_S = 30.0
"""How long one sign-in and recipe list may take before the sync gives up."""


SessionFactory = Callable[[], aiohttp.ClientSession]


def _default_session(timeout_s: float) -> SessionFactory:
    def make() -> aiohttp.ClientSession:
        return aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout_s))

    return make


class XBloomAccount:
    """:class:`RecipeAccount` on xbloom-py's cloud client."""

    def __init__(
        self,
        *,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        session_factory: SessionFactory | None = None,
    ) -> None:
        self._timeout_s = timeout_s
        self._session_factory = session_factory or _default_session(timeout_s)

    async def fetch_recipes(self, email: str, password: str) -> list[AccountRecipe]:
        """Sign in, list the created and saved recipes, then close the connection."""
        try:
            async with self._session_factory() as http, asyncio.timeout(self._timeout_s):
                client = XBloomCloudClient(http)
                login = await client.login(email, password)
                raws = await client.list_recipes(int(login["memberId"]), str(login["token"]))
        except XBloomAuthError as error:
            if error.expired:
                msg = "xBloom ended the session while the recipes were being read. Try again."
                raise AccountUnavailableError(msg) from None
            msg = f"xBloom refused the sign-in ({error}). Check the login in the secrets file."
            raise AccountSignInError(msg) from None
        except TimeoutError:
            msg = f"xBloom didn't answer within {self._timeout_s:g} seconds."
            raise AccountUnavailableError(msg) from None
        except (XBloomError, aiohttp.ClientError, OSError) as error:
            msg = f"xBloom couldn't be reached ({type(error).__name__}: {error})."
            raise AccountUnavailableError(msg) from None
        except (KeyError, TypeError, ValueError) as error:
            msg = f"xBloom gave an answer Finjan can't read ({type(error).__name__}: {error})."
            raise AccountUnavailableError(msg) from None
        return [account_recipe(raw) for raw in raws]


def _temperature(degrees: float) -> Temperature:
    if degrees == spec.ROOM_TEMP_C:
        return ROOM_TEMPERATURE
    if degrees == spec.BOILING_POINT_C:
        return BOILING_POINT
    return degrees


def _flag(value: object, setting: str, problems: list[str]) -> bool:
    if value == _ON:
        return True
    if value != _OFF:
        problems.append(f"{setting} has the unknown setting {value!r}")
    return False


def _pour(raw: Mapping[str, object], number: int, problems: list[str]) -> AccountPour:
    pattern_code = raw.get("pattern")
    pattern = _PATTERNS.get(pattern_code) if isinstance(pattern_code, int) else None
    return AccountPour(
        water_ml=_number(raw.get("volume_ml")),
        temperature=_temperature(_number(raw.get("temperature_c"))),
        pattern=pattern or f"pattern {pattern_code}",
        flow_ml_s=_number(raw.get("flow_rate")),
        pause_s=_number(raw.get("pause_s")),
        agitate_before=_flag(raw.get("agitate_before"), f"pour {number} agitation", problems),
        agitate_after=_flag(raw.get("agitate_after"), f"pour {number} agitation", problems),
    )


def _number(value: object) -> float:
    """The value as a float, or NaN (which the limits check refuses) if it isn't a number."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return float("nan")
    return float(value)


def account_recipe(raw: Mapping[str, object]) -> AccountRecipe:
    """Turn one recipe as xbloom-py parses it into an :class:`AccountRecipe`.

    Never raises on odd values: what can't be read is listed in ``problems``,
    or comes through as a value the limits check refuses.
    """
    problems: list[str] = []
    cup_code = raw.get("cup_type")
    dripper = _DRIPPERS.get(cup_code) if isinstance(cup_code, int) else None

    grind = _number(raw.get("grinder_size"))
    if not _flag(raw.get("grinder_size_enabled"), "grinder", problems):
        grind = 0.0

    raw_pours = raw.get("pours")
    pours: list[AccountPour] = []
    if isinstance(raw_pours, list):
        for number, raw_pour in enumerate(raw_pours, start=1):
            if isinstance(raw_pour, Mapping):
                pours.append(_pour(raw_pour, number, problems))
            else:
                problems.append(f"pour {number} can't be read")

    bypass_water: float | None = None
    bypass_temperature: Temperature | None = None
    if _flag(raw.get("bypass_water_enabled"), "bypass", problems):
        water = raw.get("bypass_volume_ml")
        degrees = raw.get("bypass_temp_c")
        if water is None or degrees is None:
            problems.append("bypass is on, but the account gives no bypass water or temperature")
        else:
            bypass_water = _number(water)
            bypass_temperature = _temperature(_number(degrees))

    return AccountRecipe(
        account_id=str(raw.get("id", "")),
        name=str(raw.get("name", "")),
        dripper=dripper or f"cup type {cup_code}",
        dose_g=_number(raw.get("dose_g")),
        ratio=_number(raw.get("water_ratio")),
        grind=grind,
        grinder_speed_rpm=_number(raw.get("rpm")),
        pours=tuple(pours),
        bypass_water_ml=bypass_water,
        bypass_temperature=bypass_temperature,
        problems=tuple(problems),
    )
