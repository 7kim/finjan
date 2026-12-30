"""The restore test (#49, NFR-12): rebuild a working hub from the backup, once a week.

Each run proves the newest backup in the backup repo can bring the hub back:

1. It clones the backup repo into a new temporary folder (a fresh bare copy,
   fetched with the same gated git and the same deploy key as the backup) and
   reads ``finjan.sql`` and ``manifest.json`` from the newest commit. The SQL
   file must have the size and SHA-256 the manifest gives.
2. It restores the SQL into a new database in that folder. Every table must
   have the rows the manifest says, at the migration it says. Then the copy is
   brought up to this hub's migrations.
3. It compares the record counts with the live database. Every live table must
   be in the copy, and a table that only ever grows (brews, the activity log,
   the runs) must not have fewer rows live than in the backup. Other
   differences are what changed since the backup, so they are shown, not failed.
4. It starts a second hub, the real ``finjan-hub`` program, on the copy, with
   the simulated xBloom Studio, a secrets file with no secrets, and a port on
   the Pi only. It checks that hub serves every profile's recipes and the brew
   history the copy holds, then stops it. That hub can't reach xBloom (no
   login), a machine (the simulator) or the backup repo (pointed at a folder
   that isn't there).
5. It fails when the newest backup is more than two days old: the restore
   worked, but the daily backup isn't keeping up.

The temporary folder, the copy and the second hub are gone when the run ends.
Every run, passed or failed, is one row in ``restore_runs``; a failure is
logged too, and shown on the Pi's log page and by
``GET /api/v1/backup/restore-test``. See ``docs/decisions/0028-restore-test.md``.
"""

import asyncio
import contextlib
import fcntl
import hashlib
import json
import logging
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Awaitable, Callable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any, NoReturn

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from finjan.core.backup.export import MANIFEST_FILE, SQL_FILE, row_counts
from finjan.core.backup.git import BackupRemote, GitError, LocalCopy
from finjan.core.backup.service import backup_remote_url, default_backup_dir
from finjan.core.secrets import Secrets, redact
from finjan.core.storage import RestoreRunRow, create_db_engine, migrate

log = logging.getLogger(__name__)

RESTORE_INTERVAL = timedelta(days=7)
"""How often the restore test runs by itself (#49: every week)."""
RESTORE_RETRY_AFTER = timedelta(days=1)
"""After a failed run, how long until the next try."""
RESTORE_FIRST_DELAY = timedelta(minutes=30)
"""After the hub starts, how long until a test that is due runs: after the start, and
after a backup that is due, which runs 10 minutes after the start (decision 0027)."""
MAX_BACKUP_AGE = timedelta(days=2)
"""How old the newest backup may be. The daily backup should keep it under a day."""
HUB_START_TIMEOUT_S = 120.0
"""How long the second hub has to start and answer, on a slow Pi."""
HISTORY_CHECKED = 200
"""How many of the newest brews the second hub must serve, the most the API gives."""
KEPT_RUNS = 30
"""How many runs the status shows."""
GROWING_TABLES = frozenset(
    {
        "brews",
        "activity_log",
        "recipe_sync_runs",
        "backup_runs",
        "restore_runs",
        "made_recipe_versions",
        "bean_draws",
        "brew_waters",
    }
)
"""Tables the hub only ever adds to: the live database must never have fewer rows."""
HUB_COMMAND: tuple[str, ...] = (sys.executable, "-m", "finjan.main")
"""The second hub: the same ``finjan-hub`` the Pi runs, from the same install."""


class RestoreTrigger(StrEnum):
    """Why a restore test ran."""

    WEEKLY = "weekly"
    BY_HAND = "by hand"


class RestoreErrorCode(StrEnum):
    """Why a restore test failed. Stable, like the API's error codes."""

    NO_KEY = "restore_no_key"
    UNREACHABLE = "restore_unreachable"
    NO_BACKUP = "restore_no_backup"
    FILES_MISSING = "restore_files_missing"
    CHECKSUM_MISMATCH = "restore_checksum_mismatch"
    SQL_FAILED = "restore_sql_failed"
    COUNTS_MISMATCH = "restore_counts_mismatch"
    TABLES_MISSING = "restore_tables_missing"
    LIVE_HAS_FEWER = "restore_live_has_fewer"
    HUB_FAILED = "restore_hub_failed"
    BACKUP_TOO_OLD = "restore_backup_too_old"
    BUSY = "restore_busy"
    UNEXPECTED = "restore_unexpected"


@dataclass(frozen=True)
class TableCount:
    """One table's rows: in the backup's manifest, in the restored copy, and live."""

    table: str
    backup: int | None
    """``None`` when the backup has no such table (a migration newer than the backup)."""
    restored: int | None
    """After the copy was brought up to this hub's migrations."""
    live: int | None
    """``None`` when the live database has no such table."""


@dataclass(frozen=True)
class RestoreRun:
    """One past run of the restore test. Holds no secret."""

    trigger: RestoreTrigger
    started_at: datetime
    finished_at: datetime
    ok: bool
    error_code: RestoreErrorCode | None
    error: str | None
    commit: str | None
    """The backup commit it restored, once it had one."""
    exported_at: datetime | None
    """When that backup was made."""
    tables: tuple[TableCount, ...]
    """The counts it compared, by table name, once it got that far."""


@dataclass(frozen=True)
class RestoreStatus:
    """The newest restore test runs, and when one last passed."""

    runs: list[RestoreRun]
    """Newest first, up to :data:`KEPT_RUNS`."""
    last_ok_at: datetime | None

    @property
    def last_run(self) -> RestoreRun | None:
        """The newest run, or None before the first."""
        return self.runs[0] if self.runs else None

    @property
    def failing(self) -> bool:
        """Whether the newest run failed: what Hakim needs to see."""
        return self.last_run is not None and not self.last_run.ok


class _FailedError(Exception):
    def __init__(self, code: RestoreErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass
class _Found:
    """What a run found before it stopped, kept with its record."""

    commit: str | None = None
    exported_at: datetime | None = None
    tables: tuple[TableCount, ...] = field(default=())


def _utc_now() -> datetime:
    return datetime.now(UTC)


Sleep = Callable[[float], Awaitable[None]]


class RestoreTester:
    """Runs the restore test once a week and on demand, one run at a time."""

    def __init__(  # noqa: PLR0913 - each is a separate thing a test can swap
        self,
        engine: Engine,
        secrets: Secrets,
        *,
        remote_url: str | None = None,
        state_dir: Path | None = None,
        ssh_program: Sequence[str] = ("ssh",),
        hub_command: Sequence[str] = HUB_COMMAND,
        hub_start_timeout_s: float = HUB_START_TIMEOUT_S,
        now: Callable[[], datetime] = _utc_now,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self._engine = engine
        self._secrets = secrets
        self._url = remote_url or backup_remote_url()
        self._state = state_dir or default_backup_dir().parent
        self._ssh = tuple(ssh_program)
        self._hub_command = tuple(hub_command)
        self._start_timeout_s = hub_start_timeout_s
        self._now = now
        self._sleep = sleep

    def run_once(self, trigger: RestoreTrigger) -> RestoreRun:
        """Run one restore test now and record it. Never raises: a failure is returned."""
        started = self._now()
        found = _Found()
        code: RestoreErrorCode | None = None
        error: str | None = None
        try:
            with _only_one_run(self._state):
                self._test(started, found)
        except _FailedError as failure:
            code, error = failure.code, str(failure)
        except BlockingIOError:
            code = RestoreErrorCode.BUSY
            error = "Another restore test was already running, so this one didn't start."
        except Exception as unexpected:
            log.exception("Restore test: unexpected error")
            code = RestoreErrorCode.UNEXPECTED
            error = f"Unexpected error: {type(unexpected).__name__}."
        if error is not None:
            # Never keep a secret, even one quoted back in git's own message.
            error = redact(error, self._secrets.all_secrets())
        run = RestoreRun(
            trigger=trigger,
            started_at=started,
            finished_at=self._now(),
            ok=code is None,
            error_code=code,
            error=error,
            commit=found.commit,
            exported_at=found.exported_at,
            tables=found.tables,
        )
        _record(self._engine, run)
        if run.ok:
            log.info(
                "Restore test passed: backup %s, made %s, rebuilt a working hub",
                run.commit,
                run.exported_at,
            )
        else:
            log.warning("Restore test failed (%s): %s", code, error)
        return run

    def _test(self, started: datetime, found: _Found) -> None:
        with tempfile.TemporaryDirectory(prefix="finjan-restore-") as name:
            folder = Path(name)
            os.chmod(folder, 0o700)
            sql, manifest = self._clone(folder, found)
            restored_path = folder / "restored" / "finjan.sqlite3"
            _restore(sql, manifest, restored_path)
            found.tables = self._compare(restored_path, manifest)
            _check_counts(found.tables)
            self._check_hub(folder, restored_path)
        if found.exported_at is not None and started - found.exported_at > MAX_BACKUP_AGE:
            raise _FailedError(
                RestoreErrorCode.BACKUP_TOO_OLD,
                "The restore worked, but the newest backup was made "
                f"{found.exported_at.strftime('%Y-%m-%d %H:%M UTC')}, more than "
                f"{MAX_BACKUP_AGE.days} days ago. Check the daily backup on the log page.",
            )

    # --- 1. Clone the backup repo -------------------------------------------

    def _clone(self, folder: Path, found: _Found) -> tuple[bytes, dict[str, Any]]:
        remote = BackupRemote(
            url=self._url,
            # The key leaves the secrets file here, for the length of one run.
            key=None if (key := self._secrets.backup.deploy_key) is None else key.reveal(),
            ssh_program=self._ssh,
        )
        if remote.uses_ssh and remote.key is None:
            raise _FailedError(
                RestoreErrorCode.NO_KEY,
                "The secrets file has no [backup] deploy_key, so the backup repo can't be "
                "read. Run the installer again to make one.",
            )
        copy = LocalCopy(folder / "backup.git", remote)
        try:
            with copy.connected():
                if copy.remote_tip() is None:
                    raise _FailedError(
                        RestoreErrorCode.NO_BACKUP,
                        "The backup repo has no backup yet. Run finjan-backup once, then "
                        "the restore test again.",
                    )
                copy.fetch()
                commit = copy.known_tip()
                if commit is None:  # pragma: no cover - the fetch just set it
                    raise _FailedError(RestoreErrorCode.NO_BACKUP, "The fetch brought nothing.")
                found.commit = commit
                sql = copy.read_file(commit, SQL_FILE)
                manifest_data = copy.read_file(commit, MANIFEST_FILE)
        except GitError as error:
            raise _FailedError(
                RestoreErrorCode.UNREACHABLE,
                f"The backup repo couldn't be reached or read. {error}",
            ) from None
        missing = [
            name for name, data in ((SQL_FILE, sql), (MANIFEST_FILE, manifest_data)) if data is None
        ]
        if sql is None or manifest_data is None:
            raise _FailedError(
                RestoreErrorCode.FILES_MISSING,
                f"The newest backup has no {' or '.join(missing)}.",
            )
        manifest = _manifest(manifest_data)
        found.exported_at = _exported_at(manifest)
        expected = manifest["files"][SQL_FILE]
        if len(sql) != expected["bytes"] or hashlib.sha256(sql).hexdigest() != expected["sha256"]:
            raise _FailedError(
                RestoreErrorCode.CHECKSUM_MISMATCH,
                f"{SQL_FILE} in the backup isn't the file the manifest describes: its size "
                "or SHA-256 differs. The backup may have been changed or cut short.",
            )
        return sql, manifest

    # --- 3. Compare with the live database ------------------------------------

    def _compare(self, restored_path: Path, manifest: dict[str, Any]) -> tuple[TableCount, ...]:
        restored = _counts_at(restored_path)
        live = _live_counts(self._engine)
        backup: dict[str, int] = manifest["tables"]
        names = sorted(set(restored) | set(live) | set(backup))
        return tuple(
            TableCount(
                table=name,
                backup=backup.get(name),
                restored=restored.get(name),
                live=live.get(name),
            )
            for name in names
        )

    # --- 4. Start a hub on the copy ------------------------------------------

    def _check_hub(self, folder: Path, restored_path: Path) -> None:
        expected = _expected_served(restored_path)
        home = folder / "home"
        home.mkdir(mode=0o700)
        secrets_path = home / "secrets.toml"
        # No secrets at all: the second hub can't sign in to xBloom or push a backup.
        fd = os.open(secrets_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(fd)
        port = _free_port()
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "LANG": os.environ.get("LANG", "C.UTF-8"),
            "HOME": str(home),
            "FINJAN_DATABASE_PATH": str(restored_path),
            "FINJAN_SECRETS_PATH": str(secrets_path),
            "FINJAN_MACHINE": "simulator",
            "FINJAN_HOST": "127.0.0.1",
            "FINJAN_PORT": str(port),
            # Never the real backup repo: a folder that isn't there.
            "FINJAN_BACKUP_REMOTE": str(folder / "no-backup-repo.git"),
            "FINJAN_BACKUP_DIR": str(home / "backup.git"),
        }
        hub_log = folder / "hub.log"
        with hub_log.open("wb") as out:
            hub = subprocess.Popen(  # noqa: S603 - the hub's own program, no shell
                self._hub_command,
                env=env,
                cwd=home,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
            )
            try:
                self._check_served(hub, port, expected)
            except _FailedError as failure:
                raise _FailedError(failure.code, f"{failure} {_last_lines(hub_log)}") from None
            finally:
                _stop(hub)

    def _check_served(self, hub: subprocess.Popen[bytes], port: int, expected: "_Served") -> None:
        base = f"http://127.0.0.1:{port}/api/v1"
        deadline = time.monotonic() + self._start_timeout_s
        while True:
            if hub.poll() is not None:
                raise _FailedError(
                    RestoreErrorCode.HUB_FAILED,
                    f"A hub started on the restored copy stopped with exit code {hub.returncode}.",
                )
            status, _ = _get(f"{base}/health")
            if status == 200:
                break
            if time.monotonic() > deadline:
                raise _FailedError(
                    RestoreErrorCode.HUB_FAILED,
                    "A hub started on the restored copy didn't answer within "
                    f"{self._start_timeout_s:.0f} seconds.",
                )
            time.sleep(0.25)
        status, _ = _get(f"{base}/machine")
        _expect(status == 200, "didn't answer for the simulated machine")
        status, body = _get(f"{base}/profiles")
        _expect(status == 200, "didn't list the profiles")
        served_profiles = {profile["id"] for profile in body["profiles"]}
        _expect(
            set(expected.recipes) <= served_profiles,
            "didn't list every profile that has recipes",
        )
        for profile in sorted(served_profiles):
            status, body = _get(f"{base}/profiles/{profile}/recipes")
            ids = sorted(recipe["id"] for recipe in body["recipes"]) if status == 200 else []
            _expect(
                ids == expected.recipes.get(profile, []),
                f"served {len(ids)} recipes for {profile}, but the copy holds "
                f"{len(expected.recipes.get(profile, []))}",
            )
        status, body = _get(f"{base}/brews?limit={HISTORY_CHECKED}")
        _expect(status == 200, "didn't serve the brew history")
        brew_ids = [brew["id"] for brew in body["brews"]]
        _expect(
            brew_ids == expected.brews,
            f"served {len(brew_ids)} brews in history, but the copy holds {len(expected.brews)}",
        )

    # --- The weekly run --------------------------------------------------------

    def next_wait(self) -> timedelta:
        """How long until the next restore test is due, from the runs kept in the database."""
        runs = _runs(self._engine, limit=1)
        if not runs:
            return RESTORE_FIRST_DELAY
        last = runs[0]
        due = last.started_at + (RESTORE_INTERVAL if last.ok else RESTORE_RETRY_AFTER)
        return max(due - self._now(), RESTORE_FIRST_DELAY)

    async def run_weekly(self) -> NoReturn:
        """Run the restore test once a week, until cancelled. A failed run tries again sooner.

        A Pi that was off when a test was due runs it shortly after it starts.
        """
        wait = self.next_wait()
        while True:
            await self._sleep(wait.total_seconds())
            try:
                run = await asyncio.to_thread(self.run_once, RestoreTrigger.WEEKLY)
                wait = RESTORE_INTERVAL if run.ok else RESTORE_RETRY_AFTER
            except Exception:  # pragma: no cover - run_once never raises
                log.exception("Restore test: the weekly run failed")
                wait = RESTORE_RETRY_AFTER


# --- 2. Restore into a new database --------------------------------------------


def _manifest(data: bytes) -> dict[str, Any]:
    try:
        manifest = json.loads(data)
        files = manifest["files"][SQL_FILE]
        tables = manifest["tables"]
        ok = (
            isinstance(files["bytes"], int)
            and isinstance(files["sha256"], str)
            and isinstance(tables, dict)
            and all(isinstance(count, int) for count in tables.values())
            and isinstance(manifest["exported_at"], str)
        )
    except (ValueError, KeyError, TypeError):
        ok = False
    if not ok:
        raise _FailedError(
            RestoreErrorCode.FILES_MISSING,
            f"The newest backup's {MANIFEST_FILE} can't be read: it isn't the manifest the "
            "backup writes.",
        )
    result: dict[str, Any] = manifest
    return result


def _exported_at(manifest: dict[str, Any]) -> datetime | None:
    try:
        moment = datetime.fromisoformat(manifest["exported_at"])
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


_REFUSED_ACTIONS = frozenset({sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH})
"""What the backup's SQL may never do while it is restored: open or close another file."""


def _only_this_database(refused: list[int]) -> Callable[..., int]:
    """An SQLite authorizer that refuses ATTACH and DETACH, and notes each refusal."""

    def authorize(action: int, *_: object) -> int:
        if action in _REFUSED_ACTIONS:
            refused.append(action)
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    return authorize


def _restore(sql: bytes, manifest: dict[str, Any], path: Path) -> None:
    """Rebuild a database at ``path`` from ``sql``, and check it against ``manifest``."""
    path.parent.mkdir(mode=0o700)
    refused: list[int] = []
    try:
        connection = sqlite3.connect(path)
        try:
            # The SQL comes from the backup repo, so it is only data to load. It may
            # never open another database file: an ATTACH could reach the live
            # database, and VACUUM INTO (an ATTACH too) could write anywhere.
            connection.set_authorizer(_only_this_database(refused))
            connection.executescript(sql.decode("utf-8"))
            connection.set_authorizer(None)
            counts = row_counts(connection)
            revision = _revision(connection)
        finally:
            connection.close()
    except (sqlite3.Error, UnicodeDecodeError) as error:
        if refused:
            raise _FailedError(
                RestoreErrorCode.SQL_FAILED,
                f"{SQL_FILE} tried to open another database file, which a backup never "
                "does, so nothing was restored. The backup repo may have been changed: "
                "check 7kim/finjan-backup on GitHub.",
            ) from None
        raise _FailedError(
            RestoreErrorCode.SQL_FAILED,
            f"{SQL_FILE} couldn't be restored into a new database: {type(error).__name__}.",
        ) from None
    expected: dict[str, int] = manifest["tables"]
    wrong = sorted(
        name for name in set(counts) | set(expected) if counts.get(name) != expected.get(name)
    )
    if wrong:
        raise _FailedError(
            RestoreErrorCode.COUNTS_MISMATCH,
            "The restored copy doesn't have the rows the backup's manifest says, in "
            + ", ".join(
                f"{name} ({counts.get(name, 'no table')} restored, "
                f"{expected.get(name, 'no table')} in the manifest)"
                for name in wrong
            )
            + ".",
        )
    if revision != manifest.get("schema_revision"):
        raise _FailedError(
            RestoreErrorCode.SQL_FAILED,
            f"The restored copy is at migration {revision}, but the backup's manifest says "
            f"{manifest.get('schema_revision')}.",
        )
    engine = create_db_engine(path)
    try:
        migrate(engine)
    except Exception as error:
        log.exception("Restore test: the restored copy couldn't be migrated")
        raise _FailedError(
            RestoreErrorCode.SQL_FAILED,
            "The restored copy couldn't be brought up to this hub's migrations: "
            f"{type(error).__name__}.",
        ) from None
    finally:
        engine.dispose()


def _revision(connection: sqlite3.Connection) -> str | None:
    try:
        row = connection.execute("SELECT version_num FROM alembic_version").fetchone()
    except sqlite3.Error:
        return None
    return None if row is None else str(row[0])


def _counts_at(path: Path) -> dict[str, int]:
    connection = sqlite3.connect(path)
    try:
        return row_counts(connection)
    finally:
        connection.close()


def _live_counts(engine: Engine) -> dict[str, int]:
    raw = engine.raw_connection()
    try:
        source = raw.driver_connection
        if not isinstance(source, sqlite3.Connection):  # pragma: no cover - always SQLite
            msg = "The restore test needs the hub's SQLite database."
            raise TypeError(msg)
        return row_counts(source)
    finally:
        raw.close()


def _check_counts(tables: Sequence[TableCount]) -> None:
    missing = [count.table for count in tables if count.live is not None and count.restored is None]
    if missing:
        raise _FailedError(
            RestoreErrorCode.TABLES_MISSING,
            "The restored copy has no " + ", ".join(missing) + " table, which the live "
            "database has. The backup doesn't hold all of Finjan's data.",
        )
    fewer = [
        count
        for count in tables
        if count.table in GROWING_TABLES
        and count.live is not None
        and count.restored is not None
        and count.live < count.restored
    ]
    if fewer:
        raise _FailedError(
            RestoreErrorCode.LIVE_HAS_FEWER,
            "The live database has fewer rows than the backup in "
            + ", ".join(f"{c.table} ({c.live} live, {c.restored} in the backup)" for c in fewer)
            + ". Finjan only ever adds to these, so data may have been lost on the Pi. "
            "Don't restore over it before checking.",
        )


# --- 4. What the second hub must serve ------------------------------------------


@dataclass(frozen=True)
class _Served:
    recipes: dict[str, list[str]]
    """Each profile's synced recipe ids, sorted."""
    brews: list[int]
    """The newest brew ids, newest first, as the history lists them."""


def _expected_served(path: Path) -> _Served:
    connection = sqlite3.connect(path)
    try:
        recipes: dict[str, list[str]] = {}
        for profile, recipe_id in connection.execute(
            "SELECT profile, account_recipe_id FROM synced_recipes"
        ):
            recipes.setdefault(str(profile), []).append(str(recipe_id))
        brews = [
            int(row[0])
            for row in connection.execute(
                "SELECT id FROM brews ORDER BY id DESC LIMIT ?",
                (HISTORY_CHECKED,),
            )
        ]
    finally:
        connection.close()
    return _Served(recipes={key: sorted(ids) for key, ids in recipes.items()}, brews=brews)


def _expect(ok: bool, what: str) -> None:
    if not ok:
        raise _FailedError(
            RestoreErrorCode.HUB_FAILED, f"A hub started on the restored copy {what}."
        )


def _get(url: str) -> tuple[int, Any]:
    """GET ``url`` on the Pi itself: its status and its JSON body, or 0 when nothing answered."""
    try:
        with urllib.request.urlopen(url, timeout=10) as answer:  # noqa: S310 - our own http URL
            return int(answer.status), json.loads(answer.read())
    except urllib.error.HTTPError as error:
        return int(error.code), None
    except (OSError, ValueError):
        return 0, None


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


def _stop(hub: subprocess.Popen[bytes]) -> None:
    if hub.poll() is not None:
        return
    hub.terminate()
    try:
        hub.wait(timeout=15)
    except subprocess.TimeoutExpired:  # pragma: no cover - the hub stops on SIGTERM
        hub.kill()
        hub.wait()


def _last_lines(hub_log: Path) -> str:
    """The second hub's last log lines, for the message. Its database holds no secret."""
    try:
        lines = hub_log.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:  # pragma: no cover - the file is ours
        return ""
    said = " | ".join(line.strip() for line in lines[-3:] if line.strip())[-400:]
    return f"Its last log lines: {said}" if said else ""


# --- Records ---------------------------------------------------------------------


@contextlib.contextmanager
def _only_one_run(state_dir: Path) -> Iterator[None]:
    """Hold a lock in the hub's state folder, so the timer and a run by hand never overlap."""
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(state_dir / ".restore-test.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _record(engine: Engine, run: RestoreRun) -> None:
    with Session(engine) as session, session.begin():
        session.add(
            RestoreRunRow(
                trigger=run.trigger.value,
                started_at=run.started_at,
                finished_at=run.finished_at,
                ok=run.ok,
                error_code=None if run.error_code is None else run.error_code.value,
                error=run.error,
                commit=run.commit,
                exported_at=run.exported_at,
                tables=[
                    {
                        "table": count.table,
                        "backup": count.backup,
                        "restored": count.restored,
                        "live": count.live,
                    }
                    for count in run.tables
                ]
                or None,
            )
        )


def _utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _from_row(row: RestoreRunRow) -> RestoreRun:
    return RestoreRun(
        trigger=RestoreTrigger(row.trigger),
        started_at=_utc(row.started_at),
        finished_at=_utc(row.finished_at),
        ok=row.ok,
        error_code=None if row.error_code is None else RestoreErrorCode(row.error_code),
        error=row.error,
        commit=row.commit,
        exported_at=None if row.exported_at is None else _utc(row.exported_at),
        tables=tuple(
            TableCount(
                table=str(item["table"]),
                backup=item.get("backup"),
                restored=item.get("restored"),
                live=item.get("live"),
            )
            for item in row.tables or []
        ),
    )


def _runs(engine: Engine, *, limit: int) -> list[RestoreRun]:
    with Session(engine) as session:
        rows = session.scalars(
            select(RestoreRunRow)
            .order_by(RestoreRunRow.started_at.desc(), RestoreRunRow.id.desc())
            .limit(limit)
        )
        return [_from_row(row) for row in rows]


def restore_status(engine: Engine) -> RestoreStatus:
    """The newest restore test runs and when one last passed."""
    with Session(engine) as session:
        last_ok = session.scalar(
            select(RestoreRunRow.finished_at)
            .where(RestoreRunRow.ok.is_(True))
            .order_by(RestoreRunRow.finished_at.desc())
            .limit(1)
        )
    return RestoreStatus(
        runs=_runs(engine, limit=KEPT_RUNS),
        last_ok_at=None if last_ok is None else _utc(last_ok),
    )
