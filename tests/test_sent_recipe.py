"""A recipe sent from the iPhone to the Pi (#179), through the real brew action."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from finjan.core.activity import ActivityAction, ActivitySource, Surface
from finjan.core.brewing import BrewStatus
from finjan.core.errors import (
    BrewNotStartedError,
    NameTapOnlyOnThePiError,
    ProfileKeepsNothingError,
    RecipeChangedError,
    SentRecipeGoneError,
)
from finjan.core.profiles import GUEST, HAKIM
from finjan.core.sent_recipe import WAITS_FOR, SentRecipe
from finjan.core.storage import SyncedRecipeRow
from finjan.core.sync import RecipeNotBrewableError
from tests.fake_hub import PI, READY, SeededHub, seeded_hub

IPHONE = ActivitySource(Surface.IPHONE)


@pytest.fixture
def seeded(engine: Engine) -> SeededHub:
    return seeded_hub(engine)


def send(seeded: SeededHub) -> SentRecipe:
    version = seeded.hub.recipe("r-1").changed_at.replace(tzinfo=UTC)
    seeded.hub.send_recipe(HAKIM, "r-1", version, source=IPHONE)
    return waiting(seeded)[0]


def waiting(seeded: SeededHub) -> tuple[SentRecipe, bool]:
    state = seeded.hub.sent_recipe(HAKIM)
    assert state is not None
    return state


def change_the_saved_recipe(engine: Engine) -> None:
    """As a sync does when the recipe was edited in the xBloom app."""
    with Session(engine) as session:
        row = session.query(SyncedRecipeRow).filter_by(account_recipe_id="r-1").one()
        row.recipe = {**row.recipe, "grind": row.recipe["grind"] + 5}
        row.changed_at = datetime.now(UTC)
        session.commit()


def logged(seeded: SeededHub) -> list[ActivityAction]:
    return [entry.action for entry in reversed(seeded.hub.activity())]


async def _brewed(seeded: SeededHub) -> None:
    await seeded.studio.wait_until_idle()
    async with asyncio.timeout(5):
        while seeded.hub.brew_queue().busy:
            await asyncio.sleep(0.005)


def test_it_waits_and_the_pi_brews_the_version_that_was_sent(
    seeded: SeededHub, engine: Engine
) -> None:
    hub = seeded.hub
    sent = send(seeded)
    assert hub.brews() == []  # sending starts nothing and queues nothing
    assert not hub.brew_queue().busy
    change_the_saved_recipe(engine)
    assert waiting(seeded) == (sent, True)

    async def run() -> None:
        for _ in range(2):  # a retry with the same key gives the same brew back
            await hub.brew_sent_recipe(HAKIM, sent.id, "k", source=PI, ready=READY)
        with pytest.raises(SentRecipeGoneError):  # a second tap has nothing left to brew
            await hub.brew_sent_recipe(HAKIM, sent.id, "k2", source=PI, ready=READY)
        await _brewed(seeded)

    asyncio.run(run())
    (brew,) = hub.brews()
    assert brew.status is BrewStatus.FINISHED
    assert brew.recipe is not None
    assert brew.recipe["grind"] == sent.recipe.grind != hub.recipe("r-1").recipe.grind
    assert not brew.one_time
    assert hub.sent_recipe(HAKIM) is None
    assert logged(seeded) == [ActivityAction.RECIPE_SENT, ActivityAction.BREW_REQUESTED]


def test_a_new_send_replaces_the_old_one(seeded: SeededHub) -> None:
    old, new = send(seeded), send(seeded)
    with pytest.raises(SentRecipeGoneError):
        asyncio.run(seeded.hub.brew_sent_recipe(HAKIM, old.id, "k", source=PI, ready=READY))
    assert waiting(seeded) == (new, False)
    assert seeded.hub.brews() == []


def test_a_brew_that_didnt_start_leaves_it_waiting(seeded: SeededHub) -> None:
    sent = send(seeded)
    with pytest.raises(BrewNotStartedError):  # no ready check
        asyncio.run(seeded.hub.brew_sent_recipe(HAKIM, sent.id, "k", source=PI))
    assert waiting(seeded) == (sent, False)


def test_it_expires_and_can_be_cancelled(
    seeded: SeededHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    hub = seeded.hub
    send(seeded)
    hub.cancel_sent_recipe(HAKIM, source=IPHONE)
    with pytest.raises(SentRecipeGoneError):
        hub.cancel_sent_recipe(HAKIM, source=IPHONE)
    sent = send(seeded)
    monkeypatch.setattr(hub, "_clock", lambda: datetime.now(UTC) + WAITS_FOR - timedelta(seconds=9))
    assert waiting(seeded)[0] == sent
    monkeypatch.setattr(hub, "_clock", lambda: datetime.now(UTC) + WAITS_FOR)
    with pytest.raises(SentRecipeGoneError):
        asyncio.run(hub.brew_sent_recipe(HAKIM, sent.id, "k", source=PI, ready=READY))
    assert hub.sent_recipe(HAKIM) is None
    actions = logged(seeded)
    assert actions.count(ActivityAction.RECIPE_SEND_EXPIRED) == 1
    assert actions.count(ActivityAction.RECIPE_SEND_CANCELLED) == 2  # done, then refused


def test_the_hub_drops_an_expired_one_when_nobody_looks(
    seeded: SeededHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    hub = seeded.hub
    send(seeded)
    monkeypatch.setattr(hub, "_clock", lambda: datetime.now(UTC) + WAITS_FOR)
    naps = 0

    async def nap(_: float) -> None:
        nonlocal naps
        naps += 1
        if naps == 2:
            raise asyncio.CancelledError

    monkeypatch.setattr(asyncio, "sleep", nap)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(hub._expire_sent_recipes())
    assert logged(seeded)[-1] is ActivityAction.RECIPE_SEND_EXPIRED


def test_what_is_refused(seeded: SeededHub, engine: Engine) -> None:
    hub = seeded.hub
    version = hub.recipe("r-1").changed_at.replace(tzinfo=UTC)
    with pytest.raises(RecipeNotBrewableError):
        hub.send_recipe(HAKIM, "r-2", version, source=IPHONE)
    change_the_saved_recipe(engine)
    with pytest.raises(RecipeChangedError):  # the phone still shows the old version
        hub.send_recipe(HAKIM, "r-1", version, source=IPHONE)
    assert hub.sent_recipe(HAKIM) is None
    with pytest.raises(ProfileKeepsNothingError):
        hub.sent_recipe(GUEST)
    sent = send(seeded)
    with pytest.raises(NameTapOnlyOnThePiError):  # only a tap on the Pi brews it
        asyncio.run(hub.brew_sent_recipe(HAKIM, sent.id, "k", source=IPHONE, ready=READY))


def test_the_pinned_version_still_passes_the_limits(seeded: SeededHub) -> None:
    hub = seeded.hub
    sent = send(seeded)
    hub._sent[HAKIM] = replace(sent, recipe=replace(sent.recipe, grind=500))
    with pytest.raises(BrewNotStartedError):
        asyncio.run(hub.brew_sent_recipe(HAKIM, sent.id, "k", source=PI, ready=READY))
