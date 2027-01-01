"""The new phone app (#255): how the hub serves it at ``/next/``, next to today's at ``/app/``.

Its source is in ``web/``, with its own tests there. These check the built files in the
package: the hub serves them, the browser checks them for updates, and nothing in the page
comes from the internet. Every value is fake.
"""

import json
import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from finjan.api.app import PHONE_APP_DIR, PHONE_APP_PATH, STRINGS_PATH, create_app, openapi_document
from tests.fake_hub import seeded_hub

PAGE = (PHONE_APP_DIR / "index.html").read_text(encoding="utf-8")
STYLE = (PHONE_APP_DIR / "assets" / "index.css").read_text(encoding="utf-8")


@pytest.fixture
def client(engine: Engine) -> Iterator[TestClient]:
    app = create_app(seeded_hub(engine).hub, run_background=False)
    with TestClient(app, client=("100.101.102.103", 50000)) as test_client:
        yield test_client


def test_every_file_the_page_asks_for_is_served(client: TestClient) -> None:
    page = client.get(f"{PHONE_APP_PATH}/")
    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    asked = re.findall(r'(?:href|src)="([^"]+)"', PAGE)
    asked += re.findall(r"url\(([^)]+\.woff2)\)", STYLE)
    manifest = json.loads((PHONE_APP_DIR / "manifest.webmanifest").read_text(encoding="utf-8"))
    asked += [icon["src"] for icon in manifest["icons"]]
    assert len(asked) >= 10
    for name in asked:
        path = name.strip("\"'")
        # All at the hub's own address, never the internet.
        assert re.match(r"/(next|app)/", path), path
        assert client.get(path).status_code == 200, path
    assert (
        client.get(f"{PHONE_APP_PATH}/manifest.webmanifest")
        .headers["content-type"]
        .startswith("application/manifest+json")
    )


@pytest.mark.parametrize(
    "path",
    [f"{PHONE_APP_PATH}/", f"{PHONE_APP_PATH}/assets/app.js", f"{STRINGS_PATH}/strings.js"],
)
def test_the_browser_checks_each_file_for_an_update(client: TestClient, path: str) -> None:
    answer = client.get(path)
    assert answer.headers["cache-control"] == "no-cache"
    again = client.get(path, headers={"If-None-Match": answer.headers["etag"]})
    assert again.status_code == 304


def test_it_takes_its_words_from_the_catalog_the_hub_serves() -> None:
    script = (PHONE_APP_DIR / "assets" / "app.js").read_text(encoding="utf-8")
    assert f'"{STRINGS_PATH}/strings.js"' in script or f"`{STRINGS_PATH}/strings.js`" in script


def test_it_opens_full_screen_clear_of_the_notch_and_the_home_indicator() -> None:
    assert "viewport-fit=cover" in PAGE
    assert "user-scalable=no" not in PAGE
    assert '<meta name="apple-mobile-web-app-capable" content="yes">' in PAGE
    for side in ("top", "right", "bottom", "left"):
        assert f"env(safe-area-inset-{side})" in STYLE


def test_the_app_stays_out_of_the_api_document() -> None:
    assert not any(path.startswith(PHONE_APP_PATH) for path in openapi_document()["paths"])


def test_the_secret_scan_reads_the_built_files() -> None:
    # With -diff (or binary, which includes it) git hides them from gitleaks.
    attributes = (Path(__file__).parents[1] / ".gitattributes").read_text(encoding="utf-8")
    rules = [line for line in attributes.splitlines() if not line.startswith("#")]
    assert not {"-diff", "binary"} & set(" ".join(rules).split())


def test_the_licenses_of_what_is_built_in_are_beside_it() -> None:
    licenses = (PHONE_APP_DIR / "licenses.md").read_text(encoding="utf-8")
    for name in ("react", "react-dom", "@base-ui/react", "openapi-fetch"):
        assert f"## {name} " in licenses
    assert "SIL OPEN FONT LICENSE" in (PHONE_APP_DIR / "OFL.txt").read_text(encoding="utf-8")
