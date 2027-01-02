"""The water in the machine's tank: its switch, and when it was last full (#166, #252)."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Integer
from sqlalchemy.orm import Mapped, mapped_column

from finjan.core.storage.database import Base


class TankRow(Base):
    """One row, once the machine has said whether its water is low."""

    __tablename__ = "tank"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    """Always 1: there is one machine."""
    low: Mapped[bool | None] = mapped_column(Boolean)
    """What the low-water switch read last. None when only an amount typed before #252 is known."""
    ml: Mapped[float | None] = mapped_column(Float)
    """What it held at ``at``. None until a refill is seen."""
    at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When it held that much (UTC). Brews started after it take their water from it."""
