"""The ready check (#28, FR-03, FR-02): beans, filter, water and cup before every brew.

The integration tests go through the API on a simulated xBloom Studio, as the
ticket's "How to test" asks: a brew with no passed check and no override is
refused before the machine is touched; an override is logged with who gave it
and from which surface; a queued brew asks again when its turn comes. The rest
check that an override can never come from an AI path, in core and through the
API, and that an answer counts for one brew only. All values are fake, and
nothing reaches xBloom or a machine.
"""

import asyncio
from collections.abc import Iterator, Mapping
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from finjan.api.app import API_PREFIX, create_app
from finjan.core.activity import (
    DONE,
    ActivityAction,
    ActivityEntry,
    ActivitySource,
    AiName,
    Surface,
    list_activity,
)
from finjan.core.brewing import Brewer, BrewFailure, list_brews
from finjan.core.brewing.queue import BrewQueue, RequestStatus
from finjan.core.errors import (
    BrewNotStartedError,
    ErrorCode,
    ReadyCheckNeedsAPersonError,
    ReadyCheckNotAskedError,
)
from finjan.core.hub import Hub
from finjan.core.ready import (
    CHECK_FIRST,
    NOT_ANSWERED,
    OVERRIDE_SURFACES,
    ReadyAnswer,
    ReadyGate,
    ReadyItem,
    SaidBy,
    accept_answer,
    not_ready_message,
)
from finjan.driver.simulator import SimulatedDriver
from tests.fake_hub import (
    FROM_PI,
    PI,
    READY,
    READY_BODY,
    SeededHub,
    answer_when_asked,
    seeded_hub,
    until_asked,
)

BREWS = f"{API_PREFIX}/brews"
IPHONE = ActivitySource(Surface.IPHONE)
GAHWAJI = ActivitySource(Surface.GAHWAJI, AiName.GEMINI)
OVERRIDE = ReadyAnswer(SaidBy.PERSON, override=True)
NO_CUP = ReadyAnswer(SaidBy.PERSON, frozenset(ReadyItem) - {ReadyItem.CUP})

AI_PATHS = [
    ActivitySource(Surface.GAHWAJI, AiName.GEMINI),
    ActivitySource(Surface.GAHWAJI, AiName.CLAUDE),
    ActivitySource(Surface.MCP, AiName.CLAUDE),
    ActivitySource(Surface.MCP, AiName.CODEX),
    ActivitySource(Surface.WIDGET, AiName.CLAUDE),
    ActivitySource(Surface.ALEXA, AiName.OPENAI),
]
"""Every way a request can come through an AI."""
NOT_A_PERSONS_SCREEN = [*AI_PATHS, ActivitySource(Surface.ALEXA), ActivitySource(Surface.SCHEDULE)]
"""Everywhere an override is refused: every AI path, Alexa's own voice, and the schedule."""


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    return seeded_hub(engine, ready=ReadyGate(answer_within=timedelta(seconds=0.3)))


@pytest.fixture
def client(seeded: SeededHub) -> Iterator[TestClient]:
    with TestClient(create_app(seeded.hub, run_background=False), headers=FROM_PI) as test_client:
        yield test_client


def entries(engine: Engine) -> list[ActivityEntry]:
    """Every entry, oldest first."""
    return list_activity(engine, limit=200)[::-1]


def brew_body(ready: Mapping[str, object] | None) -> dict[str, object]:
    return {"recipe_id": "r-1"} if ready is None else {"recipe_id": "r-1", "ready": ready}


async def queue_behind_a_slow_brew(seeded: SeededHub, ready: ReadyAnswer | None = READY) -> int:
    """Start a slow brew and queue a second behind it. Returns the second's request id."""
    seeded.studio.timing.wall_s_per_s = 0.01
    await seeded.hub.start_brew("r-1", "first", source=PI, ready=READY)
    second = await seeded.hub.start_brew("r-1", "second", source=PI, ready=ready)
    assert second.view.request.status is RequestStatus.WAITING
    return second.view.request.request_id


# --- The integration tests (#28 "How to test") -------------------------------


@pytest.mark.parametrize(
    ("ready", "message"),
    [
        (None, CHECK_FIRST),
        (
            {"said_by": "person", "in_place": ["beans", "filter", "water"]},
            "The cup isn't in place, so Finjan didn't start the brew. "
            "Put them in place, then brew again.",
        ),
        ({"said_by": "person"}, None),
    ],
    ids=["no answer", "no cup", "nothing in place"],
)
def test_a_brew_with_no_passed_check_or_override_is_refused_before_the_machine(
    seeded: SeededHub,
    client: TestClient,
    engine: Engine,
    ready: dict[str, object] | None,
    message: str | None,
) -> None:
    response = client.post(BREWS, json=brew_body(ready), headers={"Idempotency-Key": "k"})

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "not_ready"
    if message is not None:
        assert error["message"] == message
    assert seeded.studio.accepted == []
    (brew,) = list_brews(engine)
    assert brew.failure is BrewFailure.NOT_READY
    (entry,) = entries(engine)
    assert (entry.action, entry.outcome) == (ActivityAction.BREW_REQUESTED, ErrorCode.NOT_READY)


def test_a_passed_check_brews_and_is_logged_with_the_request(
    seeded: SeededHub, client: TestClient, engine: Engine
) -> None:
    response = client.post(BREWS, json=brew_body(READY_BODY), headers={"Idempotency-Key": "k"})

    assert response.status_code == 202
    assert response.json()["brew"]["status"] in ("started", "finished")
    assert seeded.studio.accepted == ["load_recipe", "start"]
    (entry,) = entries(engine)
    assert entry.outcome == DONE
    assert entry.detail == "beans, filter, water and cup in place, said by a person"


@pytest.mark.parametrize(("surface", "source"), [("pi", PI), ("iphone", IPHONE)])
def test_an_override_from_a_persons_screen_brews_and_is_logged_with_who_and_where(
    seeded: SeededHub,
    client: TestClient,
    engine: Engine,
    surface: str,
    source: ActivitySource,
) -> None:
    response = client.post(
        BREWS,
        json=brew_body({"said_by": "person", "override": True}),
        headers={"Idempotency-Key": "skip", "Finjan-Surface": surface},
    )

    assert response.status_code == 202, response.text
    assert seeded.studio.accepted == ["load_recipe", "start"]
    (entry,) = entries(engine)
    assert entry.outcome == DONE
    assert entry.source == source
    assert entry.profile == "hakim"
    assert entry.detail == "override for this brew, said by a person"
    assert entry.brew_id == response.json()["brew"]["id"]


def test_a_queued_brew_asks_again_when_its_turn_comes(seeded: SeededHub, engine: Engine) -> None:
    hub = seeded.hub

    async def run() -> None:
        # It was asked for with everything in place, but behind another brew.
        request_id = await queue_behind_a_slow_brew(seeded, ready=READY)
        await until_asked(hub, request_id)
        asking = hub.brew_request(request_id)
        assert asking.request.status is RequestStatus.RUNNING
        assert asking.ready_check_answer_by is not None
        assert seeded.studio.accepted.count("start") == 1  # it hasn't started yet

        view = await hub.answer_ready_check(request_id, READY, source=IPHONE)
        assert view.ready_check_answer_by is None
        assert view.brew is not None
        assert view.brew.started_at is not None
        await seeded.studio.wait_until_idle()

    asyncio.run(run())
    assert seeded.studio.accepted.count("start") == 2
    answered = entries(engine)[-1]
    assert (answered.action, answered.outcome, answered.source) == (
        ActivityAction.READY_CHECK_ANSWERED,
        DONE,
        IPHONE,
    )


def test_a_queued_brew_asks_again_through_the_api(seeded: SeededHub, client: TestClient) -> None:
    seeded.studio.timing.wall_s_per_s = 0.01
    client.post(BREWS, json=brew_body(READY_BODY), headers={"Idempotency-Key": "one"})
    waiting = client.post(BREWS, json=brew_body(READY_BODY), headers={"Idempotency-Key": "two"})
    request = waiting.json()
    assert (request["status"], request["ready_check_answer_by"]) == ("waiting", None)
    seeded.studio.timing.wall_s_per_s = 0.0

    path = f"{API_PREFIX}/queue/{request['request_id']}"
    for _ in range(500):
        request = client.get(path).json()
        if request["ready_check_answer_by"]:
            break
        asyncio.run(asyncio.sleep(0.005))
    assert request["status"] == "running"
    assert request["brew"] is None

    answered = client.post(f"{path}/ready", json={"said_by": "person", "override": True})
    assert answered.status_code == 200, answered.text
    assert answered.json()["brew"]["status"] in ("started", "finished")


# --- Only a person can override --------------------------------------------


@pytest.mark.parametrize("source", NOT_A_PERSONS_SCREEN, ids=str)
def test_an_override_from_an_ai_path_is_refused_in_core(source: ActivitySource) -> None:
    with pytest.raises(ReadyCheckNeedsAPersonError):
        accept_answer(OVERRIDE, source)


@pytest.mark.parametrize("surface", sorted(OVERRIDE_SURFACES))
def test_an_override_from_a_persons_own_screen_is_taken(surface: Surface) -> None:
    accept_answer(OVERRIDE, ActivitySource(surface))


@pytest.mark.parametrize("source", [PI, IPHONE, *NOT_A_PERSONS_SCREEN], ids=str)
def test_an_answer_an_ai_decided_alone_is_refused_from_anywhere(source: ActivitySource) -> None:
    for answer in (
        ReadyAnswer(SaidBy.AI, frozenset(ReadyItem)),
        ReadyAnswer(SaidBy.AI, override=True),
    ):
        with pytest.raises(ReadyCheckNeedsAPersonError):
            accept_answer(answer, source)


@pytest.mark.parametrize("source", AI_PATHS, ids=str)
def test_an_ai_can_pass_on_a_persons_check(source: ActivitySource) -> None:
    accept_answer(READY, source)


def test_the_schedule_cant_answer_until_q02() -> None:
    with pytest.raises(ReadyCheckNeedsAPersonError) as caught:
        accept_answer(READY, ActivitySource(Surface.SCHEDULE))
    assert "Q-02" in caught.value.details[0]


@pytest.mark.parametrize(
    ("surface", "ai"),
    [("gahwaji", "gemini"), ("mcp", "claude"), ("widget", "claude"), ("alexa", "openai")],
)
def test_an_ai_origin_override_is_refused_by_the_api_and_nothing_is_queued(
    seeded: SeededHub, client: TestClient, engine: Engine, surface: str, ai: str
) -> None:
    # The request even says a person asked: an AI path still can't carry an override.
    response = client.post(
        BREWS,
        json=brew_body({"said_by": "person", "in_place": [], "override": True}),
        headers={"Idempotency-Key": "ai-skip", "Finjan-Surface": surface, "Finjan-AI": ai},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ready_check_needs_a_person"
    assert client.get(f"{API_PREFIX}/queue").json()["busy"] is False
    assert list_brews(engine) == []
    assert seeded.studio.accepted == []
    (entry,) = entries(engine)
    assert (entry.action, entry.outcome, entry.source.ai) == (
        ActivityAction.BREW_REQUESTED,
        ErrorCode.READY_CHECK_NEEDS_A_PERSON,
        AiName(ai),
    )


def test_an_ai_origin_override_at_a_queued_brews_turn_is_refused_and_it_keeps_asking(
    seeded: SeededHub, engine: Engine
) -> None:
    hub = seeded.hub

    async def run() -> None:
        request_id = await queue_behind_a_slow_brew(seeded)
        await until_asked(hub, request_id)
        with pytest.raises(ReadyCheckNeedsAPersonError):
            await hub.answer_ready_check(request_id, OVERRIDE, source=GAHWAJI)
        assert hub.brew_request(request_id).ready_check_answer_by is not None
        # A person's word through the same AI is taken.
        view = await hub.answer_ready_check(request_id, READY, source=GAHWAJI)
        assert view.brew is not None
        assert view.brew.started_at is not None
        await seeded.studio.wait_until_idle()

    asyncio.run(run())
    logged = [(e.action, e.outcome) for e in entries(engine) if e.source == GAHWAJI]
    assert logged == [
        (ActivityAction.READY_CHECK_OVERRIDDEN, ErrorCode.READY_CHECK_NEEDS_A_PERSON),
        (ActivityAction.READY_CHECK_ANSWERED, DONE),
    ]


def test_an_override_at_a_queued_brews_turn_is_logged_with_its_surface(
    seeded: SeededHub, engine: Engine
) -> None:
    hub = seeded.hub

    async def run() -> int:
        request_id = await queue_behind_a_slow_brew(seeded, ready=None)
        view = await answer_when_asked(hub, request_id, OVERRIDE, source=PI)
        assert view.brew is not None
        await seeded.studio.wait_until_idle()
        return view.brew.id

    brew_id = asyncio.run(run())
    entry = entries(engine)[-1]
    assert (entry.action, entry.outcome, entry.source, entry.brew_id, entry.detail) == (
        ActivityAction.READY_CHECK_OVERRIDDEN,
        DONE,
        PI,
        brew_id,
        "override for this brew, said by a person",
    )


# --- One brew at a time, and nobody answering --------------------------------


def test_an_override_counts_for_one_brew_only(seeded: SeededHub, client: TestClient) -> None:
    skip = brew_body({"said_by": "person", "override": True})
    assert client.post(BREWS, json=skip, headers={"Idempotency-Key": "skip"}).status_code == 202
    while client.get(f"{API_PREFIX}/queue").json()["busy"]:
        asyncio.run(asyncio.sleep(0.005))

    again = client.post(BREWS, json=brew_body(None), headers={"Idempotency-Key": "next"})
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "not_ready"
    assert seeded.studio.accepted.count("start") == 1


def test_a_queued_brew_nobody_answers_doesnt_start_and_the_queue_goes_on(
    seeded: SeededHub,
) -> None:
    hub = seeded.hub

    async def run() -> None:
        request_id = await queue_behind_a_slow_brew(seeded)
        third = await hub.start_brew("r-1", "third", source=PI, ready=READY)
        await until_asked(hub, request_id)
        with pytest.raises(BrewNotStartedError) as caught:
            # Waits out the 0.3 s the fixture gives a person to answer.
            await hub.answer_ready_check(request_id, NO_CUP, source=PI)
        assert caught.value.code is ErrorCode.NOT_READY
        assert caught.value.message == not_ready_message(NO_CUP)
        # The third gets its turn, and asks too; nobody answers it.
        third_id = third.view.request.request_id
        await until_asked(hub, third_id)
        async with asyncio.timeout(5):
            while hub.brew_request(third_id).request.status is not RequestStatus.DONE:
                await asyncio.sleep(0.01)
        view = hub.brew_request(third_id)
        assert view.brew is not None
        assert (view.brew.failure, view.brew.message) == (BrewFailure.NOT_READY, NOT_ANSWERED)

    asyncio.run(run())
    assert seeded.studio.accepted.count("start") == 1
    assert hub.brew_queue().busy is False


def test_answering_a_request_that_isnt_asking_is_refused(seeded: SeededHub) -> None:
    hub = seeded.hub

    async def run() -> None:
        request_id = await queue_behind_a_slow_brew(seeded)
        with pytest.raises(ReadyCheckNotAskedError):
            await hub.answer_ready_check(request_id, READY, source=PI)  # still waiting
        await answer_when_asked(hub, request_id)
        await seeded.studio.wait_until_idle()

    asyncio.run(run())


def test_the_hub_wont_brew_on_a_queue_that_skips_the_ready_check(engine: Engine) -> None:
    seeded = seeded_hub(engine)
    skipping = BrewQueue(Brewer(engine, SimulatedDriver()))
    with pytest.raises(TypeError, match="ready check"):
        Hub(engine, seeded.hub._sync, seeded.machine, queue=skipping)


def test_a_brew_the_hub_didnt_ask_for_doesnt_start(engine: Engine) -> None:
    seeded = seeded_hub(engine)
    gate = ReadyGate()
    brewer = Brewer(engine, seeded.driver, ready_check=gate)

    async def run() -> None:
        run = await brewer.brew("r-1")
        assert run.started.failure is BrewFailure.NOT_READY
        assert run.started.message == CHECK_FIRST

    asyncio.run(run())
    assert seeded.studio.accepted == []


@pytest.mark.parametrize(
    ("answer", "text"),
    [
        (NO_CUP, "The cup isn't in place"),
        (ReadyAnswer(SaidBy.PERSON, frozenset({ReadyItem.CUP})), "The beans, filter and water"),
        (ReadyAnswer(SaidBy.PERSON, frozenset({ReadyItem.BEANS, ReadyItem.CUP})), "filter and"),
    ],
)
def test_the_not_ready_message_names_what_is_missing(answer: ReadyAnswer, text: str) -> None:
    assert text in not_ready_message(answer)
    assert answer.passed is False
    assert answer.detail.startswith("missing: ")
