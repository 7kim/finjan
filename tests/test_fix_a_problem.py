"""Fix a problem (#73): what Gahwaji is told about a brew that failed on the simulator."""

import asyncio
import contextlib
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine

from finjan.core.activity import ActivitySource, Surface
from finjan.core.beans import BagDraft
from finjan.core.brewing.history import BrewFailure, BrewStatus, StopReason, update_brew
from finjan.core.errors import CoreError
from finjan.core.profiles import BROTHER, HAKIM
from finjan.core.secrets import uninstall_log_redaction
from finjan.driver.interface import CommandRefusal
from finjan.driver.simulator.studio import SimulatedStudio
from tests.fake_hub import PI, READY, SeededHub, seeded_hub
from tests.test_chat import ask, connect, secret_for, told

IPHONE = ActivitySource(Surface.IPHONE)


@pytest.fixture
def seeded(engine: Engine, tmp_path: Path) -> Iterator[SeededHub]:
    path = tmp_path / "secrets.toml"
    path.write_text("")
    path.chmod(0o600)
    seeded = seeded_hub(engine, secrets_path=path)
    connect(seeded)
    yield seeded
    uninstall_log_redaction()


def brew(seeded: SeededHub, key: str = "one", profile: str = HAKIM) -> None:
    async def run() -> None:
        with contextlib.suppress(CoreError):
            await seeded.hub.start_brew("r-1", key, profile, source=IPHONE, ready=READY)
        async with asyncio.timeout(10):
            await seeded.studio.wait_until_idle()
            while seeded.hub.brew_queue().busy:
                await asyncio.sleep(0.01)

    asyncio.run(run())


def data(seeded: SeededHub, profile: str = HAKIM) -> dict[str, Any]:
    ask(seeded, secret_for(seeded, profile), "What went wrong?")
    return told()[1]


def low_water(studio: SimulatedStudio) -> None:
    studio.tank_reads_low()


def refuse_for_water(studio: SimulatedStudio) -> None:
    studio.refuse_next(CommandRefusal.NO_WATER)


@pytest.mark.parametrize(
    ("breaks", "found", "words"),
    [
        (SimulatedStudio.leave_standby, {"kind": "not_on_standby"}, "home screen"),
        (low_water, {"kind": "low_water_warning"}, "water"),
        (refuse_for_water, {"kind": "low_water"}, "water"),
        (
            SimulatedStudio.play_whole_bean_path,
            {"result": "stopped", "stopped_by": "Finjan"},
            "whole beans",
        ),
        (SimulatedStudio.hold_link, {"kind": "machine_held"}, "xBloom app"),
    ],
    ids=["not on standby", "low water", "no water", "whole beans", "held connection"],
)
def test_each_failure_goes_with_its_reason_and_the_log(
    seeded: SeededHub, breaks: Callable[[SimulatedStudio], None], found: dict[str, str], words: str
) -> None:
    breaks(seeded.studio)
    brew(seeded)
    before = seeded.hub.activity()
    known = data(seeded)
    newest = known["newest_brews"][0]
    assert found.items() <= newest.items()
    assert words in newest["problem"]
    [asked] = [
        entry for entry in known["log_around_newest_problem"] if entry["action"] == "brew_requested"
    ]
    assert asked["by"] == "iphone"
    # Each kind a brew can fail with is explained to the AI.
    rules = told()[0]
    assert (newest.get("kind") or "stopped_by Finjan") in rules
    # Explaining changes nothing.
    assert [entry for entry in seeded.hub.activity() if entry.brew_id] == [
        entry for entry in before if entry.brew_id
    ]


def test_the_machines_own_reason_goes_too(seeded: SeededHub) -> None:
    refuse_for_water(seeded.studio)
    brew(seeded)
    assert data(seeded)["newest_brews"][0]["machine_reasons"] == [CommandRefusal.NO_WATER.value]


def test_a_good_brew_is_no_problem(seeded: SeededHub) -> None:
    brew(seeded)
    known = data(seeded)
    assert "log_around_newest_problem" not in known
    assert not {"problem", "kind", "stopped_by"} & set(known["newest_brews"][0])


def test_the_persons_own_stop_is_told_but_is_no_problem(seeded: SeededHub, engine: Engine) -> None:
    brew(seeded)
    [done] = seeded.hub.brews()
    update_brew(engine, done.id, status=BrewStatus.STOPPED, stop_reason=StopReason.PERSON)
    known = data(seeded)
    assert known["newest_brews"][0]["stopped_by"] == "the person"
    assert "log_around_newest_problem" not in known


def test_only_the_persons_own_log_near_the_problem_goes(
    seeded: SeededHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    hub = seeded.hub
    now = datetime.now(UTC)
    monkeypatch.setattr(hub, "_clock", lambda: now - timedelta(hours=1))
    hub.add_bean_bag(BagDraft("Long before", 250), source=PI)
    monkeypatch.setattr(hub, "_clock", lambda: now)
    hub.add_bean_bag(BagDraft("From Someone", 250), source=PI)
    seeded.studio.hold_link()
    brew(seeded)
    log = data(seeded)["log_around_newest_problem"]
    assert [entry["action"] for entry in log].count("bean_bag_added") == 1
    assert "Someone" not in str(log)
    assert "log_around_newest_problem" not in data(seeded, BROTHER)


def test_every_kind_the_machine_or_a_check_causes_is_explained(seeded: SeededHub) -> None:
    data(seeded)
    rules = told()[0]
    # These bring their own full message, which names the recipe or the fault.
    plain = {
        BrewFailure.NO_LOCAL_COPY,
        BrewFailure.NOT_BREWABLE,
        BrewFailure.LIMITS,
        BrewFailure.MACHINE_BUSY,
        BrewFailure.MACHINE_REFUSED,
        BrewFailure.MACHINE_ERROR,
        BrewFailure.RECIPE_NOT_SUPPORTED,
        BrewFailure.DRIVER_ERROR,
    }
    assert [kind for kind in BrewFailure if kind not in plain and kind.value not in rules] == []
