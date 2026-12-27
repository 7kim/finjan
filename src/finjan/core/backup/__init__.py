"""The daily add-only backup of the hub's data to the private backup repo (#48, FR-50).

- :func:`export_database` makes the data-only export (NFR-11).
- :func:`scan` is the secret scan that runs before every backup (NFR-10).
- :class:`LocalCopy` is the add-only git: it never forces, deletes or rewrites.
- :class:`BackupRunner` runs it all once a day and records every run.
- :class:`RestoreTester` proves once a week that the newest backup rebuilds a working hub (#49).

See ``docs/decisions/0027-daily-backup.md`` and ``docs/decisions/0028-restore-test.md``.
"""

from finjan.core.backup.export import EXPORT_FILES, MANIFEST_FILE, SQL_FILE, Export, export_database
from finjan.core.backup.git import (
    BRANCH,
    FORBIDDEN_OPTIONS,
    GIT_COMMANDS,
    KNOWN_HOSTS,
    BackupRemote,
    ForbiddenGitCommandError,
    GitError,
    HistoryChangedError,
    LocalCopy,
    PushRejectedError,
    check_git_args,
)
from finjan.core.backup.restore import (
    MAX_BACKUP_AGE,
    RESTORE_FIRST_DELAY,
    RESTORE_INTERVAL,
    RESTORE_RETRY_AFTER,
    RestoreErrorCode,
    RestoreRun,
    RestoreStatus,
    RestoreTester,
    RestoreTrigger,
    TableCount,
    restore_status,
)
from finjan.core.backup.scan import Finding, scan
from finjan.core.backup.service import (
    BACKUP_DIR_ENV,
    BACKUP_INTERVAL,
    BACKUP_REMOTE_ENV,
    DEFAULT_REMOTE,
    FIRST_RUN_DELAY,
    RETRY_AFTER,
    BackupErrorCode,
    BackupRun,
    BackupRunner,
    BackupStatus,
    BackupTrigger,
    backup_remote_url,
    backup_status,
    default_backup_dir,
)

__all__ = [
    "BACKUP_DIR_ENV",
    "BACKUP_INTERVAL",
    "BACKUP_REMOTE_ENV",
    "BRANCH",
    "DEFAULT_REMOTE",
    "EXPORT_FILES",
    "FIRST_RUN_DELAY",
    "FORBIDDEN_OPTIONS",
    "GIT_COMMANDS",
    "KNOWN_HOSTS",
    "MANIFEST_FILE",
    "MAX_BACKUP_AGE",
    "RESTORE_FIRST_DELAY",
    "RESTORE_INTERVAL",
    "RESTORE_RETRY_AFTER",
    "RETRY_AFTER",
    "SQL_FILE",
    "BackupErrorCode",
    "BackupRemote",
    "BackupRun",
    "BackupRunner",
    "BackupStatus",
    "BackupTrigger",
    "Export",
    "Finding",
    "ForbiddenGitCommandError",
    "GitError",
    "HistoryChangedError",
    "LocalCopy",
    "PushRejectedError",
    "RestoreErrorCode",
    "RestoreRun",
    "RestoreStatus",
    "RestoreTester",
    "RestoreTrigger",
    "TableCount",
    "backup_remote_url",
    "backup_status",
    "check_git_args",
    "default_backup_dir",
    "export_database",
    "restore_status",
    "scan",
]
