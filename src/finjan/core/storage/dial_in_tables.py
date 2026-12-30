"""The dial-in table (#93): one row for each bean a person dialled in, or is dialling in.

The cups themselves are ordinary brews and ratings, found by what was brewed, so nothing
about them is copied here. Times are stored in UTC.
"""

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from finjan.core.storage.database import Base
from finjan.core.storage.profile_tables import PROFILE_ID_LENGTH


class DialInRow(Base):
    """One person's dial-in of one bag."""

    __tablename__ = "dial_ins"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile: Mapped[str] = mapped_column(
        String(PROFILE_ID_LENGTH), ForeignKey("profiles.id"), index=True
    )
    bag_id: Mapped[int] = mapped_column(Integer, ForeignKey("bean_bags.id"))
    account_recipe_id: Mapped[str] = mapped_column(String(64))
    """The synced recipe every test cup starts from."""
    dose_g: Mapped[float] = mapped_column(Float)
    ratio: Mapped[float] = mapped_column(Float)
    """The dose and ratio of every cup, so only the grind differs."""
    grinds: Mapped[list[int]] = mapped_column(JSON)
    """The grind of each cup asked for so far, in order. The first is the recipe's own."""
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    open: Mapped[bool] = mapped_column(Boolean)
    """True until the best cup is saved or the person stops."""
    made_recipe_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("made_recipes.id"))
    """The bean's recipe, saved from the best cup."""
