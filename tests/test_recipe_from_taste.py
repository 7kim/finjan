"""A recipe from a taste description (#75): every card passes the machine's limits."""

import asyncio
from collections.abc import Iterator, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter
from sqlalchemy import Engine

from finjan.core.ai import AiCall, AiMessage, AiReply, AiTool
from finjan.core.ai.gahwaji import Gahwaji
from finjan.core.profiles import HAKIM
from finjan.core.recipes import Recipe, check_recipe, machine_limits
from finjan.core.recipes.model import Bypass, DripperType, Pour, PourPattern
from finjan.core.secrets import uninstall_log_redaction
from tests.fake_hub import FakeAi, SeededHub, seeded_hub
from tests.test_chat import ask, connect, secret_for, told


@pytest.fixture
def seeded(engine: Engine, tmp_path: Path) -> Iterator[SeededHub]:
    path = tmp_path / "secrets.toml"
    path.write_text("")
    path.chmod(0o600)
    seeded = seeded_hub(engine, secrets_path=path)
    connect(seeded)
    yield seeded
    uninstall_log_redaction()


POUR = Pour(80, 92, PourPattern.SPIRAL, 3.0, 10)
GOOD = Recipe("Sweet", DripperType.OMNI, 15, 16, 50, 90, (POUR, POUR, POUR))


def with_pour(**changed: Any) -> Recipe:  # noqa: ANN401
    return replace(GOOD, pours=(replace(POUR, **changed), POUR, POUR))


DESCRIPTIONS = {
    "sweet and light": replace(GOOD, dose_g=30),
    "strong and short": replace(GOOD, ratio=3),
    "bright and fruity": replace(GOOD, grind=90),
    "syrupy, heavy body": replace(GOOD, grinder_speed_rpm=130),
    "no bitterness at all": with_pour(temperature=30),
    "like tea, very clean": with_pour(flow_ml_s=5.0),
    "chocolate and nuts": with_pour(pause_s=90),
    "حلو وخفيف": with_pour(water_ml=20),
    "floral, for a hot day": replace(GOOD, bypass=Bypass(150, "room temperature")),  # type: ignore[arg-type]
    "round, with a long finish": with_pour(pattern=PourPattern.CENTER, agitate_after=True),
}
"""Ten descriptions, each with a first answer that breaks another limit."""


@pytest.mark.parametrize("description", DESCRIPTIONS)
def test_every_card_for_a_taste_passes_the_limits(
    seeded: SeededHub, monkeypatch: pytest.MonkeyPatch, description: str
) -> None:
    bad = DESCRIPTIONS[description]
    assert check_recipe(bad)
    heard: list[str] = []

    async def reply(
        _: FakeAi,
        messages: Sequence[AiMessage],
        *,
        system: str | None = None,
        tools: Sequence[AiTool] = (),
    ) -> AiReply:
        assert system
        assert tools
        heard.append(messages[-1].text)
        recipe = bad if len(heard) == 1 else GOOD
        given = {"recipe": TypeAdapter(Recipe).dump_python(recipe, mode="json")}
        return AiReply("Here you go.", AiCall("save_recipe", given))

    monkeypatch.setattr(FakeAi, "reply", reply)
    secret = secret_for(seeded, HAKIM)
    card = asyncio.run(Gahwaji(seeded.hub).chat(secret, [AiMessage("user", description)])).card
    assert card is not None
    assert card.recipe == GOOD
    assert check_recipe(card.recipe) == ()
    # The AI was told what failed, so it could put it right.
    assert len(heard) == 2
    assert "allowed" in heard[1]
    assert seeded.hub.made_recipes(HAKIM) == []


def test_the_ai_is_told_the_limits_the_check_uses(seeded: SeededHub) -> None:
    ask(seeded, secret_for(seeded, HAKIM))
    rules = told()[0]
    for limit in machine_limits().all_limits().values():
        assert limit.describe() in rules
