"""Contract tests (NFR-25): the running API against the OpenAPI document in the repo.

The hub is served by uvicorn on a free local port, as on the Pi, and called
over HTTP. Every documented operation has at least one case here, every case
must hit a response the document lists for that operation, and every body
must match that response's schema. A response the document doesn't describe,
or a field it doesn't list, fails the test.

The cases run in order against one hub, and the brew cases (#19) build on each
other: a brew is started, retried with its key, queued behind, cancelled and
read back from history, on a simulated xBloom Studio.

All values are fake, and nothing reaches xBloom or a machine.
"""

import json
import socket
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
import zxingcpp
from jsonschema import Draft202012Validator
from pydantic import TypeAdapter
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from finjan.api.app import API_PREFIX, OPENAPI_PATH, PHONE_COOKIE, create_app, openapi_document
from finjan.api.openapi import DOCUMENT_PATH, render
from finjan.core import blind_test, dial_in
from finjan.core.activity import ActivitySource, AiName, Surface
from finjan.core.beans import BagDraft, take_dose
from finjan.core.brewing.history import BrewStatus, add_brew, update_brew
from finjan.core.guest import GUEST_MENU_SIZE, add_to_guest_menu, remove_from_guest_menu
from finjan.core.recipes import Recipe
from finjan.core.secrets.setup import secrets_text, write_new_secrets_file
from finjan.core.storage import BrewTraceRow, create_db_engine
from finjan.core.sync.local import recipe_to_json
from finjan.driver.interface import DriverError, RecipeData
from tests.fake_hub import (
    FAKE_EMAIL,
    FAKE_PASSWORD,
    FROM_PI,
    GONE_ID,
    OFFLINE_ID,
    OUTSIDE_ID,
    PI,
    READY_BODY,
    SHARED_ID,
    SHARED_LINK,
    UNREADABLE_ID,
    SeededHub,
    seeded_hub,
)
from tests.test_profiles import keep_copy

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCUMENT_FILE = REPO_ROOT / DOCUMENT_PATH
METHODS = ("get", "put", "post", "delete", "patch")


def load_document() -> dict[str, Any]:
    document: dict[str, Any] = json.loads(DOCUMENT_FILE.read_text(encoding="utf-8"))
    return document


# --- The running hub --------------------------------------------------------


@dataclass
class RunningHub:
    url: str
    seeded: SeededHub
    engine: Engine


@pytest.fixture(scope="module")
def running_hub(tmp_path_factory: pytest.TempPathFactory) -> Iterator[RunningHub]:
    """The API served by uvicorn on 127.0.0.1, on a hub with made-up recipes."""
    directory = tmp_path_factory.mktemp("contract")
    engine: Engine = create_db_engine(directory / "finjan.sqlite3")
    secret_file = directory / "config" / "secrets.toml"
    write_new_secrets_file(secret_file, secrets_text(FAKE_EMAIL, FAKE_PASSWORD))
    seeded = seeded_hub(engine, secrets_path=secret_file)
    app = create_app(seeded.hub, run_background=False)
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", lifespan="on"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert thread.is_alive(), "the API server stopped while starting"
        assert time.monotonic() < deadline, "the API server didn't start"
        time.sleep(0.02)
    try:
        yield RunningHub(url=f"http://127.0.0.1:{port}", seeded=seeded, engine=engine)
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()
        engine.dispose()


# --- The cases --------------------------------------------------------------

SEEN: dict[str, Any] = {}
"""What earlier cases got back, by the name they were remembered under."""


@dataclass(frozen=True)
class Case:
    """One call to the running API, and the status it should get."""

    name: str
    method: str
    path: str
    """The path as the document has it, such as ``/api/v1/recipes/{recipe_id}``."""
    status: int
    params: dict[str, str] = field(default_factory=dict)
    before: Callable[[RunningHub], dict[str, str] | None] | None = None
    """Runs first. It may return path parameters, such as an id an earlier case got."""
    check: Callable[[dict[str, Any]], None] | None = None
    headers: dict[str, str] = field(default_factory=dict)
    json: dict[str, Any] | None = None
    query: dict[str, str] = field(default_factory=dict)
    remember: str | None = None
    """Keep the body in :data:`SEEN` under this name, for later cases."""
    source: dict[str, str] | None = None
    """The surface and AI headers. ``None`` sends the Pi's on every change (#27)."""
    body: Callable[[], dict[str, Any]] | None = None
    """Builds the JSON body when the case runs, from what earlier cases got."""
    phone_cookie: bool = False
    """Send the signed-in phone's cookie (#30), kept in :data:`SEEN` as ``phone_secret``."""
    phone_secret: str = "phone_secret"
    """Which phone's secret in :data:`SEEN` the cookie holds, when ``phone_cookie`` is set."""
    content: bytes | None = None
    """A raw body, sent as ``application/octet-stream`` in place of JSON (#45)."""
    stream_events: int = 0
    """For a server-sent events stream: how many events to read. Each event's data
    must match the document, and ``check`` gets ``{"events": [...]}``."""


def _health(body: dict[str, Any]) -> None:
    assert body == {"status": "ok", "hub_version": "0.1.0", "xbloom_py_version": "0.8.0"}


def _machine(body: dict[str, Any]) -> None:
    assert body == {
        "connected": True,
        "firmware": "V12.0D.500",
        "firmware_warning": None,
        "link": None,
        "busy": False,
        "water_low": None,
        "water_left_when_low_ml": 270,
    }


_NO_WATER_NOTED = {"low": False, "left_ml": None, "cups": None, "cup_ml": 240}


def _idle(body: dict[str, Any]) -> None:
    # Nothing is scheduled until #65, and no bag of beans is added yet (#37, #51).
    assert body == {
        "next_brew": None,
        "beans": None,
        "care": [],
        "supplies_low": [],
        "tank": _NO_WATER_NOTED,
        "screensaver": {"mode": "both", "bag": None},
    }


def _recipe_list(body: dict[str, Any]) -> None:
    assert [r["name"] for r in body["recipes"]] == ["House omni", "Odd one"]
    # The hub adds up each recipe's water (#39); the odd one's values still add up.
    assert body["recipes"][0]["water_ml"] == 340
    assert [r["brewable"] for r in body["recipes"]] == [True, False]
    assert body["last_sync"]["ok"] is True


def _most_used_list(body: dict[str, Any]) -> None:
    # Nothing has brewed yet when this case runs, so the list says so and keeps name order.
    assert body["sort"] == "most_used"
    assert body["sort_note"] == "No brews yet, so this list is in name order."
    assert [r["name"] for r in body["recipes"]] == ["House omni", "Odd one"]
    assert [r["brews"] for r in body["recipes"]] == [0, 0]


def _sorted_by(sort: str) -> Callable[[dict[str, Any]], None]:
    def check(body: dict[str, Any]) -> None:
        assert body["sort"] == sort
        assert {r["name"] for r in body["recipes"]} == {"House omni", "Odd one"}

    return check


def _brewable(body: dict[str, Any]) -> None:
    assert body["id"] == "r-1"
    assert body["settings"]["pours"][1]["temperature"] == "boiling point"
    assert body["settings"]["bypass"] == {"water_ml": 40.0, "temperature": "room temperature"}


def _not_brewable(body: dict[str, Any]) -> None:
    assert body["brewable"] is False
    assert body["settings"]["dripper"] == "cup type 9"
    assert body["settings"]["dose_g"] is None
    assert body["settings"]["pours"][0]["pattern"] == "pattern 7"


def _synced(body: dict[str, Any]) -> None:
    assert (body["trigger"], body["fetched"], body["unchanged"]) == ("on demand", 2, 2)


def _error(code: str) -> Callable[[dict[str, Any]], None]:
    def check(body: dict[str, Any]) -> None:
        assert body["error"]["code"] == code
        assert body["error"]["message"]

    return check


def _offline(running: RunningHub) -> None:
    running.seeded.account.go_offline()


def _online(running: RunningHub) -> None:
    running.seeded.account.error = None


# --- Brew cases (#19) -------------------------------------------------------

SLOW_BREW = 0.02
"""Real seconds per machine second while a case needs a brew to keep running."""


def _wait_until_idle(running: RunningHub) -> None:
    deadline = time.monotonic() + 15
    while httpx.get(f"{running.url}{API_PREFIX}/queue", timeout=10).json()["busy"]:
        assert time.monotonic() < deadline, "the brew queue didn't empty"
        time.sleep(0.02)


def _fresh(running: RunningHub) -> None:
    """Wait for the queue to empty, then put the machine back on standby, fast."""
    _wait_until_idle(running)
    studio = running.seeded.studio
    studio.timing.wall_s_per_s = 0.0
    studio.switch_on()
    studio.release_link()
    studio.water_low = False


def _slow(running: RunningHub) -> None:
    _fresh(running)
    running.seeded.studio.timing.wall_s_per_s = SLOW_BREW


def _then(*steps: Callable[[RunningHub], None]) -> Callable[[RunningHub], None]:
    def before(running: RunningHub) -> None:
        _fresh(running)
        for step in steps:
            step(running)

    return before


def _ids(**names: str) -> Callable[[RunningHub], dict[str, str]]:
    """Path parameters from earlier cases: ``request_id="first"`` takes its request id."""

    def before(_running: RunningHub) -> dict[str, str]:
        params = {}
        for param, seen in names.items():
            body = SEEN[seen]
            value = body["request_id"] if param == "request_id" else body["brew"]["id"]
            params[param] = str(value)
        return params

    return before


def _break_the_driver_once(running: RunningHub) -> None:
    driver = running.seeded.driver
    real = driver.load_recipe

    async def broken(_recipe: RecipeData) -> None:
        driver.load_recipe = real  # type: ignore[method-assign]
        raise DriverError("A made-up driver problem.")

    driver.load_recipe = broken  # type: ignore[method-assign,assignment]


def _key(key: str) -> dict[str, str]:
    return {"Idempotency-Key": key}


def _asking(*steps: Callable[[RunningHub], None]) -> Callable[[RunningHub], dict[str, str]]:
    """A queued brew whose turn has come and asks its ready check again (#28).

    A slow brew runs, a second waits behind it, the first ends, and the second
    asks. Then ``steps`` run, such as switching the machine off.
    """

    def before(running: RunningHub) -> dict[str, str]:
        _slow(running)
        url = f"{running.url}{API_PREFIX}/brews"
        headers = {**FROM_PI, "Idempotency-Key": f"asking-{uuid.uuid4()}"}
        first = httpx.post(url, json=R1, headers=headers, timeout=10)
        assert first.status_code == 202, first.text
        headers = {**FROM_PI, "Idempotency-Key": f"asking-{uuid.uuid4()}"}
        second = httpx.post(url, json=R1, headers=headers, timeout=10)
        assert second.json()["status"] == "waiting", second.text
        running.seeded.studio.timing.wall_s_per_s = 0.0
        request_id = second.json()["request_id"]
        deadline = time.monotonic() + 15
        while True:
            read = httpx.get(f"{running.url}{API_PREFIX}/queue/{request_id}", timeout=10).json()
            if read["ready_check_answer_by"] is not None:
                break
            assert read["status"] in ("waiting", "running"), read
            assert time.monotonic() < deadline, "the queued brew never asked"
            time.sleep(0.02)
        for step in steps:
            step(running)
        return {"request_id": str(request_id)}

    return before


def _answered(body: dict[str, Any]) -> None:
    assert (body["status"], body["ready_check_answer_by"]) == ("running", None)
    assert body["brew"]["status"] == "started"


def _started(body: dict[str, Any]) -> None:
    assert (body["status"], body["position"], body["recipe_id"]) == ("running", 0, "r-1")
    assert body["brew"]["status"] == "started"
    assert body["brew"]["started_at"] is not None


def _same_as_first(body: dict[str, Any]) -> None:
    assert body["request_id"] == SEEN["first"]["request_id"]
    assert body["brew"]["id"] == SEEN["first"]["brew"]["id"]


def _busy_with_first(body: dict[str, Any]) -> None:
    assert body["busy"] is True
    assert body["running"]["request_id"] == SEEN["first"]["request_id"]


def _waiting(body: dict[str, Any]) -> None:
    assert (body["status"], body["position"], body["brew"]) == ("waiting", 1, None)


def _cancelled(body: dict[str, Any]) -> None:
    assert (body["status"], body["position"], body["brew"]) == ("cancelled", None, None)
    assert body["message"]


def _idle_queue(body: dict[str, Any]) -> None:
    assert body == {"busy": False, "running": None, "waiting": []}


def _first_finished(body: dict[str, Any]) -> None:
    _same_as_first(body)
    assert body["status"] == "done"
    assert body["brew"]["status"] == "finished"
    assert body["brew"]["grams"] is not None


def _history(body: dict[str, Any]) -> None:
    brews = body["brews"]
    ids = [brew["id"] for brew in brews]
    assert ids == sorted(ids, reverse=True)
    statuses = {brew["status"] for brew in brews}
    assert {"finished", "failed"} <= statuses
    for brew in brews:
        if brew["status"] == "failed":
            assert brew["failure"]
            assert brew["message"]


def _the_first_brew(body: dict[str, Any]) -> None:
    assert body["id"] == SEEN["first"]["brew"]["id"]
    assert (body["status"], body["ok"], body["failure"]) == ("finished", True, None)


# --- Activity log cases (#27) ----------------------------------------------


def _activity(body: dict[str, Any]) -> None:
    entries = body["entries"]
    ids = [entry["id"] for entry in entries]
    assert ids == sorted(ids, reverse=True)
    # Everything came from the Pi, but the two overrides tried through an AI (#28).
    assert {entry["surface"] for entry in entries} == {"pi", "gahwaji", "mcp"}
    assert {entry["ai"] for entry in entries} == {None, "gemini", "claude"}
    through_ai = [(e["action"], e["outcome"]) for e in entries if e["ai"] is not None]
    assert through_ai[::-1] == [
        ("brew_requested", "ready_check_needs_a_person"),
        ("ready_check_overridden", "ready_check_needs_a_person"),
    ]
    actions = {entry["action"] for entry in entries}
    assert {"recipes_synced", "brew_requested", "language_set", "ready_check_answered"} <= actions
    first_id = SEEN["first"]["request_id"]
    for_first = [
        (e["action"], e["ok"], e["outcome"]) for e in entries if e["request_id"] == first_id
    ]
    # Oldest first: asked for once (the retries with its key ask for nothing new), a
    # cancel refused because it had already started, an override refused because it
    # came through an AI, and an answer refused because it wasn't asking (#28).
    assert for_first[::-1] == [
        ("brew_requested", True, "done"),
        ("brew_request_cancelled", False, "brew_request_not_waiting"),
        ("ready_check_overridden", False, "ready_check_needs_a_person"),
        ("ready_check_answered", False, "ready_check_not_asked"),
    ]
    asked = next(e for e in entries if e["request_id"] == first_id and e["ok"])
    assert asked["brew_id"] == SEEN["first"]["brew"]["id"]
    assert any(e["outcome"] == "low_water" and not e["ok"] for e in entries)
    assert any(e["outcome"] == "low_water_warning" and not e["ok"] for e in entries)


def _only_the_guest(body: dict[str, Any]) -> None:
    assert body["entries"]
    assert {entry["profile"] for entry in body["entries"]} == {"guest"}


def _only_the_refused_override(body: dict[str, Any]) -> None:
    # MCP's one entry: an override it tried to give, refused (#28).
    assert [(e["action"], e["ai"], e["ok"]) for e in body["entries"]] == [
        ("ready_check_overridden", "claude", False)
    ]


# --- Phone cases (#30) --------------------------------------------------------

PI_SOURCE = PI
IPHONE_SOURCE = ActivitySource(Surface.IPHONE)
SIGN_IN_CODES = f"{API_PREFIX}/phones/sign-in-codes"
PHONES = f"{API_PREFIX}/phones"
A_PHONE = f"{API_PREFIX}/phones/{{phone_id}}"
PHONE_SIGN_IN = f"{API_PREFIX}/phone/sign-in"
THIS_PHONE = f"{API_PREFIX}/phone"
COMPUTERS = f"{API_PREFIX}/phone/computers"
COMPUTER_CODE = f"{COMPUTERS}/code"
A_COMPUTER = f"{COMPUTERS}/{{computer_id}}"
USUAL_BREWS = f"{API_PREFIX}/phone/usual/brews"
PHONE_BREWS = f"{API_PREFIX}/phone/brews"
ONE_TIME = f"{API_PREFIX}/profiles/{{profile_id}}/recipes/{{recipe_id}}/one-time"
OVER_TAILNET = {"X-Forwarded-For": "100.101.102.103"}
HOME_NETWORK = {"X-Forwarded-For": "192.168.1.20"}
FROM_IPHONE = {"Finjan-Surface": "iphone"}


def _a_code_for(profile: str) -> Callable[[dict[str, Any]], None]:
    def check(body: dict[str, Any]) -> None:
        assert body["profile"] == profile
        assert len(body["code"]) == 6
        assert body["code"].isdigit()

    return check


def _hakims_phone(body: dict[str, Any]) -> None:
    assert body["phone"]["profile"] == "hakim"
    assert body["profile"]["id"] == "hakim"
    assert body["profile"]["name"] == "Hakim"


def _phone_for(profile: str) -> Callable[[dict[str, Any]], None]:
    def check(body: dict[str, Any]) -> None:
        assert body["profile"] == profile

    return check


def _hakims_two_phones(body: dict[str, Any]) -> None:
    # The one the sign-in case signed in, and the one signed in for its secret.
    assert [phone["profile"] for phone in body["phones"]] == ["hakim", "hakim"]


def _keep_phone_secret(running: RunningHub) -> None:
    """Sign a second phone in to Hakim's profile through core, for its secret: the
    cookie the sign-in case's answer set isn't kept by the case runner."""
    hub = running.seeded.hub
    made = hub.make_phone_code("hakim", source=PI_SOURCE)
    SEEN["phone_secret"] = hub.sign_in_phone(made.code, source=IPHONE_SOURCE).secret
    SEEN["second_phone"] = hub.this_phone(SEEN["phone_secret"])[0].id


def _connect_a_computer(running: RunningHub) -> dict[str, str]:
    """Connect Claude to Hakim's profile, as a computer does."""
    hub = running.seeded.hub
    made = hub.make_phone_code("hakim", source=PI_SOURCE)
    signed = hub.sign_in_phone(made.code, source=ActivitySource(Surface.MCP, AiName.CLAUDE))
    return {"computer_id": str(signed.phone.id)}


def _the_computer(running: RunningHub) -> dict[str, str]:
    (computer,) = running.seeded.hub.computers(SEEN["phone_secret"])
    return {"computer_id": str(computer.id)}


def _a_phone_as_a_computer(_running: RunningHub) -> dict[str, str]:
    return {"computer_id": str(SEEN["second_phone"])}


def _one_computer(body: dict[str, Any]) -> None:
    assert [(one["profile"], one["ai"]) for one in body["phones"]] == [("hakim", "claude")]


def _the_signed_in_phone(_running: RunningHub) -> dict[str, str]:
    return {"phone_id": str(SEEN["signed_in"]["phone"]["id"])}


def _a_brothers_phone(running: RunningHub) -> dict[str, str]:
    hub = running.seeded.hub
    made = hub.make_phone_code("brother", source=PI_SOURCE)
    signed = hub.sign_in_phone(made.code, source=IPHONE_SOURCE)
    return {"phone_id": str(signed.phone.id)}


def _with_usual(*steps: Callable[[RunningHub], None]) -> Callable[[RunningHub], None]:
    """Hakim's usual is the brewable recipe, the machine is fresh, then ``steps`` run (#34)."""

    def before(running: RunningHub) -> None:
        running.seeded.hub.set_usual("hakim", "r-1", source=PI_SOURCE)
        _then(*steps)(running)

    return before


def _no_usual_set(running: RunningHub) -> None:
    running.seeded.hub.clear_usual("hakim", source=PI_SOURCE)


def _usual_brewed_for_hakim(body: dict[str, Any]) -> None:
    assert (body["profile"], body["recipe_id"]) == ("hakim", "r-1")
    assert body["brew"]["status"] in ("started", "finished")


# --- Cup rating cases (#55) -------------------------------------------------

RATE = f"{API_PREFIX}/brews/{{brew_id}}/rating"
PHONE_RATE = f"{API_PREFIX}/phone/brews/{{brew_id}}/rating"


def _a_brew(
    profile: str, *, started: bool = True, ended: bool = True
) -> Callable[[RunningHub], dict[str, str]]:
    """A brew of r-1 in history for ``profile``, written through core: finished by default."""

    def before(running: RunningHub) -> dict[str, str]:
        engine = running.seeded.hub._engine
        moment = datetime.now(UTC)
        brew = add_brew(engine, profile, "r-1", moment)
        if started:
            status = BrewStatus.FINISHED if ended else BrewStatus.STARTED
            update_brew(
                engine,
                brew.id,
                status=status,
                started_at=moment,
                ended_at=moment if ended else None,
            )
        return {"brew_id": str(brew.id)}

    return before


def _rated(profile: str, score: int) -> Callable[[dict[str, Any]], None]:
    def check(body: dict[str, Any]) -> None:
        assert (body["profile"], body["recipe_id"], body["score"]) == (profile, "r-1", score)

    return check


TASTE = f"{API_PREFIX}/brews/{{brew_id}}/taste"
PHONE_TASTE = f"{API_PREFIX}/phone/brews/{{brew_id}}/taste"
CUPS = f"{API_PREFIX}/profiles/{{profile_id}}/cups"
PHONE_CUPS = f"{API_PREFIX}/phone/cups"
GRAPH = f"{CUPS}/{{brew_id}}/graph"
PHONE_GRAPH = f"{PHONE_CUPS}/{{brew_id}}/graph"
SWEET = {"sweetness": 4, "acidity": None, "bitterness": None, "body": 2}


def _a_graph(profile: str) -> Callable[[RunningHub], dict[str, str]]:
    """A finished brew for ``profile`` with its readings (#172)."""

    def before(running: RunningHub) -> dict[str, str]:
        made = _a_brew(profile)(running)
        with Session(running.seeded.hub._engine) as session, session.begin():
            row = BrewTraceRow(
                brew_id=int(made["brew_id"]), weights=[(3.0, 0.0), (5.0, 9.5)], pours=[3.0]
            )
            session.add(row)
        return made

    return before


def _has_graph(body: dict[str, Any]) -> None:
    assert body["weights"] == [{"seconds": 0.0, "grams": 0.0}, {"seconds": 2.0, "grams": 9.5}]
    assert (body["pours"], body["status"], body["planned"]) == ([0.0], "finished", [])


def _tasted(body: dict[str, Any]) -> None:
    assert body == SWEET


def _has_cups(body: dict[str, Any]) -> None:
    assert body["cups"][0]["taste"] == dict.fromkeys(SWEET)


# --- Profile cases (#26) ----------------------------------------------------


def _no_recipes_yet(body: dict[str, Any]) -> None:
    assert body.pop("today")
    assert body == {"recipes": [], "last_sync": None, "sort": "name", "sort_note": None}


def _iced(body: dict[str, Any]) -> None:
    assert body["problems"] == []
    assert body["settings"]["ice_g"] > 0
    assert sum(pour["water_ml"] for pour in body["pours"]) < 240


def _scaled_to_12_g(body: dict[str, Any]) -> None:
    assert (body["settings"]["dose_g"], body["settings"]["ratio"]) == (12, 15)
    assert sum(pour["water_ml"] for pour in body["pours"]) == 180
    assert body["problems"] == []


def _brewed_with_12_g(body: dict[str, Any]) -> None:
    assert body["profile"] == "hakim"
    assert body["brew"]["one_time"] is True
    assert body["one_time"] == {"dose_g": 12, "ratio": 15, "ice_percent": 0}
    assert body["brew"]["settings"]["dose_g"] == 12


def _no_decaf_advice(body: dict[str, Any]) -> None:
    assert body == {"suggest": False, "cut_off_hour": None, "bag_id": None, "bag_name": None}


def _is_dark(body: dict[str, Any]) -> None:
    assert body["roast"] == "dark"


def _a_first_recipe(body: dict[str, Any]) -> None:
    assert body["name"] == "Ethiopia Guji"
    assert body["for_origin"] is True
    assert body["from_cup"] is None
    assert body["water_ml"] == 255


def _is_decaf(body: dict[str, Any]) -> None:
    assert body["decaf"] is True


def _cut_off_at_15(body: dict[str, Any]) -> None:
    assert body["caffeine_cut_off_hour"] == 15


def _brothers_failed_sync(body: dict[str, Any]) -> None:
    # The brother's login isn't in the fake secrets file, so his run fails on its own.
    assert body["error"]["code"] == "sync_failed"
    assert "[xbloom.brother]" in body["error"]["details"][0]


def _three_profiles(body: dict[str, Any]) -> None:
    profiles = body["profiles"]
    assert [p["id"] for p in profiles] == ["hakim", "brother", "guest"]
    assert [p["role"] for p in profiles] == ["owner", "member", "guest"]
    assert [p["admin"] for p in profiles] == [True, False, False]
    assert [p["keeps_data"] for p in profiles] == [True, True, False]
    assert [p["has_xbloom_account"] for p in profiles] == [True, True, False]


def _hakim(body: dict[str, Any]) -> None:
    assert (body["id"], body["role"], body["admin"]) == ("hakim", "owner", True)


def _usual_is_r1(body: dict[str, Any]) -> None:
    assert (body["id"], body["usual_recipe_id"]) == ("hakim", "r-1")


def _no_usual(body: dict[str, Any]) -> None:
    assert body["usual_recipe_id"] is None


def _favourites(*ids: str) -> Callable[[dict[str, Any]], None]:
    def check(body: dict[str, Any]) -> None:
        assert body["favourite_recipe_ids"] == list(ids)

    return check


def _arabic(body: dict[str, Any]) -> None:
    assert body["language"] == "ar"


def _hakims_brews(body: dict[str, Any]) -> None:
    assert body["brews"]
    assert {brew["profile"] for brew in body["brews"]} == {"hakim"}


def _no_brews(body: dict[str, Any]) -> None:
    assert body == {"brews": []}


# --- The live brew (#35) ----------------------------------------------------


def _live_idle(body: dict[str, Any]) -> None:
    assert (body["phase"], body["brew_id"], body["stale"]) == ("idle", None, False)
    assert (body["pour"], body["grams"], body["seconds_left"]) == (None, None, None)


def _no_restore_test_yet(body: dict[str, Any]) -> None:
    # The contract hub has no restore tester, so no run is recorded (#49).
    assert body == {"failing": False, "last_ok_at": None, "runs": []}


def _no_backup_yet(body: dict[str, Any]) -> None:
    # The contract hub has no backup runner, so no run is recorded (#48).
    assert body == {"failing": False, "last_ok_at": None, "runs": []}


def _live_idle_stream(body: dict[str, Any]) -> None:
    (first,) = body["events"]
    _live_idle(first)


def _live_brewing(body: dict[str, Any]) -> None:
    assert body["phase"] == "brewing"
    assert body["brew_id"] == SEEN["first"]["brew"]["id"]
    assert (body["recipe_id"], body["recipe_name"], body["pours"]) == ("r-1", "House omni", 2)
    assert body["stale"] is False


def _live_brewing_stream(body: dict[str, Any]) -> None:
    events = body["events"]
    for event in events:
        _live_brewing(event)
    sequences = [event["sequence"] for event in events]
    assert sequences == sorted(set(sequences))


RECIPE = f"{API_PREFIX}/recipes/{{recipe_id}}"
SYNC = f"{API_PREFIX}/recipes/sync"
BREWS = f"{API_PREFIX}/brews"
BREW = f"{API_PREFIX}/brews/{{brew_id}}"
QUEUE = f"{API_PREFIX}/queue"
REQUEST = f"{API_PREFIX}/queue/{{request_id}}"
READY = f"{API_PREFIX}/queue/{{request_id}}/ready"
R1 = {"recipe_id": "r-1", "ready": READY_BODY}
USUAL_R1 = {"recipe_id": "r-1"}
PROFILES = f"{API_PREFIX}/profiles"
PROFILE = f"{API_PREFIX}/profiles/{{profile_id}}"
USUAL = f"{API_PREFIX}/profiles/{{profile_id}}/usual"
FAVOURITE = f"{API_PREFIX}/profiles/{{profile_id}}/favourites/{{recipe_id}}"
LANGUAGE = f"{API_PREFIX}/profiles/{{profile_id}}/language"
PROFILE_BREWS = f"{API_PREFIX}/profiles/{{profile_id}}/brews"
PROFILE_REQUEST = f"{API_PREFIX}/profiles/{{profile_id}}/queue/{{request_id}}"
ACTIVITY = f"{API_PREFIX}/activity"
PROFILE_RECIPES = f"{API_PREFIX}/profiles/{{profile_id}}/recipes"
PROFILE_SYNC = f"{API_PREFIX}/profiles/{{profile_id}}/recipes/sync"
HAKIM = {"profile_id": "hakim"}
BROTHER = {"profile_id": "brother"}
GUEST = {"profile_id": "guest"}
NOBODY = {"profile_id": "cousin"}
TOO_LONG = {"profile_id": "x" * 33}
LIVE = f"{API_PREFIX}/live-brew"
LIVE_STREAM = f"{API_PREFIX}/live-brew/stream"

CASES = [
    Case("health", "get", f"{API_PREFIX}/health", 200, check=_health),
    Case("machine status", "get", f"{API_PREFIX}/machine", 200, check=_machine),
    Case("open the machine's link", "post", f"{API_PREFIX}/machine/connect", 200),
    Case("let the machine's link go", "post", f"{API_PREFIX}/machine/disconnect", 200),
    Case(
        "a phone can't open the machine's link",
        "post",
        f"{API_PREFIX}/machine/connect",
        403,
        headers=OVER_TAILNET,
    ),
    Case(
        "a phone can't let the machine's link go",
        "post",
        f"{API_PREFIX}/machine/disconnect",
        403,
        headers=OVER_TAILNET,
    ),
    Case("idle screen", "get", f"{API_PREFIX}/idle", 200, check=_idle),
    Case("backup status", "get", f"{API_PREFIX}/backup", 200, check=_no_backup_yet),
    Case(
        "restore test status",
        "get",
        f"{API_PREFIX}/backup/restore-test",
        200,
        check=_no_restore_test_yet,
    ),
    Case("list recipes", "get", f"{API_PREFIX}/recipes", 200, check=_recipe_list),
    Case(
        "list recipes most used first",
        "get",
        f"{API_PREFIX}/recipes",
        200,
        query={"sort": "most_used"},
        check=_most_used_list,
    ),
    Case(
        "list recipes in an order there isn't",
        "get",
        f"{API_PREFIX}/recipes",
        422,
        query={"sort": "colour"},
        check=_error("invalid_request"),
    ),
    Case("read the live brew before any brew", "get", LIVE, 200, check=_live_idle),
    Case(
        "stream the live brew before any brew",
        "get",
        LIVE_STREAM,
        200,
        stream_events=1,
        check=_live_idle_stream,
    ),
    Case("read a brewable recipe", "get", RECIPE, 200, {"recipe_id": "r-1"}, check=_brewable),
    Case(
        "read a not-brewable recipe", "get", RECIPE, 200, {"recipe_id": "r-2"}, check=_not_brewable
    ),
    Case(
        "read a missing recipe",
        "get",
        RECIPE,
        404,
        {"recipe_id": "nope"},
        check=_error("recipe_not_found"),
    ),
    Case(
        "read with a too-long id",
        "get",
        RECIPE,
        422,
        {"recipe_id": "x" * 65},
        check=_error("invalid_request"),
    ),
    Case("sync now", "post", SYNC, 200, before=_online, check=_synced),
    Case(
        "sync now while xBloom is offline",
        "post",
        SYNC,
        502,
        before=_offline,
        check=_error("sync_failed"),
    ),
    Case(
        "sync now with no surface",
        "post",
        SYNC,
        422,
        before=_online,
        source={},
        check=_error("invalid_request"),
    ),
    Case(
        "sync now from MCP naming no AI",
        "post",
        SYNC,
        422,
        source={"Finjan-Surface": "mcp"},
        check=_error("invalid_activity_source"),
    ),
    # A brew, retried with its key, a second one queued behind it, and cancels.
    Case(
        "start a brew",
        "post",
        BREWS,
        202,
        before=_slow,
        headers=_key("contract-first"),
        json=R1,
        check=_started,
        remember="first",
    ),
    Case(
        "retry the brew with the same key",
        "post",
        BREWS,
        202,
        headers=_key("contract-first"),
        json=R1,
        check=_same_as_first,
    ),
    Case("read the queue while a brew runs", "get", QUEUE, 200, check=_busy_with_first),
    Case("read the live brew while a brew runs", "get", LIVE, 200, check=_live_brewing),
    Case(
        "stream the live brew while a brew runs",
        "get",
        LIVE_STREAM,
        200,
        stream_events=3,
        check=_live_brewing_stream,
    ),
    Case(
        "ask for a second brew while the first runs",
        "post",
        BREWS,
        202,
        headers=_key("contract-second"),
        json=R1,
        check=_waiting,
        remember="second",
    ),
    Case(
        "read a waiting request",
        "get",
        REQUEST,
        200,
        before=_ids(request_id="second"),
        check=_waiting,
    ),
    Case(
        "cancel the waiting request",
        "delete",
        REQUEST,
        200,
        before=_ids(request_id="second"),
        check=_cancelled,
    ),
    Case(
        "cancel the running request",
        "delete",
        REQUEST,
        409,
        before=_ids(request_id="first"),
        check=_error("brew_request_not_waiting"),
    ),
    Case(
        "cancel an unknown request",
        "delete",
        REQUEST,
        404,
        {"request_id": "999999"},
        check=_error("brew_request_not_found"),
    ),
    Case(
        "cancel with an id that isn't one",
        "delete",
        REQUEST,
        422,
        {"request_id": "0"},
        check=_error("invalid_request"),
    ),
    Case(
        "read an unknown request",
        "get",
        REQUEST,
        404,
        {"request_id": "999999"},
        check=_error("brew_request_not_found"),
    ),
    Case(
        "read a request with an id that isn't a number",
        "get",
        REQUEST,
        422,
        {"request_id": "first"},
        check=_error("invalid_request"),
    ),
    Case(
        "reuse a key for another recipe",
        "post",
        BREWS,
        422,
        headers=_key("contract-first"),
        json={"recipe_id": "r-2", "ready": READY_BODY},
        check=_error("idempotency_key_reused"),
    ),
    Case(
        "ask for a brew with no key",
        "post",
        BREWS,
        422,
        json=R1,
        check=_error("invalid_request"),
    ),
    Case(
        "ask for a brew from the Pi naming an AI",
        "post",
        BREWS,
        422,
        headers=_key("contract-pi-ai"),
        source={"Finjan-Surface": "pi", "Finjan-AI": "claude"},
        json=R1,
        check=_error("invalid_activity_source"),
    ),
    Case(
        "ask for a brew from a surface Finjan doesn't know",
        "post",
        BREWS,
        422,
        headers=_key("contract-fax"),
        source={"Finjan-Surface": "fax"},
        json=R1,
        check=_error("invalid_request"),
    ),
    Case("read the queue once it empties", "get", QUEUE, 200, before=_fresh, check=_idle_queue),
    Case(
        "read the first request once its brew finished",
        "get",
        REQUEST,
        200,
        before=_ids(request_id="first"),
        check=_first_finished,
    ),
    Case(
        "retry the first key once its brew finished",
        "post",
        BREWS,
        202,
        headers=_key("contract-first"),
        json=R1,
        check=_first_finished,
    ),
    # Brews that fail before the machine starts them, each with its code.
    Case(
        "start a brew off the standby screen",
        "post",
        BREWS,
        409,
        before=_then(lambda r: r.seeded.studio.leave_standby()),
        headers=_key("contract-standby"),
        json=R1,
        check=_error("not_on_standby"),
    ),
    Case(
        "start a brew while the xBloom app holds the machine",
        "post",
        BREWS,
        409,
        before=_then(lambda r: r.seeded.studio.hold_link()),
        headers=_key("contract-held"),
        json=R1,
        check=_error("machine_held"),
    ),
    Case(
        "start a brew with the tank low",
        "post",
        BREWS,
        409,
        before=_then(lambda r: setattr(r.seeded.studio, "water_low", True)),
        headers=_key("contract-low-water"),
        json=R1,
        check=_error("low_water_warning"),
    ),
    Case(
        "retry the low-water brew with its key after filling the tank",
        "post",
        BREWS,
        409,
        before=_fresh,
        headers=_key("contract-low-water"),
        json=R1,
        check=_error("low_water_warning"),
    ),
    Case(
        "brew anyway with the tank low, and the machine refuses",
        "post",
        BREWS,
        409,
        before=_then(lambda r: setattr(r.seeded.studio, "water_low", True)),
        headers=_key("contract-low-water-anyway"),
        json={"recipe_id": "r-1", "ready": {**READY_BODY, "brew_on_low_water": True}},
        check=_error("low_water"),
    ),
    Case(
        "start a not-brewable recipe",
        "post",
        BREWS,
        409,
        before=_fresh,
        headers=_key("contract-odd"),
        json={"recipe_id": "r-2", "ready": READY_BODY},
        check=_error("recipe_not_brewable"),
    ),
    Case(
        "start a recipe with no local copy",
        "post",
        BREWS,
        404,
        before=_fresh,
        headers=_key("contract-nope"),
        json={"recipe_id": "nope", "ready": READY_BODY},
        check=_error("recipe_not_found"),
    ),
    Case(
        "start a brew with the machine switched off",
        "post",
        BREWS,
        503,
        before=_then(lambda r: r.seeded.studio.switch_off()),
        headers=_key("contract-off"),
        json=R1,
        check=_error("machine_unavailable"),
    ),
    Case(
        "start a brew the machine doesn't answer",
        "post",
        BREWS,
        504,
        before=_then(lambda r: r.seeded.studio.stay_silent_next("load_recipe")),
        headers=_key("contract-silent"),
        json=R1,
        check=_error("machine_no_reply"),
    ),
    Case(
        "start a brew the driver fails",
        "post",
        BREWS,
        502,
        before=_then(_break_the_driver_once),
        headers=_key("contract-driver"),
        json=R1,
        check=_error("driver_error"),
    ),
    # History.
    # The ready check (#28): a brew asked for at once with no answer, an override
    # through an AI, and a queued brew that asks again at its turn.
    Case(
        "start a brew with no ready check answer",
        "post",
        BREWS,
        409,
        before=_fresh,
        headers=_key("contract-no-check"),
        json={"recipe_id": "r-1"},
        check=_error("not_ready"),
    ),
    Case(
        "start a brew with an override through an AI",
        "post",
        BREWS,
        403,
        before=_fresh,
        headers=_key("contract-ai-override"),
        json={"recipe_id": "r-1", "ready": {"said_by": "person", "override": True}},
        source={"Finjan-Surface": "gahwaji", "Finjan-AI": "gemini"},
        check=_error("ready_check_needs_a_person"),
    ),
    Case(
        "answer a queued brew's ready check at its turn",
        "post",
        READY,
        200,
        before=_asking(),
        json=READY_BODY,
        check=_answered,
    ),
    Case(
        "override a brew's ready check through an AI",
        "post",
        READY,
        403,
        before=_ids(request_id="first"),
        json={"said_by": "person", "override": True},
        source={"Finjan-Surface": "mcp", "Finjan-AI": "claude"},
        check=_error("ready_check_needs_a_person"),
    ),
    Case(
        "answer the ready check of a request that isn't asking",
        "post",
        READY,
        409,
        before=_ids(request_id="first"),
        json=READY_BODY,
        check=_error("ready_check_not_asked"),
    ),
    Case(
        "answer the ready check of an unknown request",
        "post",
        READY,
        404,
        {"request_id": "999999"},
        json=READY_BODY,
        check=_error("brew_request_not_found"),
    ),
    Case(
        "answer the ready check with no one named as saying it",
        "post",
        READY,
        422,
        before=_ids(request_id="first"),
        json={"in_place": ["cup"]},
        check=_error("invalid_request"),
    ),
    Case(
        "answer the ready check with the machine switched off",
        "post",
        READY,
        503,
        before=_asking(lambda r: r.seeded.studio.switch_off()),
        json=READY_BODY,
        check=_error("machine_unavailable"),
    ),
    Case(
        "answer the ready check when the machine doesn't answer",
        "post",
        READY,
        504,
        before=_asking(lambda r: r.seeded.studio.stay_silent_next("load_recipe")),
        json=READY_BODY,
        check=_error("machine_no_reply"),
    ),
    Case(
        "answer the ready check when the driver breaks",
        "post",
        READY,
        502,
        before=_asking(_break_the_driver_once),
        json=READY_BODY,
        check=_error("driver_error"),
    ),
    Case("read brew history", "get", BREWS, 200, before=_fresh, check=_history),
    Case(
        "read brew history with a bad limit",
        "get",
        BREWS,
        422,
        query={"limit": "0"},
        check=_error("invalid_request"),
    ),
    Case("read one brew", "get", BREW, 200, before=_ids(brew_id="first"), check=_the_first_brew),
    Case(
        "read an unknown brew",
        "get",
        BREW,
        404,
        {"brew_id": "999999"},
        check=_error("brew_not_found"),
    ),
    Case(
        "read a brew with an id that isn't one",
        "get",
        BREW,
        422,
        {"brew_id": "0"},
        check=_error("invalid_request"),
    ),
    # Profiles (#26), after the brews, so Hakim has a history.
    Case("list the profiles", "get", PROFILES, 200, check=_three_profiles),
    Case("read a profile", "get", PROFILE, 200, HAKIM, check=_hakim),
    Case(
        "read an unknown profile",
        "get",
        PROFILE,
        404,
        NOBODY,
        check=_error("profile_not_found"),
    ),
    Case(
        "read a profile with a too-long id",
        "get",
        PROFILE,
        422,
        TOO_LONG,
        check=_error("invalid_request"),
    ),
    Case("set the usual", "put", USUAL, 200, HAKIM, json=USUAL_R1, check=_usual_is_r1),
    Case(
        "set a not-brewable recipe as the usual",
        "put",
        USUAL,
        409,
        HAKIM,
        json={"recipe_id": "r-2"},
        check=_error("recipe_not_brewable"),
    ),
    Case(
        "set another profile's recipe as the usual",
        "put",
        USUAL,
        404,
        BROTHER,
        json=USUAL_R1,
        check=_error("recipe_not_found"),
    ),
    Case(
        "set the usual with no recipe",
        "put",
        USUAL,
        422,
        HAKIM,
        json={},
        check=_error("invalid_request"),
    ),
    Case("clear the usual", "delete", USUAL, 200, HAKIM, check=_no_usual),
    Case(
        "clear the guest's usual",
        "delete",
        USUAL,
        409,
        GUEST,
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "clear an unknown profile's usual",
        "delete",
        USUAL,
        404,
        NOBODY,
        check=_error("profile_not_found"),
    ),
    Case(
        "clear a usual with a too-long id",
        "delete",
        USUAL,
        422,
        TOO_LONG,
        check=_error("invalid_request"),
    ),
    Case(
        "mark a favourite",
        "put",
        FAVOURITE,
        200,
        {**HAKIM, "recipe_id": "r-2"},
        check=_favourites("r-2"),
    ),
    Case(
        "mark the same favourite again",
        "put",
        FAVOURITE,
        200,
        {**HAKIM, "recipe_id": "r-2"},
        check=_favourites("r-2"),
    ),
    Case(
        "mark a favourite with no local copy",
        "put",
        FAVOURITE,
        404,
        {**HAKIM, "recipe_id": "nope"},
        check=_error("recipe_not_found"),
    ),
    Case(
        "mark a favourite for the guest",
        "put",
        FAVOURITE,
        409,
        {**GUEST, "recipe_id": "r-1"},
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "mark a favourite with a too-long recipe id",
        "put",
        FAVOURITE,
        422,
        {**HAKIM, "recipe_id": "x" * 65},
        check=_error("invalid_request"),
    ),
    Case(
        "take a recipe off the favourites",
        "delete",
        FAVOURITE,
        200,
        {**HAKIM, "recipe_id": "r-2"},
        check=_favourites(),
    ),
    Case(
        "take a favourite off an unknown profile",
        "delete",
        FAVOURITE,
        404,
        {**NOBODY, "recipe_id": "r-1"},
        check=_error("profile_not_found"),
    ),
    Case(
        "take a favourite off the guest",
        "delete",
        FAVOURITE,
        409,
        {**GUEST, "recipe_id": "r-1"},
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "take a favourite off with a too-long profile id",
        "delete",
        FAVOURITE,
        422,
        {**TOO_LONG, "recipe_id": "r-1"},
        check=_error("invalid_request"),
    ),
    Case(
        "set the language",
        "put",
        LANGUAGE,
        200,
        HAKIM,
        json={"language": "ar"},
        check=_arabic,
    ),
    Case(
        "set an unknown language",
        "put",
        LANGUAGE,
        422,
        HAKIM,
        json={"language": "fr"},
        check=_error("invalid_request"),
    ),
    Case(
        "set the guest's language",
        "put",
        LANGUAGE,
        409,
        GUEST,
        json={"language": "ar"},
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "set an unknown profile's language",
        "put",
        LANGUAGE,
        404,
        NOBODY,
        json={"language": "ar"},
        check=_error("profile_not_found"),
    ),
    Case("read Hakim's brews", "get", PROFILE_BREWS, 200, HAKIM, check=_hakims_brews),
    Case("read the brother's brews", "get", PROFILE_BREWS, 200, BROTHER, check=_no_brews),
    Case(
        "read the guest's brews",
        "get",
        PROFILE_BREWS,
        409,
        GUEST,
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "read an unknown profile's brews",
        "get",
        PROFILE_BREWS,
        404,
        NOBODY,
        check=_error("profile_not_found"),
    ),
    Case(
        "read a profile's brews with a bad limit",
        "get",
        PROFILE_BREWS,
        422,
        HAKIM,
        query={"limit": "0"},
        check=_error("invalid_request"),
    ),
    # Each profile's own recipes and sync (#41), after the brother's history.
    Case("sync Hakim's recipes", "post", PROFILE_SYNC, 200, HAKIM, before=_online, check=_synced),
    Case("list Hakim's recipes", "get", PROFILE_RECIPES, 200, HAKIM, check=_recipe_list),
    Case(
        "list Hakim's recipes favourites first",
        "get",
        PROFILE_RECIPES,
        200,
        HAKIM,
        query={"sort": "favourite"},
        check=_sorted_by("favourite"),
    ),
    Case(
        "list the brother's recipes before his first sync",
        "get",
        PROFILE_RECIPES,
        200,
        BROTHER,
        check=_no_recipes_yet,
    ),
    Case(
        "list the guest's recipes",
        "get",
        PROFILE_RECIPES,
        409,
        GUEST,
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "list an unknown profile's recipes",
        "get",
        PROFILE_RECIPES,
        404,
        NOBODY,
        check=_error("profile_not_found"),
    ),
    Case(
        "list recipes with a too-long profile id",
        "get",
        PROFILE_RECIPES,
        422,
        TOO_LONG,
        check=_error("invalid_request"),
    ),
    Case(
        "sync the brother's recipes with no login on the Pi",
        "post",
        PROFILE_SYNC,
        502,
        BROTHER,
        check=_brothers_failed_sync,
    ),
    Case(
        "sync the guest's recipes",
        "post",
        PROFILE_SYNC,
        409,
        GUEST,
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "sync an unknown profile's recipes",
        "post",
        PROFILE_SYNC,
        404,
        NOBODY,
        check=_error("profile_not_found"),
    ),
    Case(
        "sync with a too-long profile id",
        "post",
        PROFILE_SYNC,
        422,
        TOO_LONG,
        check=_error("invalid_request"),
    ),
    # The activity log (#27), last, so every action above is in it.
    Case("read the activity log", "get", ACTIVITY, 200, query={"limit": "200"}, check=_activity),
    Case(
        "read the guest's activity",
        "get",
        ACTIVITY,
        200,
        query={"profile": "guest"},
        check=_only_the_guest,
    ),
    Case(
        "read the activity from MCP",
        "get",
        ACTIVITY,
        200,
        query={"surface": "mcp"},
        check=_only_the_refused_override,
    ),
    Case(
        "read an unknown profile's activity",
        "get",
        ACTIVITY,
        404,
        query={"profile": "cousin"},
        check=_error("profile_not_found"),
    ),
    Case(
        "read the activity with a bad limit",
        "get",
        ACTIVITY,
        422,
        query={"limit": "0"},
        check=_error("invalid_request"),
    ),
    # Phones (#30), last, so the activity log above holds only the Pi's actions. The
    # running hub is on 127.0.0.1, so each call is from the Pi itself unless it sends
    # X-Forwarded-For, which uvicorn trusts from 127.0.0.1 only: a tailnet address
    # for a phone, a home network address for a phone without Tailscale.
    Case(
        "sign in a phone before any code was made",
        "post",
        PHONE_SIGN_IN,
        403,
        json={"code": "123456"},
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        check=_error("sign_in_code_wrong"),
    ),
    Case(
        "make a sign-in code for Hakim's phone",
        "post",
        SIGN_IN_CODES,
        200,
        json={"profile": "hakim"},
        check=_a_code_for("hakim"),
        remember="code",
    ),
    Case(
        "make a sign-in code for the guest",
        "post",
        SIGN_IN_CODES,
        409,
        json={"profile": "guest"},
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "make a sign-in code for an unknown profile",
        "post",
        SIGN_IN_CODES,
        404,
        json={"profile": "cousin"},
        check=_error("profile_not_found"),
    ),
    Case(
        "make a sign-in code with no profile",
        "post",
        SIGN_IN_CODES,
        422,
        json={},
        check=_error("invalid_request"),
    ),
    Case(
        "make a sign-in code from a phone",
        "post",
        SIGN_IN_CODES,
        403,
        json={"profile": "hakim"},
        headers=OVER_TAILNET,
        check=_error("pi_only"),
    ),
    Case(
        "sign in a phone from the home network without Tailscale",
        "post",
        PHONE_SIGN_IN,
        403,
        body=lambda: {"code": SEEN["code"]["code"]},
        headers=HOME_NETWORK,
        source=FROM_IPHONE,
        check=_error("not_over_tailscale"),
    ),
    Case(
        "sign in a phone with a code that isn't six digits",
        "post",
        PHONE_SIGN_IN,
        422,
        json={"code": "12ab"},
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        check=_error("invalid_request"),
    ),
    Case(
        "sign in Hakim's phone over the tailnet",
        "post",
        PHONE_SIGN_IN,
        200,
        body=lambda: {"code": SEEN["code"]["code"]},
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        check=_hakims_phone,
        remember="signed_in",
    ),
    Case(
        "ask whose phone this is",
        "get",
        THIS_PHONE,
        200,
        headers=OVER_TAILNET,
        before=_keep_phone_secret,
        phone_cookie=True,
        check=_hakims_phone,
    ),
    Case(
        "ask whose phone this is with no sign-in",
        "get",
        THIS_PHONE,
        401,
        headers=OVER_TAILNET,
        check=_error("phone_not_signed_in"),
    ),
    Case(
        "ask whose phone this is with a too-long cookie",
        "get",
        THIS_PHONE,
        422,
        headers={**OVER_TAILNET, "Cookie": "finjan_phone=" + "x" * 200},
        check=_error("invalid_request"),
    ),
    Case(
        "ask whose phone this is without Tailscale",
        "get",
        THIS_PHONE,
        403,
        headers=HOME_NETWORK,
        phone_cookie=True,
        check=_error("not_over_tailscale"),
    ),
    # Brew my usual from the iPhone (#34): the profile comes from the phone's cookie.
    Case(
        "brew this phone's usual with the ready check passed",
        "post",
        USUAL_BREWS,
        202,
        before=_with_usual(),
        headers={**OVER_TAILNET, **_key("contract-usual")},
        json={"ready": READY_BODY},
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_usual_brewed_for_hakim,
    ),
    Case(
        "brew this phone's usual with no ready check answer",
        "post",
        USUAL_BREWS,
        409,
        before=_with_usual(),
        headers={**OVER_TAILNET, **_key("contract-usual-no-check")},
        json={},
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("not_ready"),
    ),
    Case(
        "brew this phone's usual before one is picked",
        "post",
        USUAL_BREWS,
        409,
        before=_then(_no_usual_set),
        headers={**OVER_TAILNET, **_key("contract-no-usual")},
        json={"ready": READY_BODY},
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("no_usual"),
    ),
    Case(
        "brew this phone's usual with no sign-in",
        "post",
        USUAL_BREWS,
        401,
        headers={**OVER_TAILNET, **_key("contract-usual-nobody")},
        json={"ready": READY_BODY},
        source=FROM_IPHONE,
        check=_error("phone_not_signed_in"),
    ),
    Case(
        "brew this phone's usual without Tailscale",
        "post",
        USUAL_BREWS,
        403,
        headers={**HOME_NETWORK, **_key("contract-usual-wifi")},
        json={"ready": READY_BODY},
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("not_over_tailscale"),
    ),
    Case(
        "brew this phone's usual with no key",
        "post",
        USUAL_BREWS,
        422,
        headers=OVER_TAILNET,
        json={"ready": READY_BODY},
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("invalid_request"),
    ),
    Case(
        "brew this phone's usual with the machine switched off",
        "post",
        USUAL_BREWS,
        503,
        before=_with_usual(lambda r: r.seeded.studio.switch_off()),
        headers={**OVER_TAILNET, **_key("contract-usual-off")},
        json={"ready": READY_BODY},
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("machine_unavailable"),
    ),
    Case(
        "brew this phone's usual when the machine doesn't answer",
        "post",
        USUAL_BREWS,
        504,
        before=_with_usual(lambda r: r.seeded.studio.stay_silent_next("load_recipe")),
        headers={**OVER_TAILNET, **_key("contract-usual-silent")},
        json={"ready": READY_BODY},
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("machine_no_reply"),
    ),
    Case(
        "brew this phone's usual when the driver breaks",
        "post",
        USUAL_BREWS,
        502,
        before=_with_usual(_break_the_driver_once),
        headers={**OVER_TAILNET, **_key("contract-usual-driver")},
        json={"ready": READY_BODY},
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("driver_error"),
    ),
    # Another dose and ratio for one cup (#171).
    Case(
        "look at a recipe with another dose and ratio",
        "get",
        ONE_TIME,
        200,
        {"profile_id": "hakim", "recipe_id": "r-1"},
        query={"dose_g": "12", "ratio": "15"},
        check=_scaled_to_12_g,
    ),
    Case(
        "look at a recipe iced",
        "get",
        ONE_TIME,
        200,
        {"profile_id": "hakim", "recipe_id": "r-1"},
        query={"ice_percent": "40"},
        check=_iced,
    ),
    Case(
        "make a recipe all ice",
        "get",
        ONE_TIME,
        422,
        {"profile_id": "hakim", "recipe_id": "r-1"},
        query={"ice_percent": "100"},
        check=_error("invalid_request"),
    ),
    Case(
        "change a recipe that isn't there",
        "get",
        ONE_TIME,
        404,
        {"profile_id": "hakim", "recipe_id": "nope"},
        query={},
        check=_error("recipe_not_found"),
    ),
    Case(
        "change the guest's recipe",
        "get",
        ONE_TIME,
        409,
        {"profile_id": "guest", "recipe_id": "r-1"},
        query={},
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "change a recipe to no dose",
        "get",
        ONE_TIME,
        422,
        {"profile_id": "hakim", "recipe_id": "r-1"},
        query={"dose_g": "0"},
        check=_error("invalid_request"),
    ),
    Case(
        "brew a changed recipe once from the phone",
        "post",
        PHONE_BREWS,
        202,
        before=_then(),
        headers={**OVER_TAILNET, **_key("contract-once")},
        json={"recipe_id": "r-1", "ready": READY_BODY, "one_time": {"dose_g": 12, "ratio": 15}},
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_brewed_with_12_g,
    ),
    Case(
        "brew a changed recipe that is not there",
        "post",
        PHONE_BREWS,
        404,
        before=_then(),
        headers={**OVER_TAILNET, **_key("contract-once-404")},
        json={"recipe_id": "nope", "ready": READY_BODY, "one_time": {"dose_g": 12, "ratio": 15}},
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("recipe_not_found"),
    ),
    Case(
        "brew a changed recipe with no sign-in",
        "post",
        PHONE_BREWS,
        401,
        headers={**OVER_TAILNET, **_key("contract-once-nobody")},
        json={"recipe_id": "r-1", "ready": READY_BODY, "one_time": {"dose_g": 12, "ratio": 15}},
        source=FROM_IPHONE,
        check=_error("phone_not_signed_in"),
    ),
    Case(
        "brew a changed recipe without Tailscale",
        "post",
        PHONE_BREWS,
        403,
        headers={**HOME_NETWORK, **_key("contract-once-wifi")},
        json={"recipe_id": "r-1", "ready": READY_BODY, "one_time": {"dose_g": 12, "ratio": 15}},
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("not_over_tailscale"),
    ),
    Case(
        "brew a changed recipe with no key",
        "post",
        PHONE_BREWS,
        422,
        headers=OVER_TAILNET,
        json={"recipe_id": "r-1", "ready": READY_BODY, "one_time": {"dose_g": 12, "ratio": 15}},
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("invalid_request"),
    ),
    Case(
        "brew a changed recipe while the tank is low",
        "post",
        PHONE_BREWS,
        409,
        before=_then(lambda r: setattr(r.seeded.studio, "water_low", True)),
        headers={**OVER_TAILNET, **_key("contract-once-low")},
        json={"recipe_id": "r-1", "ready": READY_BODY, "one_time": {"dose_g": 12, "ratio": 15}},
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("low_water"),
    ),
    Case(
        "brew a changed recipe with the machine switched off",
        "post",
        PHONE_BREWS,
        503,
        before=_then(lambda r: r.seeded.studio.switch_off()),
        headers={**OVER_TAILNET, **_key("contract-once-off")},
        json={"recipe_id": "r-1", "ready": READY_BODY, "one_time": {"dose_g": 12, "ratio": 15}},
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("machine_unavailable"),
    ),
    Case(
        "brew a changed recipe when the machine doesn't answer",
        "post",
        PHONE_BREWS,
        504,
        before=_then(lambda r: r.seeded.studio.stay_silent_next("load_recipe")),
        headers={**OVER_TAILNET, **_key("contract-once-silent")},
        json={"recipe_id": "r-1", "ready": READY_BODY, "one_time": {"dose_g": 12, "ratio": 15}},
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("machine_no_reply"),
    ),
    Case(
        "brew a changed recipe when the driver breaks",
        "post",
        PHONE_BREWS,
        502,
        before=_then(_break_the_driver_once),
        headers={**OVER_TAILNET, **_key("contract-once-driver")},
        json={"recipe_id": "r-1", "ready": READY_BODY, "one_time": {"dose_g": 12, "ratio": 15}},
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("driver_error"),
    ),
    # Rate a cup in one tap after it brews (#55): for the brew's own profile.
    Case(
        "rate a finished brew's cup from the Pi",
        "put",
        RATE,
        200,
        before=_a_brew("hakim"),
        json={"score": 4},
        check=_rated("hakim", 4),
    ),
    Case(
        "rate a cup that isn't in history",
        "put",
        RATE,
        404,
        {"brew_id": "999999"},
        json={"score": 4},
        check=_error("brew_not_found"),
    ),
    Case(
        "rate a brew that is still running",
        "put",
        RATE,
        409,
        before=_a_brew("hakim", ended=False),
        json={"score": 4},
        check=_error("brew_not_rateable"),
    ),
    Case(
        "rate the guest's cup",
        "put",
        RATE,
        409,
        before=_a_brew("guest"),
        json={"score": 4},
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "rate a cup 6 out of 5",
        "put",
        RATE,
        422,
        before=_a_brew("hakim"),
        json={"score": 6},
        check=_error("invalid_request"),
    ),
    Case(
        "rate a cup from MCP naming no AI",
        "put",
        RATE,
        422,
        before=_a_brew("hakim"),
        json={"score": 4},
        source={"Finjan-Surface": "mcp"},
        check=_error("invalid_activity_source"),
    ),
    Case(
        "rate this phone's own cup",
        "put",
        PHONE_RATE,
        200,
        before=_a_brew("hakim"),
        headers=OVER_TAILNET,
        json={"score": 5},
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_rated("hakim", 5),
    ),
    Case(
        "rate the brother's cup from Hakim's phone",
        "put",
        PHONE_RATE,
        403,
        before=_a_brew("brother"),
        headers=OVER_TAILNET,
        json={"score": 5},
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("not_your_brew"),
    ),
    Case(
        "rate a cup from a phone with no sign-in",
        "put",
        PHONE_RATE,
        401,
        before=_a_brew("hakim"),
        headers=OVER_TAILNET,
        json={"score": 5},
        source=FROM_IPHONE,
        check=_error("phone_not_signed_in"),
    ),
    Case(
        "rate a cup from a phone that isn't in history",
        "put",
        PHONE_RATE,
        404,
        {"brew_id": "999999"},
        headers=OVER_TAILNET,
        json={"score": 5},
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("brew_not_found"),
    ),
    Case(
        "rate a cup from a phone that never started",
        "put",
        PHONE_RATE,
        409,
        before=_a_brew("hakim", started=False),
        headers=OVER_TAILNET,
        json={"score": 5},
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("brew_not_rateable"),
    ),
    Case(
        "rate a cup from a phone with no score",
        "put",
        PHONE_RATE,
        422,
        before=_a_brew("hakim"),
        headers=OVER_TAILNET,
        json={},
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("invalid_request"),
    ),
    Case(
        "score how a cup tasted from the Pi",
        "put",
        TASTE,
        200,
        before=_a_brew("hakim"),
        json=SWEET,
        check=_tasted,
    ),
    Case(
        "score a cup's taste over the tailnet on the Pi's route",
        "put",
        TASTE,
        403,
        before=_a_brew("hakim"),
        json=SWEET,
        headers=OVER_TAILNET,
        check=_error("pi_only"),
    ),
    Case(
        "score the taste of a cup not in history",
        "put",
        TASTE,
        404,
        {"brew_id": "999999"},
        json=SWEET,
        check=_error("brew_not_found"),
    ),
    Case(
        "score the taste of a running brew",
        "put",
        TASTE,
        409,
        before=_a_brew("hakim", ended=False),
        json=SWEET,
        check=_error("brew_not_rateable"),
    ),
    Case(
        "score the taste of the guest's cup",
        "put",
        TASTE,
        409,
        before=_a_brew("guest"),
        json=SWEET,
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "score a taste 6 out of 5",
        "put",
        TASTE,
        422,
        before=_a_brew("hakim"),
        json={**SWEET, "body": 6},
        check=_error("invalid_request"),
    ),
    Case(
        "score a taste from MCP naming no AI",
        "put",
        TASTE,
        422,
        before=_a_brew("hakim"),
        json=SWEET,
        source={"Finjan-Surface": "mcp"},
        check=_error("invalid_activity_source"),
    ),
    Case(
        "score how this phone's cup tasted",
        "put",
        PHONE_TASTE,
        200,
        before=_a_brew("hakim"),
        json=SWEET,
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_tasted,
    ),
    Case(
        "score the brother's cup's taste from Hakim's phone",
        "put",
        PHONE_TASTE,
        403,
        before=_a_brew("brother"),
        json=SWEET,
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("not_your_brew"),
    ),
    Case(
        "score a cup's taste with no sign-in",
        "put",
        PHONE_TASTE,
        401,
        before=_a_brew("hakim"),
        json=SWEET,
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        check=_error("phone_not_signed_in"),
    ),
    Case(
        "score the taste of no such cup from a phone",
        "put",
        PHONE_TASTE,
        404,
        {"brew_id": "999999"},
        json=SWEET,
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("brew_not_found"),
    ),
    Case(
        "score the taste of a cup that never started",
        "put",
        PHONE_TASTE,
        409,
        before=_a_brew("hakim", started=False),
        json=SWEET,
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("brew_not_rateable"),
    ),
    Case(
        "score only some of a taste, naming the others",
        "put",
        PHONE_TASTE,
        422,
        before=_a_brew("hakim"),
        json={"body": 3},
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("invalid_request"),
    ),
    Case(
        "a person's last cups on the Pi",
        "get",
        CUPS,
        200,
        HAKIM,
        before=_a_brew("hakim"),
        check=_has_cups,
    ),
    Case(
        "a person's last cups over the tailnet",
        "get",
        CUPS,
        403,
        HAKIM,
        headers=OVER_TAILNET,
        check=_error("pi_only"),
    ),
    Case(
        "the last cups of nobody",
        "get",
        CUPS,
        404,
        NOBODY,
        check=_error("profile_not_found"),
    ),
    Case(
        "the guest's last cups",
        "get",
        CUPS,
        409,
        GUEST,
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "the last cups of too long a name",
        "get",
        CUPS,
        422,
        TOO_LONG,
        check=_error("invalid_request"),
    ),
    Case(
        "this phone's last cups",
        "get",
        PHONE_CUPS,
        200,
        before=_a_brew("hakim"),
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_has_cups,
    ),
    Case(
        "last cups on a phone with no sign-in",
        "get",
        PHONE_CUPS,
        401,
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        check=_error("phone_not_signed_in"),
    ),
    Case(
        "this phone's last cups on the home network",
        "get",
        PHONE_CUPS,
        403,
        headers=HOME_NETWORK,
        check=_error("not_over_tailscale"),
    ),
    Case(
        "this phone's last cups with too long a sign-in",
        "get",
        PHONE_CUPS,
        422,
        headers={**OVER_TAILNET, "Cookie": "finjan_phone=" + "x" * 5000},
        check=_error("invalid_request"),
    ),
    Case(
        "a cup's graph on the Pi",
        "get",
        GRAPH,
        200,
        HAKIM,
        before=_a_graph("hakim"),
        check=_has_graph,
    ),
    Case(
        "a cup's graph over the tailnet",
        "get",
        GRAPH,
        403,
        HAKIM,
        before=_a_graph("hakim"),
        headers=OVER_TAILNET,
        check=_error("pi_only"),
    ),
    Case(
        "the graph of a cup with no readings",
        "get",
        GRAPH,
        404,
        HAKIM,
        before=_a_brew("hakim"),
        check=_error("brew_not_found"),
    ),
    Case(
        "a cup's graph for the guest",
        "get",
        GRAPH,
        409,
        GUEST,
        before=_a_graph("hakim"),
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "the graph of a brew id below 1",
        "get",
        GRAPH,
        422,
        {**HAKIM, "brew_id": "0"},
        check=_error("invalid_request"),
    ),
    Case(
        "this phone's cup's graph",
        "get",
        PHONE_GRAPH,
        200,
        before=_a_graph("hakim"),
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_has_graph,
    ),
    Case(
        "another person's graph from this phone",
        "get",
        PHONE_GRAPH,
        404,
        before=_a_graph("brother"),
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("brew_not_found"),
    ),
    Case(
        "a graph on a phone with no sign-in",
        "get",
        PHONE_GRAPH,
        401,
        before=_a_graph("hakim"),
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        check=_error("phone_not_signed_in"),
    ),
    Case(
        "a phone's graph on the home network",
        "get",
        PHONE_GRAPH,
        403,
        before=_a_graph("hakim"),
        headers=HOME_NETWORK,
        check=_error("not_over_tailscale"),
    ),
    Case(
        "a phone's graph of a brew id below 1",
        "get",
        PHONE_GRAPH,
        422,
        {"brew_id": "0"},
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("invalid_request"),
    ),
    Case(
        "make a computer code with no sign-in",
        "post",
        COMPUTER_CODE,
        401,
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        check=_error("phone_not_signed_in"),
    ),
    Case(
        "make a computer code on the home network",
        "post",
        COMPUTER_CODE,
        403,
        headers=HOME_NETWORK,
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("not_over_tailscale"),
    ),
    Case(
        "list the computers with no sign-in",
        "get",
        COMPUTERS,
        401,
        headers=OVER_TAILNET,
        check=_error("phone_not_signed_in"),
    ),
    Case(
        "list the computers on the home network",
        "get",
        COMPUTERS,
        403,
        headers=HOME_NETWORK,
        phone_cookie=True,
        check=_error("not_over_tailscale"),
    ),
    Case(
        "remove a computer with no sign-in",
        "delete",
        A_COMPUTER,
        401,
        {"computer_id": "999"},
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        check=_error("phone_not_signed_in"),
    ),
    Case(
        "remove a computer on the home network",
        "delete",
        A_COMPUTER,
        403,
        {"computer_id": "999"},
        headers=HOME_NETWORK,
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("not_over_tailscale"),
    ),
    Case(
        "make a computer code",
        "post",
        COMPUTER_CODE,
        200,
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_a_code_for("hakim"),
    ),
    Case(
        "make a computer code from MCP with no AI",
        "post",
        COMPUTER_CODE,
        422,
        headers=OVER_TAILNET,
        source={"Finjan-Surface": "mcp"},
        phone_cookie=True,
        check=_error("invalid_activity_source"),
    ),
    Case(
        "list the computers",
        "get",
        COMPUTERS,
        200,
        before=_connect_a_computer,
        headers=OVER_TAILNET,
        phone_cookie=True,
        check=_one_computer,
    ),
    Case(
        "remove a computer",
        "delete",
        A_COMPUTER,
        200,
        before=_the_computer,
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_phone_for("hakim"),
    ),
    Case(
        "remove a computer that is a phone",
        "delete",
        A_COMPUTER,
        404,
        before=_a_phone_as_a_computer,
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("phone_not_found"),
    ),
    Case(
        "remove computer 0",
        "delete",
        A_COMPUTER,
        422,
        {"computer_id": "0"},
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("invalid_request"),
    ),
    Case(
        "list the computers with a too-long cookie",
        "get",
        COMPUTERS,
        422,
        headers={**OVER_TAILNET, "Cookie": "finjan_phone=" + "x" * 200},
        check=_error("invalid_request"),
    ),
    Case("list the phones on the Pi", "get", PHONES, 200, before=_fresh, check=_hakims_two_phones),
    Case(
        "list the phones from a phone",
        "get",
        PHONES,
        403,
        headers=OVER_TAILNET,
        check=_error("pi_only"),
    ),
    Case(
        "sign out a phone from a phone",
        "delete",
        A_PHONE,
        403,
        headers=OVER_TAILNET,
        before=_the_signed_in_phone,
        check=_error("pi_only"),
    ),
    Case(
        "sign out an unknown phone",
        "delete",
        A_PHONE,
        404,
        {"phone_id": "999"},
        check=_error("phone_not_found"),
    ),
    Case(
        "sign out phone 0",
        "delete",
        A_PHONE,
        422,
        {"phone_id": "0"},
        check=_error("invalid_request"),
    ),
    Case(
        "sign this phone out without Tailscale",
        "delete",
        THIS_PHONE,
        403,
        headers=HOME_NETWORK,
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("not_over_tailscale"),
    ),
    Case(
        "sign this phone out from MCP with no AI",
        "delete",
        THIS_PHONE,
        422,
        headers=OVER_TAILNET,
        source={"Finjan-Surface": "mcp"},
        phone_cookie=True,
        check=_error("invalid_activity_source"),
    ),
    Case(
        "sign this phone out",
        "delete",
        THIS_PHONE,
        200,
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_phone_for("hakim"),
    ),
    Case(
        "sign this phone out again",
        "delete",
        THIS_PHONE,
        401,
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        phone_cookie=True,
        check=_error("phone_not_signed_in"),
    ),
    Case(
        "sign the brother's phone out from the Pi",
        "delete",
        A_PHONE,
        200,
        before=_a_brothers_phone,
        check=_phone_for("brother"),
    ),
    # The Pi's name tap (#32): a brew and a cancel for the person who tapped.
    Case(
        "brew for Hakim after his name tap on the Pi",
        "post",
        PROFILE_BREWS,
        202,
        HAKIM,
        before=_slow,
        headers=_key("contract-pi-first"),
        json=R1,
        check=_started,
        remember="pi_first",
    ),
    Case(
        "brew for Hakim again while his first runs",
        "post",
        PROFILE_BREWS,
        202,
        HAKIM,
        headers=_key("contract-pi-second"),
        json=R1,
        check=_waiting,
        remember="pi_second",
    ),
    Case(
        "cancel Hakim's waiting request as the brother",
        "delete",
        PROFILE_REQUEST,
        403,
        BROTHER,
        before=_ids(request_id="pi_second"),
        check=_error("not_your_brew_request"),
    ),
    Case(
        "cancel Hakim's waiting request after his name tap",
        "delete",
        PROFILE_REQUEST,
        200,
        HAKIM,
        before=_ids(request_id="pi_second"),
        check=_cancelled,
    ),
    Case(
        "cancel Hakim's running request after his name tap",
        "delete",
        PROFILE_REQUEST,
        409,
        HAKIM,
        before=_ids(request_id="pi_first"),
        check=_error("brew_request_not_waiting"),
    ),
    Case(
        "cancel an unknown request after a name tap",
        "delete",
        PROFILE_REQUEST,
        404,
        {"profile_id": "hakim", "request_id": "999999"},
        check=_error("brew_request_not_found"),
    ),
    Case(
        "cancel request 0 after a name tap",
        "delete",
        PROFILE_REQUEST,
        422,
        {"profile_id": "hakim", "request_id": "0"},
        check=_error("invalid_request"),
    ),
    Case(
        "cancel for a named profile from a phone",
        "delete",
        PROFILE_REQUEST,
        403,
        {"profile_id": "hakim", "request_id": "1"},
        headers=OVER_TAILNET,
        check=_error("pi_only"),
    ),
    Case(
        "brew for a named profile from a phone",
        "post",
        PROFILE_BREWS,
        403,
        HAKIM,
        before=_fresh,
        headers={**OVER_TAILNET, **_key("contract-pi-phone")},
        json=R1,
        check=_error("pi_only"),
    ),
    Case(
        "brew for a named profile through MCP",
        "post",
        PROFILE_BREWS,
        403,
        HAKIM,
        headers=_key("contract-pi-mcp"),
        source={"Finjan-Surface": "mcp", "Finjan-AI": "claude"},
        json=R1,
        check=_error("pi_only"),
    ),
    Case(
        "brew for an unknown profile",
        "post",
        PROFILE_BREWS,
        404,
        NOBODY,
        headers=_key("contract-pi-nobody"),
        json=R1,
        check=_error("profile_not_found"),
    ),
    Case(
        "brew after a name tap with no ready check",
        "post",
        PROFILE_BREWS,
        409,
        HAKIM,
        before=_fresh,
        headers=_key("contract-pi-unchecked"),
        json=USUAL_R1,
        check=_error("not_ready"),
    ),
    Case(
        "brew after a name tap with no key",
        "post",
        PROFILE_BREWS,
        422,
        HAKIM,
        json=R1,
        check=_error("invalid_request"),
    ),
    Case(
        "brew after a name tap with the machine off",
        "post",
        PROFILE_BREWS,
        503,
        HAKIM,
        before=_then(lambda r: r.seeded.studio.switch_off()),
        headers=_key("contract-pi-off"),
        json=R1,
        check=_error("machine_unavailable"),
    ),
    Case(
        "brew after a name tap with a silent machine",
        "post",
        PROFILE_BREWS,
        504,
        HAKIM,
        before=_then(lambda r: r.seeded.studio.stay_silent_next("load_recipe")),
        headers=_key("contract-pi-silent"),
        json=R1,
        check=_error("machine_no_reply"),
    ),
    Case(
        "brew after a name tap with a broken driver",
        "post",
        PROFILE_BREWS,
        502,
        HAKIM,
        before=_then(_break_the_driver_once),
        headers=_key("contract-pi-driver"),
        json=R1,
        check=_error("driver_error"),
    ),
]


# --- Stop the running brew (#36) ----------------------------------------------

STOP_FOR_PROFILE = f"{API_PREFIX}/profiles/{{profile_id}}/brews/{{brew_id}}/stop"
STOP_FROM_PHONE = f"{API_PREFIX}/phone/brews/{{brew_id}}/stop"


def _running(
    profile_id: str = "hakim", *steps: Callable[[RunningHub], None]
) -> Callable[[RunningHub], dict[str, str]]:
    """Hakim's brew runs, slowly, from a name tap on the Pi. Then ``steps`` run.

    The path names ``profile_id``, the person asking to stop it.
    """

    def before(running: RunningHub) -> dict[str, str]:
        _slow(running)
        url = f"{running.url}{API_PREFIX}/profiles/hakim/brews"
        headers = {**FROM_PI, "Idempotency-Key": f"stop-{uuid.uuid4()}"}
        started = httpx.post(url, json=R1, headers=headers, timeout=10)
        assert started.status_code == 202, started.text
        assert started.json()["brew"]["status"] == "started", started.text
        for step in steps:
            step(running)
        return {"brew_id": str(started.json()["brew"]["id"]), "profile_id": profile_id}

    return before


def _break_the_stop_once(running: RunningHub) -> None:
    driver = running.seeded.driver
    real = driver.stop

    async def broken() -> None:
        driver.stop = real  # type: ignore[method-assign]
        raise DriverError("A made-up driver problem.")

    driver.stop = broken  # type: ignore[method-assign]


def _phone_secret_for(profile: str) -> Callable[[RunningHub], None]:
    """Sign a phone in to ``profile`` through core, for its secret, kept as ``<profile>_phone``."""

    def step(running: RunningHub) -> None:
        hub = running.seeded.hub
        made = hub.make_phone_code(profile, source=PI_SOURCE)
        SEEN[f"{profile}_phone"] = hub.sign_in_phone(made.code, source=IPHONE_SOURCE).secret

    return step


def _a_finished_brew_on_hakims_phone(running: RunningHub) -> dict[str, str]:
    _phone_secret_for("hakim")(running)
    return _a_finished_brew(running)


def _stopping(body: dict[str, Any]) -> None:
    # The stop was sent; the machine's report of it ends the brew.
    assert (body["profile"], body["recipe_id"]) == ("hakim", "r-1")
    assert body["status"] in ("started", "stopped")
    assert body["stop_reason"] == "person"


def _a_finished_brew(running: RunningHub) -> dict[str, str]:
    _fresh(running)
    newest = httpx.get(f"{running.url}{API_PREFIX}/brews?limit=1", timeout=10).json()
    return {"brew_id": str(newest["brews"][0]["id"]), "profile_id": "hakim"}


STOP_CASES = [
    Case(
        "stop your own running brew on the Pi",
        "post",
        STOP_FOR_PROFILE,
        202,
        before=_running(),
        check=_stopping,
    ),
    Case(
        "stop someone else's brew on the Pi",
        "post",
        STOP_FOR_PROFILE,
        202,
        before=_running("brother"),
        check=_stopping,
    ),
    Case(
        "stop a brew on the Pi for an unknown profile",
        "post",
        STOP_FOR_PROFILE,
        404,
        before=_running("cousin"),
        check=_error("profile_not_found"),
    ),
    Case(
        "stop a brew that has ended, on the Pi",
        "post",
        STOP_FOR_PROFILE,
        409,
        before=_a_finished_brew,
        check=_error("brew_not_running"),
    ),
    Case(
        "stop a brew on the Pi with a bad brew id",
        "post",
        STOP_FOR_PROFILE,
        422,
        {"profile_id": "hakim", "brew_id": "0"},
        check=_error("invalid_request"),
    ),
    Case(
        "stop a brew on the Pi when the machine doesn't take the stop",
        "post",
        STOP_FOR_PROFILE,
        502,
        before=_running("hakim", _break_the_stop_once),
        check=_error("brew_not_stopped"),
    ),
    Case(
        "stop a named person's brew from a phone",
        "post",
        STOP_FOR_PROFILE,
        403,
        before=_running(),
        headers=OVER_TAILNET,
        check=_error("pi_only"),
    ),
    Case(
        "stop this phone's person's running brew",
        "post",
        STOP_FROM_PHONE,
        202,
        before=_running("hakim", _phone_secret_for("hakim")),
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        phone_cookie=True,
        phone_secret="hakim_phone",
        check=_stopping,
    ),
    Case(
        "stop a brew from a phone that isn't signed in",
        "post",
        STOP_FROM_PHONE,
        401,
        before=_running(),
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        check=_error("phone_not_signed_in"),
    ),
    Case(
        "stop someone else's brew from a phone",
        "post",
        STOP_FROM_PHONE,
        403,
        before=_running("hakim", _phone_secret_for("brother")),
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        phone_cookie=True,
        phone_secret="brother_phone",
        check=_error("not_your_brew_to_stop"),
    ),
    Case(
        "stop a brew that has ended, from a phone",
        "post",
        STOP_FROM_PHONE,
        409,
        before=_a_finished_brew_on_hakims_phone,
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        phone_cookie=True,
        phone_secret="hakim_phone",
        check=_error("brew_not_running"),
    ),
    Case(
        "stop a brew from a phone with a bad brew id",
        "post",
        STOP_FROM_PHONE,
        422,
        {"brew_id": "0"},
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        phone_cookie=True,
        phone_secret="hakim_phone",
        check=_error("invalid_request"),
    ),
    Case(
        "stop a brew from a phone when the machine doesn't take the stop",
        "post",
        STOP_FROM_PHONE,
        502,
        before=_running("hakim", _phone_secret_for("hakim"), _break_the_stop_once),
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        phone_cookie=True,
        phone_secret="hakim_phone",
        check=_error("brew_not_stopped"),
    ),
]
CASES += STOP_CASES

# --- Cancel a waiting brew from a phone (#256) --------------------------------

PHONE_REQUEST = f"{API_PREFIX}/phone/queue/{{request_id}}"


def _second_waits(running: RunningHub) -> dict[str, str]:
    """Hakim's second request waits behind his running brew; both phones are signed in."""
    _running("hakim", _phone_secret_for("hakim"), _phone_secret_for("brother"))(running)
    url = f"{running.url}{API_PREFIX}/profiles/hakim/brews"
    headers = {**FROM_PI, "Idempotency-Key": f"cancel-{uuid.uuid4()}"}
    SEEN["phone_second"] = httpx.post(url, json=R1, headers=headers, timeout=10).json()
    SEEN["phone_first"] = httpx.get(f"{running.url}{API_PREFIX}/queue", timeout=10).json()[
        "running"
    ]
    return {"request_id": str(SEEN["phone_second"]["request_id"])}


CASES += [
    Case(
        "cancel Hakim's waiting request from the brother's phone",
        "delete",
        PHONE_REQUEST,
        403,
        before=_second_waits,
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        phone_cookie=True,
        phone_secret="brother_phone",
        check=_error("not_your_brew_request"),
    ),
    Case(
        "cancel a request from a phone that isn't signed in",
        "delete",
        PHONE_REQUEST,
        401,
        before=_ids(request_id="phone_second"),
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        check=_error("phone_not_signed_in"),
    ),
    Case(
        "cancel Hakim's waiting request from his phone",
        "delete",
        PHONE_REQUEST,
        200,
        before=_ids(request_id="phone_second"),
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        phone_cookie=True,
        phone_secret="hakim_phone",
        check=_cancelled,
    ),
    Case(
        "cancel Hakim's running request from his phone",
        "delete",
        PHONE_REQUEST,
        409,
        before=_ids(request_id="phone_first"),
        headers=OVER_TAILNET,
        source=FROM_IPHONE,
        phone_cookie=True,
        phone_secret="hakim_phone",
        check=_error("brew_request_not_waiting"),
    ),
    *(
        Case(
            f"cancel request {request_id} from a phone",
            "delete",
            PHONE_REQUEST,
            status,
            {"request_id": request_id},
            headers=OVER_TAILNET,
            source=FROM_IPHONE,
            phone_cookie=True,
            phone_secret="hakim_phone",
            check=_error(code),
        )
        for request_id, status, code in (
            ("999999", 404, "brew_request_not_found"),
            ("0", 422, "invalid_request"),
        )
    ),
]

# --- Recipes made in Finjan (#42) ---------------------------------------------

MADE = f"{API_PREFIX}/profiles/{{profile_id}}/made-recipes"
A_MADE = f"{API_PREFIX}/profiles/{{profile_id}}/made-recipes/{{recipe_id}}"
NEW_RECIPE: dict[str, Any] = {
    "name": "Morning omni",
    "dripper": "omni",
    "dose_g": 15,
    "ratio": 16,
    "grind": 60,
    "grinder_speed_rpm": 100,
    "pours": [
        {
            "water_ml": 40,
            "temperature": 93,
            "pattern": "spiral",
            "flow_ml_s": 3.0,
            "pause_s": 30,
            "agitate_after": True,
        },
        {"water_ml": 200, "temperature": "boiling point", "pattern": "ring", "flow_ml_s": 3.5},
    ],
    "bypass": {"water_ml": 20, "temperature": "room temperature"},
}


def _no_made_recipes(body: dict[str, Any]) -> None:
    assert body == {"recipes": []}


def _made_recipe(body: dict[str, Any]) -> None:
    assert body["profile"] == "hakim"
    assert body["name"] == "Morning omni"
    assert body["settings"]["pours"][1]["temperature"] == "boiling point"
    assert body["settings"]["grind"] == 60


def _made_list(body: dict[str, Any]) -> None:
    assert [r["name"] for r in body["recipes"]] == ["Morning omni"]


def _changed(body: dict[str, Any]) -> None:
    assert body["name"] == "Morning omni, finer"
    assert body["settings"]["grind"] == 55


def _outside(*fields: str) -> Callable[[dict[str, Any]], None]:
    def check(body: dict[str, Any]) -> None:
        assert body["error"]["code"] == "recipe_outside_limits"
        assert [found["field"] for found in body["error"]["fields"]] == list(fields)

    return check


# --- Guest mode (#38) -----------------------------------------------------------

GUEST_MENU = f"{API_PREFIX}/guest/menu"
GUEST_MENU_ITEM = f"{API_PREFIX}/profiles/{{profile_id}}/guest-menu/{{recipe_id}}"


def _guest_menu(*ids: str) -> Callable[[dict[str, Any]], None]:
    def check(body: dict[str, Any]) -> None:
        assert [recipe["id"] for recipe in body["recipes"]] == list(ids)
        assert body["most"] == GUEST_MENU_SIZE

    return check


def _bad_field(field: str) -> Callable[[dict[str, Any]], None]:
    def check(body: dict[str, Any]) -> None:
        assert body["error"]["code"] == "invalid_request"
        assert field in [found["field"] for found in body["error"]["fields"]]

    return check


def _hakims_made(_running: RunningHub) -> dict[str, str]:
    return {"profile_id": "hakim", "recipe_id": str(SEEN["made"]["id"])}


def _brothers_view_of_hakims(_running: RunningHub) -> dict[str, str]:
    return {"profile_id": "brother", "recipe_id": str(SEEN["made"]["id"])}


MADE_CASES = [
    Case("list Hakim's made recipes before any", "get", MADE, 200, HAKIM, check=_no_made_recipes),
    Case(
        "make a recipe from the iPhone",
        "post",
        MADE,
        201,
        HAKIM,
        json=NEW_RECIPE,
        source=FROM_IPHONE,
        check=_made_recipe,
        remember="made",
    ),
    Case(
        "make a recipe outside the limits",
        "post",
        MADE,
        422,
        HAKIM,
        json={**NEW_RECIPE, "dose_g": 19, "pours": [{**NEW_RECIPE["pours"][0], "water_ml": 241}]},
        source=FROM_IPHONE,
        check=_outside("dose_g", "pours.0.water_ml"),
    ),
    Case(
        "make a recipe with no name",
        "post",
        MADE,
        422,
        HAKIM,
        json={**NEW_RECIPE, "name": ""},
        check=_bad_field("name"),
    ),
    Case(
        "make a recipe for the guest",
        "post",
        MADE,
        409,
        GUEST,
        json=NEW_RECIPE,
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "make a recipe for an unknown profile",
        "post",
        MADE,
        404,
        NOBODY,
        json=NEW_RECIPE,
        check=_error("profile_not_found"),
    ),
    Case("list Hakim's made recipes", "get", MADE, 200, HAKIM, check=_made_list),
    Case(
        "list the guest's made recipes",
        "get",
        MADE,
        409,
        GUEST,
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "list an unknown profile's made recipes",
        "get",
        MADE,
        404,
        NOBODY,
        check=_error("profile_not_found"),
    ),
    Case(
        "list made recipes with a too-long profile id",
        "get",
        MADE,
        422,
        TOO_LONG,
        check=_error("invalid_request"),
    ),
    Case("read Hakim's made recipe", "get", A_MADE, 200, before=_hakims_made, check=_made_recipe),
    Case(
        "read Hakim's made recipe as the brother",
        "get",
        A_MADE,
        404,
        before=_brothers_view_of_hakims,
        check=_error("recipe_not_found"),
    ),
    Case(
        "read a made recipe for the guest",
        "get",
        A_MADE,
        409,
        {**GUEST, "recipe_id": "1"},
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "read made recipe 0",
        "get",
        A_MADE,
        422,
        {**HAKIM, "recipe_id": "0"},
        check=_error("invalid_request"),
    ),
    Case(
        "change Hakim's made recipe",
        "put",
        A_MADE,
        200,
        before=_hakims_made,
        json={**NEW_RECIPE, "name": "Morning omni, finer", "grind": 55},
        source=FROM_IPHONE,
        check=_changed,
    ),
    Case(
        "change a made recipe to one outside the limits",
        "put",
        A_MADE,
        422,
        before=_hakims_made,
        json={**NEW_RECIPE, "grind": 81},
        source=FROM_IPHONE,
        check=_outside("grind"),
    ),
    Case(
        "change Hakim's made recipe as the brother",
        "put",
        A_MADE,
        404,
        before=_brothers_view_of_hakims,
        json=NEW_RECIPE,
        check=_error("recipe_not_found"),
    ),
    Case(
        "change a made recipe for the guest",
        "put",
        A_MADE,
        409,
        {**GUEST, "recipe_id": "1"},
        json=NEW_RECIPE,
        check=_error("profile_keeps_nothing"),
    ),
]

CASES += MADE_CASES


# --- Bean bags (#51) ------------------------------------------------------------

BEANS = f"{API_PREFIX}/beans"
BAGS = f"{API_PREFIX}/beans/bags"
A_BAG = f"{API_PREFIX}/beans/bags/{{bag_id}}"
IN_USE = f"{API_PREFIX}/beans/in-use"
DECAF_BAG = f"{API_PREFIX}/beans/bags/{{bag_id}}/decaf"
ROAST = f"{API_PREFIX}/beans/bags/{{bag_id}}/roast"
SCREENSAVER = f"{API_PREFIX}/screensaver"
COFFEE = f"{API_PREFIX}/beans/bags/{{bag_id}}/coffee"
FIRST_RECIPE = f"{API_PREFIX}/profiles/{{profile_id}}/first-recipe/{{bag_id}}"
CUT_OFF = f"{API_PREFIX}/profiles/{{profile_id}}/caffeine-cut-off"
DECAF = f"{API_PREFIX}/profiles/{{profile_id}}/decaf"
RESTING = f"{API_PREFIX}/beans/bags/{{bag_id}}/resting"
LOW_LEVEL = f"{API_PREFIX}/beans/low-level"
NEW_BAG: dict[str, Any] = {
    "name": "Ethiopia Guji",
    "origin": "Guji, Ethiopia",
    "roast_date": "2026-12-20",
    "weight_g": 250,
    "price": 65.5,
    "profile_id": "brother",
}


def _no_beans(body: dict[str, Any]) -> None:
    assert body == {
        "bags": [],
        "in_use_bag_id": None,
        "offered_bag_id": None,
        "grams_left": None,
        "low": False,
        "low_below_g": 50.0,
    }


def _new_bag(body: dict[str, Any]) -> None:
    assert body["name"] == "Ethiopia Guji"
    assert (body["weight_g"], body["grams_left"]) == (250.0, 250.0)
    assert body["roast_date"] == "2026-12-20"
    assert body["added_by"] == "brother"
    assert (body["in_use"], body["low"], body["brews"]) == (True, False, 0)


def _bean_field(field: str) -> Callable[[dict[str, Any]], None]:
    def check(body: dict[str, Any]) -> None:
        assert body["error"]["code"] == "bean_bag_invalid"
        assert [found["field"] for found in body["error"]["fields"]] == [field]

    return check


def _the_bag(_running: RunningHub) -> dict[str, str]:
    return {"bag_id": str(SEEN["bag"]["id"])}


def _choose_the_bag() -> dict[str, Any]:
    return {"bag_id": SEEN["bag"]["id"]}


def _stock_with_bag(body: dict[str, Any]) -> None:
    assert body["in_use_bag_id"] == SEEN["bag"]["id"]
    assert body["grams_left"] == 250.0
    assert [bag["name"] for bag in body["bags"]] == ["Ethiopia Guji"]


def _low_now(body: dict[str, Any]) -> None:
    assert (body["low_below_g"], body["low"]) == (300.0, True)
    assert body["bags"][0]["low"] is True


def _rested(body: dict[str, Any]) -> None:
    assert (body["rest_from_days"], body["rest_to_days"]) == (7, 30)
    assert (body["ready_from"], body["ready_until"]) == ("2026-12-27", "2027-01-19")
    assert body["status"] in {"resting", "ready", "past"}


def _is_washed_geisha(body: dict[str, Any]) -> None:
    assert (body["variety"], body["process"]) == ("Geisha", "Washed")


def _idle_beans(body: dict[str, Any]) -> None:
    assert body["beans"] == {"grams": 250.0, "low": True}


BEAN_CASES = [
    Case("read the bean stock before any bag", "get", BEANS, 200, check=_no_beans),
    Case(
        "add a bag of beans from the iPhone",
        "post",
        BAGS,
        201,
        json=NEW_BAG,
        source=FROM_IPHONE,
        check=_new_bag,
        remember="bag",
    ),
    Case(
        "add a bag of 0 g",
        "post",
        BAGS,
        422,
        json={**NEW_BAG, "weight_g": 0},
        check=_bean_field("weight_g"),
    ),
    Case(
        "add a bag with no name",
        "post",
        BAGS,
        422,
        json={"weight_g": 250},
        check=_bad_field("name"),
    ),
    Case(
        "add a bag for an unknown profile",
        "post",
        BAGS,
        404,
        json={**NEW_BAG, "profile_id": "cousin"},
        check=_error("profile_not_found"),
    ),
    Case("read the bag", "get", A_BAG, 200, before=_the_bag, check=_new_bag),
    Case(
        "read bag 999",
        "get",
        A_BAG,
        404,
        {"bag_id": "999"},
        check=_error("bean_bag_not_found"),
    ),
    Case("read bag 0", "get", A_BAG, 422, {"bag_id": "0"}, check=_error("invalid_request")),
    Case(
        "set the bag's resting days",
        "put",
        RESTING,
        200,
        before=_the_bag,
        json={"rest_from_days": 7, "rest_to_days": 30},
        source=FROM_IPHONE,
        check=_rested,
    ),
    Case(
        "set only one end of the resting days",
        "put",
        RESTING,
        422,
        before=_the_bag,
        json={"rest_from_days": 7, "rest_to_days": None},
        check=_bean_field("rest_to_days"),
    ),
    Case(
        "set the resting days of bag 999",
        "put",
        RESTING,
        404,
        {"bag_id": "999"},
        json={"rest_from_days": 7, "rest_to_days": 30},
        check=_error("bean_bag_not_found"),
    ),
    # Decaf after the caffeine cut-off (#78).
    Case(
        "ask for decaf advice with no cut-off",
        "get",
        DECAF,
        200,
        {"profile_id": "hakim"},
        query={"recipe_id": "r-1"},
        check=_no_decaf_advice,
    ),
    Case(
        "ask for decaf advice on a recipe that is not there",
        "get",
        DECAF,
        404,
        {"profile_id": "hakim"},
        query={"recipe_id": "nope"},
        check=_error("recipe_not_found"),
    ),
    Case(
        "ask for decaf advice for the guest",
        "get",
        DECAF,
        409,
        {"profile_id": "guest"},
        query={"recipe_id": "r-1"},
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "ask for decaf advice on no recipe",
        "get",
        DECAF,
        422,
        {"profile_id": "hakim"},
        check=_error("invalid_request"),
    ),
    Case(
        "set a caffeine cut-off",
        "put",
        CUT_OFF,
        200,
        {"profile_id": "brother"},
        json={"hour": 15},
        check=_cut_off_at_15,
    ),
    Case(
        "set a cut-off for nobody",
        "put",
        CUT_OFF,
        404,
        {"profile_id": "cousin"},
        json={"hour": 15},
        check=_error("profile_not_found"),
    ),
    Case(
        "set a cut-off for the guest",
        "put",
        CUT_OFF,
        409,
        {"profile_id": "guest"},
        json={"hour": 15},
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "set a cut-off at 24",
        "put",
        CUT_OFF,
        422,
        {"profile_id": "hakim"},
        json={"hour": 24},
        check=_error("invalid_request"),
    ),
    Case(
        "mark a bag as decaf",
        "put",
        DECAF_BAG,
        200,
        before=_the_bag,
        json={"decaf": True},
        source=FROM_IPHONE,
        check=_is_decaf,
    ),
    Case(
        "mark bag 999 as decaf",
        "put",
        DECAF_BAG,
        404,
        {"bag_id": "999"},
        json={"decaf": True},
        check=_error("bean_bag_not_found"),
    ),
    Case(
        "mark a bag as decaf without saying so",
        "put",
        DECAF_BAG,
        422,
        {"bag_id": "1"},
        json={},
        check=_error("invalid_request"),
    ),
    # A starting recipe for a bag (#94).
    Case(
        "say a bag's roast",
        "put",
        ROAST,
        200,
        before=_the_bag,
        json={"roast": "dark"},
        source=FROM_IPHONE,
        check=_is_dark,
    ),
    Case(
        "say bag 999's roast",
        "put",
        ROAST,
        404,
        {"bag_id": "999"},
        json={"roast": "dark"},
        check=_error("bean_bag_not_found"),
    ),
    Case(
        "say a roast there isn't",
        "put",
        ROAST,
        422,
        {"bag_id": "1"},
        json={"roast": "burnt"},
        check=_error("invalid_request"),
    ),
    # A bag's variety and process, and the Pi's screensaver (decision 0084).
    Case(
        "say a bag's variety and process",
        "put",
        COFFEE,
        200,
        before=_the_bag,
        json={"variety": "Geisha", "process": "Washed"},
        source=FROM_IPHONE,
        check=_is_washed_geisha,
    ),
    Case(
        "say bag 999's variety",
        "put",
        COFFEE,
        404,
        {"bag_id": "999"},
        json={"variety": "Geisha", "process": None},
        check=_error("bean_bag_not_found"),
    ),
    Case(
        "say a variety that is too long",
        "put",
        COFFEE,
        422,
        before=_the_bag,
        json={"variety": "x" * 201, "process": None},
        check=_bean_field("variety"),
    ),
    Case(
        "choose what the screensaver shows",
        "put",
        SCREENSAVER,
        200,
        json={"mode": "bag", "profile_id": "brother"},
        source=FROM_IPHONE,
    ),
    Case(
        "choose the screensaver for an unknown profile",
        "put",
        SCREENSAVER,
        404,
        json={"mode": "bag", "profile_id": "cousin"},
        check=_error("profile_not_found"),
    ),
    Case(
        "choose a screensaver there isn't",
        "put",
        SCREENSAVER,
        422,
        json={"mode": "fish"},
        check=_error("invalid_request"),
    ),
    Case(
        "a starting recipe for a bag",
        "get",
        FIRST_RECIPE,
        200,
        {"profile_id": "hakim"},
        before=_the_bag,
        check=_a_first_recipe,
    ),
    Case(
        "a starting recipe for bag 999",
        "get",
        FIRST_RECIPE,
        404,
        {"profile_id": "hakim", "bag_id": "999"},
        check=_error("bean_bag_not_found"),
    ),
    Case(
        "a starting recipe for the guest",
        "get",
        FIRST_RECIPE,
        409,
        {"profile_id": "guest", "bag_id": "1"},
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "a starting recipe for no bag",
        "get",
        FIRST_RECIPE,
        422,
        {"profile_id": "hakim", "bag_id": "0"},
        check=_error("invalid_request"),
    ),
    Case("choose the bag in use", "put", IN_USE, 200, body=_choose_the_bag, check=_stock_with_bag),
    Case(
        "choose bag 999",
        "put",
        IN_USE,
        404,
        json={"bag_id": 999},
        check=_error("bean_bag_not_found"),
    ),
    Case(
        "choose a bag for an unknown profile",
        "put",
        IN_USE,
        404,
        body=lambda: {**_choose_the_bag(), "profile_id": "cousin"},
        check=_error("profile_not_found"),
    ),
    Case(
        "choose a bag with no id",
        "put",
        IN_USE,
        422,
        json={},
        check=_error("invalid_request"),
    ),
    Case(
        "raise the low level above the bag",
        "put",
        LOW_LEVEL,
        200,
        json={"grams": 300},
        source=FROM_IPHONE,
        check=_low_now,
    ),
    Case(
        "set a low level below 0 g",
        "put",
        LOW_LEVEL,
        422,
        json={"grams": -1},
        check=_bean_field("grams"),
    ),
    Case(
        "set the low level for an unknown profile",
        "put",
        LOW_LEVEL,
        404,
        json={"grams": 50, "profile_id": "cousin"},
        check=_error("profile_not_found"),
    ),
    Case("read the bean stock", "get", BEANS, 200, check=_low_now),
    Case("idle screen with the bag in use", "get", f"{API_PREFIX}/idle", 200, check=_idle_beans),
]

CASES += BEAN_CASES

# --- Insights (#56) -----------------------------------------------------------

INSIGHTS = f"{API_PREFIX}/profiles/{{profile_id}}/insights"


def _month(body: dict[str, Any]) -> None:
    assert body["period"] == "month"
    assert body["cups"] == sum(group["cups"] for group in body["by_recipe"]) >= 1
    assert body["cups"] == sum(group["cups"] for group in body["by_bean"])


def _last_week(body: dict[str, Any]) -> None:
    first, last = date.fromisoformat(body["first_day"]), date.fromisoformat(body["last_day"])
    assert (first.weekday(), (last - first).days) == (0, 6)


CASES += [
    Case(
        "Hakim's coffee over a month",
        "get",
        INSIGHTS,
        200,
        {"profile_id": "hakim"},
        query={"period": "month"},
        check=_month,
    ),
    Case(
        "Hakim's weekly report",
        "get",
        INSIGHTS,
        200,
        {"profile_id": "hakim"},
        query={"period": "last_week"},
        check=_last_week,
    ),
    Case(
        "the guest's coffee",
        "get",
        INSIGHTS,
        409,
        {"profile_id": "guest"},
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "an unknown profile's coffee",
        "get",
        INSIGHTS,
        404,
        {"profile_id": "cousin"},
        check=_error("profile_not_found"),
    ),
    Case(
        "coffee over a year",
        "get",
        INSIGHTS,
        422,
        {"profile_id": "hakim"},
        query={"period": "year"},
        check=_error("invalid_request"),
    ),
]

# --- Waters (#54) ---------------------------------------------------------------

WATERS = f"{API_PREFIX}/waters"
A_WATER = f"{API_PREFIX}/waters/{{water_id}}"
WATER_IN_USE = f"{API_PREFIX}/waters/in-use"


def _waters(names: list[str], in_use: int | None) -> Callable[[dict[str, Any]], None]:
    def check(body: dict[str, Any]) -> None:
        assert [water["name"] for water in body["waters"]] == names
        assert body["in_use_water_id"] == in_use

    return check


CASES += [
    Case("read the waters before any", "get", WATERS, 200, check=_waters([], None)),
    Case(
        "add a water",
        "post",
        WATERS,
        201,
        json={"name": "Filter jug", "profile_id": "brother"},
        source=FROM_IPHONE,
        check=_waters(["Filter jug"], 1),
    ),
    Case(
        "add the same water again",
        "post",
        WATERS,
        422,
        json={"name": "filter jug"},
        check=_error("water_invalid"),
    ),
    Case(
        "add a water for an unknown profile",
        "post",
        WATERS,
        404,
        json={"name": "Bottled", "profile_id": "cousin"},
        check=_error("profile_not_found"),
    ),
    Case(
        "rename the water",
        "put",
        A_WATER,
        200,
        {"water_id": "1"},
        json={"name": "Jug"},
        check=_waters(["Jug"], 1),
    ),
    Case(
        "rename the water to nothing",
        "put",
        A_WATER,
        422,
        {"water_id": "1"},
        json={"name": " "},
        check=_error("water_invalid"),
    ),
    Case(
        "rename water 999",
        "put",
        A_WATER,
        404,
        {"water_id": "999"},
        json={"name": "Jug"},
        check=_error("water_not_found"),
    ),
    Case(
        "use no water",
        "put",
        WATER_IN_USE,
        200,
        json={"water_id": None},
        check=_waters(["Jug"], None),
    ),
    Case(
        "use water 999",
        "put",
        WATER_IN_USE,
        404,
        json={"water_id": 999},
        check=_error("water_not_found"),
    ),
    Case(
        "use water 0",
        "put",
        WATER_IN_USE,
        422,
        json={"water_id": 0},
        check=_error("invalid_request"),
    ),
    Case(
        "remove the water",
        "delete",
        A_WATER,
        200,
        {"water_id": "1"},
        check=_waters([], None),
    ),
    Case(
        "remove it again",
        "delete",
        A_WATER,
        404,
        {"water_id": "1"},
        check=_error("water_not_found"),
    ),
    Case(
        "remove water 0",
        "delete",
        A_WATER,
        422,
        {"water_id": "0"},
        check=_error("invalid_request"),
    ),
]


# --- The water in the tank (#252) ----------------------------------------------

TANK = f"{API_PREFIX}/tank"


def _tank(body: dict[str, Any]) -> None:
    # Earlier cases ran the tank low, filled it and brewed, so only its shape is known.
    assert body["low"] is False
    assert body["cup_ml"] == 240
    assert body["cups"] is None or body["cups"] == max(1, body["left_ml"] // 240)


CASES += [
    Case("read the tank", "get", TANK, 200, check=_tank),
    Case(
        "read the tank for someone with no usual",
        "get",
        TANK,
        200,
        query={"profile_id": "brother"},
        check=_tank,
    ),
    Case(
        "read the tank for an unknown profile",
        "get",
        TANK,
        404,
        query={"profile_id": "cousin"},
        check=_error("profile_not_found"),
    ),
    Case(
        "read the tank for a name that is too long",
        "get",
        TANK,
        422,
        query={"profile_id": "x" * 33},
        check=_error("invalid_request"),
    ),
]


# --- Machine care (#58) --------------------------------------------------------

CARE = f"{API_PREFIX}/care"
CARE_DONE = f"{API_PREFIX}/care/{{task}}/done"
CARE_SNOOZE = f"{API_PREFIX}/care/{{task}}/snooze"
CARE_RULE = f"{API_PREFIX}/care/{{task}}/rule"


def _care(task: str, **expected: str | int | bool | None) -> Callable[[dict[str, Any]], None]:
    def check(body: dict[str, Any]) -> None:
        [found] = [one for one in body["tasks"] if one["task"] == task]
        assert {name: found[name] for name in expected} == expected

    return check


CASES += [
    Case("read the care tasks", "get", CARE, 200, check=_care("clean_tank", state="unknown")),
    Case(
        "enter when the tank was last cleaned",
        "put",
        CARE_DONE,
        200,
        {"task": "clean_tank"},
        json={"done_on": "2020-11-30", "profile_id": "brother"},
        source=FROM_IPHONE,
        check=_care("clean_tank", state="overdue", next_due="2021-02-28", reminds=True),
    ),
    Case(
        "snooze the tank",
        "put",
        CARE_SNOOZE,
        200,
        {"task": "clean_tank"},
        json={"days": 3},
        check=_care("clean_tank", state="overdue", reminds=False),
    ),
    Case(
        "clean the tank every month",
        "put",
        CARE_RULE,
        200,
        {"task": "clean_tank"},
        json={"interval": 1},
        check=_care("clean_tank", interval=1, next_due="2020-12-30"),
    ),
    Case(
        "mark the tank done now",
        "put",
        CARE_DONE,
        200,
        {"task": "clean_tank"},
        json={},
        check=_care("clean_tank", state="up_to_date", snoozed_until=None),
    ),
    Case(
        "snooze a task that isn't due",
        "put",
        CARE_SNOOZE,
        422,
        {"task": "clean_tank"},
        json={"days": 3},
        check=_error("care_invalid"),
    ),
    Case(
        "enter a done date in the future",
        "put",
        CARE_DONE,
        422,
        {"task": "clean_tank"},
        json={"done_on": "2999-01-01"},
        check=_error("care_invalid"),
    ),
    Case(
        "enter a date that doesn't exist",
        "put",
        CARE_DONE,
        422,
        {"task": "clean_tank"},
        json={"done_on": "2026-02-30"},
        check=_error("invalid_request"),
    ),
    Case(
        "give the tank a brew count",
        "put",
        CARE_RULE,
        422,
        {"task": "clean_tank"},
        json={"count": 5},
        check=_error("care_invalid"),
    ),
    *(
        Case(
            f"change care for an unknown profile: {what}",
            "put",
            path,
            404,
            {"task": "clean_tank"},
            json={**body, "profile_id": "cousin"},
            check=_error("profile_not_found"),
        )
        for what, path, body in (
            ("done", CARE_DONE, {}),
            ("snooze", CARE_SNOOZE, {"days": 3}),
            ("rule", CARE_RULE, {"interval": 2}),
        )
    ),
]


# --- Supplies (#169) -----------------------------------------------------------

SUPPLIES = f"{API_PREFIX}/supplies"
SUPPLY = f"{API_PREFIX}/supplies/{{item}}"


def _supply(item: str, **expected: int | bool | None) -> Callable[[dict[str, Any]], None]:
    def check(body: dict[str, Any]) -> None:
        [found] = [one for one in body["supplies"] if one["item"] == item]
        assert {name: found[name] for name in expected} == expected

    return check


CASES += [
    Case(
        "read the supplies",
        "get",
        SUPPLIES,
        200,
        check=_supply("descaler", count=None, low=False, on_list=False),
    ),
    Case(
        "count the paper filters",
        "put",
        SUPPLY,
        200,
        {"item": "paper_filters"},
        json={"count": 12, "low_level": 12, "profile_id": "brother"},
        source=FROM_IPHONE,
        check=_supply("paper_filters", count=12, low=True, on_list=True),
    ),
    Case(
        "use a filter from an old count",
        "put",
        SUPPLY,
        409,
        {"item": "paper_filters"},
        json={"was": 13, "count": 12},
        check=_error("supply_changed"),
    ),
    Case(
        "count fewer than no filters",
        "put",
        SUPPLY,
        422,
        {"item": "paper_filters"},
        json={"was": 12, "count": -1},
        check=_error("invalid_request"),
    ),
    Case(
        "count filters for an unknown profile",
        "put",
        SUPPLY,
        404,
        {"item": "paper_filters"},
        json={"was": 12, "count": 11, "profile_id": "cousin"},
        check=_error("profile_not_found"),
    ),
]


# --- Recipes from a share link or its QR code (#45) -------------------------

SHARED_PREVIEW = f"{API_PREFIX}/profiles/{{profile_id}}/shared-recipes/preview"
SHARED_ADD = f"{API_PREFIX}/profiles/{{profile_id}}/shared-recipes"
READ_QR = f"{API_PREFIX}/shared-recipes/read-qr"


def _share_link(share_id: str) -> dict[str, str]:
    return {"link": f"https://share-h5.xbloom.com/?id={share_id}"}


def _preview(can_save: bool, *fields: str) -> Callable[[dict[str, Any]], None]:
    def check(body: dict[str, Any]) -> None:
        assert body["can_save"] is can_save
        assert [found["field"] for found in body["problems"]] == list(fields)

    return check


def _added(body: dict[str, Any]) -> None:
    assert body["profile"] == "brother"
    assert body["name"] == "Friend's ring pour"


def _qr_link(body: dict[str, Any]) -> None:
    assert body == {"link": SHARED_LINK}


def _qr_picture() -> tuple[bytes, int, int]:
    image = memoryview(
        zxingcpp.create_barcode(SHARED_LINK, zxingcpp.BarcodeFormat.QRCode).to_image(6)
    )
    assert image.shape is not None
    rows, columns = image.shape
    return bytes(image), columns, rows


QR_PIXELS, QR_WIDTH, QR_HEIGHT = _qr_picture()

SHARED_CASES = [
    Case(
        "preview a shared recipe",
        "post",
        SHARED_PREVIEW,
        200,
        BROTHER,
        json=_share_link(SHARED_ID),
        source=FROM_IPHONE,
        check=_preview(True),
    ),
    Case(
        "preview a shared recipe outside the limits",
        "post",
        SHARED_PREVIEW,
        200,
        BROTHER,
        json=_share_link(OUTSIDE_ID),
        check=_preview(False, "dose_g"),
    ),
    Case(
        "preview a text that isn't a share link",
        "post",
        SHARED_PREVIEW,
        422,
        BROTHER,
        json={"link": "https://example.com/?id=AbCdEf123456"},
        check=_error("share_link_invalid"),
    ),
    Case(
        "preview a link xBloom has no recipe for",
        "post",
        SHARED_PREVIEW,
        404,
        BROTHER,
        json=_share_link(GONE_ID),
        check=_error("shared_recipe_not_found"),
    ),
    Case(
        "preview a link while xBloom is out of reach",
        "post",
        SHARED_PREVIEW,
        502,
        BROTHER,
        json=_share_link(OFFLINE_ID),
        check=_error("xbloom_unavailable"),
    ),
    Case(
        "preview a shared recipe for the guest",
        "post",
        SHARED_PREVIEW,
        409,
        GUEST,
        json=_share_link(SHARED_ID),
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "add a shared recipe",
        "post",
        SHARED_ADD,
        201,
        BROTHER,
        json=_share_link(SHARED_ID),
        source=FROM_IPHONE,
        check=_added,
    ),
    Case(
        "add a shared recipe outside the limits",
        "post",
        SHARED_ADD,
        422,
        BROTHER,
        json=_share_link(OUTSIDE_ID),
        source=FROM_IPHONE,
        check=_outside("dose_g"),
    ),
    Case(
        "add a shared recipe Finjan can't read",
        "post",
        SHARED_ADD,
        422,
        BROTHER,
        json=_share_link(UNREADABLE_ID),
        check=_error("shared_recipe_unreadable"),
    ),
    Case(
        "add a link xBloom has no recipe for",
        "post",
        SHARED_ADD,
        404,
        BROTHER,
        json=_share_link(GONE_ID),
        check=_error("shared_recipe_not_found"),
    ),
    Case(
        "add a link while xBloom is out of reach",
        "post",
        SHARED_ADD,
        502,
        BROTHER,
        json=_share_link(OFFLINE_ID),
        check=_error("xbloom_unavailable"),
    ),
    Case(
        "add a shared recipe for the guest",
        "post",
        SHARED_ADD,
        409,
        GUEST,
        json=_share_link(SHARED_ID),
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "read the link in a QR code",
        "post",
        READ_QR,
        200,
        query={"width": str(QR_WIDTH), "height": str(QR_HEIGHT)},
        content=QR_PIXELS,
        source=FROM_IPHONE,
        check=_qr_link,
    ),
    Case(
        "read a picture with no QR code",
        "post",
        READ_QR,
        422,
        query={"width": "20", "height": "10"},
        content=b"\x80" * 200,
        check=_error("qr_code_unreadable"),
    ),
]

CASES += SHARED_CASES

# --- Recipe versions (#43) -----------------------------------------------------

VERSIONS = f"{A_MADE}/versions"
A_VERSION = f"{A_MADE}/versions/{{number}}"
RESTORE = f"{A_MADE}/versions/{{number}}/restore"


def _hakims_version(number: int) -> Callable[[RunningHub], dict[str, str]]:
    def params(_running: RunningHub) -> dict[str, str]:
        return {**_hakims_made(_running), "number": str(number)}

    return params


def _brothers_view_of_version(_running: RunningHub) -> dict[str, str]:
    return {**_brothers_view_of_hakims(_running), "number": "1"}


def _two_versions(body: dict[str, Any]) -> None:
    # Made, then changed: the refused change saved nothing.
    versions = body["versions"]
    assert [v["number"] for v in versions] == [2, 1]
    assert [v["name"] for v in versions] == ["Morning omni, finer", "Morning omni"]
    assert {(v["saved_by"], v["surface"], v["restored_from"]) for v in versions} == {
        ("hakim", "iphone", None)
    }


def _first_version(body: dict[str, Any]) -> None:
    assert body["number"] == 1
    assert body["name"] == "Morning omni"
    assert body["settings"]["grind"] == 60


def _restored_first(body: dict[str, Any]) -> None:
    assert body["version"] == 3
    assert body["name"] == "Morning omni"
    assert body["settings"]["grind"] == 60


VERSION_CASES = [
    Case(
        "list the versions of Hakim's made recipe",
        "get",
        VERSIONS,
        200,
        before=_hakims_made,
        check=_two_versions,
    ),
    Case(
        "list the versions of Hakim's made recipe as the brother",
        "get",
        VERSIONS,
        404,
        before=_brothers_view_of_hakims,
        check=_error("recipe_not_found"),
    ),
    Case(
        "list the versions of a made recipe for the guest",
        "get",
        VERSIONS,
        409,
        {**GUEST, "recipe_id": "1"},
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "list the versions of a made recipe for an unknown profile",
        "get",
        VERSIONS,
        404,
        {**NOBODY, "recipe_id": "1"},
        check=_error("profile_not_found"),
    ),
    Case(
        "list the versions of made recipe 0",
        "get",
        VERSIONS,
        422,
        {**HAKIM, "recipe_id": "0"},
        check=_error("invalid_request"),
    ),
    Case(
        "read the first version of Hakim's made recipe",
        "get",
        A_VERSION,
        200,
        before=_hakims_version(1),
        check=_first_version,
    ),
    Case(
        "read a version Hakim's made recipe doesn't have",
        "get",
        A_VERSION,
        404,
        before=_hakims_version(9),
        check=_error("recipe_version_not_found"),
    ),
    Case(
        "read a version of Hakim's made recipe as the brother",
        "get",
        A_VERSION,
        404,
        before=_brothers_view_of_version,
        check=_error("recipe_not_found"),
    ),
    Case(
        "read a version of a made recipe for the guest",
        "get",
        A_VERSION,
        409,
        {**GUEST, "recipe_id": "1", "number": "1"},
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "read version 0 of a made recipe",
        "get",
        A_VERSION,
        422,
        {**HAKIM, "recipe_id": "1", "number": "0"},
        check=_error("invalid_request"),
    ),
    Case(
        "restore the first version of Hakim's made recipe",
        "post",
        RESTORE,
        200,
        before=_hakims_version(1),
        source=FROM_IPHONE,
        check=_restored_first,
    ),
    Case(
        "restore a version Hakim's made recipe doesn't have",
        "post",
        RESTORE,
        404,
        before=_hakims_version(9),
        source=FROM_IPHONE,
        check=_error("recipe_version_not_found"),
    ),
    Case(
        "restore a version of Hakim's made recipe as the brother",
        "post",
        RESTORE,
        404,
        before=_brothers_view_of_version,
        check=_error("recipe_not_found"),
    ),
    Case(
        "restore a version of a made recipe for the guest",
        "post",
        RESTORE,
        409,
        {**GUEST, "recipe_id": "1", "number": "1"},
        check=_error("profile_keeps_nothing"),
    ),
    Case(
        "restore a version of a made recipe for an unknown profile",
        "post",
        RESTORE,
        404,
        {**NOBODY, "recipe_id": "1", "number": "1"},
        check=_error("profile_not_found"),
    ),
    Case(
        "restore version 0 of a made recipe",
        "post",
        RESTORE,
        422,
        {**HAKIM, "recipe_id": "1", "number": "0"},
        check=_error("invalid_request"),
    ),
]

CASES += VERSION_CASES


def _guest_started(body: dict[str, Any]) -> None:
    assert (body["status"], body["profile"], body["recipe_id"]) == ("running", "guest", "r-1")
    assert body["brew"]["status"] == "started"


def _fill_the_guest_menu(running: RunningHub) -> None:
    """Hakim's own recipes on the guest menu until it holds the most it can, and one more."""
    on_menu = len(httpx.get(running.url + GUEST_MENU, timeout=10).json()["recipes"])
    for number in range(on_menu, GUEST_MENU_SIZE + 1):
        keep_copy(running.engine, "hakim", f"g-{number}")
        if number < GUEST_MENU_SIZE:
            add_to_guest_menu(running.engine, "hakim", f"g-{number}")


def _guest_cases() -> list["Case"]:
    r1 = {"profile_id": "hakim", "recipe_id": "r-1"}
    return [
        Case("guest menu, empty", "get", GUEST_MENU, 200, check=_guest_menu()),
        Case(
            "put a recipe on the guest menu",
            "put",
            GUEST_MENU_ITEM,
            200,
            r1,
            check=_guest_menu("r-1"),
        ),
        Case(
            "put a recipe on the guest menu twice",
            "put",
            GUEST_MENU_ITEM,
            200,
            r1,
            check=_guest_menu("r-1"),
        ),
        Case("guest menu, one recipe", "get", GUEST_MENU, 200, check=_guest_menu("r-1")),
        Case(
            "put a recipe that can't brew on the guest menu",
            "put",
            GUEST_MENU_ITEM,
            409,
            {"profile_id": "hakim", "recipe_id": "r-2"},
            check=_error("recipe_not_brewable"),
        ),
        Case(
            "put an unknown recipe on the guest menu",
            "put",
            GUEST_MENU_ITEM,
            404,
            {"profile_id": "hakim", "recipe_id": "nope"},
            check=_error("recipe_not_found"),
        ),
        Case(
            "put a recipe on the guest menu as the brother",
            "put",
            GUEST_MENU_ITEM,
            403,
            {"profile_id": "brother", "recipe_id": "r-1"},
            check=_error("owner_only"),
        ),
        Case(
            "put a recipe on the guest menu from a phone",
            "put",
            GUEST_MENU_ITEM,
            403,
            r1,
            headers=OVER_TAILNET,
            check=_error("pi_only"),
        ),
        Case(
            "put a recipe on the guest menu for an unknown profile",
            "put",
            GUEST_MENU_ITEM,
            404,
            {"profile_id": "cousin", "recipe_id": "r-1"},
            check=_error("profile_not_found"),
        ),
        Case(
            "put a recipe on the guest menu with a profile id too long",
            "put",
            GUEST_MENU_ITEM,
            422,
            {"profile_id": "x" * 33, "recipe_id": "r-1"},
            check=_error("invalid_request"),
        ),
        Case(
            "the guest brews a recipe from the menu",
            "post",
            PROFILE_BREWS,
            202,
            GUEST,
            before=_fresh,
            headers=_key("contract-guest-menu"),
            json=R1,
            check=_guest_started,
        ),
        Case(
            "the guest brews a recipe that isn't on the menu",
            "post",
            PROFILE_BREWS,
            404,
            GUEST,
            before=_fresh,
            headers=_key("contract-guest-off-menu"),
            json={"recipe_id": "r-2", "ready": READY_BODY},
            check=_error("not_on_guest_menu"),
        ),
        Case(
            "put a recipe on a full guest menu",
            "put",
            GUEST_MENU_ITEM,
            409,
            {"profile_id": "hakim", "recipe_id": f"g-{GUEST_MENU_SIZE}"},
            before=_fill_the_guest_menu,
            check=_error("guest_menu_full"),
        ),
        Case(
            "take a recipe off the guest menu as the brother",
            "delete",
            GUEST_MENU_ITEM,
            403,
            {"profile_id": "brother", "recipe_id": "r-1"},
            check=_error("owner_only"),
        ),
        Case(
            "take a recipe off the guest menu from a phone",
            "delete",
            GUEST_MENU_ITEM,
            403,
            r1,
            headers=OVER_TAILNET,
            check=_error("pi_only"),
        ),
        Case(
            "take a recipe off the guest menu for an unknown profile",
            "delete",
            GUEST_MENU_ITEM,
            404,
            {"profile_id": "cousin", "recipe_id": "r-1"},
            check=_error("profile_not_found"),
        ),
        Case(
            "take a recipe off the guest menu with a profile id too long",
            "delete",
            GUEST_MENU_ITEM,
            422,
            {"profile_id": "x" * 33, "recipe_id": "r-1"},
            check=_error("invalid_request"),
        ),
        Case(
            "take a recipe off the guest menu",
            "delete",
            GUEST_MENU_ITEM,
            200,
            r1,
            check=_guest_menu(*(f"g-{number}" for number in range(1, GUEST_MENU_SIZE))),
        ),
    ]


CASES += _guest_cases()

PHONE_GUEST_MENU_ITEM = f"{API_PREFIX}/phone/guest-menu/{{recipe_id}}"


def _no_guest_menu(running: RunningHub) -> None:
    """Hakim's phone, with nothing on the guest menu."""
    _keep_phone_secret(running)
    for recipe in httpx.get(running.url + GUEST_MENU, timeout=10).json()["recipes"]:
        remove_from_guest_menu(running.engine, "hakim", recipe["id"])


def _full_guest_menu(running: RunningHub) -> None:
    _no_guest_menu(running)
    for number in range(GUEST_MENU_SIZE):
        keep_copy(running.engine, "hakim", f"p-{number}")
        add_to_guest_menu(running.engine, "hakim", f"p-{number}")


def _phone_guest_menu_cases() -> list["Case"]:
    def change(name: str, method: str, status: int, **other: Any) -> Case:  # noqa: ANN401
        given: dict[str, Any] = {
            "params": {"recipe_id": "r-1"},
            "phone_cookie": True,
            "before": _no_guest_menu,
        }
        return Case(name, method, PHONE_GUEST_MENU_ITEM, status, **(given | other))

    cases = [
        change("the owner's phone adds to the guest menu", "put", 200, check=_guest_menu("r-1")),
        change(
            "the owner's phone adds an unknown recipe",
            "put",
            404,
            params={"recipe_id": "nope"},
            check=_error("recipe_not_found"),
        ),
        change(
            "the owner's phone adds a recipe that can't brew",
            "put",
            409,
            params={"recipe_id": "r-2"},
            check=_error("recipe_not_brewable"),
        ),
        change(
            "the owner's phone adds to a full guest menu",
            "put",
            409,
            before=_full_guest_menu,
            check=_error("guest_menu_full"),
        ),
        change("the owner's phone takes one off the guest menu", "delete", 200),
    ]
    for method in ("put", "delete"):
        cases += [
            change(
                f"{method} the guest menu from a signed-out phone",
                method,
                401,
                phone_cookie=False,
                check=_error("phone_not_signed_in"),
            ),
            change(
                f"{method} the guest menu from the home network",
                method,
                403,
                headers=HOME_NETWORK,
                check=_error("not_over_tailscale"),
            ),
            change(
                f"{method} the guest menu with a recipe id too long",
                method,
                422,
                params={"recipe_id": "x" * 300},
                check=_error("invalid_request"),
            ),
        ]
    return cases


CASES += _phone_guest_menu_cases()

SETUP = f"{API_PREFIX}/phone/setup"
SETUP_NAME = SETUP + "/{profile_id}/name"
SETUP_XBLOOM = SETUP + "/{profile_id}/xbloom"
SETUP_LOGIN = {"email": FAKE_EMAIL, "password": FAKE_PASSWORD}


def _setup_cases() -> list[Case]:
    cases = [
        Case("owner setup", "get", SETUP, 200, before=_keep_phone_secret, phone_cookie=True),
        Case("signed out setup", "get", SETUP, 401, check=_error("phone_not_signed_in")),
        Case("setup on home network", "get", SETUP, 403, headers=HOME_NETWORK),
        Case(
            "invalid setup cookie",
            "get",
            SETUP,
            422,
            headers={"Cookie": f"{PHONE_COOKIE}=" + "x" * 129},
        ),
    ]
    cases.append(
        Case(
            "rename setup profile",
            "put",
            SETUP_NAME,
            200,
            params={"profile_id": "brother"},
            phone_cookie=True,
            json={"name": "Brother"},
            source=FROM_IPHONE,
        )
    )
    cases.append(
        Case(
            "save setup account",
            "put",
            SETUP_XBLOOM,
            200,
            params={"profile_id": "hakim"},
            phone_cookie=True,
            json=SETUP_LOGIN,
            source=FROM_IPHONE,
        )
    )
    for path, body in ((SETUP_NAME, {"name": "Brother"}), (SETUP_XBLOOM, SETUP_LOGIN)):
        for status, params, cookie, headers in (
            (401, {"profile_id": "brother"}, False, {}),
            (403, {"profile_id": "brother"}, True, HOME_NETWORK),
            (404, {"profile_id": "missing"}, True, {}),
            (409, {"profile_id": "guest"}, True, {}),
            (422, {"profile_id": "brother"}, True, {}),
        ):
            cases.append(
                Case(
                    f"setup {path} {status}",
                    "put",
                    path,
                    status,
                    params=params,
                    phone_cookie=cookie,
                    headers=headers,
                    json={} if status == 422 else body,
                    source=FROM_IPHONE,
                )
            )
    return cases


CASES += _setup_cases()

AI = f"{API_PREFIX}/phone/ai"
AI_KEY = AI + "/{provider}"
CHAT = f"{API_PREFIX}/phone/chat"


def _ai_cases() -> list[Case]:
    """The owner's AI keys (#67). The fake AI fails for the keys that name a failure."""

    def change(name: str, method: str, status: int, **other: Any) -> Case:  # noqa: ANN401
        given: dict[str, Any] = {
            "params": {"provider": "gemini"},
            "phone_cookie": True,
            "json": {"key": "fake-key"} if method == "put" else None,
            "source": FROM_IPHONE,
            **other,
        }
        return Case(f"{name} ({method})", method, AI_KEY, status, **given)

    cases = [
        Case("AI keys", "get", AI, 200, phone_cookie=True),
        Case("signed out AI keys", "get", AI, 401, check=_error("phone_not_signed_in")),
        Case("AI keys on home network", "get", AI, 403, headers=HOME_NETWORK),
        Case(
            "invalid AI cookie",
            "get",
            AI,
            422,
            headers={"Cookie": f"{PHONE_COOKIE}=" + "x" * 129},
        ),
        change("save an AI key", "put", 200),
        change("AI with no answer", "put", 502, json={"key": "fake-down"}),
        change("AI limit reached", "put", 502, json={"key": "fake-limit"}),
        change(
            "AI key refused",
            "put",
            422,
            json={"key": "fake-refused"},
            check=_error("ai_key_refused"),
        ),
    ]
    for method in ("put", "delete"):
        cases += [
            change("signed out AI key", method, 401, phone_cookie=False),
            change("AI key on home network", method, 403, headers=HOME_NETWORK),
            change("an AI Finjan can't connect", method, 422, params={"provider": "openai"}),
        ]
    return [
        *_chat_cases(connected=False),
        *cases,
        *_chat_cases(connected=True),
        *_card_cases(),
        change("remove an AI key", "delete", 200),
    ]


def _chat_cases(*, connected: bool) -> list[Case]:
    """The chat with Gahwaji (#69), before and after an AI key is saved."""

    def ask(name: str, status: int, text: str = "Hi", **other: Any) -> Case:  # noqa: ANN401
        given: dict[str, Any] = {
            "phone_cookie": True,
            "json": {"messages": [{"role": "user", "text": text}]},
            **other,
        }
        return Case(name, "post", CHAT, status, **given)

    if not connected:
        return [
            ask("chat with no AI", 409, check=_error("ai_not_connected")),
            ask("offline brew", 200, "Brew House Omni"),
            ask("offline what's next", 200, "What's next?"),
            ask("offline stop", 200, "stop"),
            ask(
                "offline brew with no usual",
                409,
                "Brew my usual",
                before=_no_usual_set,
                check=_error("no_usual"),
            ),
            ask(
                "offline brew over the limits",
                409,
                "Brew odd one",
                check=_error("recipe_not_brewable"),
            ),
            ask(
                "offline stop the machine doesn't take",
                502,
                "stop",
                before=_running("hakim", _phone_secret_for("hakim"), _break_the_stop_once),
                phone_secret="hakim_phone",
                check=_error("brew_not_stopped"),
            ),
        ]
    return [
        ask("chat", 200),
        ask("chat with an AI that is down", 502, "fake-down", check=_error("ai_unavailable")),
        ask("chat over the limit", 502, "fake-limit", check=_error("ai_limit_reached")),
        ask("chat with a refused key", 422, "fake-refused", check=_error("ai_key_refused")),
        ask("chat with no question", 422, json={"messages": []}, check=_error("invalid_request")),
        ask("signed out chat", 401, phone_cookie=False, check=_error("phone_not_signed_in")),
        ask("chat on home network", 403, headers=HOME_NETWORK),
    ]


CARD_CONFIRM = f"{API_PREFIX}/phone/cards/{{card_id}}/confirm"
CARD_UNDO = f"{API_PREFIX}/phone/cards/{{card_id}}/undo"


def _card(
    tool: str,
    *steps: Callable[[RunningHub], None],
    confirmed: bool = False,
    given: dict[str, Any] | None = None,
) -> Callable[[RunningHub], dict[str, str]]:
    """A card Gahwaji offers this phone's person (#71). The fake AI asks for what it is told."""

    def before(running: RunningHub) -> dict[str, str]:
        _then(*steps)(running)
        text = json.dumps({"tool": tool, "given": given or CARD_GIVEN[tool]})
        phone = {"Cookie": f"{PHONE_COOKIE}={SEEN['phone_secret']}"}
        url = f"{running.url}{API_PREFIX}/phone"
        chat = {"messages": [{"role": "user", "text": text}]}
        answer = httpx.post(f"{url}/chat", json=chat, headers=phone, timeout=10)
        assert answer.status_code == 200, answer.text
        card_id: str = answer.json()["card"]["id"]
        if confirmed:
            headers = {**phone, **_key("contract-card-before")}
            done = httpx.post(
                f"{url}/cards/{card_id}/confirm", json={}, headers=headers, timeout=10
            )
            assert done.json()["can_undo"], done.text
        return {"card_id": card_id}

    return before


CARD_GIVEN: dict[str, dict[str, Any]] = {
    "brew": {"recipe_id": "r-1"},
    "add_beans": {"bag": {"name": "Guji", "weight_g": 250}},
}


def _another_bag(running: RunningHub) -> None:
    """Another bag, so the one a card added can be chosen over it."""
    hub = running.seeded.hub
    hub.add_bean_bag(BagDraft("Another", 250), source=PI_SOURCE)


def _bag_used_since(running: RunningHub) -> dict[str, str]:
    params = _card("add_beans", _another_bag, confirmed=True)(running)
    hub = running.seeded.hub
    hub.use_bean_bag(max(bag.id for bag in hub.bean_stock().bags), source=PI_SOURCE)
    return params


def _card_for_a_lost_recipe(running: RunningHub) -> dict[str, str]:
    """A card that changes a made recipe, which is gone by the time it is confirmed."""
    hub = running.seeded.hub
    made = hub.make_recipe("hakim", hub.recipe("r-1").recipe, source=PI_SOURCE)
    recipe = TypeAdapter(Recipe).dump_python(made.recipe, mode="json")
    params = _card("save_recipe", given={"recipe": recipe, "made_id": made.id})(running)
    hub.undo_made_recipe("hakim", made.id, source=PI_SOURCE)
    return params


TASTE_NOTES = f"{API_PREFIX}/phone/taste-notes"
TASTE_NOTE = TASTE_NOTES + "/{note_id}"


def _a_note(running: RunningHub) -> dict[str, str]:
    saved = running.seeded.hub.add_taste_note("hakim", "Likes light coffee", source=PI_SOURCE)
    return {"note_id": str(saved.id)}


def _taste_cases() -> list[Case]:
    """What Gahwaji remembers of this phone's person (#74)."""
    long_cookie = {"Cookie": f"{PHONE_COOKIE}=" + "x" * 129}

    def delete(name: str, status: int, **other: Any) -> Case:  # noqa: ANN401
        given: dict[str, Any] = {
            "before": _a_note,
            "phone_cookie": True,
            "source": FROM_IPHONE,
            **other,
        }
        return Case(f"delete a taste note: {name}", "delete", TASTE_NOTE, status, **given)

    return [
        Case("taste notes", "get", TASTE_NOTES, 200, before=_a_note, phone_cookie=True),
        Case("signed out taste notes", "get", TASTE_NOTES, 401),
        Case("taste notes on home network", "get", TASTE_NOTES, 403, headers=HOME_NETWORK),
        Case("taste notes with a bad cookie", "get", TASTE_NOTES, 422, headers=long_cookie),
        delete("own", 200),
        delete("signed out", 401, phone_cookie=False),
        delete("home network", 403, headers=HOME_NETWORK),
        delete("unknown", 404, before=None, params={"note_id": "999999"}),
        delete("no surface", 422, source={}),
    ]


CASES += _taste_cases()


def _one_to_three_picks(body: dict[str, Any]) -> None:
    # Which ones depends on the recipes and beans the cases before left.
    assert 1 <= len(body["picks"]) <= 3
    assert body["none_because"] is None


PICKS = f"{API_PREFIX}/profiles/{{profile_id}}/picks"
CASES += [
    Case(
        f"picks: {name}", "get", PICKS, status, {"profile_id": profile}, before=_then(), check=check
    )
    for name, status, profile, check in (
        ("Hakim's", 200, "hakim", _one_to_three_picks),
        ("a stranger's", 404, "cousin", _error("profile_not_found")),
        ("the guest's", 409, "guest", _error("profile_keeps_nothing")),
        ("a bad id", 422, "x" * 33, _error("invalid_request")),
    )
]


DIAL_IN = f"{API_PREFIX}/phone/dial-in"


def _dial_in(*steps: Callable[[RunningHub], None], rated: int = 0) -> Callable[[RunningHub], None]:
    """Hakim dials in a new bag, with ``rated`` cups brewed and rated. Then ``steps`` run."""

    def before(running: RunningHub) -> None:
        _then()(running)
        hub = running.seeded.hub
        bag = hub.add_bean_bag(BagDraft("Dial-in beans", 250), source=PI_SOURCE)
        hub.use_bean_bag(bag.id, source=PI_SOURCE)
        hub.start_dial_in("hakim", "r-1", source=PI_SOURCE)
        for _ in range(rated):
            _a_test_cup(running)
        for step in steps:
            step(running)

    return before


def _a_test_cup(running: RunningHub) -> None:
    """The next cup, written through core as a finished brew from the bag, and rated."""
    hub = running.seeded.hub
    state = hub.dial_in("hakim")
    assert state is not None
    found, recipe = state
    assert recipe is not None
    dial_in.keep_plan(hub._engine, found)
    now = datetime.now(UTC)
    brew = add_brew(hub._engine, "hakim", "r-1", now)
    take_dose(hub._engine, brew.id, recipe, clock=lambda: now)
    sent = recipe_to_json(recipe)
    update_brew(
        hub._engine, brew.id, status=BrewStatus.FINISHED, recipe=sent, started_at=now, ended_at=now
    )
    hub.rate_brew(brew.id, 4, source=PI_SOURCE)


def _dial_in_cases() -> list[Case]:
    """Three test cups of a bean (#93)."""
    long_cookie = {"Cookie": f"{PHONE_COOKIE}=" + "x" * 129}

    def case(name: str, method: str, path: str, status: int, **other: Any) -> Case:  # noqa: ANN401
        given: dict[str, Any] = {"phone_cookie": True, "source": FROM_IPHONE, **other}
        if method == "post" and path == DIAL_IN:
            given.setdefault("json", {"recipe_id": "r-1"})
        if path.endswith("/brews"):
            key = _key(f"dial-in-{name}".replace(" ", "-"))
            given["headers"] = {**key, **other.get("headers", {})}
            given["json"] = {"ready": READY_BODY}
        return Case(f"dial in: {name}", method, path, status, **given)

    def error(code: str) -> dict[str, Any]:
        return {"check": _error(code)}

    def studio(step: Callable[[Any], None]) -> dict[str, Any]:
        return {"before": _dial_in(lambda running: step(running.seeded.studio))}

    def silent(studio: Any) -> None:  # noqa: ANN401
        studio.stay_silent_next("load_recipe")

    brews, recipe = f"{DIAL_IN}/brews", f"{DIAL_IN}/recipe"
    signed_out: dict[str, Any] = {"phone_cookie": False, **error("phone_not_signed_in")}
    home: dict[str, Any] = {"headers": HOME_NETWORK, **error("not_over_tailscale")}
    none_open = {"before": _no_dial_in, **error("dial_in_not_now")}
    return [
        case("none open", "get", DIAL_IN, 200, before=_no_dial_in, check=_no_dial_in_open),
        case("start", "post", DIAL_IN, 200, before=_dial_in(), check=_first_cup_next),
        case("start with no such recipe", "post", DIAL_IN, 404, json={"recipe_id": "nope"}),
        case("start with one that can't brew", "post", DIAL_IN, 409, json={"recipe_id": "r-2"}),
        case("start with no recipe", "post", DIAL_IN, 422, json={}),
        case("brew a cup", "post", brews, 202, before=_dial_in(rated=1)),
        case("brew with none open", "post", brews, 409, **none_open),
        case("brew with no key", "post", brews, 422, headers={"Idempotency-Key": ""}),
        case("brew, switched off", "post", brews, 503, **studio(lambda s: s.switch_off())),
        case("brew, no reply", "post", brews, 504, **studio(silent)),
        case("brew, broken driver", "post", brews, 502, before=_dial_in(_break_the_driver_once)),
        case("save too soon", "post", recipe, 409, before=_dial_in(rated=2)),
        case("save the best", "post", recipe, 201, before=_dial_in(rated=3), check=_beans_name),
        case("save with no surface", "post", recipe, 422, source={}),
        case("stop", "delete", DIAL_IN, 200, before=_dial_in(), check=_no_dial_in_open),
        case("stop with none open", "delete", DIAL_IN, 409, **none_open),
        case("stop with no surface", "delete", DIAL_IN, 422, source={}),
        case("bad cookie", "get", DIAL_IN, 422, phone_cookie=False, headers=long_cookie),
        *(
            case(f"{method} {path.rsplit('/', 1)[1]} {why}", method, path, status, **given)
            for method, path in (
                ("get", DIAL_IN),
                ("post", DIAL_IN),
                ("delete", DIAL_IN),
                ("post", brews),
                ("post", recipe),
            )
            for why, status, given in (("signed out", 401, signed_out), ("at home", 403, home))
        ),
    ]


def _no_dial_in(running: RunningHub) -> None:
    dial_in.close(running.seeded.hub._engine, "hakim")


def _no_dial_in_open(body: dict[str, Any]) -> None:
    assert body == {"dial_in": None}


def _first_cup_next(body: dict[str, Any]) -> None:
    assert (body["dial_in"]["of"], body["dial_in"]["next"]["by"]) == (3, 0)


def _beans_name(body: dict[str, Any]) -> None:
    assert body["name"] == "Dial-in beans"


CASES += _dial_in_cases()


BLIND_TEST = f"{API_PREFIX}/phone/blind-test"


def _blind_test(
    *steps: Callable[[RunningHub], None], brewed: int = 0
) -> Callable[[RunningHub], None]:
    """Hakim's open test of two recipes, with ``brewed`` cups done. Then ``steps`` run."""

    def before(running: RunningHub) -> None:
        _then()(running)
        engine = running.seeded.hub._engine
        blind_test.stop(engine, "hakim")
        recipe = running.seeded.hub.recipe("r-1").recipe
        pairs = [("r-1", recipe), ("r-9", replace(recipe, name="Another"))]
        now = datetime.now(UTC)
        blind_test.start(engine, "hakim", pairs, now)
        found = blind_test.current(engine, "hakim")
        assert found is not None
        for cup in found.cups[:brewed]:
            brew = add_brew(engine, "hakim", cup.stand_in, now)
            update_brew(engine, brew.id, status=BrewStatus.FINISHED, started_at=now, ended_at=now)
        for step in steps:
            step(running)

    return before


def _no_blind_test(running: RunningHub) -> None:
    blind_test.stop(running.seeded.hub._engine, "hakim")


def _two_alike(running: RunningHub) -> None:
    _no_blind_test(running)
    for recipe_id in ("b-1", "b-2"):
        keep_copy(running.engine, "hakim", recipe_id)


def _first_cup(body: dict[str, Any]) -> None:
    assert body["test"]["next"] == 0
    assert body["test"]["cups"] == [{"brew_id": None, "score": None}] * 2


def _no_blind_test_open(body: dict[str, Any]) -> None:
    assert body["test"] is None


def _second_cup_next(body: dict[str, Any]) -> None:
    test = body["test"]
    assert (test["recipes"], test["next"]) == (["Another", "House omni"], 1)
    assert test["recipe_id"].startswith("blind-")


def _a_hidden_cup(body: dict[str, Any]) -> None:
    assert body["recipe_id"].startswith("blind-")
    assert (body["brew"]["recipe_name"], body["brew"]["settings"]) == ("Cup A", None)


def _blind_test_cases() -> list[Case]:
    """Two recipes in a hidden order (#102)."""

    def case(name: str, method: str, path: str, status: int, **other: Any) -> Case:  # noqa: ANN401
        given: dict[str, Any] = {"phone_cookie": True, "source": FROM_IPHONE, **other}
        if method == "post" and path == BLIND_TEST:
            given.setdefault("json", {"recipe_ids": ["r-1", "r-1"]})
        if path.endswith("/brews"):
            key = _key(f"blind-{name}".replace(" ", "-"))
            given["headers"] = {**key, **other.get("headers", {})}
            given["json"] = {"ready": READY_BODY}
        return Case(f"blind test: {name}", method, path, status, **given)

    def error(code: str) -> dict[str, Any]:
        return {"check": _error(code)}

    def studio(step: Callable[[Any], None]) -> dict[str, Any]:
        return {"before": _blind_test(lambda running: step(running.seeded.studio))}

    def silent(studio: Any) -> None:  # noqa: ANN401
        studio.stay_silent_next("load_recipe")

    def start(*recipe_ids: str) -> dict[str, Any]:
        return {"before": _no_blind_test, "json": {"recipe_ids": recipe_ids}}

    brews = f"{BLIND_TEST}/brews"
    long_cookie = {"Cookie": f"{PHONE_COOKIE}=" + "x" * 129}
    signed_out: dict[str, Any] = {"phone_cookie": False, **error("phone_not_signed_in")}
    home: dict[str, Any] = {"headers": HOME_NETWORK, **error("not_over_tailscale")}
    none_open = {"before": _no_blind_test, **error("blind_test_not_now")}
    pair = {"recipe_ids": ["b-1", "b-2"]}
    broken = _blind_test(_break_the_driver_once)
    return [
        case("none open", "get", BLIND_TEST, 200, before=_no_blind_test, check=_no_blind_test_open),
        case(
            "one open", "get", BLIND_TEST, 200, before=_blind_test(brewed=1), check=_second_cup_next
        ),
        case("start", "post", BLIND_TEST, 200, before=_two_alike, json=pair, check=_first_cup),
        case("start twice the same", "post", BLIND_TEST, 409, **none_open),
        case("start with no such recipe", "post", BLIND_TEST, 404, **start("r-1", "nope")),
        case("start with one that can't brew", "post", BLIND_TEST, 409, **start("r-1", "r-2")),
        case("start with one recipe", "post", BLIND_TEST, 422, **start("r-1")),
        case("brew a cup", "post", brews, 202, before=_blind_test(), check=_a_hidden_cup),
        case("brew with none open", "post", brews, 409, **none_open),
        case("brew with no key", "post", brews, 422, headers={"Idempotency-Key": ""}),
        case("brew, switched off", "post", brews, 503, **studio(lambda s: s.switch_off())),
        case("brew, no reply", "post", brews, 504, **studio(silent)),
        case("brew, broken driver", "post", brews, 502, before=broken),
        case("stop", "delete", BLIND_TEST, 200, before=_blind_test(), check=_no_blind_test_open),
        case("stop with none open", "delete", BLIND_TEST, 409, **none_open),
        case("stop with no surface", "delete", BLIND_TEST, 422, source={}),
        case("bad cookie", "get", BLIND_TEST, 422, phone_cookie=False, headers=long_cookie),
        *(
            case(f"{method} {path.rsplit('/', 1)[1]} {why}", method, path, status, **given)
            for method, path in (
                ("get", BLIND_TEST),
                ("post", BLIND_TEST),
                ("delete", BLIND_TEST),
                ("post", brews),
            )
            for why, status, given in (("signed out", 401, signed_out), ("at home", 403, home))
        ),
    ]


CASES += _blind_test_cases()


PHONE_RINSE = f"{API_PREFIX}/phone/rinse"
FILTER_RINSE = f"{API_PREFIX}/profiles/{{profile_id}}/filter-rinse"
PI_RINSE = f"{API_PREFIX}/profiles/{{profile_id}}/rinse"


def _rinse_ml(ml: int | None) -> Callable[[RunningHub], None]:
    return _then(
        lambda running: running.seeded.hub.set_rinse("hakim", ml, source=IPHONE_SOURCE)  # type: ignore[arg-type]
    )


def _rinses(body: dict[str, Any]) -> None:
    assert body["recipe_id"] == "rinse-60-omni"
    assert body["brew"]["settings"]["grind"] == 0


def _rinse_is_60(body: dict[str, Any]) -> None:
    assert body["rinse_ml"] == 60


def _rinse_cases() -> list[Case]:
    """The filter rinse before a brew (#160)."""

    def error(code: str) -> dict[str, Any]:
        return {"check": _error(code)}

    def case(path: str, name: str, status: int, **other: Any) -> Case:  # noqa: ANN401
        given: dict[str, Any] = {"before": _rinse_ml(60), "json": {"filter_empty": True}}
        if path == PI_RINSE:
            given["params"] = HAKIM
        else:
            given |= {"phone_cookie": True, "source": FROM_IPHONE}
        key = _key(f"rinse-{path[-12:]}-{name}".replace(" ", "-").replace("/", "-"))
        given |= {**other, "headers": {**key, **other.get("headers", {})}}
        return Case(f"rinse: {path} {name}", "post", path, status, **given)

    def setting(name: str, status: int, **other: Any) -> Case:  # noqa: ANN401
        given: dict[str, Any] = {"params": HAKIM, "json": {"ml": 60}, "source": FROM_IPHONE}
        return Case(f"rinse: set {name}", "put", FILTER_RINSE, status, **{**given, **other})

    def machine(step: Callable[[Any], None]) -> dict[str, Any]:
        return {"before": _then(_rinse_ml(60), lambda running: step(running.seeded.studio))}

    def silent(studio: Any) -> None:  # noqa: ANN401
        studio.stay_silent_next("load_recipe")

    broken = _then(_rinse_ml(60), _break_the_driver_once)
    home: dict[str, Any] = {"headers": HOME_NETWORK, **error("not_over_tailscale")}
    long_cookie = {"Cookie": f"{PHONE_COOKIE}=" + "x" * 129}
    guest, cousin = {"profile_id": "guest"}, {"profile_id": "cousin"}
    return [
        setting("60 ml", 200, check=_rinse_is_60),
        setting("another amount", 422, json={"ml": 50}),
        setting("the guest's", 409, params=guest, **error("profile_keeps_nothing")),
        setting("a stranger's", 404, params=cousin, **error("profile_not_found")),
        *(
            one
            for path in (PHONE_RINSE, PI_RINSE)
            for one in (
                case(path, "rinse", 202, check=_rinses),
                case(path, "off", 409, before=_rinse_ml(None), **error("rinse_not_now")),
                case(path, "not said empty", 422, json={"filter_empty": False}),
                case(path, "switched off", 503, **machine(lambda studio: studio.switch_off())),
                case(path, "no reply", 504, **machine(silent)),
                case(path, "broken driver", 502, before=broken),
            )
        ),
        case(PHONE_RINSE, "signed out", 401, phone_cookie=False, **error("phone_not_signed_in")),
        case(PHONE_RINSE, "at home", 403, **home),
        case(PHONE_RINSE, "bad cookie", 422, phone_cookie=False, headers=long_cookie),
        case(PI_RINSE, "a stranger's", 404, params=cousin, **error("profile_not_found")),
        case(PI_RINSE, "from a phone", 403, headers=OVER_TAILNET, **error("pi_only")),
    ]


CASES += _rinse_cases()


PHONE_WATER_TEST = f"{API_PREFIX}/phone/water-test"
PI_WATER_TEST = f"{API_PREFIX}/water-test"


def _tests_water(body: dict[str, Any]) -> None:
    assert body["recipe_id"] == "rinse-water-test"
    assert body["brew"]["settings"]["grind"] == 0


def _water_test_cases() -> list[Case]:
    """The one-tap water test (decision 0081)."""

    def case(path: str, name: str, status: int, **other: Any) -> Case:  # noqa: ANN401
        given: dict[str, Any] = {"json": {"cup_in_place": True}}
        if path == PHONE_WATER_TEST:
            given |= {"phone_cookie": True, "source": FROM_IPHONE}
        key = _key(f"water-{path[-16:]}-{name}".replace(" ", "-").replace("/", "-"))
        given |= {**other, "headers": {**key, **other.get("headers", {})}}
        return Case(f"water test: {path} {name}", "post", path, status, **given)

    def machine(step: Callable[[Any], None]) -> dict[str, Any]:
        return {"before": _then(lambda running: step(running.seeded.studio))}

    long_cookie = {"Cookie": f"{PHONE_COOKIE}=" + "x" * 129}
    return [
        *(
            one
            for path in (PHONE_WATER_TEST, PI_WATER_TEST)
            for one in (
                case(
                    path,
                    "test",
                    202,
                    check=_tests_water,
                    **machine(lambda studio: studio.fill_tank()),
                ),
                case(path, "not said ready", 422, json={"cup_in_place": False}),
                case(path, "switched off", 503, **machine(lambda studio: studio.switch_off())),
                case(
                    path,
                    "no reply",
                    504,
                    **machine(lambda studio: studio.stay_silent_next("load_recipe")),
                ),
                case(path, "broken driver", 502, before=_break_the_driver_once),
                case(
                    path,
                    "no water",
                    409,
                    **machine(lambda studio: studio.tank_reads_low(refuses=True)),
                ),
            )
        ),
        case(PHONE_WATER_TEST, "signed out", 401, phone_cookie=False),
        case(PHONE_WATER_TEST, "at home", 403, headers=HOME_NETWORK),
        case(PHONE_WATER_TEST, "bad cookie", 422, phone_cookie=False, headers=long_cookie),
        case(PI_WATER_TEST, "from a phone", 403, headers=OVER_TAILNET, check=_error("pi_only")),
    ]


CASES += _water_test_cases()


def _card_cases() -> list[Case]:
    def confirm(name: str, status: int, code: str | None = None, **other: Any) -> Case:  # noqa: ANN401
        given: dict[str, Any] = {
            "before": _card("brew"),
            "phone_cookie": True,
            "headers": _key(f"contract-card-{name}".replace(" ", "-")),
            "json": {"ready": READY_BODY},
            "check": None if code is None else _error(code),
            **other,
        }
        return Case(f"confirm a card: {name}", "post", CARD_CONFIRM, status, **given)

    def undo(name: str, status: int, code: str | None = None, **other: Any) -> Case:  # noqa: ANN401
        given: dict[str, Any] = {
            "params": {"card_id": "gone"},
            "phone_cookie": True,
            "source": FROM_IPHONE,
            "check": None if code is None else _error(code),
            **other,
        }
        return Case(f"undo a card: {name}", "post", CARD_UNDO, status, **given)

    gone: dict[str, Any] = {"before": None, "params": {"card_id": "gone"}}
    return [
        confirm("a brew", 200),
        confirm("beans", 200, before=_card("add_beans"), json={}),
        confirm("no ready check", 409, "not_ready", json={}),
        confirm("one that is gone", 409, "card_closed", **gone),
        confirm("no key", 422, "invalid_request", headers={}),
        confirm("signed out", 401, "phone_not_signed_in", phone_cookie=False),
        confirm("home network", 403, headers={**HOME_NETWORK, **_key("contract-card-home")}),
        confirm("recipe gone", 404, "recipe_not_found", before=_card_for_a_lost_recipe),
        confirm("no machine", 503, before=_card("brew", lambda r: r.seeded.studio.switch_off())),
        confirm(
            "no reply",
            504,
            before=_card("brew", lambda r: r.seeded.studio.stay_silent_next("load_recipe")),
        ),
        confirm("broken driver", 502, before=_card("brew", _break_the_driver_once)),
        undo("a new bag", 200, before=_card("add_beans", confirmed=True)),
        undo("used since", 409, "undo_too_late", before=_bag_used_since),
        undo("one that is gone", 409, "card_closed"),
        undo("no surface", 422, "invalid_request", source={}),
        undo("signed out", 401, "phone_not_signed_in", phone_cookie=False),
        undo("home network", 403, headers=HOME_NETWORK),
    ]


CASES += _ai_cases()


def _schema(document: dict[str, Any], case: Case) -> dict[str, Any]:
    operation = document["paths"][case.path][case.method]
    responses = operation["responses"]
    assert str(case.status) in responses, (
        f"{case.method.upper()} {case.path} returned {case.status}, "
        f"which the OpenAPI document doesn't list ({', '.join(responses)})"
    )
    content = responses[str(case.status)]["content"]
    if case.stream_events:
        item = content["text/event-stream"]["itemSchema"]
        schema: dict[str, Any] = item["properties"]["data"]["contentSchema"]
    else:
        schema = content["application/json"]["schema"]
    # Resolve "#/components/..." against the whole document.
    return {**schema, "components": document["components"]}


def _read_events(response: httpx.Response, count: int) -> list[Any]:
    """The data of the first ``count`` server-sent events, read as JSON."""
    events: list[Any] = []
    data: list[str] = []
    for line in response.iter_lines():
        if line.startswith("data:"):
            data.append(line.removeprefix("data:").removeprefix(" "))
        elif not line and data:
            events.append(json.loads("\n".join(data)))
            data = []
            if len(events) == count:
                break
    return events


def _call(running_hub: RunningHub, case: Case, url: str) -> tuple[httpx.Response, Any]:
    source = case.source
    if source is None:
        source = {} if case.method == "get" else FROM_PI
    headers = {**source, **case.headers}
    if case.phone_cookie:
        headers["Cookie"] = f"finjan_phone={SEEN[case.phone_secret]}"
    if not case.stream_events:
        if case.content is not None:
            headers["Content-Type"] = "application/octet-stream"
            response = httpx.request(
                case.method.upper(),
                url,
                headers=headers,
                content=case.content,
                params=case.query,
                timeout=10,
            )
        else:
            response = httpx.request(
                case.method.upper(),
                url,
                headers=headers,
                json=case.json if case.body is None else case.body(),
                params=case.query,
                timeout=10,
            )
        assert response.status_code == case.status, response.text
        assert response.headers["content-type"] == "application/json"
        return response, response.json()
    with httpx.stream(case.method.upper(), url, headers=headers, timeout=10) as response:
        assert response.status_code == case.status
        assert response.headers["content-type"].startswith("text/event-stream")
        return response, {"events": _read_events(response, case.stream_events)}


@pytest.mark.parametrize("case", CASES, ids=[case.name for case in CASES])
def test_the_running_api_matches_the_document(running_hub: RunningHub, case: Case) -> None:
    document = load_document()
    params = dict(case.params)
    if case.before is not None:
        params |= case.before(running_hub) or {}
    _response, body = _call(running_hub, case, running_hub.url + case.path.format(**params))
    validator = Draft202012Validator(_schema(document, case))
    bodies = body["events"] if case.stream_events else [body]
    if case.stream_events:
        assert len(bodies) == case.stream_events, "the stream ended early"
    for one in bodies:
        errors = sorted(validator.iter_errors(one), key=lambda e: e.path)
        assert not errors, "\n".join(f"{list(e.path)}: {e.message}" for e in errors)
    if case.check is not None:
        case.check(body)
    if case.remember is not None:
        SEEN[case.remember] = body


def test_every_documented_operation_has_a_case() -> None:
    document = load_document()
    documented = {(method, path) for path, item in document["paths"].items() for method in item}
    tested = {(case.method, case.path) for case in CASES}
    assert documented - tested == set(), "add a contract case for each new operation"
    assert tested - documented == set(), "a case calls an operation the document doesn't list"


def test_every_documented_error_status_has_a_case() -> None:
    document = load_document()
    tested = {(case.method, case.path, str(case.status)) for case in CASES}
    for path, item in document["paths"].items():
        for method, operation in item.items():
            for status in operation["responses"]:
                if status == "500":
                    continue  # tested by forcing a failure in test_api.py
                assert (method, path, status) in tested, f"no case for {method} {path} {status}"


# --- The document itself ----------------------------------------------------


def test_the_document_in_the_repo_is_up_to_date() -> None:
    assert DOCUMENT_FILE.read_text(encoding="utf-8") == render(openapi_document()), (
        "docs/api/openapi.json is out of date. Run `make openapi`."
    )


def test_the_running_api_serves_the_same_document(running_hub: RunningHub) -> None:
    response = httpx.get(running_hub.url + OPENAPI_PATH, timeout=10)
    assert response.status_code == 200
    assert response.json() == load_document()


def test_every_route_is_under_api_v1() -> None:
    document = load_document()
    assert document["paths"]
    for path in document["paths"]:
        assert path.startswith(f"{API_PREFIX}/"), path


def test_every_operation_has_a_stable_id_and_typed_responses() -> None:
    document = load_document()
    ids = []
    for item in document["paths"].values():
        for method, operation in item.items():
            assert method in METHODS
            ids.append(operation["operationId"])
            for status, response in operation["responses"].items():
                content = response["content"]
                if status == "200" and "text/event-stream" in content:
                    data = content["text/event-stream"]["itemSchema"]["properties"]["data"]
                    schema = data["contentSchema"]
                else:
                    schema = content["application/json"]["schema"]
                assert "$ref" in schema, f"{operation['operationId']} {status} isn't a model"
                if not status.startswith("2"):
                    assert schema["$ref"] == "#/components/schemas/ErrorResponse"
    assert len(ids) == len(set(ids))


def test_every_model_forbids_extra_fields() -> None:
    for name, schema in load_document()["components"]["schemas"].items():
        if schema.get("type") == "object" or "properties" in schema:
            assert schema.get("additionalProperties") is False, name
