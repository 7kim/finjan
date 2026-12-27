"""Close off brews a hub restart cut short (NFR-15, #40).

The brew queue lives in memory, and so does following a running brew. When the
Pi loses power, or the hub stops in any other way mid-brew, history is left
with a brew that still says ``requested`` or ``started`` and will never hear
how it ended.

When the hub starts, before it serves anything, :func:`interrupt_unfinished_brews`
records every such brew as ``interrupted``, with the time it was found and a
plain message. Nothing more: the brew is never resumed or retried, and nothing
is sent to the machine (NFR-04). The brew stays in its owner's history, so the
person whose brew it was sees what happened.

See ``docs/decisions/0025-brew-interrupted-by-a-restart.md``.
"""

import logging
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from finjan.core.brewing.brew import NO_RETRY
from finjan.core.brewing.history import UNFINISHED, BrewRecord, BrewStatus, update_brew
from finjan.core.storage import BrewRow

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
