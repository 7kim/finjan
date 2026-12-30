"""The daily backup (#48, FR-50): export, scan, commit on top, push, record.

:class:`BackupRunner` runs one backup at a time, once a day from the hub's
background work and on demand from ``finjan-backup``. Every run that starts, ok or
failed, is one row in ``backup_runs``; a failure is logged too, and shown on the Pi's
log page and by ``GET /api/v1/backup``. See ``docs/decisions/0027-daily-backup.md``.
"""

import asyncio
import fcntl
import logging
import os
from collections.abc import Awaitable, Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import NoReturn

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from finjan.core.backup.export import EXPORT_FILES, export_database
from finjan.core.backup.git import (
    BackupRemote,
    GitError,
    HistoryChangedError,
    LocalCopy,
    PushRejectedError,
)
from finjan.core.backup.scan import scan
from finjan.core.secrets import Secrets, redact
from finjan.core.storage import BackupRunRow

log = logging.getLogger(__name__)

BACKUP_REMOTE_ENV = "FINJAN_BACKUP_REMOTE"
BACKUP_DIR_ENV = "FINJAN_BACKUP_DIR"
DEFAULT_REMOTE = "git@github.com:7kim/finjan-backup.git"
"""The private backup repo. Its deploy key is the Pi's, and reaches nothing else."""

BACKUP_INTERVAL = timedelta(days=1)
RETRY_AFTER = timedelta(hours=3)
"""After a failed run, how long until the next try."""
FIRST_RUN_DELAY = timedelta(minutes=10)
"""After the hub starts, how long until a backup that is due runs, so the start settles first."""
KEPT_RUNS = 30
"""How many runs the status shows."""


class BackupTrigger(StrEnum):
    """Why a backup ran."""

    DAILY = "daily"
    BY_HAND = "by hand"


class BackupErrorCode(StrEnum):
    """Why a backup failed. Stable, like the API's error codes."""

    NO_KEY = "backup_no_key"
    SECRET_FOUND = "backup_secret_found"  # noqa: S105 - a code, not a secret
    EXPORT_FAILED = "backup_export_failed"
    UNREACHABLE = "backup_unreachable"
    HISTORY_CHANGED = "backup_history_changed"
    PUSH_REJECTED = "backup_push_rejected"
    BUSY = "backup_busy"
    UNEXPECTED = "backup_unexpected"


@dataclass(frozen=True)
class BackupRun:
    """One past run of the backup. Holds no secret."""

    trigger: BackupTrigger
    started_at: datetime
    finished_at: datetime
    ok: bool
    error_code: BackupErrorCode | None
    error: str | None
    commit: str | None
    size_bytes: int | None


@dataclass(frozen=True)
class BackupStatus:
    """The newest runs, and when the backup last worked."""

    runs: list[BackupRun]
    """Newest first, up to :data:`KEPT_RUNS`."""
    last_ok_at: datetime | None

    @property
    def last_run(self) -> BackupRun | None:
        """The newest run, or None before the first."""
        return self.runs[0] if self.runs else None

    @property
    def failing(self) -> bool:
        """Whether the newest run failed: what Hakim needs to see."""
        return self.last_run is not None and not self.last_run.ok


class _FailedError(Exception):
    def __init__(self, code: BackupErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code


def default_backup_dir() -> Path:
    """Where the local copy of the backup repo lives unless ``FINJAN_BACKUP_DIR`` says otherwise.

    Defaults to ``$XDG_STATE_HOME/finjan/backup.git``, which on the Pi is
    ``~/.local/state/finjan/backup.git`` in the hub's home.
    """
    override = os.environ.get(BACKUP_DIR_ENV)
    if override:
        return Path(override).expanduser()
    state_home = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(state_home) / "finjan" / "backup.git"


def backup_remote_url() -> str:
    """The backup repo's URL, from ``FINJAN_BACKUP_REMOTE`` or :data:`DEFAULT_REMOTE`."""
    return os.environ.get(BACKUP_REMOTE_ENV) or DEFAULT_REMOTE


def _utc_now() -> datetime:
    return datetime.now(UTC)


Sleep = Callable[[float], Awaitable[None]]


class BackupRunner:
    """Runs the backup once a day and on demand, one run at a time."""

    def __init__(  # noqa: PLR0913 - each is a separate thing a test can swap
        self,
        engine: Engine,
        secrets: Secrets,
        *,
        remote_url: str | None = None,
        local_dir: Path | None = None,
        ssh_program: Sequence[str] = ("ssh",),
        now: Callable[[], datetime] = _utc_now,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self._engine = engine
        self._secrets = secrets
        self._url = remote_url or backup_remote_url()
        self._dir = local_dir or default_backup_dir()
        self._ssh = tuple(ssh_program)
        self._now = now
        self._sleep = sleep

    def run_once(self, trigger: BackupTrigger) -> BackupRun:
        """Run one backup now and record it. Never raises: a failure is returned.

        A run refused because another is going never started, so it isn't recorded (#141).
        """
        started = self._now()
        size: int | None = None
        commit: str | None = None
        code: BackupErrorCode | None = None
        error: str | None = None
        try:
            with _only_one_run(self._dir):
                commit, size = self._back_up(started)
        except _FailedError as failure:
            code, error = failure.code, str(failure)
        except BlockingIOError:
            code = BackupErrorCode.BUSY
            error = "Another backup was already running, so this one didn't start."
        except Exception as unexpected:
            log.exception("Backup: unexpected error")
            code = BackupErrorCode.UNEXPECTED
            error = f"Unexpected error: {type(unexpected).__name__}."
        if error is not None:
            # Never keep a secret, even one quoted back in git's own message.
            error = redact(error, self._secrets.all_secrets())
        run = BackupRun(
            trigger=trigger,
            started_at=started,
            finished_at=self._now(),
            ok=code is None,
            error_code=code,
            error=error,
            commit=commit,
            size_bytes=size,
        )
        if code is BackupErrorCode.BUSY:
            log.info("Backup: %s", error)
            return run
        _record(self._engine, run)
        if run.ok:
            log.info("Backup: pushed %s (%d bytes) to the backup repo", commit, size or 0)
        else:
            log.warning("Backup failed (%s): %s", code, error)
        return run

    def _back_up(self, started: datetime) -> tuple[str, int]:
        remote = BackupRemote(
            url=self._url,
            # The key leaves the secrets file here, for the length of one run.
            key=None if (key := self._secrets.backup.deploy_key) is None else key.reveal(),
            ssh_program=self._ssh,
        )
        if remote.uses_ssh and remote.key is None:
            raise _FailedError(
                BackupErrorCode.NO_KEY,
                "The secrets file has no [backup] deploy_key. Run the installer again to "
                "make one, then add it to the backup repo as a deploy key with write access.",
            )
        try:
            export = export_database(self._engine, at=started)
        except Exception as error:
            log.exception("Backup: the database couldn't be exported")
            raise _FailedError(
                BackupErrorCode.EXPORT_FAILED,
                f"The database couldn't be exported: {type(error).__name__}.",
            ) from None
        unexpected_files = sorted(set(export.files) - set(EXPORT_FILES))
        if unexpected_files:  # pragma: no cover - the export only ever makes EXPORT_FILES
            raise _FailedError(BackupErrorCode.EXPORT_FAILED, "The export made files it shouldn't.")
        message = f"Backup {started.strftime('%Y-%m-%d %H:%M UTC')}\n"
        findings = scan(
            {**export.files, "commit message": message.encode()}, self._secrets.all_secrets()
        )
        if findings:
            raise _FailedError(
                BackupErrorCode.SECRET_FOUND,
                "The secret scan found "
                + "; ".join(str(finding) for finding in findings)
                + ". Nothing was committed or pushed.",
            )
        copy = LocalCopy(self._dir, remote)
        try:
            with copy.connected():
                parent = None
                if copy.remote_tip() is not None:
                    copy.fetch()
                    parent = copy.known_tip()
                elif copy.known_tip() is not None:
                    # This Pi pushed before, and now the branch is gone: someone deleted it.
                    raise HistoryChangedError(
                        "The backup repo's branch is gone, though this Pi pushed to it "
                        "before. Nothing was pushed. Check 7kim/finjan-backup on GitHub."
                    )
                commit = copy.commit(export.files, parent, message)
                copy.push(commit, parent)
        except HistoryChangedError as error:
            raise _FailedError(BackupErrorCode.HISTORY_CHANGED, str(error)) from None
        except PushRejectedError as error:
            raise _FailedError(BackupErrorCode.PUSH_REJECTED, str(error)) from None
        except GitError as error:
            raise _FailedError(
                BackupErrorCode.UNREACHABLE,
                f"The backup repo couldn't be reached or read. {error}",
            ) from None
        return commit, export.size_bytes

    def next_wait(self) -> timedelta:
        """How long until the next backup is due, from the runs kept in the database."""
        runs = _runs(self._engine, limit=1)
        if not runs:
            return FIRST_RUN_DELAY
        last = runs[0]
        due = last.started_at + (BACKUP_INTERVAL if last.ok else RETRY_AFTER)
        return max(due - self._now(), FIRST_RUN_DELAY)

    async def run_daily(self) -> NoReturn:
        """Back up once a day, until cancelled. A failed run tries again sooner.

        A Pi that was off when a backup was due backs up shortly after it starts.
        """
        wait = self.next_wait()
        while True:
            await self._sleep(wait.total_seconds())
            try:
                run = await asyncio.to_thread(self.run_once, BackupTrigger.DAILY)
                wait = BACKUP_INTERVAL if run.ok else RETRY_AFTER
            except Exception:  # pragma: no cover - run_once never raises
                log.exception("Backup: the daily run failed")
                wait = RETRY_AFTER


@contextmanager
def _only_one_run(local_dir: Path) -> Iterator[None]:
    """Hold a lock beside the local copy, so the timer and a run by hand never overlap."""
    local_dir.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock_path = local_dir.parent / f".{local_dir.name}.lock"
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _record(engine: Engine, run: BackupRun) -> None:
    with Session(engine) as session, session.begin():
        session.add(
            BackupRunRow(
                trigger=run.trigger.value,
                started_at=run.started_at,
                finished_at=run.finished_at,
                ok=run.ok,
                error_code=None if run.error_code is None else run.error_code.value,
                error=run.error,
                commit=run.commit,
                size_bytes=run.size_bytes,
            )
        )


def _utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _from_row(row: BackupRunRow) -> BackupRun:
    return BackupRun(
        trigger=BackupTrigger(row.trigger),
        started_at=_utc(row.started_at),
        finished_at=_utc(row.finished_at),
        ok=row.ok,
        error_code=None if row.error_code is None else BackupErrorCode(row.error_code),
        error=row.error,
        commit=row.commit,
        size_bytes=row.size_bytes,
    )


def _runs(engine: Engine, *, limit: int) -> list[BackupRun]:
    with Session(engine) as session:
        rows = session.scalars(
            select(BackupRunRow)
            .order_by(BackupRunRow.started_at.desc(), BackupRunRow.id.desc())
            .limit(limit)
        )
        return [_from_row(row) for row in rows]


def backup_status(engine: Engine) -> BackupStatus:
    """The newest backup runs and when the backup last worked."""
    with Session(engine) as session:
        last_ok = session.scalar(
            select(BackupRunRow.finished_at)
            .where(BackupRunRow.ok.is_(True))
            .order_by(BackupRunRow.finished_at.desc())
            .limit(1)
        )
    return BackupStatus(
        runs=_runs(engine, limit=KEPT_RUNS),
        last_ok_at=None if last_ok is None else _utc(last_ok),
    )
