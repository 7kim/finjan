"""The backup's two commands on the Pi (#48).

- ``finjan-backup-key``: the installer runs it as the hub's user. It makes the
  Pi's backup key once, keeps the private half in the secrets file (mode 600,
  decision 0007), and prints the public half, for Hakim to add to the backup
  repo as a deploy key with write access. A deploy key reaches that one repo
  and nothing else. Running it again keeps the key and prints the same public key.
- ``finjan-backup``: runs one backup now, as the hub's user, and says how it went.
  For a check by hand; the hub backs up once a day by itself.
- ``finjan-restore-test``: runs the restore test now (#49), as the hub's user,
  and says how it went. For the first pass by hand; the hub runs it once a week.

See ``docs/decisions/0027-daily-backup.md`` and ``docs/decisions/0028-restore-test.md``.
"""

import logging
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TextIO

from finjan.core.backup.restore import RestoreTester, RestoreTrigger
from finjan.core.backup.service import BackupRunner, BackupTrigger
from finjan.core.secrets import (
    EXIT_CONFIG,
    SecretsError,
    default_secrets_path,
    install_log_redaction,
    load_secrets,
    load_secrets_or_exit,
)
from finjan.core.secrets.setup import add_backup_key
from finjan.core.storage import create_db_engine, migrate

EXIT_UNAVAILABLE = 69
"""EX_UNAVAILABLE from sysexits.h: ssh-keygen isn't there."""
EXIT_FAILED = 1
KEY_COMMENT = "finjan-pi-backup"


def _ssh_keygen(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed program, arguments from this module
        ["ssh-keygen", *args],  # noqa: S607 - found on PATH, as on the Pi
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )


def make_key() -> str:
    """Make a new ed25519 SSH key with no passphrase and return its private half.

    It is made in a new private folder that is removed straight after.
    """
    with tempfile.TemporaryDirectory(prefix="finjan-key-") as folder:
        os.chmod(folder, 0o700)
        key_file = Path(folder) / "key"
        _ssh_keygen("-q", "-t", "ed25519", "-N", "", "-C", KEY_COMMENT, "-f", str(key_file))
        return key_file.read_text(encoding="utf-8")


def public_key(private_key: str) -> str:
    """The public half of ``private_key``, one line, as GitHub's deploy key page takes it."""
    with tempfile.TemporaryDirectory(prefix="finjan-key-") as folder:
        os.chmod(folder, 0o700)
        key_file = Path(folder) / "key"
        fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(private_key.rstrip("\n") + "\n")
        found = _ssh_keygen("-y", "-f", str(key_file)).stdout.strip()
    kind, blob = found.split()[:2]
    return f"{kind} {blob} {KEY_COMMENT}"


def key_main(argv: list[str] | None = None, out: TextIO | None = None) -> int:
    """Make the backup key if the secrets file has none, then print its public half.

    Usage: ``finjan-backup-key [PATH]``. Exits 0 when it printed the public key,
    78 when the secrets file can't be used, and 69 when ssh-keygen isn't there.
    """
    args = sys.argv[1:] if argv is None else argv
    stream = out if out is not None else sys.stdout
    path = Path(args[0]) if args else default_secrets_path()
    try:
        secrets = load_secrets(path)
        key = secrets.backup.deploy_key
        if key is None:
            add_backup_key(path, make_key())
            key = load_secrets(path).backup.deploy_key
            print(f"Backup key made and kept in {path}", file=sys.stderr)
        else:
            print(f"Backup key already in {path}, kept as it is", file=sys.stderr)
        assert key is not None  # noqa: S101 - it was just added, or it was there
        print(public_key(key.reveal()), file=stream)
    except SecretsError as error:
        print(f"Secrets file problem: {error}", file=sys.stderr)
        return EXIT_CONFIG
    except (FileNotFoundError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        print(
            "ssh-keygen couldn't make or read the backup key. Install openssh-client, "
            "or run the installer again.",
            file=sys.stderr,
        )
        return EXIT_UNAVAILABLE
    return 0


def run_main(argv: list[str] | None = None, out: TextIO | None = None) -> int:
    """Run one backup now and say how it went. Exits 0 when it worked, 1 when not.

    Usage: ``finjan-backup``, as the hub's user. It uses the hub's secrets file,
    database and local copy of the backup repo, and waits for no daily timer.
    """
    del argv
    stream = out if out is not None else sys.stdout
    secrets = load_secrets_or_exit()
    install_log_redaction(secrets)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    engine = create_db_engine()
    migrate(engine)
    run = BackupRunner(engine, secrets).run_once(BackupTrigger.BY_HAND)
    engine.dispose()
    if run.ok:
        print(f"Backup pushed: commit {run.commit}, {run.size_bytes} bytes.", file=stream)
        return 0
    print(f"Backup failed ({run.error_code}): {run.error}", file=sys.stderr)
    return EXIT_FAILED


def restore_main(argv: list[str] | None = None, out: TextIO | None = None) -> int:
    """Run the restore test now and say how it went. Exits 0 when it passed, 1 when not.

    Usage: ``finjan-restore-test``, as the hub's user. It clones the backup repo
    with the hub's key, restores the newest backup into a temporary database,
    compares it with the hub's database, starts a second hub on it with the
    simulated machine, and records the run where the hub shows it.
    """
    del argv
    stream = out if out is not None else sys.stdout
    secrets = load_secrets_or_exit()
    install_log_redaction(secrets)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    engine = create_db_engine()
    migrate(engine)
    run = RestoreTester(engine, secrets).run_once(RestoreTrigger.BY_HAND)
    engine.dispose()
    if run.ok:
        print(
            f"Restore test passed: backup {run.commit}, made {run.exported_at}, "
            f"{len(run.tables)} tables checked, and a hub started on it served its recipes "
            "and history.",
            file=stream,
        )
        for count in run.tables:
            print(f"  {count.table}: {count.backup} in the backup, {count.live} live", file=stream)
        return 0
    print(f"Restore test failed ({run.error_code}): {run.error}", file=sys.stderr)
    return EXIT_FAILED
