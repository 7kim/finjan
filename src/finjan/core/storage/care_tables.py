"""The machine's care tasks (#58, FR-07): when each was last done, and what was changed."""

from datetime import date, datetime

from sqlalchemy import Date, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from finjan.core.storage.database import Base


class CareTaskRow(Base):
    """One care task, once a person did it, snoozed it or changed it. Shared by everyone."""

    __tablename__ = "care_tasks"

    task: Mapped[str] = mapped_column(String(32), primary_key=True)
    """A ``finjan.core.care.CareTask`` value."""
    done_on: Mapped[date | None] = mapped_column(Date)
    """The household's date it was last done. None while nobody has said."""
    counted_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """Brews after this moment (UTC) count towards the next time. Set with ``done_on``."""
    snoozed_until: Mapped[date | None] = mapped_column(Date)
    """The reminder is quiet before this date. It stays due."""
    count_limit: Mapped[int | None] = mapped_column(Integer)
    """Brews or grams between two times, when a person changed it. None: the default."""
    interval: Mapped[int | None] = mapped_column(Integer)
    """Days or months between two times, when a person changed it. None: the default."""
