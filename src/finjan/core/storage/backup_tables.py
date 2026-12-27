"""The table of daily backup runs (#48, FR-50).

Times are stored in UTC. See ``docs/decisions/0027-daily-backup.md``.
"""

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from finjan.core.storage.database import Base


class BackupRunRow(Base):
    """One run of the daily backup, ok or failed.

    A failed run keeps a stable ``error_code`` and a message for a person, so
    the log page and the API can show Hakim what went wrong. Neither ever holds
    a secret.
    """

    __tablename__ = "backup_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    trigger: Mapped[str] = mapped_column(String(16))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ok: Mapped[bool]
    error_code: Mapped[str | None] = mapped_column(String(32))
    error: Mapped[str | None] = mapped_column(Text)
    commit: Mapped[str | None] = mapped_column(String(64))
    """The commit pushed to the backup repo, when the run worked."""
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    """How big the exported data was, when the run got that far."""
