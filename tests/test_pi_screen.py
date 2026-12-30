"""The basic Pi touchscreen (#20): how the hub serves it, and what its files allow.

The screen is a plain page in ``src/finjan/api/pi_screen``. These tests check
the hub serves it, that it loads nothing from the internet (NFR-06), that it
needs no hover or keyboard (NFR-17), that its touch targets are at least 48
px, and that its colours meet 4.5:1 contrast. The screen's own logic has its
tests in ``tests/screen/logic.test.mjs``, run by ``node --test``.
"""

import re
from collections.abc import Iterator
from html.parser import HTMLParser

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from finjan.api.app import SCREEN_DIR, SCREEN_PATH, create_app, openapi_document
from tests.fake_hub import seeded_hub

SCREEN_FILES = ("index.html", "screen.css", "screen.js", "logic.js")


@pytest.fixture
def client(engine: Engine) -> Iterator[TestClient]:
    with TestClient(create_app(seeded_hub(engine).hub, run_background=False)) as test_client:
        yield test_client


def screen_file(name: str) -> str:
    return (SCREEN_DIR / name).read_text(encoding="utf-8")


class _Assets(HTMLParser):
    """The files a page asks for, and the form fields it has."""

    def __init__(self) -> None:
        super().__init__()
        self.assets: list[str] = []
        self.fields: list[str] = []
        self.ticks = 0
        self.buttons = 0
        self.meta: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        if tag == "script" and "src" in values:
            self.assets.append(values["src"])
        if tag == "link" and values.get("rel") == "stylesheet":
            self.assets.append(values["href"])
        if tag == "input" and values.get("type") == "checkbox":
            self.ticks += 1  # a tick is a tap, with no keyboard (the ready check, #28)
        elif tag in ("input", "textarea", "select"):
            self.fields.append(tag)
        if tag == "button":
            self.buttons += 1
        if tag == "meta" and "name" in values:
            self.meta[values["name"]] = values.get("content", "")


def parsed_index() -> _Assets:
    parser = _Assets()
    parser.feed(screen_file("index.html"))
    return parser


# --- Serving ----------------------------------------------------------------


def test_the_hub_opens_on_the_screen(client: TestClient) -> None:
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == f"{SCREEN_PATH}/"


def test_the_screen_page_is_served(client: TestClient) -> None:
    response = client.get(f"{SCREEN_PATH}/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "<title>Finjan</title>" in response.text


def test_every_file_the_page_asks_for_is_served(client: TestClient) -> None:
    assets = parsed_index().assets
    assert sorted(assets) == ["screen.css", "screen.js"]
    css = client.get(f"{SCREEN_PATH}/screen.css")
    assert css.status_code == 200
    assert css.headers["content-type"].startswith("text/css")
    for script in ("screen.js", "logic.js"):
        response = client.get(f"{SCREEN_PATH}/{script}")
        assert response.status_code == 200
        # A module script runs only with a JavaScript content type.
        assert response.headers["content-type"].split(";")[0] in (
            "text/javascript",
            "application/javascript",
        )


def test_a_missing_screen_file_is_the_api_error_format(client: TestClient) -> None:
    response = client.get(f"{SCREEN_PATH}/no-such-file.js")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_the_screen_stays_out_of_the_api_document() -> None:
    paths = openapi_document()["paths"]
    assert "/" not in paths
    assert not any(path.startswith(SCREEN_PATH) for path in paths)


def test_the_screen_only_calls_api_v1() -> None:
    script = screen_file("screen.js")
    assert 'const API = "/api/v1";' in script
    called = set(re.findall(r'call\(\s*[`"](/[a-z/?=0-9-]+)', script))
    assert called == {
        "/machine",
        "/machine/",  # connect on a touch, or disconnect (decision 0063)
        "/queue",
        "/queue/",  # followed by the request id
        "/brews?limit=1",
        "/profiles",  # the names on "Who's brewing?" (#32)
        "/profiles/",  # the owner's language before anyone taps a name (#31)
        "/idle",  # the next scheduled brew and the beans left on the idle screen (#37)
        "/tank",  # the water left, and a refill (#166)
        "/beans",  # every bag, for the confirm screen and Choose beans (#52)
        "/beans/in-use",  # choosing another bag (#52)
        "/guest/menu",  # the short menu Hakim picked for guests (#38)
    }
    # Everything else is the person who tapped their name (#32): their own recipes,
    # sync, usual, language, brews and cancels, all under /profiles/{id}.
    assert "return `/profiles/${encodeURIComponent(state.person.id)}${path}`;" in script
    assert set(re.findall(r'mine\(\s*"(/[a-z/-]+)"', script)) == {
        "/recipes/sync",
        "/usual",
        "/language",
        "/made-recipes",  # save as new (#171)
        "/cups",  # the last cups and how they tasted (#178)
        "/sent-recipe",  # the recipe sent from their own iPhone (#179)
    }
    # Save as new after changing a recipe for one cup (#171).
    assert 'call(mine("/made-recipes"), {' in script
    # The person's own recipes, in the sort picked (#46).
    assert 'const path = sort === "name" ? "/recipes" : `/recipes?sort=${sort}`;' in script
    assert "await call(mine(path))" in script
    # Hakim's guest menu settings (#38): his own path, one recipe at a time.
    assert "call(mine(`/guest-menu/${encodeURIComponent(recipe.id)}`), { method })" in script
    # A brew: of a recipe by its id, or of the one sent from the person's iPhone (#179).
    assert 'const path = sentId === null ? "/brews" : "/sent-recipe/brews";' in script
    assert "`/profiles/${encodeURIComponent(state.brew.profile)}${path}`" in script
    assert (
        "`/profiles/${encodeURIComponent(state.brew.profile)}/queue/${state.brew.requestId}`"
        in (script)
    )


# --- Offline, touch only (NFR-06, NFR-17) -------------------------------------


@pytest.mark.parametrize("name", SCREEN_FILES)
def test_the_screen_loads_nothing_from_the_internet(name: str) -> None:
    # The Pi brews offline, so the screen must not need a web font or a CDN.
    assert not re.search(r"https?://|//[a-z0-9.-]+\.[a-z]{2,}/", screen_file(name))
    assert "@import" not in screen_file(name)


def test_the_page_scales_to_the_display() -> None:
    viewport = parsed_index().meta["viewport"]
    assert "width=device-width" in viewport
    assert "user-scalable=no" in viewport


def test_nothing_needs_a_keyboard() -> None:
    page = parsed_index()
    assert page.fields == []
    assert page.ticks == 8  # the ready check's four, before Brew and at a queued brew's turn
    assert page.buttons >= 6
    script = screen_file("screen.js")
    for event in ("keydown", "keyup", "keypress"):
        assert event not in script


def test_nothing_needs_hover() -> None:
    assert ":hover" not in screen_file("screen.css")
    script = screen_file("screen.js")
    for event in ("mouseover", "mouseenter", "mouseleave", "dblclick"):
        assert event not in script


def _variables(css: str) -> dict[str, str]:
    root = re.search(r":root\s*\{(.*?)\}", css, re.DOTALL)
    assert root is not None
    return dict(re.findall(r"--([a-z-]+):\s*([^;]+);", root.group(1)))


def _rule(css: str, selector: str) -> str:
    match = re.search(re.escape(selector) + r"\s*\{(.*?)\}", css, re.DOTALL)
    assert match is not None, selector
    return match.group(1)


def test_every_control_is_at_least_48_px() -> None:
    css = screen_file("screen.css")
    target = _variables(css)["touch-target"]
    assert target.endswith("px")
    assert int(target.removesuffix("px")) >= 48
    controls = _rule(css, ".button,\n.recipe")
    assert "min-height: var(--touch-target);" in controls
    assert "min-width: var(--touch-target);" in controls
    # Every button on the page is one of those two kinds of control.
    assert set(re.findall(r'<button[^>]*class="([a-z ]+)"', screen_file("index.html"))) <= {
        "button primary",
        "button secondary",
        "button danger",  # Stop the brew (#36)
    }
    assert 'button.className = recipe.brewable ? "recipe" : "recipe not-brewable";' in (
        screen_file("screen.js")
    )


def test_the_idle_clock_reads_from_about_a_metre() -> None:
    # NFR-17 (proposed): 180 px digits are about 11 mm tall on the 5-inch Touch
    # Display 2 (1280 x 720), well over the 5 mm or so that reads from 1 metre (#37).
    size = re.search(r"font-size:\s*(\d+)px;", _rule(screen_file("screen.css"), ".clock"))
    assert size is not None
    assert int(size.group(1)) >= 160
    # It sits on "Who's brewing?", above the names, so the name is the one tap that
    # leaves it and the usual stays three taps away.
    page = screen_file("index.html")
    assert page.index('id="who"') < page.index('id="clock"') < page.index('id="people"')


def test_a_press_shows_at_once() -> None:
    css = screen_file("screen.css")
    assert "background" in _rule(css, ".button:active,\n.recipe:active")
    assert "touch-action: manipulation;" in _rule(css, "html,\nbody")


def _luminance(colour: str) -> float:
    value = colour.strip().removeprefix("#")
    assert len(value) == 6, colour
    channels = [int(value[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(first: str, second: str) -> float:
    light, dark = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


@pytest.mark.parametrize(
    ("text", "background"),
    [
        ("text", "bg"),
        ("text", "panel"),
        ("muted", "bg"),
        ("muted", "panel"),
        ("primary-text", "primary"),
        ("primary-text", "pressed"),
        ("good", "panel"),
        ("bad", "panel"),
        ("warn", "panel"),
        ("warn", "bg"),
    ],
)
def test_text_meets_the_contrast_the_spec_asks_for(text: str, background: str) -> None:
    colours = _variables(screen_file("screen.css"))
    assert _contrast(colours[text], colours[background]) >= 4.5
