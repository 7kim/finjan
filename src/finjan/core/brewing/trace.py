"""What the machine reported during a brew, kept for its graph (#172).

:class:`TraceRecorder` collects the weight on the scale and the start of each pour in memory
while :class:`~finjan.core.brewing.live.LiveBrew` hears them, and the hub saves them once the
brew is over, so nothing is written while the machine brews. Only what the machine reported is
kept: no flow rate, no measured temperature, and a gap where it went silent.

See ``docs/decisions/0078-brew-graphs.md``.
"""

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine, delete, select
from sqlalchemy.orm import Session

from finjan.core.blind_test import is_blind
from finjan.core.brewing.history import BrewRecord, BrewStatus
from finjan.core.errors import BrewNotFoundError
from finjan.core.recipes import Recipe
from finjan.core.storage import IS_A_CUP, BrewRow, BrewTraceRow, CupRatingRow
from finjan.core.sync.local import recipe_from_json

log = logging.getLogger(__name__)

KEPT_FOR = timedelta(days=90)
EVERY_S = 1.0
"""One weight a second is enough for a graph: the machine sends about five."""


@dataclass
class TraceRecorder:
    """One brew's readings so far. Times are when the hub heard them."""

    started_at: datetime
    weights: list[tuple[float, float | None]] = field(default_factory=list)
    pours: list[float] = field(default_factory=list)
    _skipped: tuple[float, float] | None = None

    def _seconds(self, now: datetime) -> float:
        return round((now - self.started_at).total_seconds(), 1)

    def weight(self, now: datetime, grams: float) -> None:
        at = self._seconds(now)
        if self.weights and self.weights[-1][1] is not None and at - self.weights[-1][0] < EVERY_S:
            self._skipped = (at, grams)
            return
        if self._skipped is not None and at - self._skipped[0] >= EVERY_S:
            self._catch_up()
        self._skipped = None
        self.weights.append((at, grams))

    def pour(self, now: datetime) -> None:
        self.pours.append(self._seconds(now))

    def gap(self, now: datetime) -> None:
        """The machine has gone silent."""
        self._catch_up()
        if self.weights and self.weights[-1][1] is not None:
            self.weights.append((self._seconds(now), None))

    def _catch_up(self) -> None:
        """Keep the last weight before a pause, so the line stays flat through it."""
        if self._skipped is not None:
            self.weights.append(self._skipped)
            self._skipped = None

    def done(self) -> "TraceRecorder":
        self._catch_up()
        return self


@dataclass(frozen=True)
class GraphPoint:
    seconds: float
    """Since the first pour started, so two brews line up whatever their grinding took."""
    grams: float | None


@dataclass(frozen=True)
class BrewGraph:
    """One brew's readings, beside what its recipe asked for."""

    brew_id: int
    status: BrewStatus
    recipe: Recipe | None
    """As it was sent for this brew. None when it wasn't kept."""
    score: int | None
    weights: tuple[GraphPoint, ...]
    pours: tuple[float, ...]
    planned: tuple[GraphPoint, ...]
    """The water the recipe's pours had asked for by then, 1 ml as 1 g. Not a measurement."""


def save_trace(engine: Engine, brew: BrewRecord, trace: TraceRecorder, now: datetime) -> None:
    """Keep an ended brew's readings, and drop those past :data:`KEPT_FOR`.

    A graph is only an extra, so a problem here is logged and never raised.
    """
    done = trace.done()
    if not any(grams is not None for _, grams in done.weights):
        return
    old = select(BrewRow.id).where(BrewRow.requested_at < now.astimezone(UTC) - KEPT_FOR)
    try:
        with Session(engine) as session, session.begin():
            session.merge(BrewTraceRow(brew_id=brew.id, weights=done.weights, pours=done.pours))
            session.execute(delete(BrewTraceRow).where(BrewTraceRow.brew_id.in_(old)))
    except Exception:
        log.exception("Brew %s: its readings weren't saved", brew.id)


def planned_water(recipe: Recipe) -> tuple[GraphPoint, ...]:
    """The recipe's own pours over time: its flow rates and pauses, from the first pour on."""
    seconds = water = 0.0
    points = [GraphPoint(0.0, 0.0)]
    for pour in recipe.pours:
        water += pour.water_ml
        seconds += pour.water_ml / pour.flow_ml_s
        points.append(GraphPoint(round(seconds, 1), water))
        if pour.pause_s:
            seconds += pour.pause_s
            points.append(GraphPoint(round(seconds, 1), water))
    return tuple(points)


def brew_graph(engine: Engine, profile: str, brew_id: int) -> BrewGraph:
    """One of the person's own cups. ``BrewNotFoundError`` for anyone else's, for one with
    no readings, and for a blind test's cup until its recipe is shown (#102)."""
    query = (
        select(BrewRow, BrewTraceRow, CupRatingRow.score)
        .join(BrewTraceRow, BrewTraceRow.brew_id == BrewRow.id)
        .outerjoin(CupRatingRow, CupRatingRow.brew_id == BrewRow.id)
        .where(BrewRow.id == brew_id, BrewRow.profile == profile, IS_A_CUP)
    )
    with Session(engine) as session:
        found = session.execute(query).one_or_none()
        if found is None or is_blind(found[0].account_recipe_id):
            raise BrewNotFoundError(brew_id)
        brew, trace, score = found
        zero = trace.pours[0] if trace.pours else 0.0
        before = [grams for at, grams in trace.weights if at < zero]
        # The scale is silent while nothing moves, so what it said last still held at the start.
        weights = [(zero, before[-1])] if before else []
        weights += [(at, grams) for at, grams in trace.weights if at >= zero]
        recipe = None if brew.recipe is None else recipe_from_json(brew.recipe)
        return BrewGraph(
            brew_id=brew.id,
            status=BrewStatus(brew.status),
            recipe=recipe,
            score=score,
            weights=tuple(GraphPoint(round(at - zero, 1), grams) for at, grams in weights),
            pours=tuple(round(at - zero, 1) for at in trace.pours),
            planned=() if recipe is None else planned_water(recipe),
        )
