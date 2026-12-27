# 0028: Once a week the hub rebuilds a working hub from the newest backup, on the simulated machine, and checks it against the live database

- Status: Accepted; the week, the retry, the two-day age limit and which tables only grow are working defaults. To check on a real Pi with the real backup repo.
- Date: 27 Dec 2026
- Ticket: #49. Spec: NFR-12, FR-50 (US-36)

## Decision

- **Inside the hub, beside the daily backup** (`Hub.run_background`, as decision 0027 does for the backup). A test is due 7 days after the last one started; a failed one tries again a day later. After a restart the week is kept; a Pi that was off when the test was due runs it 30 minutes after it starts, after the backup that is due 10 minutes after the start. `finjan-restore-test` runs one by hand, as the hub's user. A lock in the hub's state folder keeps the two from overlapping. No extra systemd unit or timer: the installer has nothing new to do.
- **Each run does what NFR-12 says, in order, and stops at the first failure:**
  1. **Clone the backup into a temporary folder.** A new bare copy in a new folder (mode 700), fetched with the same gated git as the backup (decision 0027) and the same deploy key, over the same pinned SSH. It only reads: the restore test adds `cat-file` to the gate's short list, and never pushes. It reads `finjan.sql` and `manifest.json` from the newest commit; the SQL file must have the size and SHA-256 the manifest gives.
  2. **Restore into a temporary database.** The SQL is run into a new SQLite file in that folder. Every table must have exactly the rows the manifest says, at the migration it says. Then the copy is migrated up to this hub's head, so a backup from before an update still restores.
  3. **Compare record counts with the live database.** Every table the live database has must be in the copy. A table Finjan only ever adds to (`brews`, `activity_log`, `recipe_sync_runs`, `backup_runs`, `restore_runs`) must not have fewer rows live than in the backup: that would mean data was lost on the Pi. Any other difference is what changed since the backup (a new brew, an expired idempotency key), so it is recorded and shown, not failed.
  4. **Start the hub against the simulated machine.** The real hub program (`python -m finjan.main`, the same code as `finjan-hub`) runs as a child process on the copy, with `FINJAN_MACHINE=simulator`, on `127.0.0.1` and a free port, with a new secrets file that holds nothing, a home folder of its own, and `FINJAN_BACKUP_REMOTE` set to a folder that doesn't exist. So it can't sign in to xBloom, reach a machine, or push a backup. Once `/api/v1/health` answers (within 120 seconds), the test checks `/api/v1/machine` answers, `/api/v1/profiles/{id}/recipes` serves exactly each profile's recipes in the copy, and `/api/v1/brews?limit=200` serves exactly the copy's newest 200 brews. Then the child is stopped.
  5. **The backup must be recent.** A test whose newest backup is more than 2 days old fails after the rest has passed: the restore works, but the daily backup isn't keeping up.
- The temporary folder, the copy and the child hub are gone when the run ends, however it ends.
- **Every run is recorded** in a new table, `restore_runs` (migration 0014): when, passed or not, the backup commit, when that backup was made, each table's rows in the backup, the restored copy and live, or a stable code and a message for a person. Messages go through the hub's redaction. Codes: `restore_no_key`, `restore_unreachable`, `restore_no_backup`, `restore_files_missing`, `restore_checksum_mismatch`, `restore_sql_failed`, `restore_counts_mismatch`, `restore_tables_missing`, `restore_live_has_fewer`, `restore_hub_failed`, `restore_backup_too_old`, `restore_busy`, `restore_unexpected`. A failure of the child hub adds its last log lines; its database holds no secret.
- **A failed test is logged and shown to Hakim** like a failed backup: a warning line in the hub's log (journald), a red warning at the top of the Pi's log page (`/log`) saying when it failed, why, and when it last passed, and `GET /api/v1/backup/restore-test` (`failing`, `last_ok_at`, the newest 30 runs with their counts). A pass logs one info line.

## Working defaults (spec gaps)

- **Every 7 days** ("every week (proposed)" in NFR-12), counted from the last run, not at a fixed time, like the backup. A failure retries after a day, not after 3 hours like the backup, because a failed restore usually needs a person, and a test every few hours would only repeat the warning.
- **What "compare record counts" fails on**: the manifest's counts exactly; and against live, a missing table, or fewer rows live in a table that only grows. Other tables may differ either way.
- **Two days** for the age limit: a day between backups, plus the backup's own retries.
- **The child hub** is the real program on the simulator, rather than the API in the same process, so the test proves the hub starts from the backup the way it starts on the Pi, and the live hub's state can't be touched by it.
- **Reuse (spec section 10):** xbloom-local's checked backup and restore was the model for checking a restore against its manifest. No code was copied, so no note of where code came from is needed (decision 0005).

## Why

- Inside the hub, like the backup, there is one process that schedules, one place a failure is recorded, and one place it shows. A systemd timer would need a second unit, a second schedule to keep in step, and a second way to report.
- The restore test uses the backup's own key and gate, so it proves the Pi can read its backup with what it has, and it can never change the backup repo.
- A second hub on the copy, with no secrets and no backup repo, is the honest "would this bring Finjan back" check, and can't harm anything if the copy is wrong.

## Tests

- `tests/test_restore.py`, with the backup repo as a bare repo in a temporary folder that the real daily backup (#48) fills, and the real hub program as the child on the simulated machine:
  - a backup rebuilds a working hub: the run passes, names the backup commit and when it was made, and each table's counts in the backup, the copy and live; newer live data is shown, not failed;
  - the child hub gets the simulator, `127.0.0.1`, an empty mode-600 secrets file in a mode-700 folder, no xBloom password, and a backup repo that isn't there; the folder is gone after the run; a hub that exits, never answers, or serves the wrong history fails the test;
  - an empty or unreachable backup repo, a changed SQL file, a missing file, a manifest that isn't one, SQL that doesn't restore, counts or a migration that don't match the manifest, each fail with their code; a backup from an older migration is brought up to this hub's;
  - a live table the backup lacks, fewer rows live in a table that only grows, and a backup over two days old each fail;
  - over SSH (the backup's fake `ssh`, which never leaves the machine), the Pi's key is given only as a mode-600 file and nothing is pushed; with no key the run fails with `restore_no_key` and never connects; a git message keeps no secret;
  - a second run at the same time doesn't start; an unexpected error is recorded, not raised;
  - the weekly loop runs once a week, retries a failure after a day, keeps the week across a restart, and logs each run; the hub runs it beside the sync and the backup;
  - `GET /api/v1/backup/restore-test` and the log page show a failed test; `finjan-restore-test` runs one by hand and exits 0 or 1;
  - migration 0014 up from 0013 and back down.
- `tests/test_api_contract.py`: `GET /backup/restore-test` against the running API.
- No test reaches GitHub or xBloom, and none holds a real key.

## What follows

- **For Hakim, once (docs/setup.md):** after the daily backup works on the Pi, run `sudo -u finjan env HOME=/var/lib/finjan /opt/finjan/venv/bin/finjan-restore-test` once and check it says `Restore test passed`. Stage 2 isn't done until it has (NFR-12). After a week, check `/log` has no red warning.
- On the real Pi, check how long the child hub takes to start; 120 seconds is the limit.
- Migration 0014 revises 0013, the newest migration on main when this was written.
