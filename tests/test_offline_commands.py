"""The commands the Pi answers with no AI (#90, FR-45). No test here may ask one."""

import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine

from finjan.core.activity import ActivitySource, Surface
from finjan.core.ai import AiMessage
from finjan.core.ai.gahwaji import ChatReply, Gahwaji
from finjan.core.ai.offline import Command, command_in
from finjan.core.brewing import BrewStatus
from finjan.core.brewing.brew import BrewNotRunningError
from finjan.core.errors import AiUnavailableError, NoUsualError
from finjan.core.profiles import BROTHER, HAKIM
from finjan.core.secrets import uninstall_log_redaction
from finjan.core.sync.local import RecipeNotBrewableError
from tests.fake_hub import PI, READY, FakeAi, SeededHub, seeded_hub
from tests.test_chat import connect, secret_for
from tests.test_stop_brew import SLOW, ended, start_hakims_brew

NAMES = {"r-1": "V60, Light!", "r-2": "قهوة الصَّباح", "r-3": "Twice", "r-4": "twice"}


@pytest.mark.parametrize(
    ("text", "command"),
    [
        ("Brew my usual", Command("brew")),
        ("  make me MY USUAL. ", Command("brew")),
        ("Brew one cup of my usual.", Command("brew")),  # the skill's own sentence
        ("حضّر قهوتي المعتادة", Command("brew")),
        ("حضّر كوبًا واحدًا من قهوتي المعتادة.", Command("brew")),
        ("brew v60 light", Command("brew", "r-1")),
        ("حضر قهوه الصباح", Command("brew", "r-2")),
        ("Stop!", Command("stop")),
        ("أوقف التحضير", Command("stop")),
        ("What\u2019s next?", Command("next")),
        ("ما التالي؟", Command("next")),
        ("brew twice", None),  # two recipes, so Finjan doesn't guess
        ("brew v60", None),
        ("brew", None),
        ("v60 light", None),
        ("Don't brew my usual", None),
        ("Why did my brew stop?", None),
        ("؟", None),
    ],
)
def test_only_the_fixed_phrases_are_commands(text: str, command: Command | None) -> None:
    assert command_in(text, NAMES) == command


@pytest.fixture
def seeded(engine: Engine, tmp_path: Path) -> Iterator[SeededHub]:
    path = tmp_path / "secrets.toml"
    path.write_text("")
    path.chmod(0o600)
    seeded = seeded_hub(engine, secrets_path=path)
    connect(seeded)
    FakeAi.told.clear()
    yield seeded
    assert FakeAi.told == []
    uninstall_log_redaction()


@pytest.fixture
def secret(seeded: SeededHub) -> str:
    return secret_for(seeded, HAKIM)


async def say(gahwaji: Gahwaji, secret: str, text: str) -> ChatReply:
    return await gahwaji.chat(secret, [AiMessage("user", text)])


def test_the_usual_brews_from_its_card_with_no_ai(seeded: SeededHub, secret: str) -> None:
    gahwaji, hub = Gahwaji(seeded.hub), seeded.hub
    with pytest.raises(NoUsualError):
        asyncio.run(say(gahwaji, secret, "Brew my usual"))
    hub.set_usual(HAKIM, "r-1", source=PI)

    async def brew() -> None:
        card = (await say(gahwaji, secret, "حضّر قهوتي المعتادة")).card
        assert card is not None
        assert (card.tool, card.recipe_id, hub.brews()) == ("brew", "r-1", [])
        done = await gahwaji.confirm(secret, card.id, "tap", READY)
        assert done.brew is not None

    asyncio.run(brew())
    assert len(hub.brews()) == 1
    assert hub.activity(limit=1)[0].source == ActivitySource(Surface.IPHONE)


def test_a_recipe_over_the_limits_gets_no_card(seeded: SeededHub, secret: str) -> None:
    bad = next(r for r in seeded.hub.profile_recipes(HAKIM).recipes if not r.brewable)
    with pytest.raises(RecipeNotBrewableError):
        asyncio.run(say(Gahwaji(seeded.hub), secret, f"brew {bad.name}"))


def test_next_and_stop_reach_the_running_brew(
    seeded: SeededHub, secret: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    seeded.studio.timing.wall_s_per_s = SLOW
    gahwaji, hub = Gahwaji(seeded.hub), seeded.hub
    brother = secret_for(seeded, BROTHER)

    async def scene() -> None:
        assert (await say(gahwaji, secret, "stop")).did == "nothing_to_stop"
        brew_id = await start_hakims_brew(hub)
        queue = (await say(gahwaji, brother, "what's next")).queue
        assert queue is not None
        assert queue.running is not None
        assert queue.running.who.profile_id == HAKIM
        assert (await say(gahwaji, brother, "stop")).did == "nothing_to_stop"
        assert "stop" not in seeded.studio.received
        assert (await say(gahwaji, secret, "أوقف")).did == "stopped"
        assert (await ended(hub, brew_id)).status is BrewStatus.STOPPED

        async def just_ended(*_: object, **__: object) -> None:
            raise BrewNotRunningError(brew_id)

        await start_hakims_brew(hub, "again")
        monkeypatch.setattr(hub, "stop_brew_from_this_phone", just_ended)
        assert (await say(gahwaji, secret, "stop")).did == "nothing_to_stop"

    asyncio.run(scene())


def test_any_other_question_still_needs_the_ai(
    seeded: SeededHub, secret: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def unreachable(*_: object, **__: object) -> None:
        raise AiUnavailableError

    monkeypatch.setattr(FakeAi, "reply", unreachable)
    with pytest.raises(AiUnavailableError):
        asyncio.run(say(Gahwaji(seeded.hub), secret, "Which beans suit a V60?"))
