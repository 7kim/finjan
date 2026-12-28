"""Recipes from an xBloom share link or its QR code (#45, FR-14).

A pasted link, or a QR code read from a photo, shows the recipe first and adds
nothing. Saving adds it to the person's own recipes made in Finjan, after the
limits check (NFR-01). A link or code that can't be read shows a clear error
and adds nothing.

Every share link, share id, recipe and QR code here is made up. No test reaches
xBloom: the share page answers from canned files through a fake HTTP session,
and the hub reads shared recipes from a fake.
"""

import asyncio
import json
from collections.abc import Iterator, Mapping
from dataclasses import replace
from pathlib import Path
from types import TracebackType
from typing import Any, Self, cast

import aiohttp
import pytest
import zxingcpp
from fastapi.testclient import TestClient
from multidict import CIMultiDict, CIMultiDictProxy
from sqlalchemy import Engine
from yarl import URL

from finjan.api.app import API_PREFIX, create_app
from finjan.core.activity import ActivityAction, ActivitySource, AiName, Surface
from finjan.core.errors import (
    ErrorCode,
    ProfileKeepsNothingError,
    QrCodeUnreadableError,
    SharedRecipeNotFoundError,
    SharedRecipeUnreadableError,
    ShareLinkInvalidError,
    XBloomUnavailableError,
)
from finjan.core.hub import Hub
from finjan.core.recipes import DripperType, PourPattern, RecipeRefusedError
from finjan.core.shared_recipes import (
    SHARED_NAME,
    SharedRecipePreview,
    read_qr_code,
    read_shared_recipe,
)
from finjan.driver.account import AccountRecipe
from finjan.driver.shared import (
    BadShareLinkError,
    NoSharedRecipeError,
    ShareLinkUnavailableError,
    share_id_from_text,
)
from finjan.driver.xbloom_share import XBloomSharedRecipes
from tests.fake_hub import (
    GONE_ID,
    OFFLINE_ID,
    OUTSIDE_ID,
    SHARED,
    SHARED_ID,
    SHARED_LINK,
    UNREADABLE_ID,
    FakeSharedRecipes,
    SeededHub,
    seeded_hub,
)

IPHONE = ActivitySource(Surface.IPHONE)
FROM_IPHONE = {"Finjan-Surface": "iphone"}
CANNED = Path(__file__).parent / "fixtures" / "xbloom_share"
PREVIEW = f"{API_PREFIX}/profiles/{{profile}}/shared-recipes/preview"
ADD = f"{API_PREFIX}/profiles/{{profile}}/shared-recipes"
READ_QR = f"{API_PREFIX}/shared-recipes/read-qr"


def link(share_id: str) -> str:
    return f"https://share-h5.xbloom.com/?id={share_id}"


# --- Reading the link -------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "share_id"),
    [
        (SHARED_LINK, SHARED_ID),
        # A "+" in the link stays a "+": it is part of the id, not a space.
        ("https://share-h5.xbloom.com/?id=ab+cd/ef==", "ab+cd/ef=="),
        # The same id, encoded as a browser would copy it.
        ("https://share-h5.xbloom.com/?id=7G6KCNhtht2%2BzWbf9U7Vnw%3D%3D", SHARED_ID),
        ("https://share-h5.xbloom.com/?lang=en&id=AbCdEf123456", "AbCdEf123456"),
        ("https://share-h5.xbloom.com/#/recipe?id=AbCdEf123456", "AbCdEf123456"),
        ("http://SHARE-H5.XBLOOM.COM/?id=AbCdEf123456", "AbCdEf123456"),
        ("https://xbloom.com/share?id=AbCdEf123456", "AbCdEf123456"),
        # A whole share message, with the link in it and a full stop after it.
        (f"Try my recipe on xBloom! {SHARED_LINK}.", SHARED_ID),
        (f"  {SHARED_LINK}\n", SHARED_ID),
        # A bare share id, as ha-xbloom's recipe field takes one.
        (SHARED_ID, SHARED_ID),
    ],
)
def test_the_share_id_is_found_in_a_link_a_message_or_on_its_own(text: str, share_id: str) -> None:
    assert share_id_from_text(text) == share_id


@pytest.mark.parametrize(
    ("text", "says"),
    [
        ("", "Paste an xBloom share link"),
        ("   ", "Paste an xBloom share link"),
        ("https://example.com/?id=AbCdEf123456", "isn't an xBloom share link"),
        # Only xBloom's own domain counts, not one that only starts like it.
        ("https://share-h5.xbloom.com.example.net/?id=AbCdEf123456", "isn't an xBloom"),
        ("https://notxbloom.com/?id=AbCdEf123456", "isn't an xBloom share link"),
        ("https://share-h5.xbloom.com/", "names no recipe"),
        ("https://share-h5.xbloom.com/?id=", "names no recipe"),
        ("https://share-h5.xbloom.com/?id=a%20b%20c%20d%20e", "can't be read"),
        ("https://share-h5.xbloom.com/?id=short", "can't be read"),
        ("http://[::1/?id=AbCdEf123456", "can't be read"),
        ("my friend's recipe", "isn't an xBloom share link"),
        ("x" * 2001, "too long"),
    ],
)
def test_text_that_isnt_a_share_link_is_refused_in_plain_words(text: str, says: str) -> None:
    with pytest.raises(BadShareLinkError, match=says):
        share_id_from_text(text)


# --- Reading the recipe from xBloom's share page ----------------------------


def canned(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((CANNED / f"{name}.json").read_text(encoding="utf-8"))
    return data


Answer = Mapping[str, Any] | BaseException | int | None
"""A JSON answer, an error to raise, an HTTP status to fail with, or None to never answer."""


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
        if isinstance(self._answer, int):
            url = URL("https://client-api.xbloom.com/RecipeDetail.html")
            info = aiohttp.RequestInfo(url, "POST", CIMultiDictProxy(CIMultiDict()), url)
            raise aiohttp.ClientResponseError(info, (), status=self._answer)

    async def json(self, content_type: str | None = None) -> Mapping[str, Any]:
        assert isinstance(self._answer, Mapping)
        return self._answer


class FakeSharePage:
    """Stands in for ``aiohttp.ClientSession`` on xBloom's share page. Records each body."""

    def __init__(self, answer: Answer) -> None:
        self.answer = answer
        self.bodies: list[dict[str, Any]] = []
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

    def post(self, url: str, *, json: dict[str, Any], headers: Mapping[str, str]) -> _Response:
        assert url == "https://client-api.xbloom.com/RecipeDetail.html"
        self.bodies.append(json)
        return _Response(self.answer)


def fetch(page: FakeSharePage, share_id: str = SHARED_ID, timeout_s: float = 5.0) -> AccountRecipe:
    reader = XBloomSharedRecipes(
        timeout_s=timeout_s, session_factory=lambda: cast("aiohttp.ClientSession", page)
    )
    return asyncio.run(reader.fetch_shared(share_id))


def test_a_shared_recipe_comes_through_under_finjans_names() -> None:
    page = FakeSharePage(canned("RecipeDetail.html"))
    recipe = fetch(page)
    assert page.bodies[0]["tableIdOfRSA"] == SHARED_ID
    assert page.closed
    assert recipe.name == "Friend's ring pour"
    assert (recipe.dripper, recipe.dose_g, recipe.ratio, recipe.grind) == ("omni", 16, 15, 55)
    assert recipe.grinder_speed_rpm == 90
    bloom, main = recipe.pours
    assert (bloom.water_ml, bloom.temperature, bloom.pattern, bloom.pause_s) == (
        40,
        94,
        "spiral",
        30,
    )
    assert (bloom.agitate_before, bloom.agitate_after) == (False, True)
    assert (main.water_ml, main.pattern, main.flow_ml_s) == (200, "ring", 3.5)
    assert recipe.bypass_water_ml is None
    assert recipe.problems == ()


@pytest.mark.parametrize("answer", [canned("RecipeDetail.html.missing"), 404, 410])
def test_a_link_xbloom_has_no_recipe_for_says_so(answer: Answer) -> None:
    with pytest.raises(NoSharedRecipeError, match="no recipe at this link"):
        fetch(FakeSharePage(answer))


@pytest.mark.parametrize(
    ("answer", "says"),
    [
        (503, "HTTP 503"),
        (aiohttp.ClientConnectionError("no route"), "couldn't be reached"),
        (OSError("network down"), "couldn't be reached"),
        ({"result": "success", "recipeVo": {"theName": "no id"}}, "can't read"),
    ],
)
def test_xbloom_out_of_reach_or_an_odd_answer_says_so(answer: Answer, says: str) -> None:
    with pytest.raises(ShareLinkUnavailableError, match=says):
        fetch(FakeSharePage(answer))


def test_xbloom_that_never_answers_gives_up() -> None:
    with pytest.raises(ShareLinkUnavailableError, match=r"didn't answer within 0\.05 seconds"):
        fetch(FakeSharePage(None), timeout_s=0.05)


# --- The preview, in core ---------------------------------------------------


def preview(text: str, source: FakeSharedRecipes | None = None) -> SharedRecipePreview:
    return asyncio.run(read_shared_recipe(source or FakeSharedRecipes(), text))


def test_the_preview_is_the_recipe_checked_against_the_limits() -> None:
    shown = preview(f"Try this: {SHARED_LINK}")
    assert shown.share_id == SHARED_ID
    assert shown.recipe.name == "Friend's ring pour"
    assert shown.recipe.dripper is DripperType.OMNI
    assert shown.recipe.pours[0].pattern is PourPattern.SPIRAL
    assert (shown.violations, shown.unreadable, shown.can_save) == ((), (), True)


def test_a_preview_names_each_setting_outside_the_limits() -> None:
    shown = preview(link(OUTSIDE_ID))
    assert not shown.can_save
    assert [v.field for v in shown.violations] == ["dose_g"]


def test_a_preview_says_what_couldnt_be_read() -> None:
    shown = preview(link(UNREADABLE_ID))
    assert not shown.can_save
    assert shown.unreadable == ("pour 1 agitation has the setting 7",)


@pytest.mark.parametrize(("name", "kept"), [("", SHARED_NAME), ("  Spaced  ", "Spaced")])
def test_a_shared_recipe_always_has_a_name(name: str, kept: str) -> None:
    source = FakeSharedRecipes()
    source.recipes[SHARED_ID] = replace(SHARED, name=name)
    assert preview(SHARED_LINK, source).recipe.name == kept


def test_a_long_name_is_cut_to_what_a_recipe_takes() -> None:
    source = FakeSharedRecipes()
    source.recipes[SHARED_ID] = replace(SHARED, name="n" * 300)
    assert len(preview(SHARED_LINK, source).recipe.name) == 200


def test_the_preview_errors_are_the_hubs_own() -> None:
    source = FakeSharedRecipes()
    with pytest.raises(ShareLinkInvalidError) as invalid:
        preview("https://example.com/?id=AbCdEf123456", source)
    assert invalid.value.code is ErrorCode.SHARE_LINK_INVALID
    with pytest.raises(SharedRecipeNotFoundError):
        preview(link(GONE_ID), source)
    with pytest.raises(XBloomUnavailableError) as offline:
        preview(link(OFFLINE_ID), source)
    assert offline.value.details == ("xBloom couldn't be reached (made up).",)
    # A text that isn't a link never reaches xBloom.
    assert source.asked == [GONE_ID, OFFLINE_ID]


def test_a_hub_with_no_way_to_xbloom_says_xbloom_is_unavailable() -> None:
    with pytest.raises(XBloomUnavailableError) as unavailable:
        asyncio.run(read_shared_recipe(None, SHARED_LINK))
    assert unavailable.value.details == ("This hub isn't set up to read xBloom share links.",)


# --- The hub: preview, then add ---------------------------------------------


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    return seeded_hub(engine)


@pytest.fixture
def hub(seeded: SeededHub) -> Hub:
    return seeded.hub


def test_a_preview_adds_nothing(hub: Hub) -> None:
    shown = asyncio.run(hub.preview_shared_recipe("hakim", SHARED_LINK))
    assert shown.can_save
    assert hub.made_recipes("hakim") == []
    assert hub.activity(profile="hakim", limit=50) == []


def test_saving_adds_it_to_the_persons_own_recipes_after_the_check(seeded: SeededHub) -> None:
    hub = seeded.hub
    made = asyncio.run(hub.add_shared_recipe("hakim", SHARED_LINK, source=IPHONE))
    assert made.profile == "hakim"
    assert made.name == "Friend's ring pour"
    assert [m.id for m in hub.made_recipes("hakim")] == [made.id]
    assert hub.made_recipes("brother") == []
    # Saving reads the link again, so what is saved is xBloom's copy now.
    assert seeded.shares.asked == [SHARED_ID]
    entry = hub.activity(profile="hakim", limit=1)[0]
    assert entry.action is ActivityAction.RECIPE_ADDED_FROM_LINK
    assert entry.ok
    assert entry.detail == f"#{made.id} Friend's ring pour from share {SHARED_ID}"
    assert entry.source == IPHONE


def test_one_outside_the_limits_is_refused_naming_its_field(hub: Hub) -> None:
    with pytest.raises(RecipeRefusedError) as refused:
        asyncio.run(hub.add_shared_recipe("hakim", link(OUTSIDE_ID), source=IPHONE))
    assert [problem.field for problem in refused.value.fields] == ["dose_g"]
    assert hub.made_recipes("hakim") == []
    entry = hub.activity(profile="hakim", limit=1)[0]
    assert entry.outcome == ErrorCode.RECIPE_OUTSIDE_LIMITS
    assert entry.detail == f"share {OUTSIDE_ID} Too strong"


def test_the_check_takes_the_source_the_request_gives(hub: Hub) -> None:
    gahwaji = ActivitySource(Surface.GAHWAJI, AiName.GEMINI)
    with pytest.raises(RecipeRefusedError) as refused:
        asyncio.run(hub.add_shared_recipe("hakim", link(OUTSIDE_ID), source=gahwaji))
    assert "from AI" in refused.value.message


def test_one_finjan_cant_read_is_refused_and_adds_nothing(hub: Hub) -> None:
    with pytest.raises(SharedRecipeUnreadableError) as unreadable:
        asyncio.run(hub.add_shared_recipe("hakim", link(UNREADABLE_ID), source=IPHONE))
    assert unreadable.value.details == ("pour 1 agitation has the setting 7",)
    assert hub.made_recipes("hakim") == []


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("not a link", ShareLinkInvalidError),
        (link(GONE_ID), SharedRecipeNotFoundError),
        (link(OFFLINE_ID), XBloomUnavailableError),
    ],
)
def test_a_bad_link_adds_nothing_and_is_logged_as_failed(
    hub: Hub, text: str, error: type[Exception]
) -> None:
    with pytest.raises(error):
        asyncio.run(hub.add_shared_recipe("brother", text, source=IPHONE))
    assert hub.made_recipes("brother") == []
    entry = hub.activity(profile="brother", limit=1)[0]
    assert entry.action is ActivityAction.RECIPE_ADDED_FROM_LINK
    assert not entry.ok


def test_the_guest_keeps_no_recipes_so_it_sees_and_adds_none(seeded: SeededHub) -> None:
    hub = seeded.hub
    with pytest.raises(ProfileKeepsNothingError):
        asyncio.run(hub.preview_shared_recipe("guest", SHARED_LINK))
    with pytest.raises(ProfileKeepsNothingError):
        asyncio.run(hub.add_shared_recipe("guest", SHARED_LINK, source=IPHONE))
    assert seeded.shares.asked == []


# --- QR codes ---------------------------------------------------------------


def qr_code(text: str, scale: int = 4) -> tuple[bytes, int, int]:
    """One made-up QR code as grey levels: its pixels, width and height."""
    image = memoryview(zxingcpp.create_barcode(text, zxingcpp.BarcodeFormat.QRCode).to_image(scale))
    assert image.shape is not None
    rows, columns = image.shape
    return bytes(image), columns, rows


def qr_picture(*texts: str) -> tuple[bytes, int, int]:
    """Made-up QR codes side by side on a white picture, as grey levels."""
    codes = [qr_code(text) for text in texts]
    height = max(rows for _, _, rows in codes) + 40
    width = sum(columns for _, columns, _ in codes) + 40 * (len(codes) + 1)
    pixels = bytearray(b"\xff" * (width * height))
    left = 40
    for flat, columns, rows in codes:
        for row in range(rows):
            start = (20 + row) * width + left
            pixels[start : start + columns] = flat[row * columns : (row + 1) * columns]
        left += columns + 40
    return bytes(pixels), width, height


def test_the_link_in_a_qr_code_is_read() -> None:
    assert read_qr_code(*qr_picture(SHARED_LINK)) == SHARED_LINK


def test_a_dim_photo_of_a_qr_code_still_reads() -> None:
    # Grey, not black and white, as a photo in a dim kitchen is.
    pixels, width, height = qr_picture(SHARED_LINK)
    dim = bytes(90 + byte // 4 for byte in pixels)
    assert read_qr_code(dim, width, height) == SHARED_LINK


def test_with_two_codes_the_xbloom_one_wins() -> None:
    picture = qr_picture("https://example.com/menu", SHARED_LINK)
    assert read_qr_code(*picture) == SHARED_LINK
    # With no xBloom link at all, the code's text comes back for the preview to refuse.
    assert read_qr_code(*qr_picture("https://example.com/menu")) == "https://example.com/menu"


def test_a_picture_with_no_code_says_so() -> None:
    with pytest.raises(QrCodeUnreadableError, match="couldn't find a QR code"):
        read_qr_code(b"\x80" * (300 * 200), 300, 200)


@pytest.mark.parametrize(
    ("pixels", "width", "height", "says"),
    [
        (b"\xff" * 99, 10, 10, "10 by 10 pixels, but 99"),
        (b"", 0, 10, "1 to 2000 pixels"),
        (b"\xff" * 2001, 2001, 1, "1 to 2000 pixels"),
    ],
)
def test_a_picture_whose_size_doesnt_match_says_so(
    pixels: bytes, width: int, height: int, says: str
) -> None:
    with pytest.raises(QrCodeUnreadableError) as unreadable:
        read_qr_code(pixels, width, height)
    assert says in unreadable.value.details[0]


# --- The API ----------------------------------------------------------------


@pytest.fixture
def client(hub: Hub) -> Iterator[TestClient]:
    with TestClient(create_app(hub, run_background=False), headers=FROM_IPHONE) as test_client:
        yield test_client


def test_the_iphone_previews_then_adds(client: TestClient) -> None:
    shown = client.post(PREVIEW.format(profile="hakim"), json={"link": SHARED_LINK})
    assert shown.status_code == 200, shown.text
    body = shown.json()
    assert body["share_id"] == SHARED_ID
    assert body["name"] == "Friend's ring pour"
    assert body["can_save"] is True
    assert body["problems"] == []
    assert body["settings"]["pours"][0]["water_ml"] == 150
    listed = client.get(f"{API_PREFIX}/profiles/hakim/made-recipes").json()
    assert listed["recipes"] == []

    added = client.post(ADD.format(profile="hakim"), json={"link": SHARED_LINK})
    assert added.status_code == 201, added.text
    assert added.json()["name"] == "Friend's ring pour"
    listed = client.get(f"{API_PREFIX}/profiles/hakim/made-recipes").json()
    assert [r["name"] for r in listed["recipes"]] == ["Friend's ring pour"]


def test_a_preview_outside_the_limits_names_the_field(client: TestClient) -> None:
    body = client.post(PREVIEW.format(profile="hakim"), json={"link": link(OUTSIDE_ID)}).json()
    assert body["can_save"] is False
    assert [problem["field"] for problem in body["problems"]] == ["dose_g"]
    refused = client.post(ADD.format(profile="hakim"), json={"link": link(OUTSIDE_ID)})
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "recipe_outside_limits"
    assert [f["field"] for f in refused.json()["error"]["fields"]] == ["dose_g"]


@pytest.mark.parametrize(
    ("text", "status", "code"),
    [
        ("https://example.com/?id=AbCdEf123456", 422, "share_link_invalid"),
        (link(GONE_ID), 404, "shared_recipe_not_found"),
        (link(OFFLINE_ID), 502, "xbloom_unavailable"),
    ],
)
def test_a_bad_link_has_a_clear_error_and_adds_nothing(
    client: TestClient, text: str, status: int, code: str
) -> None:
    for path in (PREVIEW, ADD):
        answer = client.post(path.format(profile="hakim"), json={"link": text})
        assert answer.status_code == status
        assert answer.json()["error"]["code"] == code
        assert answer.json()["error"]["message"]
    assert client.get(f"{API_PREFIX}/profiles/hakim/made-recipes").json()["recipes"] == []


def test_adding_says_where_it_came_from(client: TestClient) -> None:
    answer = client.post(
        ADD.format(profile="hakim"), json={"link": SHARED_LINK}, headers={"Finjan-Surface": ""}
    )
    assert answer.status_code == 422
    assert client.get(f"{API_PREFIX}/profiles/hakim/made-recipes").json()["recipes"] == []


def test_the_iphone_reads_a_qr_code_from_grey_levels(client: TestClient) -> None:
    pixels, width, height = qr_picture(SHARED_LINK)
    answer = client.post(
        READ_QR,
        params={"width": width, "height": height},
        content=pixels,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert answer.status_code == 200, answer.text
    assert answer.json() == {"link": SHARED_LINK}


@pytest.mark.parametrize(
    ("pixels", "width", "height"),
    [(b"\x80" * 100, 10, 10), (b"\xff" * 101, 10, 10), (b"\xff" * 99, 10, 10)],
)
def test_a_picture_with_no_code_or_the_wrong_size_is_refused(
    client: TestClient, pixels: bytes, width: int, height: int
) -> None:
    answer = client.post(READ_QR, params={"width": width, "height": height}, content=pixels)
    assert answer.status_code == 422
    assert answer.json()["error"]["code"] == "qr_code_unreadable"


def test_a_picture_too_large_is_refused_before_it_is_read(client: TestClient) -> None:
    answer = client.post(READ_QR, params={"width": 2001, "height": 10}, content=b"")
    assert answer.status_code == 422
    assert answer.json()["error"]["code"] == "invalid_request"
