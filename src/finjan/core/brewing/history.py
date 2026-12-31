"""Brew history (FR-01): every brew Finjan was asked for, and how it ended."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from finjan.core.blind_test import is_blind
from finjan.core.estimates import caffeine_mg, cost
from finjan.core.rinse import is_rinse
from finjan.core.storage import IS_A_CUP, BrewRow, BrewWaterRow


class BrewStatus(StrEnum):
    """How far a brew got."""

    REQUESTED = "requested"
    """Asked for, and not yet started or failed."""
    STARTED = "started"
    """The machine acknowledged the start and the brew is running."""
    FINISHED = "finished"
    STOPPED = "stopped"
    """Stopped before it finished, by Finjan or at the machine's own knob."""
    FAILED = "failed"
    INTERRUPTED = "interrupted"
    """The hub restarted, for example after a power cut, while the brew was starting
    or running, so how it ended is unknown. It is never resumed or retried (#40)."""


UNFINISHED = frozenset({BrewStatus.REQUESTED, BrewStatus.STARTED})
"""The statuses of a brew that hasn't ended yet."""


class BrewFailure(StrEnum):
    """Why a brew failed. The person always sees a plain message with it."""

    NO_LOCAL_COPY = "no_local_copy"
    """There is no synced copy of the recipe on the Pi."""
    NOT_BREWABLE = "not_brewable"
    """The copy failed the limits check when it was synced."""
    LIMITS = "limits"
    """The copy fails the limits check now, for example after a limits change."""
    NOT_READY = "not_ready"
    """The ready check stopped it (stage 2, #28)."""
    MACHINE_UNAVAILABLE = "machine_unavailable"
    """The link didn't open: the machine is off or out of range, or a held link
    looked like that (decision 0008)."""
    MACHINE_HELD = "machine_held"
    """Another device, such as the xBloom app, holds the machine's one link (NFR-05)."""
    NOT_ON_STANDBY = "not_on_standby"
    """The machine isn't on its home (standby) screen (NFR-22)."""
    LOW_WATER = "low_water"
    """The machine refused for lack of water (NFR-23)."""
    LOW_WATER_WARNING = "low_water_warning"
    """The tank reads low and the recipe needs more than is left, so Finjan warned
    first and didn't send it (NFR-23, #39)."""
    MACHINE_BUSY = "machine_busy"
    MACHINE_REFUSED = "machine_refused"
    """Any other refusal from the machine."""
    NO_REPLY = "no_reply"
    """The machine didn't answer, so whether it took the command is unknown."""
    RECIPE_NOT_SUPPORTED = "recipe_not_supported"
    """The driver can't send this recipe yet, such as one with bypass water."""
    MACHINE_ERROR = "machine_error"
    """The machine ended the brew with a fault."""
    LINK_LOST = "link_lost"
    """The link dropped during the brew, so how it ended is unknown."""
    DRIVER_ERROR = "driver_error"
    """Any other problem the driver reported."""
    STOP_FAILED = "stop_failed"
    """Finjan tried to stop the brew and the machine didn't take the stop."""


class StopReason(StrEnum):
    """Why Finjan itself stopped a brew, or tried to."""

    WHOLE_BEANS = "whole_beans"
    """Water started before the grinder had run (NFR-21, #16)."""
    PERSON = "person"
    """The person whose brew it is tapped Stop on the Pi or their iPhone (#36, FR-04)."""


@dataclass(frozen=True)
class BrewRecord:
    """One brew in history."""

    id: int
    profile: str
    account_recipe_id: str
    recipe_name: str | None
    status: BrewStatus
    failure: BrewFailure | None
    message: str | None
    """What the person was shown for a failure, a stop or an interruption. None for a
    good brew."""
    machine_reasons: tuple[str, ...]
    """The machine's own reasons, as the driver read them: its refusal reasons, or
    the fault that ended the brew. Empty when the machine gave none."""
    water_needed_ml: float | None
    grams: float | None
    seconds: float | None
    firmware_version: str | None
    requested_at: datetime
    started_at: datetime | None
    ended_at: datetime | None
    stop_reason: StopReason | None = None
    """Why Finjan stopped the brew, or tried to. None when Finjan didn't stop it."""
    water_id: int | None = None
    """The water it was noted with when it started (#54), or None."""
    water_name: str | None = None
    caffeine_mg: float | None = None
    """Estimated (#57). None for a brew that never started, and for tea."""
    cost: float | None = None
    """Estimated, in the household's currency. None with no bag, or a bag with no price."""
    one_time: bool = False
    """True when the dose or ratio was changed for this one cup (#171)."""
    recipe: Mapping[str, Any] | None = None
    """The settings it was brewed with, as sent. None if it was never sent."""

    @property
    def ok(self) -> bool:
        """True for a brew that started or finished."""
        return self.status in (BrewStatus.STARTED, BrewStatus.FINISHED)


def utc(moment: datetime) -> datetime:
    # SQLite keeps no time zone; every time Finjan writes is UTC.
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _utc_or_none(moment: datetime | None) -> datetime | None:
    return None if moment is None else utc(moment)


def _record(row: BrewRow) -> BrewRecord:
    draw = row.draw
    # How much and how long would tell a blind test's two cups apart.
    blind = is_blind(row.account_recipe_id)
    return BrewRecord(
        id=row.id,
        profile=row.profile,
        account_recipe_id=row.account_recipe_id,
        recipe_name=row.recipe_name,
        status=BrewStatus(row.status),
        failure=None if row.failure is None else BrewFailure(row.failure),
        message=row.message,
        machine_reasons=tuple(row.machine_reasons or ()),
        water_needed_ml=None if blind else row.water_needed_ml,
        stop_reason=None if row.stop_reason is None else StopReason(row.stop_reason),
        grams=None if blind else row.grams,
        seconds=None if blind else row.seconds,
        firmware_version=row.firmware_version,
        requested_at=utc(row.requested_at),
        started_at=_utc_or_none(row.started_at),
        ended_at=_utc_or_none(row.ended_at),
        water_id=None if row.water is None else row.water.id,
        water_name=None if row.water is None else row.water.name,
        caffeine_mg=None
        if row.started_at is None or is_rinse(row.account_recipe_id)
        else caffeine_mg(row.recipe, decaf=draw is not None and draw.bag.decaf),
        cost=None if draw is None else cost(draw.grams, draw.bag.price, draw.bag.weight_g),
        one_time=row.one_time,
        recipe=row.recipe,
    )


def add_brew(
    engine: Engine,
    profile: str,
    account_recipe_id: str,
    requested_at: datetime,
    *,
    one_time: bool = False,
) -> BrewRecord:
    """Write a new brew, as requested."""
    with Session(engine) as session:
        row = BrewRow(
            profile=profile,
            account_recipe_id=account_recipe_id,
            status=BrewStatus.REQUESTED.value,
            requested_at=requested_at,
            one_time=one_time,
        )
        session.add(row)
        session.commit()
        return _record(row)


def update_brew(engine: Engine, brew_id: int, **changes: Any) -> BrewRecord:  # noqa: ANN401
    """Change a brew's columns and return it as it now stands."""
    with Session(engine) as session:
        row = session.get_one(BrewRow, brew_id)
        for name, value in changes.items():
            if not hasattr(BrewRow, name):
                msg = f"brews has no column {name!r}"
                raise AttributeError(msg)
            setattr(row, name, value.value if isinstance(value, StrEnum) else value)
        session.commit()
        return _record(row)


def get_brew(engine: Engine, brew_id: int) -> BrewRecord:
    """One brew. Raises ``sqlalchemy.exc.NoResultFound`` when there is none."""
    with Session(engine) as session:
        return _record(session.get_one(BrewRow, brew_id))


def list_brews(
    engine: Engine, profile: str | None = None, limit: int = 50, water_id: int | None = None
) -> list[BrewRecord]:
    """The newest brews first, for one profile or for everyone, with any water or one."""
    query = select(BrewRow).where(IS_A_CUP).order_by(BrewRow.id.desc()).limit(limit)
    if profile is not None:
        query = query.where(BrewRow.profile == profile)
    if water_id is not None:
        brewed = select(BrewWaterRow.brew_id).where(BrewWaterRow.water_id == water_id)
        query = query.where(BrewRow.id.in_(brewed))
    with Session(engine) as session:
        return [_record(row) for row in session.scalars(query)]
