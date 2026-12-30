"""The water in the machine's tank (#166): what it held when that was last known."""

from datetime import datetime

from sqlalchemy import DateTime, Float, Integer
from sqlalchemy.orm import Mapped, mapped_column

from finjan.core.storage.database import Base


class TankRow(Base):
    """One row, once a person has said how much is in the tank. The activity log keeps the past."""

    __tablename__ = "tank"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    """Always 1: there is one machine."""
    ml: Mapped[float] = mapped_column(Float)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    """When it held that much (UTC). Brews started after it take their water from it."""
