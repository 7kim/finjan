"""The cup ratings table (FR-29, #55): one quick score for a brewed cup, per profile.

Each row belongs to one brew, and so to that brew's profile: a cup counts for
the person who brewed it (FR-49). A second score for the same cup replaces the
first. Times are stored in UTC.
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from finjan.core.storage.database import Base
from finjan.core.storage.profile_tables import PROFILE_ID_LENGTH


class CupRatingRow(Base):
    """One person's score for one cup they brewed."""

    __tablename__ = "cup_ratings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    brew_id: Mapped[int] = mapped_column(Integer, ForeignKey("brews.id"), unique=True)
    """The brew the cup came from. One rating per brew."""
    profile: Mapped[str] = mapped_column(
        String(PROFILE_ID_LENGTH), ForeignKey("profiles.id"), index=True
    )
    """The brew's own profile, kept here so a profile's ratings are read without a join."""
    account_recipe_id: Mapped[str] = mapped_column(String(64))
    """The brew's recipe, as the profile's recipe list names it."""
    score: Mapped[int] = mapped_column(Integer)
    """From 1 (didn't like it) to 5 (loved it)."""
    rated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    """When the score was given, or last changed."""


class CupTasteRow(Base):
    """How one cup tasted to the person who brewed it (#178). A row has at least one score."""

    __tablename__ = "cup_tastes"

    brew_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("brews.id"), primary_key=True, autoincrement=False
    )
    """The brew the cup came from, which also names its bag and its recipe as sent."""
    profile: Mapped[str] = mapped_column(
        String(PROFILE_ID_LENGTH), ForeignKey("profiles.id"), index=True
    )
    sweetness: Mapped[int | None] = mapped_column(Integer)
    """From 1 (a little) to 5 (a lot), as each of the four. None when it wasn't scored."""
    acidity: Mapped[int | None] = mapped_column(Integer)
    bitterness: Mapped[int | None] = mapped_column(Integer)
    body: Mapped[int | None] = mapped_column(Integer)
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
