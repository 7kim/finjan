"""The brew request keys table (#19): one row for each idempotency key a surface sent.

A surface sends a key with every brew request, and a retry with the same key
gets the same request back. The key is saved here, so a retry after a hub
restart still finds the brew it asked for. Times are stored in UTC.
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from finjan.core.storage.database import Base


class BrewRequestKeyRow(Base):
    """One idempotency key, the request it made and, once its turn came, its brew."""

    __tablename__ = "brew_request_keys"
    __table_args__ = (UniqueConstraint("profile", "idempotency_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile: Mapped[str] = mapped_column(String(32), ForeignKey("profiles.id"))
    """Keys are kept per profile, so two people can't collide on one."""
    idempotency_key: Mapped[str] = mapped_column(String(128))
    account_recipe_id: Mapped[str] = mapped_column(String(64))
    """The recipe the first request asked for. A retry must ask for the same one."""
    request_id: Mapped[int] = mapped_column(Integer)
    """The brew queue's id for the request."""
    brew_id: Mapped[int | None] = mapped_column(Integer)
    """The brew in history, once the request's turn came. None before, and for a
    request that was cancelled or never started."""
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
