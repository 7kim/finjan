"""What the machine reported during each brew, for its graph (#172)."""

from sqlalchemy import JSON, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from finjan.core.storage.database import Base


class BrewTraceRow(Base):
    """One brew's readings, saved once it ended and kept for 90 days."""

    __tablename__ = "brew_traces"

    brew_id: Mapped[int] = mapped_column(ForeignKey("brews.id"), primary_key=True)
    weights: Mapped[list[tuple[float, float | None]]] = mapped_column(JSON)
    """Seconds since the start, and grams on the scale. None where the machine went silent."""
    pours: Mapped[list[float]] = mapped_column(JSON)
    """When each pour started, in seconds since the start."""
