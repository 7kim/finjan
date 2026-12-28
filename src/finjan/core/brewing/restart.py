"""Close off brews a hub restart cut short (NFR-15, #40).

The brew queue lives in memory, and so does following a running brew. When the
Pi loses power, or the hub stops in any other way mid-brew, history is left
with a brew that still says ``requested`` or ``started`` and will never hear
how it ended.

When the hub starts, before it serves anything, :func:`interrupt_unfinished_brews`
records every such brew as ``interrupted``, with the time it was found and a
plain message. The brew is never resumed or retried (NFR-04). It stays in its
owner's history, so the person whose brew it was sees what happened.

The machine may still be brewing it. Once the hub runs, :func:`wait_out_running_brew`
asks the machine, and holds the link until that brew has ended, so every surface
shows the machine as busy and no other brew starts (#117). It sends no brew command.

See ``docs/decisions/0025-brew-interrupted-by-a-restart.md``.
"""

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from finjan.core.brewing.brew import NO_RETRY
from finjan.core.brewing.history import UNFINISHED, BrewRecord, BrewStatus, update_brew
from finjan.core.storage import BrewRow
from finjan.driver.interface import DriverError, MachineDriver, MachineState

log = logging.getLogger(__name__)

INTERRUPTED_RUNNING = (
    "Finjan restarted while this brew was running, perhaps after a power cut, so it "
    f"can't tell how the brew ended. {NO_RETRY}"
)
"""What the person sees for a brew the machine had started."""

INTERRUPTED_STARTING = (
    "Finjan restarted while it was starting this brew, perhaps after a power cut, so "
    f"the machine may or may not have started it. {NO_RETRY}"
)
"""What the person sees for a brew whose start the machine hadn't acknowledged yet."""

GIVE_UP_AFTER_S = 30 * 60.0
"""The longest the link is held for a brew left running, so that a missed end can't
keep the phone app off the machine for good."""


def _now() -> datetime:
    return datetime.now(UTC)


def interrupt_unfinished_brews(
    engine: Engine, *, clock: Callable[[], datetime] = _now
) -> list[BrewRecord]:
    """Record every brew that hadn't ended as interrupted, oldest first.

    Call it once as the hub starts, before any brew can be asked for: then a
    brew that hasn't ended can only be one the last run of the hub left behind.
    A second call finds nothing.
    """
    query = (
        select(BrewRow.id, BrewRow.started_at)
        .where(BrewRow.status.in_([status.value for status in UNFINISHED]))
        .order_by(BrewRow.id)
    )
    with Session(engine) as session:
        unfinished = list(session.execute(query))
    found_at = clock()
    interrupted = []
    for brew_id, started_at in unfinished:
        message = INTERRUPTED_STARTING if started_at is None else INTERRUPTED_RUNNING
        record = update_brew(
            engine,
            brew_id,
            status=BrewStatus.INTERRUPTED,
            message=message,
            ended_at=found_at,
        )
        log.warning("Brew %s was interrupted by a restart; it won't be resumed", brew_id)
        interrupted.append(record)
    return interrupted


async def wait_out_running_brew(
    driver: MachineDriver, *, check_every_s: float = 1.0, give_up_after_s: float = GIVE_UP_AFTER_S
) -> None:
    """Ask the machine whether a brew still runs, and hold the link until it has ended.

    Run it as the hub starts, when :func:`interrupt_unfinished_brews` found a
    brew. It only connects and reads the machine's state. A machine that can't
    be reached is left alone: the next brew reads the state again anyway.
    """
    running = False
    try:
        async with asyncio.timeout(give_up_after_s):
            while (await driver.connect()).machine_state is MachineState.BUSY:
                if not running:
                    log.warning("The machine is still brewing from before the restart")
                running = True
                await asyncio.sleep(check_every_s)
        log.info("The machine isn't brewing after the restart")
    except TimeoutError:
        log.warning("The machine still reads as brewing; no longer waiting for it")
    except DriverError as err:
        log.warning("Couldn't ask the machine whether it is still brewing: %s", err)
    finally:
        await driver.disconnect()
