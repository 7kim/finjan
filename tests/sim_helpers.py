"""Shared helpers for tests on the simulated xBloom Studio."""

import asyncio
from collections.abc import AsyncIterator, Mapping

from finjan.driver.interface import EventKind, MachineEvent

BREW_ENDS = frozenset({EventKind.BREW_FINISHED, EventKind.BREW_STOPPED, EventKind.BREW_ERROR})

# Finjan's recipe shape (#12): 15 g ground at 30, three pours of 225 ml in all.
RECIPE: Mapping[str, object] = {
    "name": "Hakim's usual",
    "dripper": "omni",
    "dose_g": 15.0,
    "ratio": 15.0,
    "grind": 30,
    "grinder_speed_rpm": 100,
    "pours": [
        {"water_ml": 45.0, "flow_ml_s": 3.0, "pause_s": 30, "temperature": 93},
        {"water_ml": 90.0, "flow_ml_s": 3.0, "pause_s": 10, "temperature": 93},
        {"water_ml": 90.0, "flow_ml_s": 3.0, "pause_s": 0, "temperature": 93},
    ],
}

NO_GRIND_RECIPE: Mapping[str, object] = {**RECIPE, "grind": 0}


async def collect_until(
    stream: AsyncIterator[MachineEvent],
    stop_at: frozenset[EventKind] = BREW_ENDS,
    timeout_s: float = 5.0,
) -> list[MachineEvent]:
    """Every event from ``stream`` up to and including the first of ``stop_at``."""
    events: list[MachineEvent] = []
    async with asyncio.timeout(timeout_s):
        async for event in stream:
            events.append(event)
            if event.kind in stop_at:
                return events
    return events


def kinds(events: list[MachineEvent]) -> list[EventKind]:
    return [event.kind for event in events]


def brew_kinds(events: list[MachineEvent]) -> list[EventKind]:
    """The kinds in ``events`` without the repeated weight, water and time-left readings."""
    readings = (EventKind.WEIGHT, EventKind.WATER, EventKind.TIME_LEFT)
    return [event.kind for event in events if event.kind not in readings]
