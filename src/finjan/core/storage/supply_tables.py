"""The supplies the household keeps for the machine (#169)."""

from sqlalchemy import CheckConstraint, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from finjan.core.storage.database import Base


class SupplyRow(Base):
    """One supply. The migration adds a row for each; everyone shares them."""

    __tablename__ = "supplies"
    __table_args__ = (CheckConstraint("count >= 0", name="ck_supplies_count"),)

    item: Mapped[str] = mapped_column(String(32), primary_key=True)
    """A ``finjan.core.supplies.Supply`` value."""
    count: Mapped[int | None] = mapped_column(Integer)
    """How many are left. None until a person counts them."""
    low_level: Mapped[int] = mapped_column(Integer)
    """Low at this many or fewer."""
    listed: Mapped[bool | None]
    """A person put it on the shopping list, or took it off. None: listed while it is low."""
