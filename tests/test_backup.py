"""The daily add-only backup (#48, FR-50, NFR-10, NFR-11).

"How to test" in #48: run the backup twice, check two commits, no secrets, and
that a force-push isn't possible from the code. The backup repo here is a bare
git repo in a temporary folder, with a hook that refuses anything but a
fast-forward, so every push the backup makes is checked to only add. The SSH
tests run git through ``tests/fake_ssh.py``, which never leaves the machine.

All values are fake. Nothing reaches GitHub, xBloom or a machine.
"""

import asyncio
import hashlib
import itertools
import json
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import Engine, inspect, text

from finjan.api.app import API_PREFIX, create_app
from finjan.api.log_view import LOG_PATH, backup_warning
from finjan.core.backup import (
    BACKUP_INTERVAL,
    EXPORT_FILES,
    FIRST_RUN_DELAY,
    FORBIDDEN_OPTIONS,
    GIT_COMMANDS,
    KNOWN_HOSTS,
    MANIFEST_FILE,
    RETRY_AFTER,
    SQL_FILE,
    BackupErrorCode,
    BackupRemote,
    BackupRunner,
    BackupTrigger,
    ForbiddenGitCommandError,
    backup_status,
    check_git_args,
    commands,
    export_database,
    scan,
)
from finjan.core.backup.git import LocalCopy
from finjan.core.brewing.history import add_brew
from finjan.core.phones import make_sign_in_code
from finjan.core.profiles import HAKIM
from finjan.core.secrets import BackupKeys, Secret, Secrets, XBloomLogin, load_secrets
from finjan.core.storage import current_revision, migrate
from finjan.core.storage.database import alembic_config
from tests.fake_hub import SECRETS, seeded_hub

NOW = datetime(2026, 12, 27, 3, 30, tzinfo=UTC)
FAKE_SSH = Path(__file__).with_name("fake_ssh.py")
ZERO = "0" * 40
GIT = shutil.which("git") or "git"

PRE_RECEIVE = """#!/bin/sh
# Like a protected branch: only fast-forwards, never a delete or a rewrite.
while read -r old new ref; do
    echo "$old $new $ref" >> "$GIT_DIR/updates.log"
    if [ "$new" = 0000000000000000000000000000000000000000 ]; then
        echo "refused: delete" >&2; exit 1
    fi
    if [ "$old" != 0000000000000000000000000000000000000000 ] &&
        ! git merge-base --is-ancestor "$old" "$new"; then
        echo "refused: not a fast-forward" >&2; exit 1
    fi
done
"""


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        [GIT, "--git-dir", str(repo), *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


@dataclass
class Clock:
    at: datetime = NOW

    def __call__(self) -> datetime:
        return self.at


@pytest.fixture
def remote(tmp_path: Path) -> Path:
    """The backup repo: an empty bare repo that takes only fast-forwards."""
    path = tmp_path / "finjan-backup.git"
    subprocess.run(
        [GIT, "init", "--bare", "--quiet", "--initial-branch", "main", str(path)], check=True
    )
    hook = path / "hooks" / "pre-receive"
    hook.write_text(PRE_RECEIVE)
    hook.chmod(0o755)
    return path


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def make_runner(
    engine: Engine, tmp_path: Path, remote: Path, clock: Clock
) -> Callable[..., BackupRunner]:
    seeded_hub(engine)  # a real database: profiles and synced recipes

    def make(secrets: Secrets = SECRETS, **kwargs: Any) -> BackupRunner:  # noqa: ANN401
        kwargs.setdefault("remote_url", str(remote))
        kwargs.setdefault("local_dir", tmp_path / "state" / "backup.git")
        return BackupRunner(engine, secrets, now=clock, **kwargs)

    return make


def commits(remote: Path) -> list[str]:
    return git(remote, "rev-list", "main").splitlines()


def files_at(remote: Path, ref: str = "main") -> dict[str, bytes]:
    names = git(remote, "ls-tree", "--name-only", ref).splitlines()
    return {
        name: subprocess.run(
            [GIT, "--git-dir", str(remote), "show", f"{ref}:{name}"],
            capture_output=True,
            check=True,
        ).stdout
        for name in names
    }


# --- Two runs, two commits, data only -------------------------------------------------------


def test_two_runs_make_two_commits_of_data_only(
    make_runner: Callable[..., BackupRunner], remote: Path, clock: Clock
) -> None:
    runner = make_runner()
    first = runner.run_once(BackupTrigger.DAILY)
    clock.at += BACKUP_INTERVAL
    second = runner.run_once(BackupTrigger.DAILY)

    assert first.ok, first.error
    assert second.ok, second.error
    assert commits(remote) == [second.commit, first.commit]
    assert git(remote, "rev-parse", f"{second.commit}^") == first.commit
    assert set(files_at(remote)) == set(EXPORT_FILES) == {SQL_FILE, MANIFEST_FILE}
    # Every commit touched only the export.
    for sha in (first.commit, second.commit):
        assert first.commit is not None
        changed = git(remote, "show", "--name-only", "--format=", sha or "").splitlines()
        assert set(changed) <= set(EXPORT_FILES)


def test_the_backup_holds_the_whole_database_and_restores(
    make_runner: Callable[..., BackupRunner], remote: Path, engine: Engine, tmp_path: Path
) -> None:
    run = make_runner().run_once(BackupTrigger.DAILY)
    assert run.ok, run.error
    files = files_at(remote)
    manifest = json.loads(files[MANIFEST_FILE])
    assert manifest["schema_revision"] == current_revision(engine)
    assert manifest["exported_at"] == NOW.isoformat()
    assert manifest["files"][SQL_FILE]["bytes"] == len(files[SQL_FILE])
    assert manifest["tables"]["synced_recipes"] == 2
    assert manifest["tables"]["profiles"] == 3

    # Rebuild a database from the backup: every table has its rows back.
    restored = sqlite3.connect(tmp_path / "restored.sqlite3")
    restored.executescript(files[SQL_FILE].decode())
    for table, count in manifest["tables"].items():
        query = f'SELECT COUNT(*) FROM "{table}"'  # noqa: S608 - names from the manifest
        assert restored.execute(query).fetchone()[0] == count
    restored.close()


def test_no_secret_is_in_the_backup(make_runner: Callable[..., BackupRunner], remote: Path) -> None:
    run = make_runner().run_once(BackupTrigger.DAILY)
    assert run.ok, run.error
    every_byte = b"".join(files_at(remote).values())
    for secret in SECRETS.all_secrets():
        assert secret.reveal().encode() not in every_byte
    assert scan(files_at(remote), SECRETS.all_secrets()) == []


def test_an_open_sign_in_code_stays_out_of_the_backup(
    make_runner: Callable[..., BackupRunner], remote: Path, engine: Engine
) -> None:
    code = make_sign_in_code(engine, HAKIM)
    run = make_runner().run_once(BackupTrigger.DAILY)
    assert run.ok, run.error
    files = files_at(remote)
    assert hashlib.sha256(code.code.encode()).hexdigest().encode() not in files[SQL_FILE]
    # The empty table stays, so the restored hub can make codes.
    assert b"CREATE TABLE phone_sign_in_codes" in files[SQL_FILE]
    assert json.loads(files[MANIFEST_FILE])["tables"]["phone_sign_in_codes"] == 0
    # The live code still works: only the copy was changed.
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT COUNT(*) FROM phone_sign_in_codes")) == 1


def test_a_brews_readings_stay_on_the_pi(
    make_runner: Callable[..., BackupRunner], remote: Path, engine: Engine
) -> None:
    brew = add_brew(engine, HAKIM, "r-1", datetime.now(UTC))
    with engine.begin() as connection:
        connection.execute(
            text("INSERT INTO brew_traces VALUES (:brew, '[[0.0, 1.5]]', '[]')"), {"brew": brew.id}
        )
    run = make_runner().run_once(BackupTrigger.DAILY)
    assert run.ok, run.error
    assert json.loads(files_at(remote)[MANIFEST_FILE])["tables"]["brew_traces"] == 0
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT COUNT(*) FROM brew_traces")) == 1


def test_each_run_is_recorded(
    make_runner: Callable[..., BackupRunner], engine: Engine, clock: Clock
) -> None:
    assert backup_status(engine).last_run is None
    run = make_runner().run_once(BackupTrigger.BY_HAND)
    status = backup_status(engine)
    assert status.runs == [run]
    assert status.last_ok_at == NOW
    assert not status.failing
    assert run.trigger is BackupTrigger.BY_HAND
    assert run.size_bytes is not None
    assert run.size_bytes > 0


# --- Add-only: never a force-push, a delete or a rewrite --------------------------------------


def test_every_push_only_adds(
    make_runner: Callable[..., BackupRunner], remote: Path, clock: Clock
) -> None:
    runner = make_runner()
    for _ in range(3):
        assert runner.run_once(BackupTrigger.DAILY).ok
        clock.at += BACKUP_INTERVAL
    updates = (remote / "updates.log").read_text().splitlines()
    assert len(updates) == 3
    first_old = updates[0].split()[0]
    assert first_old == ZERO  # the first backup made the branch
    for line in updates[1:]:
        old, new, ref = line.split()
        assert ref == "refs/heads/main"
        assert git(remote, "merge-base", "--is-ancestor", old, new) == ""


def test_the_code_never_runs_a_force_or_delete(
    make_runner: Callable[..., BackupRunner],
    remote: Path,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every git command the backup runs, in good runs and failed ones, is add-only."""
    ran: list[list[str]] = []
    real_run = subprocess.run

    def watch(argv: list[str], *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        if argv and argv[0] == "git":
            ran.append(list(argv))
        return real_run(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", watch)
    runner = make_runner()
    runner.run_once(BackupTrigger.DAILY)
    clock.at += BACKUP_INTERVAL
    runner.run_once(BackupTrigger.DAILY)
    rewrite_history(remote)
    runner.run_once(BackupTrigger.DAILY)

    pushes = [argv for argv in ran if "push" in argv]
    assert len(pushes) == 2
    for argv in ran:
        for arg in argv:
            assert arg.split("=", 1)[0] not in FORBIDDEN_OPTIONS
            assert not arg.startswith("--force")
        if "push" in argv or "fetch" in argv:
            refspec = argv[-1]
            assert not refspec.startswith(("+", ":")), refspec


@pytest.mark.parametrize(
    "args",
    [
        ("push", "--force", "url", "a:refs/heads/main"),
        ("push", "-f", "url", "a:refs/heads/main"),
        ("push", "--force-with-lease", "url", "a:refs/heads/main"),
        ("push", "--force-with-lease=main", "url", "a:refs/heads/main"),
        ("push", "url", "+a:refs/heads/main"),
        ("push", "url", ":refs/heads/main"),
        ("push", "--delete", "url", "main"),
        ("push", "-d", "url", "main"),
        ("push", "--mirror", "url"),
        ("push", "--all", "url"),
        ("push", "--prune", "url", "a:refs/heads/main"),
        ("fetch", "url", "+refs/heads/main:refs/remotes/backup/main"),
        ("fetch", "--prune", "url"),
        ("reset", "--hard", "HEAD~1"),
        ("rebase", "main"),
        ("filter-branch",),
        ("branch", "-D", "main"),
        ("gc", "--prune=now"),
        (),
    ],
)
def test_the_git_gate_refuses_anything_that_could_rewrite(args: tuple[str, ...]) -> None:
    with pytest.raises(ForbiddenGitCommandError):
        check_git_args(args)


def test_the_git_gate_lets_the_backups_own_commands_through() -> None:
    check_git_args(("push", "--quiet", "--porcelain", "url", "abc:refs/heads/main"))
    check_git_args(("fetch", "--quiet", "--no-tags", "url", "refs/heads/main:refs/remotes/b/m"))
    assert "push" in GIT_COMMANDS
    assert "reset" not in GIT_COMMANDS


def test_the_gate_is_on_every_git_command(tmp_path: Path) -> None:
    copy = LocalCopy(tmp_path / "copy.git", BackupRemote(url=str(tmp_path / "nowhere.git")))
    with pytest.raises(ForbiddenGitCommandError):
        copy.git("push", "--force", "url", "a:refs/heads/main")


def rewrite_history(remote: Path) -> str:
    """Someone else force-pushes a new history over the backup repo: a commit with no parent."""
    tree = git(remote, "mktree")  # empty tree, stdin closed
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "someone",
        "GIT_AUTHOR_EMAIL": "someone@example.invalid",
        "GIT_COMMITTER_NAME": "someone",
        "GIT_COMMITTER_EMAIL": "someone@example.invalid",
    }
    new = subprocess.run(
        [GIT, "--git-dir", str(remote), "commit-tree", tree, "-m", "rewritten"],
        capture_output=True,
        text=True,
        check=True,
        env=env,
    ).stdout.strip()
    git(remote, "update-ref", "refs/heads/main", new)  # past the hook, like a force-push
    return new


def test_a_rewritten_backup_repo_is_left_as_it_is(
    make_runner: Callable[..., BackupRunner], remote: Path, engine: Engine, clock: Clock
) -> None:
    runner = make_runner()
    assert runner.run_once(BackupTrigger.DAILY).ok
    rewritten = rewrite_history(remote)
    clock.at += BACKUP_INTERVAL

    run = runner.run_once(BackupTrigger.DAILY)

    assert not run.ok
    assert run.error_code is BackupErrorCode.HISTORY_CHANGED
    assert run.error is not None
    assert "rewritten" in run.error
    assert commits(remote) == [rewritten]  # nothing pushed over it
    assert backup_status(engine).failing


def test_a_deleted_branch_is_not_started_again(
    make_runner: Callable[..., BackupRunner], remote: Path, clock: Clock
) -> None:
    runner = make_runner()
    assert runner.run_once(BackupTrigger.DAILY).ok
    git(remote, "update-ref", "-d", "refs/heads/main")
    clock.at += BACKUP_INTERVAL

    run = runner.run_once(BackupTrigger.DAILY)

    assert run.error_code is BackupErrorCode.HISTORY_CHANGED
    assert git(remote, "for-each-ref") == ""


def test_a_backup_repo_that_moved_on_is_built_on(
    make_runner: Callable[..., BackupRunner], remote: Path, clock: Clock, tmp_path: Path
) -> None:
    """A commit added on GitHub (a README, say) stays: the backup commits on top of it."""
    runner = make_runner()
    first = runner.run_once(BackupTrigger.DAILY)
    work = tmp_path / "someone"
    subprocess.run([GIT, "clone", "--quiet", str(remote), str(work)], check=True)
    (work / "README.md").write_text("Finjan's backups.\n")
    for args in (
        ["add", "README.md"],
        ["-c", "user.name=someone", "-c", "user.email=s@example.invalid", "commit", "-qm", "rm"],
        ["push", "--quiet", "origin", "main"],
    ):
        subprocess.run([GIT, "-C", str(work), *args], check=True)
    readme_commit = git(remote, "rev-parse", "main")
    clock.at += BACKUP_INTERVAL

    second = runner.run_once(BackupTrigger.DAILY)

    assert second.ok, second.error
    assert commits(remote) == [second.commit, readme_commit, first.commit]
    assert set(files_at(remote)) == {*EXPORT_FILES, "README.md"}


def test_a_push_that_lost_a_race_is_refused_and_recorded(
    make_runner: Callable[..., BackupRunner],
    remote: Path,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The branch moves between the fetch and the push: git refuses, nothing is overwritten."""
    runner = make_runner()
    assert runner.run_once(BackupTrigger.DAILY).ok
    clock.at += BACKUP_INTERVAL
    real_push = LocalCopy.push
    moved: list[str] = []

    def push_after_someone(self: LocalCopy, commit: str, parent: str | None) -> None:
        moved.append(rewrite_on_top(remote))
        real_push(self, commit, parent)

    monkeypatch.setattr(LocalCopy, "push", push_after_someone)
    run = runner.run_once(BackupTrigger.DAILY)

    assert run.error_code is BackupErrorCode.PUSH_REJECTED
    assert commits(remote)[0] == moved[0]


def rewrite_on_top(remote: Path) -> str:
    """Someone adds a commit on top of the branch (a fast-forward)."""
    head = git(remote, "rev-parse", "main")
    tree = git(remote, "rev-parse", "main^{tree}")
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "s",
        "GIT_AUTHOR_EMAIL": "s@example.invalid",
        "GIT_COMMITTER_NAME": "s",
        "GIT_COMMITTER_EMAIL": "s@example.invalid",
    }
    new = subprocess.run(
        [GIT, "--git-dir", str(remote), "commit-tree", tree, "-p", head, "-m", "meanwhile"],
        capture_output=True,
        text=True,
        check=True,
        env=env,
    ).stdout.strip()
    git(remote, "update-ref", "refs/heads/main", new, head)
    return new


# --- The secret scan before every backup ----------------------------------------------------

FAKE_PASSWORD = "fake-backup-pass-0042"
SCANNED = Secrets(
    xbloom={"hakim": XBloomLogin(email="hakim@example.invalid", password=Secret(FAKE_PASSWORD))}
)


def test_a_secret_in_the_data_stops_the_backup(
    make_runner: Callable[..., BackupRunner], remote: Path, engine: Engine
) -> None:
    with engine.begin() as connection:
        connection.execute(
            text("UPDATE profiles SET name = :name WHERE id = 'brother'"), {"name": FAKE_PASSWORD}
        )
    run = make_runner(SCANNED).run_once(BackupTrigger.DAILY)

    assert run.error_code is BackupErrorCode.SECRET_FOUND
    assert run.error is not None
    assert "a value from the secrets file in finjan.sql" in run.error
    assert FAKE_PASSWORD not in run.error
    assert git(remote, "for-each-ref") == ""  # nothing pushed
    assert backup_status(engine).failing


def test_a_key_shaped_value_in_the_data_stops_the_backup(
    make_runner: Callable[..., BackupRunner], remote: Path, engine: Engine
) -> None:
    token = "gh" + "p_" + "Z" * 36  # built here, so the repo's own scan doesn't flag the test
    with engine.begin() as connection:
        connection.execute(
            text("UPDATE profiles SET name = :name WHERE id = 'brother'"), {"name": token}
        )
    run = make_runner().run_once(BackupTrigger.DAILY)

    assert run.error_code is BackupErrorCode.SECRET_FOUND
    assert run.error is not None
    assert "a GitHub token" in run.error
    assert token not in run.error
    assert git(remote, "for-each-ref") == ""


@pytest.mark.parametrize(
    ("value", "kind"),
    [
        ("-----BEGIN " + "OPENSSH PRIVATE KEY-----", "a private key"),
        ("tskey-" + "auth-abcdefgh1234", "a Tailscale key"),
        ("gh" + "p_" + "a1" * 18, "a GitHub token"),
        ("github" + "_pat_" + "x" * 30, "a GitHub token"),
        ("sk-" + "ant-" + "y" * 30, "an Anthropic key"),
        ("sk-" + "proj-" + "z" * 30, "an OpenAI key"),
        ("AI" + "za" + "q" * 35, "a Google API key"),
        ("AK" + "IA" + "ABCDEFGHIJKLMNOP", "an AWS key"),
    ],
)
def test_the_scan_knows_key_shapes(value: str, kind: str) -> None:
    found = scan({"finjan.sql": f"INSERT INTO t VALUES('{value}');".encode()}, [])
    assert [str(each) for each in found] == [f"{kind} in finjan.sql"]


def test_the_scan_finds_secrets_as_sql_and_json_write_them() -> None:
    tricky = Secret('it\'s "fake" 0042')
    as_sql = "it''s \"fake\" 0042"
    as_json = 'it\'s \\"fake\\" 0042'
    for written in (as_sql, as_json, as_json.replace("'", "''")):
        assert scan({"f": written.encode()}, [tricky]), written


def test_the_scan_skips_short_values_and_passes_ordinary_data() -> None:
    assert scan({"f": b"INSERT INTO profiles VALUES('hakim','Hakim');"}, [Secret("Hakim")]) == []


def test_the_scan_finds_any_line_of_a_key() -> None:
    key = Secret("first line\nAAAAbase64partofthekey0123456789\nlast")
    assert scan({"f": b"...AAAAbase64partofthekey0123456789..."}, [key])


# --- The key, over SSH ----------------------------------------------------------------------


@pytest.fixture
def deploy_key() -> str:
    return commands.make_key()


def ssh_runner(
    make_runner: Callable[..., BackupRunner], remote: Path, log: Path, key: str | None
) -> BackupRunner:
    return make_runner(
        Secrets(backup=BackupKeys(deploy_key=None if key is None else Secret(key))),
        remote_url=f"ssh://fake-github{remote}",
        ssh_program=(sys.executable, str(FAKE_SSH), "--log", str(log)),
    )


def test_the_key_is_offered_only_to_pinned_github_over_ssh(
    make_runner: Callable[..., BackupRunner], remote: Path, tmp_path: Path, deploy_key: str
) -> None:
    log = tmp_path / "ssh.log"
    run = ssh_runner(make_runner, remote, log, deploy_key).run_once(BackupTrigger.DAILY)

    assert run.ok, run.error
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    assert calls  # ls-remote and push at least
    for call in calls:
        assert call["host"] == "fake-github"
        assert call["key"] == deploy_key.rstrip("\n") + "\n"
        assert call["key_mode"] == 0o600
        assert call["key_folder_mode"] == 0o700
        options = call["options"]
        for wanted in (
            "IdentitiesOnly=yes",
            "IdentityAgent=none",
            "BatchMode=yes",
            "StrictHostKeyChecking=yes",
            f"UserKnownHostsFile={KNOWN_HOSTS}",
        ):
            assert wanted in options
    # The key file lived only for the run.
    assert not Path(calls[0]["key_file"]).exists()
    assert not Path(calls[0]["key_file"]).parent.exists()


def test_github_s_host_keys_are_pinned() -> None:
    lines = KNOWN_HOSTS.read_text().splitlines()
    assert [line.split()[:2] for line in lines] == [
        ["github.com", "ssh-ed25519"],
        ["github.com", "ecdsa-sha2-nistp256"],
    ]


def test_with_no_key_an_ssh_backup_fails_and_says_so(
    make_runner: Callable[..., BackupRunner], remote: Path, tmp_path: Path
) -> None:
    log = tmp_path / "ssh.log"
    run = ssh_runner(make_runner, remote, log, None).run_once(BackupTrigger.DAILY)

    assert run.error_code is BackupErrorCode.NO_KEY
    assert run.error is not None
    assert "[backup] deploy_key" in run.error
    assert not log.exists()  # never tried to connect


def test_an_unreachable_backup_repo_fails_and_says_so(
    make_runner: Callable[..., BackupRunner], tmp_path: Path
) -> None:
    run = make_runner(remote_url=str(tmp_path / "not-there.git")).run_once(BackupTrigger.DAILY)
    assert run.error_code is BackupErrorCode.UNREACHABLE
    assert run.error is not None
    assert run.error.startswith("The backup repo couldn't be reached")


def test_a_git_message_never_keeps_a_secret(
    make_runner: Callable[..., BackupRunner], tmp_path: Path
) -> None:
    secrets = Secrets(backup=BackupKeys(deploy_key=Secret("not-there")))
    # A remote URL that holds the "secret", so git quotes it back in its error.
    run = make_runner(secrets, remote_url=str(tmp_path / "not-there")).run_once(BackupTrigger.DAILY)
    assert run.error is not None
    assert "not-there" not in run.error
    assert "[redacted]" in run.error


def test_a_run_refused_as_busy_doesnt_read_as_a_failed_backup(
    make_runner: Callable[..., BackupRunner], tmp_path: Path, engine: Engine, clock: Clock
) -> None:
    import fcntl

    runner = make_runner()
    worked = runner.run_once(BackupTrigger.DAILY)
    assert worked.ok, worked.error
    clock.at += timedelta(seconds=1)
    lock = tmp_path / "state" / ".backup.git.lock"
    fd = os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        run = runner.run_once(BackupTrigger.BY_HAND)
    finally:
        os.close(fd)
    assert run.error_code is BackupErrorCode.BUSY  # the person who ran it is told
    status = backup_status(engine)
    assert status.runs == [worked]
    assert not status.failing
    assert runner.next_wait() == BACKUP_INTERVAL - timedelta(seconds=1)


def test_an_export_that_fails_is_recorded(
    make_runner: Callable[..., BackupRunner], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_args: object, **_kwargs: object) -> None:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr("finjan.core.backup.service.export_database", broken)
    run = make_runner().run_once(BackupTrigger.DAILY)
    assert run.error_code is BackupErrorCode.EXPORT_FAILED


def test_an_unexpected_error_is_recorded_not_raised(
    make_runner: Callable[..., BackupRunner], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr("finjan.core.backup.service.scan", broken)
    run = make_runner().run_once(BackupTrigger.DAILY)
    assert run.error_code is BackupErrorCode.UNEXPECTED


# --- Once a day -----------------------------------------------------------------------------


class StopLoopError(Exception):
    pass


def daily_waits(runner: BackupRunner, clock: Clock, sleeps: int) -> list[timedelta]:
    """Run the daily loop for ``sleeps`` sleeps, moving the clock on by each, and list them."""
    waits: list[timedelta] = []

    async def sleep(seconds: float) -> None:
        if len(waits) == sleeps:
            raise StopLoopError
        waits.append(timedelta(seconds=seconds))
        clock.at += timedelta(seconds=seconds)

    runner._sleep = sleep
    with pytest.raises(StopLoopError):
        asyncio.run(runner.run_daily())
    return waits


def test_it_backs_up_once_a_day(
    make_runner: Callable[..., BackupRunner], remote: Path, engine: Engine, clock: Clock
) -> None:
    runner = make_runner()
    waits = daily_waits(runner, clock, sleeps=4)

    assert waits == [FIRST_RUN_DELAY, BACKUP_INTERVAL, BACKUP_INTERVAL, BACKUP_INTERVAL]
    assert len(commits(remote)) == 4  # one run after each sleep
    starts = [run.started_at for run in reversed(backup_status(engine).runs)]
    assert [b - a for a, b in itertools.pairwise(starts)] == [BACKUP_INTERVAL] * 3
    assert all(run.trigger is BackupTrigger.DAILY for run in backup_status(engine).runs)


def test_a_failed_day_tries_again_sooner(
    make_runner: Callable[..., BackupRunner], tmp_path: Path, clock: Clock
) -> None:
    runner = make_runner(remote_url=str(tmp_path / "not-there.git"))
    waits = daily_waits(runner, clock, sleeps=3)
    assert waits == [FIRST_RUN_DELAY, RETRY_AFTER, RETRY_AFTER]


def test_after_a_restart_the_next_backup_keeps_the_day(
    make_runner: Callable[..., BackupRunner], clock: Clock
) -> None:
    runner = make_runner()
    assert runner.next_wait() == FIRST_RUN_DELAY  # never backed up: soon after the start
    assert runner.run_once(BackupTrigger.DAILY).ok
    clock.at += timedelta(hours=5)
    assert runner.next_wait() == BACKUP_INTERVAL - timedelta(hours=5)
    clock.at += timedelta(days=2)  # the Pi was off when the backup was due
    assert runner.next_wait() == FIRST_RUN_DELAY


# --- Shown to Hakim -------------------------------------------------------------------------


def test_the_api_and_the_log_page_show_a_failed_backup(
    make_runner: Callable[..., BackupRunner], engine: Engine, tmp_path: Path, clock: Clock
) -> None:
    from tests.fake_hub import seeded_hub as fresh_hub

    hub = fresh_hub(engine).hub
    with TestClient(create_app(hub, run_background=False)) as client:
        empty = client.get(f"{API_PREFIX}/backup").json()
        assert empty == {"failing": False, "last_ok_at": None, "runs": []}
        assert 'role="alert"' not in client.get(LOG_PATH).text

        assert make_runner().run_once(BackupTrigger.DAILY).ok
        clock.at += BACKUP_INTERVAL
        make_runner(remote_url=str(tmp_path / "gone.git")).run_once(BackupTrigger.DAILY)

        state = client.get(f"{API_PREFIX}/backup").json()
        assert state["failing"] is True
        assert state["last_ok_at"] == "2026-12-27T03:30:00Z"
        assert [run["ok"] for run in state["runs"]] == [False, True]
        assert state["runs"][0]["error_code"] == "backup_unreachable"
        page = client.get(LOG_PATH).text
        assert 'role="alert"' in page
        assert "The daily backup failed at 2026-12-28 03:30 UTC" in page
        assert "Last good backup: 2026-12-27 03:30 UTC." in page


def test_the_warning_says_never_before_a_good_backup(
    make_runner: Callable[..., BackupRunner], engine: Engine, tmp_path: Path
) -> None:
    make_runner(remote_url=str(tmp_path / "gone.git")).run_once(BackupTrigger.DAILY)
    assert "Last good backup: never." in backup_warning(backup_status(engine))
    assert backup_warning(None) == ""


def test_the_hub_runs_the_backup_beside_the_sync(engine: Engine) -> None:
    from finjan.core.hub import Hub
    from finjan.core.machine import NoMachineDriver

    started: list[str] = []

    class Sync:
        async def run_on_timer(self) -> None:
            started.append("sync")
            await asyncio.Event().wait()

    class Daily:
        async def run_daily(self) -> None:
            started.append("backup")
            await asyncio.Event().wait()

    migrate(engine)
    hub = Hub(engine, Sync(), NoMachineDriver(), backup=Daily())  # type: ignore[arg-type]

    async def go() -> None:
        task = asyncio.create_task(hub.run_background())
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(go())
    assert sorted(started) == ["backup", "sync"]


# --- The commands on the Pi -----------------------------------------------------------------


def private_secrets_file(tmp_path: Path, body: str = "") -> Path:
    path = tmp_path / "config" / "secrets.toml"
    path.parent.mkdir(mode=0o700)
    path.write_text(body)
    path.chmod(0o600)
    return path


def test_the_key_command_makes_the_key_once_and_prints_its_public_half(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = private_secrets_file(tmp_path, '[ai]\n# gemini_api_key = "x"\n')
    assert commands.key_main([str(path)]) == 0
    first = capsys.readouterr()
    key = load_secrets(path).backup.deploy_key
    assert key is not None
    assert first.out.startswith("ssh-ed25519 ")
    assert first.out.strip().endswith(" finjan-pi-backup")
    assert key.reveal() not in first.out + first.err
    assert "PRIVATE" not in first.out
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    before = path.read_bytes()

    assert commands.key_main([str(path)]) == 0
    second = capsys.readouterr()
    assert second.out == first.out
    assert path.read_bytes() == before
    assert "kept as it is" in second.err


def test_the_key_command_leaves_a_bad_secrets_file_alone(tmp_path: Path) -> None:
    path = private_secrets_file(tmp_path, "[nope]\n")
    assert commands.key_main([str(path)]) == 78
    assert path.read_text() == "[nope]\n"


def test_the_key_command_says_when_ssh_keygen_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = private_secrets_file(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    assert commands.key_main([str(path)]) == 69
    assert "openssh-client" in capsys.readouterr().err
    assert path.read_text() == ""


def test_the_run_command_backs_up_now(
    tmp_path: Path,
    remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("FINJAN_SECRETS_PATH", str(private_secrets_file(tmp_path)))
    monkeypatch.setenv("FINJAN_DATABASE_PATH", str(tmp_path / "data" / "finjan.sqlite3"))
    monkeypatch.setenv("FINJAN_BACKUP_REMOTE", str(remote))
    monkeypatch.setenv("FINJAN_BACKUP_DIR", str(tmp_path / "state" / "backup.git"))
    try:
        assert commands.run_main([]) == 0
        assert "Backup pushed: commit " in capsys.readouterr().out
        assert len(commits(remote)) == 1

        monkeypatch.setenv("FINJAN_BACKUP_REMOTE", str(tmp_path / "gone.git"))
        assert commands.run_main([]) == 1
        assert "Backup failed (backup_unreachable)" in capsys.readouterr().err
    finally:
        from finjan.core.secrets import uninstall_log_redaction

        uninstall_log_redaction()


def test_the_default_places(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from finjan.core.backup import DEFAULT_REMOTE, backup_remote_url, default_backup_dir

    monkeypatch.delenv("FINJAN_BACKUP_REMOTE", raising=False)
    monkeypatch.delenv("FINJAN_BACKUP_DIR", raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    assert backup_remote_url() == DEFAULT_REMOTE == "git@github.com:7kim/finjan-backup.git"
    assert default_backup_dir() == tmp_path / "finjan" / "backup.git"
    assert BackupRemote(url=DEFAULT_REMOTE).uses_ssh
    assert BackupRemote(url="ssh://github.com/7kim/finjan-backup.git").uses_ssh
    assert not BackupRemote(url="/srv/finjan-backup.git").uses_ssh


# --- The secrets file and the migration -----------------------------------------------------


def test_the_secrets_file_keeps_the_backup_key_as_a_secret(tmp_path: Path) -> None:
    path = private_secrets_file(tmp_path, '[backup]\ndeploy_key = "fake-key-0001"\n')
    secrets = load_secrets(path)
    assert secrets.backup.deploy_key is not None
    assert secrets.backup.deploy_key.reveal() == "fake-key-0001"
    assert "fake-key-0001" not in repr(secrets)
    assert secrets.summary()["backup_keys"] == ["deploy_key"]
    assert secrets.backup.deploy_key in secrets.all_secrets()


def test_the_secrets_file_refuses_an_unknown_backup_key(tmp_path: Path) -> None:
    from finjan.core.secrets import SecretsFileInvalidError

    path = private_secrets_file(tmp_path, '[backup]\ntoken = "fake"\n')
    with pytest.raises(SecretsFileInvalidError, match=r"\[backup\] has unknown keys: token"):
        load_secrets(path)


def test_the_migration_goes_up_from_the_phone_sign_in_and_back_down(engine: Engine) -> None:
    migrate(engine, "0012")
    assert "backup_runs" not in inspect(engine).get_table_names()
    migrate(engine, "0013")
    assert "backup_runs" in inspect(engine).get_table_names()
    command.downgrade(alembic_config(engine), "0012")
    assert current_revision(engine) == "0012"
    assert "backup_runs" not in inspect(engine).get_table_names()


def test_the_export_is_text_with_its_checksum(engine: Engine) -> None:
    import hashlib

    migrate(engine)
    export = export_database(engine, at=NOW)
    sql = export.files[SQL_FILE]
    manifest = json.loads(export.files[MANIFEST_FILE])
    assert sql.startswith(b"BEGIN TRANSACTION;")
    assert manifest["files"][SQL_FILE]["sha256"] == hashlib.sha256(sql).hexdigest()
    assert export.size_bytes == len(sql) + len(export.files[MANIFEST_FILE])
