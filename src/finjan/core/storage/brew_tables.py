"""The brew history table (FR-01): one row for every brew Finjan was asked for.

Times are stored in UTC.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import false

from finjan.core.storage.bean_tables import BeanDrawRow
from finjan.core.storage.database import Base
from finjan.core.storage.water_tables import WaterRow


class BrewRow(Base):
    """One brew: what was asked for, how far it got and how it ended.

    A row is written when the brew is asked for and updated as it moves on, so
    a brew that failed before reaching the machine is in history too, with the
    reason.
    """

    __tablename__ = "brews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile: Mapped[str] = mapped_column(String(32), ForeignKey("profiles.id"))
    """The profile the brew belongs to (FR-49): the person who asked, or the guest."""
    account_recipe_id: Mapped[str] = mapped_column(String(64))
    recipe_name: Mapped[str | None] = mapped_column(String(200))
    """None when there was no local copy to read the name from."""
    recipe: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    """The recipe as it was sent, in Finjan's own shape. None if it was never sent."""
    one_time: Mapped[bool] = mapped_column(Boolean, server_default=false())
    """True when the dose or ratio was changed for this one cup (#171)."""
    status: Mapped[str] = mapped_column(String(16))
    """A ``finjan.core.brewing.BrewStatus`` value."""
    failure: Mapped[str | None] = mapped_column(String(32))
    """A ``finjan.core.brewing.BrewFailure`` value when the brew failed."""
    message: Mapped[str | None] = mapped_column(Text)
    """The plain message the person was shown for a failure, a stop or an interruption."""
    machine_reasons: Mapped[list[str] | None] = mapped_column(JSON)
    """The machine's own reasons: refusal reasons, or the fault that ended the brew."""
    water_needed_ml: Mapped[float | None] = mapped_column(Float)
    stop_reason: Mapped[str | None] = mapped_column(String(32))
    """A ``finjan.core.brewing.StopReason`` value when Finjan stopped the brew itself."""
    grams: Mapped[float | None] = mapped_column(Float)
    """The weight at the end, as the machine reported it."""
    seconds: Mapped[float | None] = mapped_column(Float)
    """How long the brew ran, as the machine reported it."""
    poured_ml: Mapped[float | None] = mapped_column(Float)
    """The water a brew that ended early had poured, as the machine reported it (#252).
    None for any other brew, and when the machine hadn't said."""
    firmware_version: Mapped[str | None] = mapped_column(String(32))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When the machine acknowledged the start. None if it never started."""
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When the brew finished, stopped or failed, or when the hub found it interrupted
    on its next start (#40). None while it runs."""
    water: Mapped[WaterRow | None] = relationship(
        secondary="brew_waters", lazy="joined", viewonly=True, uselist=False
    )
    """The water it was noted with (#54). None before it started, or with none in use."""
    draw: Mapped[BeanDrawRow | None] = relationship(lazy="joined", viewonly=True, uselist=False)
    """The dose it took from a bag (#51). None before it started, or when it took none."""


RINSE_PREFIX = "rinse-"
"""What a filter rinse's ``account_recipe_id`` starts with (#160)."""

IS_A_CUP = BrewRow.account_recipe_id.not_like(f"{RINSE_PREFIX}%")
"""For a query that lists or counts cups: leaves out the filter rinses (#160)."""
