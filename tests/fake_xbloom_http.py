"""A fake HTTP session that answers like the xBloom cloud, from canned files.

Every value in the canned files is made up. Nothing here opens a network
connection.
"""

import asyncio
import json
from collections.abc import Mapping
from pathlib import Path
from types import TracebackType
from typing import Any, Self, cast

import aiohttp

from finjan.driver.xbloom_account import XBloomAccount

CANNED = Path(__file__).parent / "fixtures" / "xbloom_account"
FAKE_EMAIL = "hakim@example.invalid"
FAKE_PASSWORD = "fake-xbloom-pass-0001"

Answer = Mapping[str, Any] | BaseException | None
"""A JSON answer, an error to raise, or None to never answer."""


def canned(endpoint: str) -> dict[str, Any]:
    """The canned answer for an endpoint, such as ``tMemberLogin.thtml``."""
    data: dict[str, Any] = json.loads((CANNED / f"{endpoint}.json").read_text(encoding="utf-8"))
    return data


def canned_answers() -> dict[str, Answer]:
    """A sign-in and both recipe lists, all from the canned files."""
    return {
        endpoint: canned(endpoint)
        for endpoint in (
            "tMemberLogin.thtml",
            "tuMyTeaRecipeCreated.tuhtml",
            "tuMyRecipeShared.tuhtml",
        )
    }


class _Response:
    def __init__(self, answer: Answer) -> None:
        self._answer = answer

    async def __aenter__(self) -> Self:
        if self._answer is None:
            await asyncio.Event().wait()  # never answers
        if isinstance(self._answer, BaseException):
            raise self._answer
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        return None

    def raise_for_status(self) -> None:
        return None

    async def json(self, content_type: str | None = None) -> Mapping[str, Any]:
        assert isinstance(self._answer, Mapping)
        return self._answer


class FakeXBloomHttp:
    """Stands in for ``aiohttp.ClientSession``. Records which endpoints were called."""

    def __init__(self, answers: Mapping[str, Answer]) -> None:
        self.answers = dict(answers)
        self.calls: list[str] = []
        self.login_bodies: list[dict[str, Any]] = []
        self.bodies: list[tuple[str, str]] = []
        """Every request body as sent, by endpoint. The recipe calls' are encrypted."""
        self.closed = False

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.closed = True

    def post(self, url: str, *, data: str, headers: Mapping[str, str]) -> _Response:
        endpoint = url.rsplit("/", 1)[-1]
        self.calls.append(endpoint)
        self.bodies.append((endpoint, data))
        if endpoint == "tMemberLogin.thtml":
            # The sign-in is plain JSON; the recipe calls are encrypted.
            self.login_bodies.append(json.loads(data))
        if endpoint not in self.answers:
            return _Response(aiohttp.ClientConnectionError(f"no canned answer for {endpoint}"))
        return _Response(self.answers[endpoint])


def fake_account(http: FakeXBloomHttp, timeout_s: float = 5.0) -> XBloomAccount:
    """The real :class:`XBloomAccount`, talking to ``http`` instead of xBloom."""
    return XBloomAccount(
        timeout_s=timeout_s, session_factory=lambda: cast("aiohttp.ClientSession", http)
    )
