"""Arabic and English on every screen, with Arabic right to left (#31, NFR-16).

The words of the Pi touchscreen and the iPhone app live in one catalog,
``src/finjan/api/i18n/strings.js``; ``tests/i18n/strings.test.mjs`` checks every
word is in both languages and every view reads in Arabic. These tests check the
hub serves the catalog, that every visible word on both pages is marked to be
translated, that every error code and brew failure has its Arabic words, and
that the Pi's Phones page follows the profile's language. Every value is fake.
"""

import html
import re
import string
from collections.abc import Iterator
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from finjan.api.app import (
    API_PREFIX,
    IPHONE_APP_DIR,
    SCREEN_DIR,
    STRINGS_DIR,
    STRINGS_PATH,
    create_app,
    openapi_document,
)
from finjan.api.phone_view import PHONES_PATH, TEXT, page_language, render_phones
from finjan.core.brewing.history import BrewFailure
from finjan.core.errors import ErrorCode
from finjan.core.profiles import HAKIM, Language
from tests.fake_hub import seeded_hub

PAGES = (SCREEN_DIR / "index.html", IPHONE_APP_DIR / "index.html")
CATALOG = (STRINGS_DIR / "strings.js").read_text(encoding="utf-8")


@pytest.fixture
def client(engine: Engine) -> Iterator[TestClient]:
    # From the Pi itself, which alone may open the Phones page (decision 0026).
    app = create_app(seeded_hub(engine).hub, run_background=False)
    with TestClient(app, client=("127.0.0.1", 50000)) as test_client:
        yield test_client


def _language_part(language: str) -> str:
    """The text of one language's block in the catalog."""
    english = CATALOG.index("  en: {")
    arabic = CATALOG.index("  ar: {")
    end = CATALOG.index("\n};", arabic)
    return CATALOG[english:arabic] if language == "en" else CATALOG[arabic:end]


# --- The catalog ----------------------------------------------------------------


def test_the_hub_serves_the_words(client: TestClient) -> None:
    answer = client.get(f"{STRINGS_PATH}/strings.js")
    assert answer.status_code == 200
    assert "javascript" in answer.headers["content-type"]
    assert "export const STRINGS" in answer.text


def test_the_words_stay_out_of_the_api_document() -> None:
    assert not any(path.startswith(STRINGS_PATH) for path in openapi_document()["paths"])


@pytest.mark.parametrize("name", ["pi_screen/logic.js", "iphone_app/logic.js"])
def test_both_surfaces_load_the_one_catalog(name: str) -> None:
    script = (STRINGS_DIR.parent / name).read_text(encoding="utf-8")
    assert 'from "../i18n/strings.js"' in script


def test_the_catalog_loads_nothing_from_the_internet() -> None:
    assert not re.search(r"https?://|//[a-z0-9.-]+\.[a-z]{2,}/", CATALOG)


@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("code", [code.value for code in ErrorCode])
def test_every_error_code_has_words_in_both_languages(language: str, code: str) -> None:
    assert f'"hub.{code}":' in _language_part(language)


@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("failure", [failure.value for failure in BrewFailure])
def test_every_brew_failure_has_words_in_both_languages(language: str, failure: str) -> None:
    assert f'"hub.failure.{failure}":' in _language_part(language)


# --- The pages --------------------------------------------------------------------


class _Words(HTMLParser):
    """Every visible word on a page, and whether an element marks it for translation."""

    def __init__(self) -> None:
        super().__init__()
        self.open: list[tuple[str, bool]] = []
        self.unmarked: list[str] = []
        self.root: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        if tag == "html":
            self.root = values
        if tag in {"meta", "link", "input", "br", "img"}:
            return
        self.open.append((tag, "data-i18n" in values))

    def handle_endtag(self, tag: str) -> None:
        while self.open:
            if self.open.pop()[0] == tag:
                break

    def handle_data(self, data: str) -> None:
        text = data.strip()
        if not text or not self.open:
            return
        tags = [tag for tag, _ in self.open]
        if "script" in tags or "style" in tags or "title" in tags:
            return  # the title is set from the catalog's "brand"
        if not any(marked for _, marked in self.open):
            self.unmarked.append(text)


@pytest.mark.parametrize("page", PAGES, ids=lambda path: path.parent.name)
def test_every_word_on_the_page_is_marked_for_translation(page: Path) -> None:
    words = _Words()
    words.feed(page.read_text(encoding="utf-8"))
    assert words.unmarked == []


@pytest.mark.parametrize("page", PAGES, ids=lambda path: path.parent.name)
def test_each_page_opens_in_english_until_it_knows_the_language(page: Path) -> None:
    words = _Words()
    words.feed(page.read_text(encoding="utf-8"))
    assert words.root == {"lang": "en", "dir": "ltr"}


@pytest.mark.parametrize("page", PAGES, ids=lambda path: path.parent.name)
def test_each_page_has_a_language_switch(page: Path) -> None:
    text = page.read_text(encoding="utf-8")
    assert re.search(r'<button id="language"[^>]*data-i18n="language.switch"', text)


@pytest.mark.parametrize("css", [SCREEN_DIR / "screen.css", IPHONE_APP_DIR / "app.css"])
def test_the_layout_turns_with_the_page(css: Path) -> None:
    # Left and right are fixed sides; start and end follow the language. Only the
    # iPhone's safe areas are fixed sides, since the notch doesn't move with Arabic.
    text = css.read_text(encoding="utf-8")
    text = re.sub(r"env\(safe-area-inset-(left|right)\)", "", text)
    assert not re.search(r"\b(margin|padding|border)-(left|right)\b", text)
    assert not re.search(r"text-align:\s*(left|right)", text)
    assert not re.search(r"\b(left|right):", text)
    assert not re.search(r"float:", text)


# --- The Pi's Phones page ----------------------------------------------------------


def test_the_phones_page_has_every_word_in_both_languages() -> None:
    assert set(TEXT[Language.ARABIC]) == set(TEXT[Language.ENGLISH])
    blanks = string.Formatter()
    for key, english in TEXT[Language.ENGLISH].items():
        arabic = TEXT[Language.ARABIC][key]
        assert english.strip()
        assert arabic.strip()
        names = {name for _, name, _, _ in blanks.parse(english) if name}
        assert names == {name for _, name, _, _ in blanks.parse(arabic) if name}, key
        if key != "when":
            assert re.search("[\u0600-\u06ff]", arabic), key


def test_the_phones_page_in_arabic_runs_right_to_left() -> None:
    page = render_phones([], [], language=Language.ARABIC)
    assert '<html lang="ar" dir="rtl">' in page
    assert "لا يوجد هاتف مسجّل الدخول بعد." in page
    english = render_phones([], [])
    assert '<html lang="en" dir="ltr">' in english
    assert "No phone is signed in yet." in english


def test_the_phones_page_turns_with_the_page() -> None:
    page = render_phones([], [])
    assert "margin-inline: 0 8px;" in page
    assert not re.search(r"\b(margin|padding)-(left|right)\b", page)


def test_the_phones_page_follows_hakims_language(client: TestClient) -> None:
    assert "Sign in Hakim&#x27;s phone" in client.get(PHONES_PATH).text
    saved = client.put(
        f"{API_PREFIX}/profiles/{HAKIM}/language",
        json={"language": "ar"},
        headers={"Finjan-Surface": "pi"},
    )
    assert saved.status_code == 200
    page = html.unescape(client.get(PHONES_PATH).text)
    assert '<html lang="ar" dir="rtl">' in page
    assert "سجّل دخول هاتف Hakim" in page
    assert "Sign in" not in page


def test_the_phones_page_is_english_without_hakim() -> None:
    assert page_language([]) is Language.ENGLISH


def test_the_hub_serves_the_live_brew_panel(client: TestClient) -> None:
    # Both surfaces import the live panel (#36) from beside the catalog.
    answer = client.get(f"{STRINGS_PATH}/live.js")
    assert answer.status_code == 200
    assert "javascript" in answer.headers["content-type"]
    assert 'from "./strings.js"' in answer.text
    for name in ("pi_screen/screen.js", "iphone_app/app.js"):
        script = (STRINGS_DIR.parent / name).read_text(encoding="utf-8")
        assert 'from "../i18n/live.js"' in script


@pytest.mark.parametrize("css", [SCREEN_DIR / "screen.css", IPHONE_APP_DIR / "app.css"])
def test_the_spinner_never_styles_a_waiting_brew(css: Path) -> None:
    """A queued brew is shown as ``result waiting``; the water test's spinner isn't for it."""
    assert not re.search(r"^\s*\.waiting\b", css.read_text(encoding="utf-8"), re.MULTILINE)
