"""The weekly restore test (#49, NFR-12, FR-50).

"How to test" in #49: run it by hand once, then let the weekly run happen and
check the log. Here the backup repo is a bare git repo in a temporary folder,
filled by the real daily backup (#48), and the second hub is the real
``finjan-hub`` program on the simulated xBloom Studio, on a port of this
machine only. The SSH test runs git through ``tests/fake_ssh.py``, which never
leaves the machine.

All values are fake. Nothing reaches GitHub, xBloom or a machine.
"""

import asyncio
import fcntl
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import Engine, inspect, text

from finjan.api.app import API_PREFIX, create_app
from finjan.api.log_view import LOG_PATH, restore_warning
from finjan.core.backup import (
    MANIFEST_FILE,
    MAX_BACKUP_AGE,
    RESTORE_FIRST_DELAY,
    RESTORE_INTERVAL,
    RESTORE_RETRY_AFTER,
    SQL_FILE,
    BackupRunner,
    BackupTrigger,
    RestoreErrorCode,
    RestoreTester,
    RestoreTrigger,
    commands,
    restore_status,
)
from finjan.core.secrets import BackupKeys, Secret, Secrets
from finjan.core.storage import current_revision, migrate
from finjan.core.storage.database import alembic_config
from tests.fake_hub import FAKE_PASSWORD, PI, READY, SECRETS, FakeSync, seeded_hub
from tests.test_backup import FAKE_SSH, GIT, NOW, PRE_RECEIVE, Clock, git

pytestmark = pytest.mark.filterwarnings("ignore::ResourceWarning")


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
def live(engine: Engine) -> Engine:
    """The live database: synced recipes, and one brew in history from the simulated machine."""
    seeded = seeded_hub(engine)

    async def brew() -> None:
        await seeded.hub.start_brew("r-1", "restore-test-key-1", source=PI, ready=READY)

    asyncio.run(brew())
    return engine


@pytest.fixture
def back_up(live: Engine, tmp_path: Path, remote: Path, clock: Clock) -> Callable[[], None]:
    """Run the real daily backup (#48) into ``remote`` now."""

    def run() -> None:
        runner = BackupRunner(
            live,
            SECRETS,
            remote_url=str(remote),
            local_dir=tmp_path / "state" / "backup.git",
            now=clock,
        )
        made = runner.run_once(BackupTrigger.DAILY)
        assert made.ok, made.error

    return run


@pytest.fixture
def make_tester(live: Engine, tmp_path: Path, remote: Path, clock: Clock) -> Callable[..., Any]:
    def make(secrets: Secrets = SECRETS, **kwargs: Any) -> RestoreTester:  # noqa: ANN401
        kwargs.setdefault("remote_url", str(remote))
        kwargs.setdefault("state_dir", tmp_path / "state")
        return RestoreTester(live, secrets, now=clock, **kwargs)

    return make


def rows(engine: Engine, table: str) -> int:
    with engine.connect() as connection:
        return int(connection.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one())  # noqa: S608


# --- It works -----------------------------------------------------------------------------


def test_a_backup_rebuilds_a_working_hub(
    make_tester: Callable[..., RestoreTester],
    back_up: Callable[[], None],
    live: Engine,
    remote: Path,
) -> None:
    back_up()
    run = make_tester().run_once(RestoreTrigger.BY_HAND)

    assert run.ok, run.error
    assert run.error_code is None
    assert run.commit == git(remote, "rev-parse", "main")
    assert run.exported_at == NOW
    by_table = {count.table: count for count in run.tables}
    assert by_table["brews"].backup == by_table["brews"].restored == by_table["brews"].live == 1
    assert by_table["synced_recipes"].backup == rows(live, "synced_recipes") == 2
    assert set(by_table) >= set(inspect(live).get_table_names())
    status = restore_status(live)
    assert status.last_run == run
    assert not status.failing


def test_newer_live_data_is_shown_not_failed(
    make_tester: Callable[..., RestoreTester], back_up: Callable[[], None], live: Engine
) -> None:
    back_up()
    with live.begin() as connection:  # a brew after the backup, as on any day
        connection.execute(
            text(
                "INSERT INTO brews (profile, account_recipe_id, status, requested_at) "
                "VALUES ('hakim', 'r-1', 'failed', '2026-12-27 04:00:00')"
            )
        )
    run = make_tester().run_once(RestoreTrigger.WEEKLY)

    assert run.ok, run.error
    brews = next(count for count in run.tables if count.table == "brews")
    assert (brews.backup, brews.live) == (1, 2)


def test_the_second_hub_gets_no_secret_and_never_the_real_backup_repo(
    make_tester: Callable[..., RestoreTester], back_up: Callable[[], None], tmp_path: Path
) -> None:
    back_up()
    seen = tmp_path / "seen.json"
    spy = (
        "import json, os, pathlib, stat, sys\n"
        "secrets = pathlib.Path(os.environ['FINJAN_SECRETS_PATH'])\n"
        "json.dump({'env': dict(os.environ), 'cwd': os.getcwd(),\n"
        "  'secrets': secrets.read_text(), 'mode': stat.S_IMODE(secrets.stat().st_mode),\n"
        "  'folder_mode': stat.S_IMODE(pathlib.Path(os.getcwd()).parent.stat().st_mode)},\n"
        f"  open({str(seen)!r}, 'w'))\n"
        "sys.exit(3)\n"
    )
    run = make_tester(hub_command=(sys.executable, "-c", spy)).run_once(RestoreTrigger.BY_HAND)

    assert run.error_code is RestoreErrorCode.HUB_FAILED
    assert run.error is not None
    assert "stopped with exit code 3" in run.error
    found = json.loads(seen.read_text())
    env = found["env"]
    assert env["FINJAN_MACHINE"] == "simulator"
    assert env["FINJAN_HOST"] == "127.0.0.1"
    assert found["secrets"] == ""
    assert found["mode"] == 0o600
    assert found["folder_mode"] == 0o700
    assert env["FINJAN_BACKUP_REMOTE"].endswith("no-backup-repo.git")
    assert not Path(env["FINJAN_BACKUP_REMOTE"]).exists()
    assert "github.com" not in json.dumps(env)
    assert all(FAKE_PASSWORD not in value for value in env.values())
    # The temporary folder, with the copy and its clone, is gone after the run.
    assert not Path(found["cwd"]).parent.exists()


def test_a_hub_that_never_answers_fails_the_test(
    make_tester: Callable[..., RestoreTester], back_up: Callable[[], None]
) -> None:
    back_up()
    tester = make_tester(
        hub_command=(sys.executable, "-c", "import time; time.sleep(60)"), hub_start_timeout_s=1
    )
    run = tester.run_once(RestoreTrigger.BY_HAND)
    assert run.error_code is RestoreErrorCode.HUB_FAILED
    assert run.error is not None
    assert "didn't answer within 1 seconds" in run.error


def test_a_hub_that_serves_the_wrong_history_fails_the_test(
    make_tester: Callable[..., RestoreTester], back_up: Callable[[], None], tmp_path: Path
) -> None:
    back_up()
    # A stand-in hub that answers every call but serves no brews.
    fake = tmp_path / "fake_hub_server.py"
    fake.write_text(
        "import json, os\n"
        "from http.server import BaseHTTPRequestHandler, HTTPServer\n"
        "class H(BaseHTTPRequestHandler):\n"
        "    def log_message(self, *a): pass\n"
        "    def do_GET(self):\n"
        "        body = {'profiles': [{'id': 'hakim'}],\n"
        "                'recipes': [{'id': 'r-1'}, {'id': 'r-2'}],\n"
        "                'brews': []}\n"
        "        data = json.dumps(body).encode()\n"
        "        self.send_response(200); self.end_headers(); self.wfile.write(data)\n"
        "HTTPServer(('127.0.0.1', int(os.environ['FINJAN_PORT'])), H).serve_forever()\n"
    )
    run = make_tester(hub_command=(sys.executable, str(fake))).run_once(RestoreTrigger.BY_HAND)
    assert run.error_code is RestoreErrorCode.HUB_FAILED
    assert run.error is not None
    assert "served 0 brews in history, but the copy holds 1" in run.error


# --- A backup that can't be read -----------------------------------------------------------


def craft(remote: Path, tmp_path: Path, files: dict[str, bytes]) -> None:
    """Push a commit of ``files`` on top of the backup repo, as someone else might."""
    from finjan.core.backup import BackupRemote, LocalCopy

    copy = LocalCopy(tmp_path / "crafted" / "copy.git", BackupRemote(url=str(remote)))
    with copy.connected():
        parent = None
        if copy.remote_tip() is not None:
            copy.fetch()
            parent = copy.known_tip()
        copy.push(copy.commit(files, parent, "crafted\n"), parent)


def newest(remote: Path) -> dict[str, bytes]:
    out = {}
    for name in (SQL_FILE, MANIFEST_FILE):
        out[name] = subprocess.run(
            [GIT, "--git-dir", str(remote), "show", f"main:{name}"], capture_output=True, check=True
        ).stdout
    return out


def with_sql(files: dict[str, bytes], sql: bytes, **manifest_changes: Any) -> dict[str, bytes]:  # noqa: ANN401
    manifest = json.loads(files[MANIFEST_FILE])
    manifest["files"][SQL_FILE] = {"bytes": len(sql), "sha256": hashlib.sha256(sql).hexdigest()}
    manifest.update(manifest_changes)
    return {SQL_FILE: sql, MANIFEST_FILE: json.dumps(manifest).encode()}


def test_an_empty_backup_repo_fails_and_says_so(make_tester: Callable[..., RestoreTester]) -> None:
    run = make_tester().run_once(RestoreTrigger.BY_HAND)
    assert run.error_code is RestoreErrorCode.NO_BACKUP
    assert run.error is not None
    assert "Run finjan-backup once" in run.error


def test_an_unreachable_backup_repo_fails_and_says_so(
    make_tester: Callable[..., RestoreTester], tmp_path: Path
) -> None:
    run = make_tester(remote_url=str(tmp_path / "gone.git")).run_once(RestoreTrigger.BY_HAND)
    assert run.error_code is RestoreErrorCode.UNREACHABLE
    assert run.error is not None
    assert run.error.startswith("The backup repo couldn't be reached")


def test_a_changed_sql_file_fails_the_checksum(
    make_tester: Callable[..., RestoreTester],
    back_up: Callable[[], None],
    remote: Path,
    tmp_path: Path,
) -> None:
    back_up()
    files = newest(remote)
    craft(remote, tmp_path, {SQL_FILE: files[SQL_FILE] + b"-- changed\n"})
    run = make_tester().run_once(RestoreTrigger.BY_HAND)
    assert run.error_code is RestoreErrorCode.CHECKSUM_MISMATCH
    assert run.commit == git(remote, "rev-parse", "main")


def test_a_missing_file_fails_and_says_which(
    make_tester: Callable[..., RestoreTester], remote: Path, tmp_path: Path
) -> None:
    craft(remote, tmp_path, {"README.md": b"# backups\n"})
    run = make_tester().run_once(RestoreTrigger.BY_HAND)
    assert run.error_code is RestoreErrorCode.FILES_MISSING
    assert run.error == f"The newest backup has no {SQL_FILE} or {MANIFEST_FILE}."


def test_a_manifest_that_isn_t_one_fails(
    make_tester: Callable[..., RestoreTester], remote: Path, tmp_path: Path
) -> None:
    craft(remote, tmp_path, {SQL_FILE: b"", MANIFEST_FILE: b"{not json"})
    run = make_tester().run_once(RestoreTrigger.BY_HAND)
    assert run.error_code is RestoreErrorCode.FILES_MISSING
    assert run.error is not None
    assert "can't be read" in run.error


def test_sql_that_doesn_t_restore_fails(
    make_tester: Callable[..., RestoreTester],
    back_up: Callable[[], None],
    remote: Path,
    tmp_path: Path,
) -> None:
    back_up()
    craft(remote, tmp_path, with_sql(newest(remote), b"CREATE TABLE broken (;\n"))
    run = make_tester().run_once(RestoreTrigger.BY_HAND)
    assert run.error_code is RestoreErrorCode.SQL_FAILED


def test_a_tampered_backup_can_never_reach_the_live_database(
    make_tester: Callable[..., RestoreTester],
    back_up: Callable[[], None],
    live: Engine,
    remote: Path,
    tmp_path: Path,
) -> None:
    back_up()
    brews = rows(live, "brews")
    assert brews > 0
    live_path = live.url.database
    assert live_path is not None
    elsewhere = tmp_path / "written-elsewhere.sqlite3"
    files = newest(remote)
    tampered = (
        files[SQL_FILE]
        + (
            f"ATTACH DATABASE '{live_path}' AS live;\n"
            "DELETE FROM live.brews;\n"
            f"VACUUM INTO '{elsewhere}';\n"
        ).encode()
    )
    craft(remote, tmp_path, with_sql(files, tampered))
    run = make_tester().run_once(RestoreTrigger.BY_HAND)
    assert run.error_code is RestoreErrorCode.SQL_FAILED
    assert run.error is not None
    assert "tried to open another database file" in run.error
    assert live_path not in run.error
    assert rows(live, "brews") == brews
    assert not elsewhere.exists()


def test_a_backup_can_never_write_another_file_with_vacuum_into(
    make_tester: Callable[..., RestoreTester],
    back_up: Callable[[], None],
    remote: Path,
    tmp_path: Path,
) -> None:
    back_up()
    elsewhere = tmp_path / "written-elsewhere.sqlite3"
    files = newest(remote)
    tampered = files[SQL_FILE] + f"VACUUM INTO '{elsewhere}';\n".encode()
    craft(remote, tmp_path, with_sql(files, tampered))
    run = make_tester().run_once(RestoreTrigger.BY_HAND)
    assert run.error_code is RestoreErrorCode.SQL_FAILED
    assert not elsewhere.exists()


def test_counts_that_don_t_match_the_manifest_fail(
    make_tester: Callable[..., RestoreTester],
    back_up: Callable[[], None],
    remote: Path,
    tmp_path: Path,
) -> None:
    back_up()
    files = newest(remote)
    manifest = json.loads(files[MANIFEST_FILE])
    tables = {**manifest["tables"], "brews": 5}
    craft(remote, tmp_path, with_sql(files, files[SQL_FILE], tables=tables))
    run = make_tester().run_once(RestoreTrigger.BY_HAND)
    assert run.error_code is RestoreErrorCode.COUNTS_MISMATCH
    assert run.error is not None
    assert "brews (1 restored, 5 in the manifest)" in run.error


def test_a_migration_that_doesn_t_match_the_manifest_fails(
    make_tester: Callable[..., RestoreTester],
    back_up: Callable[[], None],
    remote: Path,
    tmp_path: Path,
) -> None:
    back_up()
    files = newest(remote)
    craft(remote, tmp_path, with_sql(files, files[SQL_FILE], schema_revision="0001"))
    run = make_tester().run_once(RestoreTrigger.BY_HAND)
    assert run.error_code is RestoreErrorCode.SQL_FAILED
    assert run.error is not None
    assert "manifest says 0001" in run.error


def test_an_older_backup_is_brought_up_to_this_hub_s_migrations(
    make_tester: Callable[..., RestoreTester], live: Engine, remote: Path, tmp_path: Path
) -> None:
    # A backup made before the restore test's own migration (0014): without the
    # tables of 0014 and of every migration after it (0019, the made recipes, #42;
    # 0020, the cup ratings, #55; 0026, their versions, #43; 0029, the bean stock, #51).
    connection = sqlite3.connect(":memory:")
    source = sqlite3.connect(live.url.database or "")
    source.backup(connection)
    source.close()
    connection.execute("DROP TABLE cup_ratings")
    connection.execute("DROP TABLE restore_runs")
    connection.execute("DROP TABLE made_recipe_versions")
    connection.execute("DROP TABLE made_recipes")
    for table in ("bean_stock", "bean_draws", "bean_bags"):
        connection.execute(f"DROP TABLE {table}")
    connection.execute("UPDATE alembic_version SET version_num = '0013'")
    connection.commit()
    sql = ("\n".join(connection.iterdump()) + "\n").encode()
    from finjan.core.backup.export import row_counts

    tables = row_counts(connection)
    connection.close()
    manifest = {
        "format": 1,
        "exported_at": NOW.isoformat(),
        "schema_revision": "0013",
        "tables": tables,
        "files": {SQL_FILE: {"bytes": len(sql), "sha256": hashlib.sha256(sql).hexdigest()}},
    }
    craft(remote, tmp_path, {SQL_FILE: sql, MANIFEST_FILE: json.dumps(manifest).encode()})
    run = make_tester().run_once(RestoreTrigger.BY_HAND)

    assert run.ok, run.error
    restore_runs = next(count for count in run.tables if count.table == "restore_runs")
    assert (restore_runs.backup, restore_runs.restored) == (None, 0)


# --- What it compares with the live database ----------------------------------------------


def test_a_live_table_the_backup_lacks_fails(
    make_tester: Callable[..., RestoreTester], back_up: Callable[[], None], live: Engine
) -> None:
    back_up()
    with live.begin() as connection:
        connection.execute(text("CREATE TABLE added_by_hand (id INTEGER PRIMARY KEY)"))
    run = make_tester().run_once(RestoreTrigger.BY_HAND)
    assert run.error_code is RestoreErrorCode.TABLES_MISSING
    assert run.error is not None
    assert "has no added_by_hand table" in run.error


def test_fewer_brews_live_than_in_the_backup_fails(
    make_tester: Callable[..., RestoreTester], back_up: Callable[[], None], live: Engine
) -> None:
    back_up()
    with live.begin() as connection:
        connection.execute(text("PRAGMA foreign_keys=OFF"))
        connection.execute(text("DELETE FROM activity_log"))
    run = make_tester().run_once(RestoreTrigger.BY_HAND)
    assert run.error_code is RestoreErrorCode.LIVE_HAS_FEWER
    assert run.error is not None
    assert "activity_log (0 live," in run.error
    assert "data may have been lost on the Pi" in run.error
    assert any(count.table == "activity_log" for count in run.tables)  # kept with the run


def test_an_old_backup_fails_after_restoring(
    make_tester: Callable[..., RestoreTester], back_up: Callable[[], None], clock: Clock
) -> None:
    back_up()
    clock.at += MAX_BACKUP_AGE + timedelta(hours=1)
    run = make_tester().run_once(RestoreTrigger.WEEKLY)
    assert run.error_code is RestoreErrorCode.BACKUP_TOO_OLD
    assert run.error is not None
    assert run.error.startswith("The restore worked, but the newest backup was made 2026-12-27")
    assert run.tables  # the restore and the counts were done


# --- Over SSH, with the backup's own key ----------------------------------------------------


def test_it_reads_the_backup_repo_with_the_pi_s_key_over_ssh(
    make_tester: Callable[..., RestoreTester],
    back_up: Callable[[], None],
    remote: Path,
    tmp_path: Path,
) -> None:
    back_up()
    log = tmp_path / "ssh.log"
    key = "fake-restore-test-key-0001\n"  # the fake ssh only writes down what it was given
    tester = make_tester(
        Secrets(backup=BackupKeys(deploy_key=Secret(key))),
        remote_url=f"ssh://fake-github{remote}",
        ssh_program=(sys.executable, str(FAKE_SSH), "--log", str(log)),
    )
    run = tester.run_once(RestoreTrigger.BY_HAND)

    assert run.ok, run.error
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    assert calls
    for call in calls:
        assert call["key"] == key
        assert call["key_mode"] == 0o600
        assert "StrictHostKeyChecking=yes" in call["options"]
        assert "git-receive-pack" not in json.dumps(call)  # it only ever reads
    assert not Path(calls[0]["key_file"]).exists()


def test_with_no_key_it_fails_and_never_connects(
    make_tester: Callable[..., RestoreTester], remote: Path, tmp_path: Path
) -> None:
    log = tmp_path / "ssh.log"
    tester = make_tester(
        Secrets(),
        remote_url=f"ssh://fake-github{remote}",
        ssh_program=(sys.executable, str(FAKE_SSH), "--log", str(log)),
    )
    run = tester.run_once(RestoreTrigger.BY_HAND)
    assert run.error_code is RestoreErrorCode.NO_KEY
    assert not log.exists()


def test_a_git_message_never_keeps_a_secret(
    make_tester: Callable[..., RestoreTester], tmp_path: Path
) -> None:
    secrets = Secrets(backup=BackupKeys(deploy_key=Secret("not-there")))
    run = make_tester(secrets, remote_url=str(tmp_path / "not-there")).run_once(
        RestoreTrigger.BY_HAND
    )
    assert run.error is not None
    assert "not-there" not in run.error
    assert "[redacted]" in run.error


# --- One at a time, and never raises ----------------------------------------------------------


def test_a_second_run_at_the_same_time_doesn_t_start(
    make_tester: Callable[..., RestoreTester], tmp_path: Path
) -> None:
    state = tmp_path / "state"
    state.mkdir()
    fd = os.open(state / ".restore-test.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        run = make_tester().run_once(RestoreTrigger.BY_HAND)
    finally:
        os.close(fd)
    assert run.error_code is RestoreErrorCode.BUSY


def test_an_unexpected_error_is_recorded_not_raised(
    make_tester: Callable[..., RestoreTester], monkeypatch: pytest.MonkeyPatch
) -> None:
    tester = make_tester()

    def boom(*_args: object) -> None:
        raise ZeroDivisionError

    monkeypatch.setattr(tester, "_test", boom)
    run = tester.run_once(RestoreTrigger.BY_HAND)
    assert run.error_code is RestoreErrorCode.UNEXPECTED
    assert run.error == "Unexpected error: ZeroDivisionError."


# --- Once a week -----------------------------------------------------------------------------


class StopLoopError(Exception):
    pass


def weekly_waits(tester: RestoreTester, clock: Clock, sleeps: int) -> list[timedelta]:
    waits: list[timedelta] = []

    async def sleep(seconds: float) -> None:
        if len(waits) == sleeps:
            raise StopLoopError
        waits.append(timedelta(seconds=seconds))
        clock.at += timedelta(seconds=seconds)

    tester._sleep = sleep
    with pytest.raises(StopLoopError):
        asyncio.run(tester.run_weekly())
    return waits


def test_it_runs_once_a_week_and_logs_each_run(
    make_tester: Callable[..., RestoreTester],
    back_up: Callable[[], None],
    clock: Clock,
    live: Engine,
    caplog: pytest.LogCaptureFixture,
) -> None:
    tester = make_tester()

    # Back up just before each run, as the daily backup would.
    original = tester.run_once

    def backed_up_first(trigger: RestoreTrigger) -> Any:  # noqa: ANN401
        back_up()
        return original(trigger)

    tester.run_once = backed_up_first  # type: ignore[method-assign]
    with caplog.at_level("INFO"):
        waits = weekly_waits(tester, clock, sleeps=3)

    assert waits == [RESTORE_FIRST_DELAY, RESTORE_INTERVAL, RESTORE_INTERVAL]
    runs = restore_status(live).runs
    assert [run.ok for run in runs] == [True, True, True]  # one after each wait
    assert all(run.trigger is RestoreTrigger.WEEKLY for run in runs)
    assert "Restore test passed" in caplog.text


def test_a_failed_week_tries_again_the_next_day_and_logs_a_warning(
    make_tester: Callable[..., RestoreTester], clock: Clock, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level("WARNING"):
        waits = weekly_waits(make_tester(), clock, sleeps=3)
    assert waits == [RESTORE_FIRST_DELAY, RESTORE_RETRY_AFTER, RESTORE_RETRY_AFTER]
    assert "Restore test failed (restore_no_backup)" in caplog.text


def test_after_a_restart_the_next_test_keeps_the_week(
    make_tester: Callable[..., RestoreTester], back_up: Callable[[], None], clock: Clock
) -> None:
    back_up()
    tester = make_tester()
    assert tester.next_wait() == RESTORE_FIRST_DELAY
    assert tester.run_once(RestoreTrigger.WEEKLY).ok
    clock.at += timedelta(days=2)
    assert tester.next_wait() == RESTORE_INTERVAL - timedelta(days=2)
    clock.at += timedelta(days=9)  # the Pi was off when the test was due
    assert tester.next_wait() == RESTORE_FIRST_DELAY


def test_the_hub_runs_the_restore_test_beside_the_sync_and_the_backup(engine: Engine) -> None:
    from finjan.core.hub import Hub
    from finjan.core.machine import NoMachineDriver

    started: list[str] = []

    class Daily:
        async def run_daily(self) -> None:
            started.append("backup")
            await asyncio.Event().wait()

    class Weekly:
        async def run_weekly(self) -> None:
            started.append("restore test")
            await asyncio.Event().wait()

    class Sync(FakeSync):
        async def run_on_timer(self) -> Any:  # noqa: ANN401
            started.append("sync")
            await asyncio.Event().wait()

    migrate(engine)
    hub = Hub(
        engine,
        Sync(None),  # type: ignore[arg-type]
        NoMachineDriver(),
        backup=Daily(),  # type: ignore[arg-type]
        restore=Weekly(),  # type: ignore[arg-type]
    )

    async def go() -> None:
        task = asyncio.create_task(hub.run_background())
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(go())
    assert sorted(started) == ["backup", "restore test", "sync"]


# --- Shown to Hakim ---------------------------------------------------------------------------


def test_the_api_and_the_log_page_show_a_failed_restore_test(
    make_tester: Callable[..., RestoreTester],
    back_up: Callable[[], None],
    live: Engine,
    tmp_path: Path,
    clock: Clock,
) -> None:
    hub = seeded_hub(live).hub
    with TestClient(create_app(hub, run_background=False)) as client:
        empty = client.get(f"{API_PREFIX}/backup/restore-test").json()
        assert empty == {"failing": False, "last_ok_at": None, "runs": []}

        back_up()
        assert make_tester().run_once(RestoreTrigger.BY_HAND).ok
        clock.at += RESTORE_INTERVAL
        make_tester(remote_url=str(tmp_path / "gone.git")).run_once(RestoreTrigger.WEEKLY)

        state = client.get(f"{API_PREFIX}/backup/restore-test").json()
        assert state["failing"] is True
        assert state["last_ok_at"] == "2026-12-27T03:30:00Z"
        assert [run["ok"] for run in state["runs"]] == [False, True]
        assert state["runs"][0]["error_code"] == "restore_unreachable"
        passed = state["runs"][1]
        assert passed["trigger"] == "by hand"
        brews = next(item for item in passed["tables"] if item["table"] == "brews")
        assert brews == {"table": "brews", "backup": 1, "restored": 1, "live": 1}

        page = client.get(LOG_PATH).text
        assert "The weekly restore test failed at 2027-01-03 03:30 UTC" in page
        assert "Last pass: 2026-12-27 03:30 UTC." in page


def test_the_warning_says_never_before_a_pass(
    make_tester: Callable[..., RestoreTester], live: Engine
) -> None:
    make_tester().run_once(RestoreTrigger.WEEKLY)
    assert "Last pass: never." in restore_warning(restore_status(live))
    assert restore_warning(None) == ""


# --- The command on the Pi --------------------------------------------------------------------


def test_the_command_runs_the_test_by_hand(  # noqa: PLR0913, PLR0917 - fixtures
    back_up: Callable[[], None],
    live: Engine,
    remote: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    back_up()
    secrets = tmp_path / "config" / "secrets.toml"
    secrets.parent.mkdir(mode=0o700)
    secrets.write_text("")
    secrets.chmod(0o600)
    monkeypatch.setenv("FINJAN_SECRETS_PATH", str(secrets))
    monkeypatch.setenv("FINJAN_DATABASE_PATH", live.url.database or "")
    monkeypatch.setenv("FINJAN_BACKUP_REMOTE", str(remote))
    monkeypatch.setenv("FINJAN_BACKUP_DIR", str(tmp_path / "state" / "backup.git"))

    assert commands.restore_main([]) == 0
    out = capsys.readouterr().out
    assert out.startswith("Restore test passed: backup ")
    assert "  brews: 1 in the backup, 1 live" in out
    assert restore_status(live).last_run is not None

    monkeypatch.setenv("FINJAN_BACKUP_REMOTE", str(tmp_path / "gone.git"))
    assert commands.restore_main([]) == 1
    assert "Restore test failed (restore_unreachable)" in capsys.readouterr().err


def test_the_command_is_installed() -> None:
    import tomllib

    scripts = tomllib.loads(Path("pyproject.toml").read_text())["project"]["scripts"]
    assert scripts["finjan-restore-test"] == "finjan.core.backup.commands:restore_main"


# --- The table -----------------------------------------------------------------------------------


def test_the_migration_goes_up_from_the_backup_s_runs_and_back_down(engine: Engine) -> None:
    config = alembic_config(engine)
    command.upgrade(config, "0013")
    assert "restore_runs" not in inspect(engine).get_table_names()
    command.upgrade(config, "0014")
    assert "restore_runs" in inspect(engine).get_table_names()
    assert current_revision(engine) == "0014"
    command.downgrade(config, "0013")
    assert "restore_runs" not in inspect(engine).get_table_names()


def test_no_run_keeps_a_secret_file_or_folder_behind(
    make_tester: Callable[..., RestoreTester], back_up: Callable[[], None]
) -> None:
    import tempfile

    back_up()
    before = set(Path(tempfile.gettempdir()).glob("finjan-restore-*"))
    assert make_tester().run_once(RestoreTrigger.BY_HAND).ok
    assert set(Path(tempfile.gettempdir()).glob("finjan-restore-*")) == before
