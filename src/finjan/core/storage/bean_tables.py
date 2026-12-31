"""Tables for the shared bean stock (#51, FR-23, FR-25).

Beans are shared between the profiles (decision 0017), so no table here has a
``profile`` column of its own: ``added_by`` and ``chosen_by`` only say who did
it, for the record. Times are stored in UTC.
"""

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import false

from finjan.core.storage.database import Base


class BeanBagRow(Base):
    """One bag of beans, as a person typed it in, with the grams it has left."""

    __tablename__ = "bean_bags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    origin: Mapped[str | None] = mapped_column(String(200))
    roast_date: Mapped[date | None] = mapped_column(Date)
    weight_g: Mapped[float] = mapped_column(Float)
    """What the bag held when it was added."""
    grams_left: Mapped[float] = mapped_column(Float)
    """Counted down by each brew's dose. Never below zero."""
    price: Mapped[float | None] = mapped_column(Float)
    """What the bag cost, in the household's own currency."""
    added_by: Mapped[str] = mapped_column(String(32), ForeignKey("profiles.id"))
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    rest_from_days: Mapped[int | None] = mapped_column(Integer)
    """Days after roast when it is ready (#52). Set with ``rest_to_days``, or neither is."""
    rest_to_days: Mapped[int | None] = mapped_column(Integer)
    """Days after roast when its range ends."""
    decaf: Mapped[bool] = mapped_column(Boolean, server_default=false())
    """True once a person marked it as decaf (#78)."""
    roast: Mapped[str | None] = mapped_column(String(16))
    """``light``, ``medium`` or ``dark`` once a person said so (#94)."""
    variety: Mapped[str | None] = mapped_column(String(200))
    process: Mapped[str | None] = mapped_column(String(200))
    """Both as typed, for the Pi's screensaver."""


class BeanDrawRow(Base):
    """The dose one brew took from a bag. At most one per brew."""

    __tablename__ = "bean_draws"

    brew_id: Mapped[int] = mapped_column(Integer, ForeignKey("brews.id"), primary_key=True)
    bag_id: Mapped[int] = mapped_column(Integer, ForeignKey("bean_bags.id"), index=True)
    grams: Mapped[float] = mapped_column(Float)
    """The recipe's dose: what the brew took, even when the bag had less left."""
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    bag: Mapped[BeanBagRow] = relationship(lazy="joined", viewonly=True)


class BeanStockRow(Base):
    """The stock's one row: which bag brews take from, and when stock is low."""

    __tablename__ = "bean_stock"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    """Always 1: there is one stock."""
    bag_in_use: Mapped[int | None] = mapped_column(Integer, ForeignKey("bean_bags.id"))
    """The bag each brew takes its dose from. None before the first bag."""
    low_below_g: Mapped[float] = mapped_column(Float)
    """A bag with fewer grams left than this is low."""
    chosen_by: Mapped[str | None] = mapped_column(String(32), ForeignKey("profiles.id"))
    """Who last chose the bag in use or the low level."""
