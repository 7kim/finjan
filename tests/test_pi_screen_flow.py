"""The touchscreen's flow (#20), call by call, on a simulated xBloom Studio.

Each test makes the calls the Pi screen makes, in its order: list the
recipes, ask for a brew with a new idempotency key, then read the request
until it leaves the queue. It checks the answer carries what the screen
shows: started, finished or failed with the machine's reason, and the plain
messages for the home screen, a held link, low water, the firmware and a
busy machine. It also times a tap's reads and a brew start (NFR-19). Every
value is fake, and nothing reaches a machine or xBloom.
"""

import re
import time
import uuid
from collections.abc import Iterator
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from finjan.api.app import API_PREFIX, create_app
from finjan.driver.interface import BrewErrorReason
from tests.fake_hub import FROM_PI, READY_BODY, SeededHub, seeded_hub

BREWABLE_ID = "r-1"
TAP_S = 1.0
"""A tap shows a response within 1 second (NFR-19)."""
START_S = 5.0
"""A confirmed brew reaches an idle machine within 5 seconds (NFR-19)."""


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    return seeded_hub(engine)


@pytest.fixture
def client(seeded: SeededHub) -> Iterator[TestClient]:
    with TestClient(create_app(seeded.hub, run_background=False), headers=FROM_PI) as test_client:
        yield test_client


def tap_brew(
    client: TestClient, recipe_id: str = BREWABLE_ID, *, brew_on_low_water: bool = False
) -> httpx2.Response:
    """What the screen sends on a tap of Brew: a new key for each tap, and the ready
    check the person ticked (#28). ``brew_on_low_water`` is a tap of Brew anyway (#39)."""
    ready = {**READY_BODY, "brew_on_low_water": True} if brew_on_low_water else READY_BODY
    response: httpx2.Response = client.post(
        f"{API_PREFIX}/brews",
        json={"recipe_id": recipe_id, "ready": ready},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    return response


def follow(client: TestClient, request: dict[str, Any]) -> dict[str, Any]:
    """Read the request, as the screen does each second, until it leaves the queue.

    When a queued brew's turn comes and it asks the ready check again, the
    person ticks all four and taps Brew, as on the screen's turn view (#28).
    """
    deadline = time.monotonic() + 10
    while request["status"] in ("waiting", "running"):
        assert time.monotonic() < deadline, request
        if request.get("ready_check_answer_by"):
            answer = client.post(
                f"{API_PREFIX}/queue/{request['request_id']}/ready", json=READY_BODY
            )
            assert answer.status_code == 200, answer.text
            request = answer.json()
            continue
        time.sleep(0.01)
        answer = client.get(f"{API_PREFIX}/queue/{request['request_id']}")
        assert answer.status_code == 200
        request = answer.json()
    return request


def test_the_list_shows_every_synced_recipe(client: TestClient) -> None:
    recipes = client.get(f"{API_PREFIX}/recipes").json()["recipes"]
    by_id = {recipe["id"]: recipe for recipe in recipes}
    assert by_id["r-1"]["brewable"] is True
    assert by_id["r-2"]["brewable"] is False
    assert by_id["r-2"]["not_brewable_reason"]


def test_a_tap_on_brew_starts_and_finishes(seeded: SeededHub, client: TestClient) -> None:
    answer = tap_brew(client)
    assert answer.status_code == 202
    request = answer.json()
    assert request["brew"]["status"] in ("started", "finished")
    assert request["brew"]["ok"] is True

    done = follow(client, request)
    assert done["status"] == "done"
    brew = done["brew"]
    assert brew["status"] == "finished"
    assert brew["grams"] is not None
    assert brew["seconds"] is not None
    assert brew["firmware_warning"] is None
    assert seeded.studio.accepted == ["load_recipe", "start"]


def test_a_tap_reads_answer_within_a_second(client: TestClient) -> None:
    for path in ("/recipes", "/machine", "/queue", "/brews?limit=1"):
        began = time.monotonic()
        assert client.get(f"{API_PREFIX}{path}").status_code == 200
        assert time.monotonic() - began < TAP_S, path


def test_a_confirmed_brew_reaches_an_idle_machine_within_five_seconds(
    seeded: SeededHub, client: TestClient
) -> None:
    seeded.studio.timing.wall_s_per_s = 0.01
    began = time.monotonic()
    answer = tap_brew(client)
    took = time.monotonic() - began
    assert answer.status_code == 202
    # The answer comes once the machine has started the brew (decision 0016).
    assert "start" in seeded.studio.accepted
    assert took < START_S
    follow(client, answer.json())


def test_off_the_home_screen_asks_to_go_back(seeded: SeededHub, client: TestClient) -> None:
    seeded.studio.leave_standby()
    answer = tap_brew(client)
    assert answer.status_code == 409
    error = answer.json()["error"]
    assert error["code"] == "not_on_standby"
    assert "Go back to the home screen on the machine" in error["message"]


def test_a_held_link_names_the_other_device(seeded: SeededHub, client: TestClient) -> None:
    seeded.studio.hold_link()
    answer = tap_brew(client)
    assert answer.status_code == 409
    error = answer.json()["error"]
    assert error["code"] == "machine_held"
    assert "held by another device" in error["message"]
    assert "xBloom app" in error["message"]


def test_low_water_says_how_much_is_needed(seeded: SeededHub, client: TestClient) -> None:
    seeded.studio.water_low = True
    answer = tap_brew(client)
    assert answer.status_code == 409
    error = answer.json()["error"]
    # The hub warns first (#39): the recipe needs more than a low tank has left.
    assert error["code"] == "low_water_warning"
    assert re.search(r"needs \d+(\.\d+)? ml", error["message"])
    assert "about 270 ml left" in error["message"]
    # Brew anyway: the simulator's machine still refuses for water, with the water needed.
    answer = tap_brew(client, brew_on_low_water=True)
    assert answer.status_code == 409
    error = answer.json()["error"]
    assert error["code"] == "low_water"
    assert re.search(r"needs \d+(\.\d+)? ml", error["message"])
    assert "Fill the tank" in error["message"]


def test_untested_firmware_is_warned_about_with_the_result(
    seeded: SeededHub, client: TestClient
) -> None:
    seeded.studio.firmware_version = "V12.0D.410"
    done = follow(client, tap_brew(client).json())
    brew = done["brew"]
    assert brew["firmware"] == "V12.0D.410"
    assert "V12.0D.500" in brew["firmware_warning"]
    # The home screen keeps the warning from the newest brew.
    newest = client.get(f"{API_PREFIX}/brews", params={"limit": 1}).json()["brews"][0]
    assert newest["firmware_warning"] == brew["firmware_warning"]


def test_a_machine_fault_shows_the_machine_s_reason(seeded: SeededHub, client: TestClient) -> None:
    seeded.studio.fault_at_pour(1, BrewErrorReason.NO_BEANS)
    done = follow(client, tap_brew(client).json())
    brew = done["brew"]
    assert brew["status"] == "failed"
    assert brew["failure"] == "machine_error"
    assert brew["message"]
    assert brew["machine_reasons"]


def test_a_busy_machine_shows_busy_and_the_next_brew_waits(
    seeded: SeededHub, client: TestClient
) -> None:
    seeded.studio.timing.wall_s_per_s = 0.01
    first = tap_brew(client).json()
    assert client.get(f"{API_PREFIX}/machine").json()["busy"] is True
    queue = client.get(f"{API_PREFIX}/queue").json()
    assert queue["busy"] is True

    second = tap_brew(client)
    assert second.status_code == 202
    waiting = second.json()
    assert waiting["status"] == "waiting"
    assert waiting["position"] == 1

    assert follow(client, first)["brew"]["status"] == "finished"
    assert follow(client, waiting)["brew"]["status"] == "finished"
    assert client.get(f"{API_PREFIX}/queue").json()["busy"] is False


def test_a_waiting_brew_can_be_cancelled_from_the_screen(
    seeded: SeededHub, client: TestClient
) -> None:
    seeded.studio.timing.wall_s_per_s = 0.01
    first = tap_brew(client).json()
    waiting = tap_brew(client).json()
    cancelled = client.delete(f"{API_PREFIX}/queue/{waiting['request_id']}")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    follow(client, first)
    assert seeded.studio.accepted.count("start") == 1


def test_try_again_with_the_same_key_never_brews_twice(
    seeded: SeededHub, client: TestClient
) -> None:
    # "Try again" appears only when the hub didn't answer; it resends the same key.
    key = str(uuid.uuid4())
    body = {"recipe_id": BREWABLE_ID, "ready": READY_BODY}
    first = client.post(f"{API_PREFIX}/brews", json=body, headers={"Idempotency-Key": key})
    again = client.post(f"{API_PREFIX}/brews", json=body, headers={"Idempotency-Key": key})
    assert first.json()["request_id"] == again.json()["request_id"]
    follow(client, again.json())
    assert seeded.studio.accepted.count("start") == 1
