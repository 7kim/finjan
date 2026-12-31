"""The blind taste test table (#102): one row for each test a person started."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from finjan.core.storage.database import Base
from finjan.core.storage.profile_tables import PROFILE_ID_LENGTH


class BlindTestRow(Base):
    """Two recipes in the hidden order they are brewed in: cup A, then cup B."""

    __tablename__ = "blind_tests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile: Mapped[str] = mapped_column(
        String(PROFILE_ID_LENGTH), ForeignKey("profiles.id"), index=True
    )
    recipe_ids: Mapped[list[str]] = mapped_column(JSON)
    recipes: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    """Both recipes as they were when the test started, so a later sync changes neither."""
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    open: Mapped[bool] = mapped_column(Boolean)
    """True until both cups are rated or the person stops."""
    scores: Mapped[list[int] | None] = mapped_column(JSON(none_as_null=True))
    """Each cup's rating when the test was revealed. None before, and for a stopped test."""
