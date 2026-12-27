"""Who is brewing and each request's place in the queue (#33, FR-02).

Two people and a guest ask for brews from the Pi against the simulated xBloom
Studio: the hub's busy state names whose brew is running, gives each waiting
request its place and who it is for, shows the guest as Guest, and tells each
waiting request whose brew has the machine now. What the Pi and the iPhone
show from it is checked in ``tests/screen`` and ``tests/iphone_app``. All
values are fake, and nothing reaches xBloom or a machine.
"""

import asyncio
from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from finjan.api.app import API_PREFIX, create_app
from finjan.core.brewing.queue import RequestStatus
from finjan.core.hub import GUEST_SHOWN_AS, QueuePerson, queue_person
from finjan.core.profiles import BROTHER, GUEST, HAKIM, get_profile, rename_profile
from tests.fake_hub import FROM_PI, PI, READY, READY_BODY, SeededHub, seeded_hub
from tests.test_profiles import keep_copy

THE_PI = ("127.0.0.1", 50000)
"""The Pi's own touchscreen reaches the hub on the loopback address."""


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    """Hakim has r-1; the brother has his own copy of r-1. The machine brews fast."""
    seeded = seeded_hub(engine)
    keep_copy(engine, BROTHER, "r-1")
    seeded.studio.timing.wall_s_per_s = 0.01
    return seeded


@pytest.fixture
def client(seeded: SeededHub) -> Iterator[TestClient]:
    app = create_app(seeded.hub, run_background=False)
    with TestClient(app, headers=FROM_PI, client=THE_PI) as test_client:
        yield test_client


def ask(client: TestClient, profile: str, key: str) -> dict[str, Any]:
    answer = client.post(
        f"{API_PREFIX}/profiles/{profile}/brews",
        json={"recipe_id": "r-1", "ready": READY_BODY},
        headers={"Idempotency-Key": key},
    )
    assert answer.status_code == 202, answer.text
    body: dict[str, Any] = answer.json()
    return body


def cancel(client: TestClient, profile: str, request_id: int) -> None:
    answer = client.delete(f"{API_PREFIX}/profiles/{profile}/queue/{request_id}")
    assert answer.status_code == 200, answer.text


def wait_until_idle(client: TestClient) -> None:
    for _ in range(2000):
        if not client.get(f"{API_PREFIX}/queue").json()["busy"]:
            return
        asyncio.run(asyncio.sleep(0.005))
    pytest.fail("the brew queue didn't empty")


def test_two_people_and_a_guest_see_names_and_places(client: TestClient) -> None:
    # A guest brews only from the menu Hakim picked (#38).
    assert client.put(f"{API_PREFIX}/profiles/{HAKIM}/guest-menu/r-1").status_code == 200
    running = ask(client, HAKIM, "hakim-1")
    brother = ask(client, BROTHER, "brother-1")
    guest = ask(client, GUEST, "guest-1")

    assert running["status"] == "running"
    assert running["who"] == {"profile": HAKIM, "name": "Hakim", "guest": False}
    assert running["brewing_now"] is None

    hakim_is_brewing = {"profile": HAKIM, "name": "Hakim", "guest": False}
    assert (brother["status"], brother["position"]) == ("waiting", 1)
    assert brother["who"]["profile"] == BROTHER
    assert brother["who"]["guest"] is False
    assert brother["brewing_now"] == hakim_is_brewing
    assert (guest["status"], guest["position"]) == ("waiting", 2)
    assert guest["who"] == {"profile": GUEST, "name": GUEST_SHOWN_AS, "guest": True}
    assert guest["brewing_now"] == hakim_is_brewing

    # The busy state any surface reads: whose brew is running, and each place in line.
    state = client.get(f"{API_PREFIX}/queue").json()
    assert state["busy"] is True
    assert state["running"]["who"] == hakim_is_brewing
    assert [(w["position"], w["who"]["name"]) for w in state["waiting"]] == [
        (1, brother["who"]["name"]),
        (2, "Guest"),
    ]
    assert all(w["brewing_now"] == hakim_is_brewing for w in state["waiting"])

    # One request read alone says the same.
    one = client.get(f"{API_PREFIX}/queue/{guest['request_id']}").json()
    assert (one["position"], one["who"]["name"], one["brewing_now"]) == (
        2,
        "Guest",
        hakim_is_brewing,
    )

    # The brother leaves the queue: the guest moves up to next.
    cancel(client, BROTHER, brother["request_id"])
    moved = client.get(f"{API_PREFIX}/queue/{guest['request_id']}").json()
    assert moved["position"] == 1
    gone = client.get(f"{API_PREFIX}/queue/{brother['request_id']}").json()
    assert (gone["status"], gone["position"], gone["brewing_now"]) == ("cancelled", None, None)
    assert gone["who"]["profile"] == BROTHER

    cancel(client, GUEST, guest["request_id"])
    wait_until_idle(client)
    done = client.get(f"{API_PREFIX}/queue/{running['request_id']}").json()
    assert done["status"] == "done"
    assert done["who"] == hakim_is_brewing
    assert client.get(f"{API_PREFIX}/queue").json() == {
        "busy": False,
        "running": None,
        "waiting": [],
    }


def test_a_renamed_person_shows_by_their_new_name(seeded: SeededHub, engine: Engine) -> None:
    rename_profile(engine, BROTHER, "Omar")
    hub = seeded.hub

    async def run() -> None:
        first = await hub.start_brew("r-1", "brother-first", BROTHER, source=PI, ready=READY)
        second = await hub.start_brew("r-1", "hakim-second", HAKIM, source=PI, ready=READY)
        assert first.view.who == QueuePerson(profile_id=BROTHER, name="Omar", guest=False)
        assert second.view.request.status is RequestStatus.WAITING
        assert second.view.brewing_now == first.view.who
        state = hub.brew_queue()
        assert state.running is not None
        assert state.running.who.name == "Omar"
        assert [w.who.name for w in state.waiting] == ["Hakim"]
        hub.cancel_brew_request(second.view.request.request_id, HAKIM, source=PI)
        await seeded.studio.wait_until_idle()

    asyncio.run(run())


def test_the_guest_always_shows_as_guest(engine: Engine) -> None:
    seeded_hub(engine)
    guest = get_profile(engine, GUEST)
    renamed = {GUEST: replace(guest, name="Visitor Sara")}
    assert queue_person(GUEST, renamed) == QueuePerson(GUEST, "Guest", guest=True)


def test_a_profile_finjan_no_longer_has_shows_by_its_id() -> None:
    assert queue_person("gone", {}) == QueuePerson("gone", "gone", guest=False)
