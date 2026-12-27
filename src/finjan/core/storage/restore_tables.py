"""The table of restore test runs (#49, NFR-12).

Times are stored in UTC. See ``docs/decisions/0028-restore-test.md``.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from finjan.core.storage.database import Base


class RestoreRunRow(Base):
    """One run of the restore test, passed or failed.

    A failed run keeps a stable ``error_code`` and a message for a person, so
    the log page and the API can show Hakim what went wrong. Neither ever holds
    a secret.
    """

    __tablename__ = "restore_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    trigger: Mapped[str] = mapped_column(String(16))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ok: Mapped[bool]
    error_code: Mapped[str | None] = mapped_column(String(32))
    error: Mapped[str | None] = mapped_column(Text)
    commit: Mapped[str | None] = mapped_column(String(64))
    """The backup commit the test restored, once it had one."""
    exported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When that backup was made, from its manifest."""
    tables: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    """For each table: rows in the backup, in the restored copy and in the live database."""
