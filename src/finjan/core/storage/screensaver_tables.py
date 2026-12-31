"""What the Pi's screensaver shows, chosen on a phone."""

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from finjan.core.storage.database import Base


class ScreensaverRow(Base):
    """One row, once a person has chosen. Until then the screensaver shows both."""

    __tablename__ = "screensaver"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    """Always 1: there is one Pi screen."""
    mode: Mapped[str] = mapped_column(String(16))
