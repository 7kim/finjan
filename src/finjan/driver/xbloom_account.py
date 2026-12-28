"""The real xBloom account, on xbloom-py's cloud client (FR-12, FR-13).

This is the only Finjan code that talks to the xBloom cloud. It signs in,
reads every recipe and turns each into an :class:`AccountRecipe`, and it
writes the recipes made in Finjan to their maker's account (#44), with
xbloom-py's own create and update calls. Core never
imports this module (the layer check keeps xbloom-py out of core); the hub's
entry point makes an :class:`XBloomAccount` and hands it to the sync.

Tests never reach the real service: :class:`XBloomAccount` takes its HTTP
session from a factory, and the tests pass one that answers with canned
responses.
"""

import asyncio
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import aiohttp
from xbloom import spec
from xbloom.cloud import XBloomAuthError, XBloomCloudClient
from xbloom.exceptions import XBloomError
from xbloom.models import Recipe

from finjan.driver.account import (
    BOILING_POINT,
    ROOM_TEMPERATURE,
    AccountPartlyReadError,
    AccountPour,
    AccountRecipe,
    AccountSignInError,
    AccountUnavailableError,
    RecipeToWrite,
    Temperature,
    WriteOutcome,
)

# Finjan's names for the account's codes. They are the values of core's
# DripperType and PourPattern, and a test keeps the two in step.
_DRIPPERS = {1: "xpod", 2: "omni", 3: "other", 4: "tea"}
_PATTERNS = {1: "center", 2: "spiral", 3: "ring"}
_DRIPPER_CODES = {name: code for code, name in _DRIPPERS.items()}
_PATTERN_CODES = {name: code for code, name in _PATTERNS.items()}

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


_PAGE_SIZE = 100
"""How many recipes xbloom-py asks a list for. It never asks for the next page."""
_LISTS = {
    "tuMyTeaRecipeCreated.tuhtml": "recipes made in the account",
    "tuMyRecipeShared.tuhtml": "recipes saved from share links",
}


class _WatchedClient(XBloomCloudClient):
    """xbloom-py's client, noting each recipe it leaves out of the list (#120).

    It logs and goes on when the shared list fails or a recipe can't be parsed,
    so its answer alone looks like the whole account.
    """

    def __init__(self, session: aiohttp.ClientSession) -> None:
        super().__init__(session)
        self.missed: list[str] = []
        self._sent = 0

    async def _post_encrypted(self, endpoint: str, payload: dict[str, Any]) -> dict[str, Any]:
        answer: dict[str, Any] = await super()._post_encrypted(endpoint, payload)
        self._sent = len(answer.get("list") or [])
        return answer

    async def _list_endpoint(
        self, endpoint: str, member_id: int, token: str, *, action: str
    ) -> list[Recipe]:
        what = _LISTS[endpoint]
        try:
            read = await super()._list_endpoint(endpoint, member_id, token, action=action)
        except (XBloomError, aiohttp.ClientError) as error:
            self.missed.append(f"the {what} couldn't be listed ({error})")
            raise
        if skipped := self._sent - len(read):
            recipes = "1 recipe" if skipped == 1 else f"{skipped} recipes"
            self.missed.append(f"{recipes} of the {what} couldn't be read")
        if self._sent >= _PAGE_SIZE:
            self.missed.append(f"only the first {_PAGE_SIZE} {what} are read")
        return read


class XBloomAccount:
    """:class:`RecipeAccount` and :class:`RecipeWriter` on xbloom-py's cloud client."""

    def __init__(
        self,
        *,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        session_factory: SessionFactory | None = None,
    ) -> None:
        self._timeout_s = timeout_s
        self._session_factory = session_factory or _default_session(timeout_s)

    async def _sign_in(
        self, client: XBloomCloudClient, email: str, password: str
    ) -> tuple[int, str]:
        login = await client.login(email, password)
        return int(login["memberId"]), str(login["token"])

    async def write_recipes(
        self, email: str, password: str, writes: Sequence[RecipeToWrite]
    ) -> list[WriteOutcome]:
        """Sign in once, add or change each recipe, then close the connection (#44).

        A recipe with an ``account_id`` is changed in place, so the xBloom app
        shows the change on the same recipe; one without is added. Each recipe
        that fails gets its own outcome, and the rest are still written.
        """
        if not writes:
            return []
        try:
            async with self._session_factory() as http:
                client = XBloomCloudClient(http)
                async with asyncio.timeout(self._timeout_s):
                    member_id, token = await self._sign_in(client, email, password)
                return [await self._write_one(client, member_id, token, write) for write in writes]
        except XBloomAuthError as error:
            msg = f"xBloom refused the sign-in ({error}). Check the login in the secrets file."
            raise AccountSignInError(msg) from None
        except TimeoutError:
            msg = f"xBloom didn't answer the sign-in within {self._timeout_s:g} seconds."
            raise AccountUnavailableError(msg) from None
        except (XBloomError, aiohttp.ClientError, OSError) as error:
            msg = f"xBloom couldn't be reached ({type(error).__name__}: {error})."
            raise AccountUnavailableError(msg) from None
        except (KeyError, TypeError, ValueError) as error:
            msg = f"xBloom gave an answer Finjan can't read ({type(error).__name__}: {error})."
            raise AccountUnavailableError(msg) from None

    async def _write_one(
        self, client: XBloomCloudClient, member_id: int, token: str, write: RecipeToWrite
    ) -> WriteOutcome:
        account_id = write.account_id
        try:
            body = cloud_recipe(write.recipe)
            async with asyncio.timeout(self._timeout_s):
                if account_id is None:
                    account_id = await client.create_recipe(member_id, token, body) or None
                    if account_id is None:
                        return WriteOutcome(
                            write.key, None, "xBloom added the recipe but gave it no id."
                        )
                else:
                    await client.update_recipe(member_id, token, account_id, body)
        except XBloomAuthError as error:
            reason = (
                "xBloom ended the session before the recipe was written."
                if error.expired
                else f"xBloom refused the sign-in ({error})."
            )
            return WriteOutcome(write.key, write.account_id, reason)
        except TimeoutError:
            reason = f"xBloom didn't answer within {self._timeout_s:g} seconds."
            return WriteOutcome(write.key, write.account_id, reason)
        except (XBloomError, aiohttp.ClientError, OSError) as error:
            reason = f"xBloom didn't take the recipe ({type(error).__name__}: {error})."
            return WriteOutcome(write.key, write.account_id, reason)
        except (KeyError, TypeError, ValueError) as error:
            reason = f"Finjan couldn't put the recipe in xBloom's shape ({error})."
            return WriteOutcome(write.key, write.account_id, reason)
        return WriteOutcome(write.key, account_id)

    async def fetch_recipes(self, email: str, password: str) -> list[AccountRecipe]:
        """Sign in, list the created and saved recipes, then close the connection."""
        try:
            async with self._session_factory() as http, asyncio.timeout(self._timeout_s):
                client = _WatchedClient(http)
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
        recipes = [account_recipe(raw) for raw in raws]
        if client.missed:
            msg = f"Only part of the xBloom account could be read: {'; '.join(client.missed)}."
            raise AccountPartlyReadError(msg, recipes)
        return recipes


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


def _degrees(value: Temperature, setting: str) -> float:
    """Degrees as the account keeps them: room temperature and boiling point are codes."""
    if value == ROOM_TEMPERATURE:
        return spec.ROOM_TEMP_C
    if value == BOILING_POINT:
        return spec.BOILING_POINT_C
    if isinstance(value, str):
        msg = f"{setting} has a temperature xBloom doesn't know: {value!r}"
        raise ValueError(msg)
    return float(value)


def _code(codes: Mapping[str, int], value: str, setting: str) -> int:
    code = codes.get(value)
    if code is None:
        msg = f"{setting} has a value xBloom doesn't know: {value!r}"
        raise ValueError(msg)
    return code


def _onoff(value: bool) -> int:
    return _ON if value else _OFF


def cloud_recipe(recipe: AccountRecipe) -> dict[str, Any]:
    """The recipe in xbloom-py's own shape, for its create and update calls (#44).

    The opposite of :func:`account_recipe`: reading back what this gives comes
    to the same recipe, which a test checks. Raises ``ValueError`` for a value
    xBloom has no code for; a recipe that passed the limits check has none.
    """
    pours = [
        {
            "volume_ml": pour.water_ml,
            "temperature_c": _degrees(pour.temperature, f"pour {number}"),
            "pattern": _code(_PATTERN_CODES, pour.pattern, f"pour {number} pattern"),
            "flow_rate": pour.flow_ml_s,
            "pause_s": int(pour.pause_s),
            "agitate_before": _onoff(pour.agitate_before),
            "agitate_after": _onoff(pour.agitate_after),
        }
        for number, pour in enumerate(recipe.pours, start=1)
    ]
    body: dict[str, Any] = {
        "name": recipe.name,
        "cup_type": _code(_DRIPPER_CODES, recipe.dripper, "dripper"),
        "dose_g": recipe.dose_g,
        "ratio": f"1:{recipe.ratio:g}",
        "water_ratio": recipe.ratio,
        "grinder_speed_rpm": int(recipe.grinder_speed_rpm),
        "pours": pours,
    }
    if recipe.grind == 0:
        # The grinder is skipped; the account keeps a size anyway, so xbloom-py's is used.
        body["grinder_size_enabled"] = _OFF
    else:
        body["grinder_size_enabled"] = _ON
        body["grind_size"] = recipe.grind
    if recipe.bypass_water_ml is not None and recipe.bypass_temperature is not None:
        body["bypass_water_enabled"] = _ON
        body["bypass_volume_ml"] = recipe.bypass_water_ml
        body["bypass_temp_c"] = _degrees(recipe.bypass_temperature, "bypass")
    else:
        body["bypass_water_enabled"] = _OFF
    return body
