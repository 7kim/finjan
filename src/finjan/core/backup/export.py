"""Export the hub's database as data only, for the daily backup (#48, NFR-11).

The export is two files and nothing else:

- ``finjan.sql``: the whole database as SQL text, from a consistent snapshot
  taken with SQLite's own backup, so a brew being saved can't tear it. Text
  keeps each day's commit small, because git stores only what changed.
- ``manifest.json``: when it was made, by which hub version, at which
  migration, how many rows each table has, and the SQL file's SHA-256, so the
  restore test (#49) can check what it got.

No code, settings or secrets go in: the secrets live in their own file, never
in the database (decision 0007). Phone sign-in codes are left out (#142).
"""

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Engine

import finjan
from finjan.core.storage import current_revision

SQL_FILE = "finjan.sql"
MANIFEST_FILE = "manifest.json"
EXPORT_FILES = (SQL_FILE, MANIFEST_FILE)
"""Every file a backup commit may add or change. Nothing else is ever written."""
FORMAT_VERSION = 1


@dataclass(frozen=True)
class Export:
    """The exported files, by name, ready to commit."""

    files: dict[str, bytes]

    @property
    def size_bytes(self) -> int:
        """How big the files are together."""
        return sum(len(data) for data in self.files.values())


def export_database(engine: Engine, *, at: datetime) -> Export:
    """Export the database behind ``engine`` as :data:`SQL_FILE` and :data:`MANIFEST_FILE`."""
    raw = engine.raw_connection()
    try:
        source = raw.driver_connection
        if not isinstance(source, sqlite3.Connection):  # pragma: no cover - always SQLite
            msg = "The backup needs the hub's SQLite database."
            raise TypeError(msg)
        snapshot = sqlite3.connect(":memory:")
        try:
            source.backup(snapshot)
            # A 6-digit code can be worked out from its hash, and is no use in a restore (#142).
            snapshot.execute("DELETE FROM phone_sign_in_codes")
            # A brew's readings stay on the Pi (#172).
            snapshot.execute("DELETE FROM brew_traces")
            sql = "\n".join(snapshot.iterdump()) + "\n"
            tables = row_counts(snapshot)
        finally:
            snapshot.close()
    finally:
        raw.close()
    data = sql.encode("utf-8")
    manifest = {
        "format": FORMAT_VERSION,
        "exported_at": at.isoformat(),
        "hub_version": finjan.__version__,
        "schema_revision": current_revision(engine),
        "tables": tables,
        "files": {SQL_FILE: {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}},
    }
    manifest_data = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    return Export(files={SQL_FILE: data, MANIFEST_FILE: manifest_data})


def row_counts(connection: sqlite3.Connection) -> dict[str, int]:
    """How many rows each table holds, by name, leaving out SQLite's own tables."""
    names = [
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
    ]
    counts: dict[str, int] = {}
    for name in names:
        quoted = '"' + name.replace('"', '""') + '"'
        (count,) = connection.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()  # noqa: S608
        counts[name] = int(count)
    return counts
