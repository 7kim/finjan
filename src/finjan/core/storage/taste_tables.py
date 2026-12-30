"""What each person likes, as Gahwaji remembers it (#74)."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from finjan.core.storage.database import Base
from finjan.core.storage.profile_tables import PROFILE_ID_LENGTH


class TasteNoteRow(Base):
    """One note about one person's taste. Deleting it deletes the row."""

    __tablename__ = "taste_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile: Mapped[str] = mapped_column(
        String(PROFILE_ID_LENGTH), ForeignKey("profiles.id"), index=True
    )
    note: Mapped[str] = mapped_column(String(200))
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
