"""The iPhone web app (#30): served by the hub, installable, full screen, fits every iPhone.

The app is a plain page in ``src/finjan/api/iphone_app``. These tests check the
hub serves it and every file it asks for with the right types; that Safari
can add it to the Home Screen and open it full screen (the Apple meta tags and
the manifest); that it fits current iPhone sizes (safe areas, fluid widths);
that it calls only ``/api/v1`` at the address it was opened from, and nothing
on the internet; and that its controls and colours meet the touch and contrast
rules. Its logic has its tests in ``tests/iphone_app/*.test.mjs``.

Adding it to a real iPhone's Home Screen is left for Hakim (see decision 0026).
"""

import json
import re
import struct
from collections.abc import Iterator
from html.parser import HTMLParser

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from finjan.api.app import (
    IPHONE_APP_DIR,
    IPHONE_APP_PATH,
    STRINGS_DIR,
    create_app,
    openapi_document,
)
from tests.fake_hub import seeded_hub
from tests.test_pi_screen import _contrast, _rule, _variables

APP_FILES = (
    "index.html",
    "app.css",
    "app.js",
    "logic.js",
    "recipes.js",
    "manifest.webmanifest",
)
ICONS = {"icon-180.png": 180, "icon-192.png": 192, "icon-512.png": 512}


@pytest.fixture
def client(engine: Engine) -> Iterator[TestClient]:
    app = create_app(seeded_hub(engine).hub, run_background=False)
    with TestClient(app, client=("100.101.102.103", 50000)) as test_client:
        yield test_client


def app_file(name: str) -> str:
    return (IPHONE_APP_DIR / name).read_text(encoding="utf-8")


class _Head(HTMLParser):
    """The page's meta tags, links, scripts and form fields."""

    def __init__(self) -> None:
        super().__init__()
        self.meta: dict[str, str] = {}
        self.links: dict[str, str] = {}
        self.scripts: list[str] = []
        self.fields: list[dict[str, str]] = []
        self.button_classes: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        if tag == "meta" and "name" in values:
            self.meta[values["name"]] = values.get("content", "")
        if tag == "link":
            self.links[values["rel"]] = values["href"]
        if tag == "script" and "src" in values:
            self.scripts.append(values["src"])
        if tag == "input":
            self.fields.append(values)
        if tag == "button":
            self.button_classes.append(values.get("class", ""))


def parsed() -> _Head:
    head = _Head()
    head.feed(app_file("index.html"))
    return head


# --- Serving ----------------------------------------------------------------


def test_the_app_is_served(client: TestClient) -> None:
    response = client.get(f"{IPHONE_APP_PATH}/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "<title>Finjan</title>" in response.text


def test_every_file_the_app_needs_is_served(client: TestClient) -> None:
    head = parsed()
    assert head.scripts == ["app.js"]
    expected = {
        head.links["stylesheet"]: "text/css",
        head.links["manifest"]: "application/manifest+json",
        head.links["apple-touch-icon"]: "image/png",
        head.links["icon"]: "image/png",
        "app.js": "text/javascript",
        "logic.js": "text/javascript",
        "recipes.js": "text/javascript",
    }
    for name, kind in expected.items():
        response = client.get(f"{IPHONE_APP_PATH}/{name}")
        assert response.status_code == 200, name
        served = response.headers["content-type"].split(";")[0]
        assert served == kind or (kind == "text/javascript" and served == "application/javascript")


def test_the_app_stays_out_of_the_api_document() -> None:
    assert not any(path.startswith(IPHONE_APP_PATH) for path in openapi_document()["paths"])


# --- Add to Home Screen, full screen (#30) ----------------------------------


def test_safari_opens_it_full_screen_from_the_home_screen() -> None:
    meta = parsed().meta
    assert meta["apple-mobile-web-app-capable"] == "yes"
    assert meta["mobile-web-app-capable"] == "yes"
    assert meta["apple-mobile-web-app-title"] == "Finjan"
    # Content runs under the status bar, kept clear by the safe areas below.
    assert meta["apple-mobile-web-app-status-bar-style"] == "black-translucent"


def test_the_manifest_opens_standalone_at_the_app() -> None:
    manifest = json.loads(app_file("manifest.webmanifest"))
    assert manifest["display"] == "standalone"
    assert manifest["start_url"] == manifest["scope"] == f"{IPHONE_APP_PATH}/"
    assert manifest["name"] == manifest["short_name"] == "Finjan"
    sizes = {icon["sizes"] for icon in manifest["icons"]}
    assert {"192x192", "512x512"} <= sizes
    for icon in manifest["icons"]:
        assert icon["src"] in ICONS


@pytest.mark.parametrize(("name", "size"), ICONS.items())
def test_each_icon_is_a_square_png_of_its_size(name: str, size: int) -> None:
    data = (IPHONE_APP_DIR / name).read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    width, height = struct.unpack(">II", data[16:24])
    assert (width, height) == (size, size)


def test_the_home_screen_icon_is_the_one_ios_asks_for() -> None:
    assert parsed().links["apple-touch-icon"] == "icon-180.png"


# --- Fits current iPhones ---------------------------------------------------


def test_the_page_fills_the_screen_and_scales_to_the_phone() -> None:
    viewport = parsed().meta["viewport"]
    assert "width=device-width" in viewport
    assert "viewport-fit=cover" in viewport
    # People may zoom: no user-scalable=no on a phone.
    assert "user-scalable=no" not in viewport


def test_it_keeps_clear_of_the_notch_and_the_home_indicator() -> None:
    # The body rule of its own, not the one shared with html.
    body = _rule(app_file("app.css"), "}\n\nbody")
    for side in ("top", "right", "bottom", "left"):
        assert f"env(safe-area-inset-{side})" in body
    assert "100dvh" in body


def test_it_fits_every_width_from_the_se_to_the_pro_max() -> None:
    css = app_file("app.css")
    main = _rule(css, "main")
    assert "width: 100%;" in main
    assert "max-width: 480px;" in main
    # No fixed widths that would overflow a 320 px screen.
    for width in re.findall(r"(?<![-a-z])width:\s*(\d+)px", css):
        assert int(width) <= 320


# --- Calls, offline and touch ------------------------------------------------


def test_the_app_only_calls_api_v1_at_its_own_address() -> None:
    script = app_file("app.js")
    assert 'const API = "/api/v1";' in script
    called = set(re.findall(r'call\(\s*[`"](/[a-z/-]+)', script))
    # "/profiles/" is followed by the phone's own profile, to save its language (#31).
    # "/queue/" is followed by the id of the phone's own brew request (#34).
    # "/phone/setup" is the owner's Setup page; the hub refuses anyone else (#192).
    # "/phone/brews" is a recipe changed for one cup (#171); the usual names none.
    # "/phone/cards/" is followed by the id of the card a person confirms (#71).
    # "/queue" alone is the busy state: who is brewing and each place (#33).
    assert called == {
        "/phone",
        "/phone/sign-in",
        "/phone/setup",
        "/phone/setup/",
        "/machine",
        "/phone/cards/",
        "/profiles/",
        "/queue",
        "/queue/",
    }
    # A test cup's own path is the next cup, which the hub picks (#93, #102).
    assert 'once?.testCup?.path ?? (once ? "/phone/brews" : "/phone/usual/brews")' in script
    own = set(re.findall(r'testCup: \{ path: "([^"]*)"', script))
    assert own == {"/phone/dial-in/brews", "/phone/blind-test/brews"}
    queue = set(re.findall(r"call\(\s*`(/queue/[^`]*)`", script))
    assert queue == {"/queue/${state.brew.requestId}", "/queue/${state.brew.requestId}/ready"}
    assert 'credentials: "same-origin"' in script


@pytest.mark.parametrize("name", APP_FILES)
def test_the_app_loads_nothing_from_the_internet(name: str) -> None:
    assert not re.search(r"https?://|//[a-z0-9.-]+\.[a-z]{2,}/", app_file(name))
    assert "@import" not in app_file(name)


def test_every_change_says_it_comes_from_the_iphone() -> None:
    assert 'const FROM_IPHONE = { "Finjan-Surface": "iphone" };' in app_file("app.js")


def test_the_code_field_shows_the_number_pad_and_fills_from_messages() -> None:
    [field] = [field for field in parsed().fields if field.get("id") == "code"]
    assert field["type"] == "text"
    assert field["inputmode"] == "numeric"
    assert field["autocomplete"] == "one-time-code"
    assert field["maxlength"] == "6"


def test_only_owner_setup_has_a_profile_picker() -> None:
    page = app_file("index.html").lower()
    # Setup picks which profile the owner is setting up (#192). Its button starts hidden,
    # and the hub refuses anyone else. The other lists are the recipe editor's settings (#42).
    [button] = re.findall(r'<button id="open-setup"[^>]*>', page)
    assert button.endswith(" hidden>")
    assert re.findall(r'<select id="([^"]+)"', page) == [
        "insights-water",  # one water's cups (#56)
        "bags-sort",  # how the bean bags are listed (#52)
        "bags-filter",
        "cut-off-hour",  # when to suggest decaf (#78)
        "rinse-ml",  # the water of the filter rinse (#160)
        "saver-mode",  # what the Pi shows, for everyone (decision 0084)
        "setup-profile",
        "ai-provider",  # which AI the key is for (#67)
        "field-dripper",
        "field-bypass-temperature_kind",
    ]
    script = app_file("app.js")
    # The app never lists profiles. It names only its own, to save its language (#31).
    uses = re.findall(r"/profiles[^`\"]*", script)
    assert uses == ["/profiles/${state.phone.profile.id}/language"]


def test_recipes_made_in_finjan_are_only_ever_the_phones_own_profiles() -> None:
    # The editor saves for the profile the hub named for this phone (#42): never a picker.
    assert "showMadeRecipes({\n    call,\n    $,\n    profileId: thisPhone.profile.id," in app_file(
        "app.js"
    )
    logic = (STRINGS_DIR / "recipe_editor.js").read_text("utf-8")
    assert re.findall(r"`(/[^`]*)`", logic) == [
        "/profiles/${encodeURIComponent(profileId)}/made-recipes"
    ]
    script = app_file("made.js")
    assert "/profiles" not in script
    assert "call(madePath(profileId))" in script
    assert "call(madePath(profileId, recipeId)" in script
    # A recipe's history and restoring a version (#43) use the same profile's paths.
    assert "call(versionsPath(profileId, editing.recipeId))" in script
    assert "call(restorePath(profileId, editing.recipeId, number)" in script
    assert "export function versionsPath(profileId, recipeId) {\n  return `${madePath(" in logic


def test_the_hub_serves_the_editors_scripts(client: TestClient) -> None:
    for path in ("/app/made.js", "/i18n/recipe_editor.js"):
        answer = client.get(path)
        assert answer.status_code == 200
        assert "javascript" in answer.headers["content-type"]


def test_the_recipe_list_is_only_ever_the_phones_own_profiles() -> None:
    # The profile id is the one the hub named for this phone (#46): never a picker.
    assert re.search(
        r"showRecipes\(\{\s*call,\s*\$,\s*profileId: thisPhone\.profile\.id,", app_file("app.js")
    )
    script = app_file("recipes.js")
    paths = re.findall(r"`(/[^`]*)`", script)
    assert paths == ["/profiles/${encodeURIComponent(profileId)}/recipes?sort=${knownSort(sort)}"]
    assert "call(recipesPath(profileId, asked))" in script
    assert "method" not in script, "the recipe list only reads"


def test_every_control_is_big_enough_to_tap() -> None:
    css = app_file("app.css")
    target = _variables(css)["touch-target"]
    assert int(target.removesuffix("px")) >= 44  # Apple's smallest
    button = _rule(css, ".button")
    assert "min-height: var(--touch-target);" in button
    assert "min-height: 56px;" in _rule(css, ".code")
    # A tick in the recipe editor: the whole row is the target, not the small box.
    assert "min-height: var(--touch-target);" in _rule(css, ".tick")
    assert all(classes.startswith("button ") for classes in parsed().button_classes)
    assert ":hover" not in css


@pytest.mark.parametrize(
    ("text", "background"),
    [
        ("text", "bg"),
        ("text", "panel"),
        ("muted", "bg"),
        ("muted", "panel"),
        ("primary-text", "primary"),
        ("primary-text", "pressed"),
        ("bad", "bg"),
        ("bad", "panel"),
    ],
)
def test_text_meets_4_5_to_1_contrast(text: str, background: str) -> None:
    colours = _variables(app_file("app.css"))
    assert _contrast(colours[text], colours[background]) >= 4.5


# --- Brew my usual (#34) ----------------------------------------------------


def test_the_home_shows_the_usual_with_a_brew_button() -> None:
    page = app_file("index.html")
    home = page[page.index('<section id="home"') : page.index('<section id="check"')]
    assert 'id="usual-name"' in home
    assert '<button id="brew" class="button primary"' in home


def test_one_confirm_says_what_must_be_in_place_with_nothing_to_tick() -> None:
    page = app_file("index.html")
    check = page[page.index('<section id="check"') : page.index('<section id="water-test"')]
    assert "<input" not in check
    assert re.findall(r'<li[^>]* data-i18n="([^"]+)"', check) == [
        "ready.beans",
        "ready.filter",
        "ready.cup",
    ]
    assert check.count('class="button primary"') == 1
    assert '<button id="check-brew" class="button primary"' in check


def test_nothing_that_loads_late_moves_confirm() -> None:
    page = app_file("index.html")
    check = page[page.index('<section id="check"') :]
    check = check[: check.index("</section>")]
    actions = check[check.index('<div class="check-actions">') :]
    assert 'id="check-brew"' in actions
    assert 'id="check-back"' in actions
    rule = _rule(app_file("app.css"), ".check-actions")
    assert "position: sticky;" in rule
    assert "margin-top: auto;" in rule
    # What must be in place is above what loads late, so it is seen first on a small phone.
    for late in ("check-bag", "decaf-note", "decaf-use", "rinse"):
        assert check.index('id="ready-cup-text"') < check.index(f'id="{late}"')


def test_the_brew_names_no_profile() -> None:
    # The hub takes it from the phone's cookie, so a brew counts for this phone's person.
    # The usual names no recipe either; one changed for this cup does (#171).
    script = app_file("app.js")
    assert (
        "body: once && !once.testCup ? "
        "{ recipe_id: once.recipe.id, one_time: once.change, ready } : { ready }," in script
    )
    # A card's brew names only the card: what it brews is the hub's own copy (#71).
    assert "body: { ready }," in script
    # A test cup's id is only for the caffeine note; its brew names nothing (#93, #102).
    assert "recipe: { id: next.recipe_id," in script
    # A pick brews by its recipe's id, as one changed for a cup does (#95).
    assert "recipe: { id: pick.recipe_id," in script
    assert script.count("recipe_id") == 5
    assert "recipe: { id: card.recipe_id," in script
