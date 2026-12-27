"""The activity log table (FR-51, #27): one row for every core action a surface asked for.

Rows are only added. A row's ``brew_id`` is the one field filled in later: when
a brew request waited in the queue, its brew gets an id once its turn comes.
Times are stored in UTC.
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from finjan.core.storage.database import Base
from finjan.core.storage.profile_tables import PROFILE_ID_LENGTH


class ActivityRow(Base):
    """One core action: what, when, for which profile, from which surface and which AI."""

    __tablename__ = "activity_log"
    __table_args__ = (
        Index("ix_activity_log_profile", "profile"),
        Index("ix_activity_log_surface", "surface"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    action: Mapped[str] = mapped_column(String(32))
    """A ``finjan.core.activity.ActivityAction`` value."""
    profile: Mapped[str] = mapped_column(String(PROFILE_ID_LENGTH), ForeignKey("profiles.id"))
    """The profile the action was for: the brew's owner, or the profile changed."""
    surface: Mapped[str] = mapped_column(String(16))
    """A ``finjan.core.activity.Surface`` value, as the surface sent it."""
    ai: Mapped[str | None] = mapped_column(String(16))
    """A ``finjan.core.activity.AiName`` value, or None where no AI was involved."""
    outcome: Mapped[str] = mapped_column(String(32))
    """``done``, or the stable error code the action failed with."""
    recipe_id: Mapped[str | None] = mapped_column(String(64))
    """The recipe the action was about, by its id in the xBloom account."""
    request_id: Mapped[int | None] = mapped_column(Integer)
    """The brew queue's id for a brew request the action made or cancelled."""
    brew_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("brews.id"))
    """The brew in history, once the request has one."""
    detail: Mapped[str | None] = mapped_column(String(200))
    """One short value more, such as the language picked."""
