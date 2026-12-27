"""Contract tests (NFR-25): the running API against the OpenAPI document in the repo.

The hub is served by uvicorn on a free local port, as on the Pi, and called
over HTTP. Every documented operation has at least one case here, every case
must hit a response the document lists for that operation, and every body
must match that response's schema. A response the document doesn't describe,
or a field it doesn't list, fails the test.

All values are fake, and nothing reaches xBloom or a machine.
"""

import json
import socket
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from jsonschema import Draft202012Validator
from sqlalchemy import Engine

from finjan.api.app import API_PREFIX, OPENAPI_PATH, create_app, openapi_document
from finjan.api.openapi import DOCUMENT_PATH, render
from finjan.core.storage import create_db_engine
from tests.fake_hub import SeededHub, seeded_hub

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


@pytest.fixture(scope="module")
def running_hub(tmp_path_factory: pytest.TempPathFactory) -> Iterator[RunningHub]:
    """The API served by uvicorn on 127.0.0.1, on a hub with made-up recipes."""
    engine: Engine = create_db_engine(tmp_path_factory.mktemp("contract") / "finjan.sqlite3")
    seeded = seeded_hub(engine)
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
        yield RunningHub(url=f"http://127.0.0.1:{port}", seeded=seeded)
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()
        engine.dispose()


# --- The cases --------------------------------------------------------------


@dataclass(frozen=True)
class Case:
    """One call to the running API, and the status it should get."""

    name: str
    method: str
    path: str
    """The path as the document has it, such as ``/api/v1/recipes/{recipe_id}``."""
    status: int
    params: dict[str, str] = field(default_factory=dict)
    before: Callable[[SeededHub], None] | None = None
    check: Callable[[dict[str, Any]], None] | None = None


def _health(body: dict[str, Any]) -> None:
    assert body == {"status": "ok", "hub_version": "0.1.0", "xbloom_py_version": "0.8.0"}


def _machine(body: dict[str, Any]) -> None:
    assert body == {"connected": True, "firmware": "V12.0D.500", "busy": False}


def _recipe_list(body: dict[str, Any]) -> None:
    assert [r["name"] for r in body["recipes"]] == ["House omni", "Odd one"]
    assert [r["brewable"] for r in body["recipes"]] == [True, False]
    assert body["last_sync"]["ok"] is True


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


def _offline(seeded: SeededHub) -> None:
    seeded.account.go_offline()


def _online(seeded: SeededHub) -> None:
    seeded.account.error = None


RECIPE = f"{API_PREFIX}/recipes/{{recipe_id}}"
SYNC = f"{API_PREFIX}/recipes/sync"

CASES = [
    Case("health", "get", f"{API_PREFIX}/health", 200, check=_health),
    Case("machine status", "get", f"{API_PREFIX}/machine", 200, check=_machine),
    Case("list recipes", "get", f"{API_PREFIX}/recipes", 200, check=_recipe_list),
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
]


def _url(case: Case) -> str:
    return case.path.format(**case.params)


def _schema(document: dict[str, Any], case: Case) -> dict[str, Any]:
    operation = document["paths"][case.path][case.method]
    responses = operation["responses"]
    assert str(case.status) in responses, (
        f"{case.method.upper()} {case.path} returned {case.status}, "
        f"which the OpenAPI document doesn't list ({', '.join(responses)})"
    )
    schema: dict[str, Any] = responses[str(case.status)]["content"]["application/json"]["schema"]
    # Resolve "#/components/..." against the whole document.
    return {**schema, "components": document["components"]}


@pytest.mark.parametrize("case", CASES, ids=[case.name for case in CASES])
def test_the_running_api_matches_the_document(running_hub: RunningHub, case: Case) -> None:
    document = load_document()
    if case.before is not None:
        case.before(running_hub.seeded)
    response = httpx.request(case.method.upper(), running_hub.url + _url(case), timeout=10)
    assert response.status_code == case.status, response.text
    assert response.headers["content-type"] == "application/json"
    body = response.json()
    errors = sorted(
        Draft202012Validator(_schema(document, case)).iter_errors(body), key=lambda e: e.path
    )
    assert not errors, "\n".join(f"{list(e.path)}: {e.message}" for e in errors)
    if case.check is not None:
        case.check(body)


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
                schema = response["content"]["application/json"]["schema"]
                assert "$ref" in schema, f"{operation['operationId']} {status} isn't a model"
                if not status.startswith("2"):
                    assert schema["$ref"] == "#/components/schemas/ErrorResponse"
    assert len(ids) == len(set(ids))


def test_every_model_forbids_extra_fields() -> None:
    for name, schema in load_document()["components"]["schemas"].items():
        if schema.get("type") == "object" or "properties" in schema:
            assert schema.get("additionalProperties") is False, name
