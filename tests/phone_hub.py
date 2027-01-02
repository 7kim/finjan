"""A hub to open the phone app on: a simulated machine, made-up data, a temporary database.

The browser test starts it (``web/playwright.config.ts``). To look at the app by hand::

    uv run python -m tests.phone_hub 8000

Requests from this computer count as the Pi's own, so a test makes its own sign-in code. A
test that is a phone says so with ``X-Forwarded-For``, which uvicorn trusts from this computer.

``POST /test/machine`` sets the simulated machine for a test, such as ``{"reads_low": 40}``. Each
call starts from a machine that is ready, so a test only says what is different.
"""

import asyncio
import sys
import tempfile
from contextlib import suppress
from dataclasses import replace
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict

from finjan.api.app import create_app
from finjan.core.errors import CoreError
from finjan.core.ready import ReadyAnswer, SaidBy
from finjan.core.secrets.setup import secrets_text, write_new_secrets_file
from finjan.core.storage import create_db_engine
from finjan.core.tank import TANK_ML
from finjan.driver.interface import BrewErrorReason
from tests.fake_hub import (
    BREWABLE,
    FAKE_EMAIL,
    FAKE_PASSWORD,
    PI,
    SeededHub,
    hold_water,
    seeded_hub,
)

MORE = tuple(
    replace(BREWABLE, account_id=f"r-{number}", name=name)
    for number, name in ((3, "Pink bourbon"), (4, "Ethiopia Yirgacheffe Aricha, washed"))
)
"""Recipes beside the usual, one with a long name."""


class Machine(BaseModel):
    """What is different about the simulated machine."""

    model_config = ConfigDict(extra="forbid")

    pace: float = 0
    """Real seconds for each machine second. 0 runs a brew as fast as it can."""
    reads_low: float | None = None
    """The water left, in ml, in a tank that reads low."""
    off: bool = False
    fault_at_pour: int | None = None
    silent_at_pour: int | None = None
    """The pour after which the machine reports nothing more, though it brews on."""


async def empty_the_queue(seeded: SeededHub) -> None:
    """End what an earlier test left: a running brew at once, and a turn nobody answered."""
    hub, studio = seeded.hub, seeded.studio
    studio.timing.wall_s_per_s = 0
    studio.resume_reporting()
    while hub.brew_queue().busy:
        queue = hub.brew_queue()
        for waiting in queue.waiting:
            hub.cancel_brew_request(waiting.request.request_id, waiting.request.profile, source=PI)
        if queue.running is not None and queue.running.ready_check_answer_by is not None:
            with suppress(CoreError):  # nothing is in place, so it doesn't start
                await hub.answer_ready_check(
                    queue.running.request.request_id,
                    ReadyAnswer(SaidBy.PERSON, frozenset()),
                    source=PI,
                )
        await asyncio.sleep(0.01)


def add_machine_switch(app: FastAPI, seeded: SeededHub) -> None:
    """Let a test set the simulated machine. Only this test hub has the route."""

    @app.post("/test/machine", status_code=204)
    async def set_machine(machine: Machine) -> None:
        studio = seeded.studio
        await empty_the_queue(seeded)
        studio.fill_tank()
        hold_water(seeded, TANK_ML)
        studio.timing.wall_s_per_s = machine.pace
        if machine.reads_low is not None:
            studio.tank_reads_low(machine.reads_low)
        if machine.fault_at_pour is not None:
            studio.fault_at_pour(machine.fault_at_pour, BrewErrorReason.NO_BEANS)
        if machine.silent_at_pour is not None:
            studio.stop_reporting_at_pour(machine.silent_at_pour)
        if machine.off:
            studio.switch_off()
        elif not studio.powered_on:
            studio.switch_on()


def main() -> None:
    port = int(sys.argv[1])
    with tempfile.TemporaryDirectory() as folder:
        engine = create_db_engine(Path(folder) / "finjan.sqlite3")
        secrets = Path(folder) / "secrets.toml"  # the keys and logins a test saves
        write_new_secrets_file(secrets, secrets_text(FAKE_EMAIL, FAKE_PASSWORD))
        # Two seconds of silence, so a test needn't wait the hub's own ten.
        seeded = seeded_hub(engine, secrets_path=secrets, stale_after_s=2)
        seeded.account.recipes = (*seeded.account.recipes, *MORE)
        asyncio.run(seeded.hub.sync_now(source=PI))
        app = create_app(seeded.hub, run_background=False)
        add_machine_switch(app, seeded)
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
