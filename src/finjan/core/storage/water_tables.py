"""The household's waters, and the one each brew used (#54)."""

from sqlalchemy import Boolean, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from finjan.core.storage.database import Base


class WaterRow(Base):
    """One water, such as a bottled brand or the filter jug. Shared by every profile."""

    __tablename__ = "waters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    in_use: Mapped[bool] = mapped_column(Boolean)
    """True for the water every brew is noted with. At most one row has it."""
    removed: Mapped[bool] = mapped_column(Boolean)
    """True once taken off the list. The row stays, so past brews keep their water."""


class BrewWaterRow(Base):
    """The water one brew used. A brew noted with none has no row."""

    __tablename__ = "brew_waters"

    brew_id: Mapped[int] = mapped_column(ForeignKey("brews.id"), primary_key=True)
    water_id: Mapped[int] = mapped_column(ForeignKey("waters.id"), index=True)
