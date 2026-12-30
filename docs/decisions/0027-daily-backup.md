# 0027: The hub pushes a data-only export to the backup repo once a day, add-only, with a deploy key made on the Pi

- Status: Accepted; the export format, the times and where the failure shows are working defaults. To check on a real Pi with the real backup repo.
- Date: 27 Dec 2026
- Ticket: #48. Spec: FR-50, NFR-11, NFR-10, NFR-20

## Decision

- **Once a day**, inside the hub, beside the recipe sync timer (`Hub.run_background`). A backup is due a day after the last one started; a failed one tries again after 3 hours. After a restart the day is kept: the next backup comes when it was due, and a Pi that was off when it was due backs up 10 minutes after it starts. `finjan-backup` runs one by hand, as the hub's user. A lock beside the local copy keeps the two from overlapping.
- **Data only (NFR-11).** A backup is two files and nothing else:
  - `finjan.sql`: the whole database as SQL text (`iterdump`), from a consistent snapshot made with SQLite's own backup, so a brew being saved can't tear it. Text keeps each day's commit small, because git stores only what changed.
  - `manifest.json`: when it was made, the hub version, the migration it is at, the rows in each table, and the SQL file's size and SHA-256, for the restore test (#49).
  Open phone sign-in codes are left out: the table is there, with no rows (#142).
  No code, settings or secrets go in. The secrets live in their own file, never in the database (decision 0007).
- **A secret scan before every backup (NFR-10).** Both files and the commit message are scanned for every value in the secrets file (as it is, and as SQL and JSON would write it; values under 6 characters are skipped so a short password can't match ordinary data) and for anything shaped like a key or token: private keys, Tailscale keys, GitHub tokens, Anthropic, OpenAI, Google and AWS keys. Any finding stops the backup before anything is committed. The finding names the file and the kind of secret, never the value.
- **Add-only (the free plan has no branch protection).** The hub keeps a bare local copy of the backup repo (`~/.local/state/finjan/backup.git`, set by `FINJAN_BACKUP_DIR`). Each backup fetches the branch with no `+`, makes one new commit with the parent set to the branch's newest commit (git plumbing in a private index, so no working tree and only the two files), and pushes `commit:refs/heads/main` with no force and no `+`. Git refuses a push that isn't a fast-forward unless forced, and nothing can force: every git command goes through one gate (`check_git_args`) that allows a short list of commands and refuses `--force` in any form, `-f`, `--delete`, `-d`, `--mirror`, `--prune`, `--all`, `--tags`, and `+` or `:` refspecs. Files someone adds to the backup repo, like a README, stay.
- **A rewritten history is never built on.** If the branch was rewritten or deleted since this Pi last pushed, the fetch is refused (or the branch is missing), the backup stops with `backup_history_changed`, and nothing is pushed over it.
- **The key reaches only the backup repo.** The installer runs `finjan-backup-key` as the hub's user. It makes an ed25519 SSH key once with `ssh-keygen`, keeps the private half in a new `[backup]` table of the secrets file (`deploy_key`, mode 600, decision 0007), and prints the public half. Hakim adds that as a **deploy key with write access** on `7kim/finjan-backup`, so it reaches that one repo and nothing else on his account. Running the installer again keeps the key and prints the same public half. For each run the hub writes the key to a new file, mode 600, in a new folder, mode 700, and removes both when the run ends. `ssh` is run with only that key (`IdentitiesOnly`, no agent), no prompts, and GitHub's host keys pinned in `src/finjan/core/backup/github_known_hosts` (`StrictHostKeyChecking=yes`), so the key is only ever offered to GitHub.
- **Every run that starts is recorded** in a new table, `backup_runs` (migration 0013): when, ok or not, the commit pushed, the size, or a stable code and a message for a person. Messages go through the hub's redaction, so even a secret git quoted back is kept out. Codes: `backup_no_key`, `backup_secret_found`, `backup_export_failed`, `backup_unreachable`, `backup_history_changed`, `backup_push_rejected`, `backup_unexpected`. A run refused because another is going (`backup_busy`) is told to whoever ran it and isn't recorded, so it never makes a working backup read as failing (#141).
- **A failed backup is logged and shown to Hakim**: a warning line in the hub's log (journald), a red warning at the top of the Pi's log page (`/log`) saying when it failed, why, and when the last good backup was, and `GET /api/v1/backup` (`failing`, `last_ok_at`, the newest 30 runs) for the iPhone app and later surfaces.
- **The backup repo's address** is `git@github.com:7kim/finjan-backup.git`, set by `FINJAN_BACKUP_REMOTE`.

## Working defaults (spec gaps)

- **Once a day** is counted from the last backup, not at a fixed time, so it never needs the Pi's clock to be set to a time zone. A failure retries after 3 hours.
- **Where the failure shows**: the log page and the API. The touchscreen's home screen and the iPhone app can show `failing` from `GET /api/v1/backup` when their screens are designed (#24).
- **SQL text, not the SQLite file**, so the history diffs and stays small. The restore test (#49) rebuilds a database from it; the test here already does.
- **GitHub's host keys** are pinned from GitHub's published list (ed25519 `SHA256:+DiY3wvvV6TuJJhbpZisF/zLDA0zPMSvHdkr4UvCOqU`, ECDSA `SHA256:p2QAMXNIC1TJYWeIOttrVc98/R1BUFWu3/LiyKgUfQM`). If GitHub ever changes them, backups fail with `backup_unreachable` until the file is updated.

## Why

- Inside the hub, like the recipe sync (decision 0010), there is one process, one database writer and one place a failure is recorded; no extra systemd timer to install or keep in step.
- A deploy key is GitHub's way to give one machine access to one repo, on the free plan (NFR-20), with no personal token that could reach every repo Hakim has.
- With no branch protection on the free plan, the guarantee has to be in the code: one gate for every git command, a fast-forward-only push, and a fetch that refuses a rewritten history.
- Scanning the exact bytes about to be committed, for the hub's own secret values as well as for key shapes, catches a secret that reached the database by any path.

## Tests

- `tests/test_backup.py`, with the backup repo as a bare repo in a temporary folder whose hook refuses anything but a fast-forward:
  - two runs make two commits, each the parent of the next, with only `finjan.sql` and `manifest.json`; the SQL rebuilds every table with the manifest's row counts; no secret value is in any file;
  - every push the backup makes is a fast-forward; every git command it runs, in good and failed runs, has no force, delete, mirror or prune option and no `+` or `:` refspec; the gate refuses each such command;
  - a rewritten or deleted branch is left as it is and the run fails with `backup_history_changed`; a branch that moved on (a README) is built on and the README kept; a push that loses a race is refused by git and recorded;
  - a secret from the secrets file, or a key-shaped value, in the data stops the backup before anything is pushed, and the message holds no value;
  - over SSH (a fake `ssh` that never leaves the machine), the key is given only as a mode-600 file in a mode-700 folder, removed after the run, with the pinned host keys and no agent or prompt; with no key the run fails with `backup_no_key` and never connects;
  - the daily loop backs up once a day, retries a failure after 3 hours, and keeps the day across a restart;
  - `GET /api/v1/backup` and the log page show a failed backup; the hub runs the backup beside the sync;
  - `finjan-backup-key` makes the key once, keeps the file at mode 600, prints the same public half each time and never the private half; `finjan-backup` runs one backup;
  - the `[backup]` table in the secrets file, and migration 0013 up from 0012 and back down.
- `tests/test_api_contract.py`: `GET /backup` against the running API.
- The installer's dry run: git and ssh-keygen are installed, the key is in the secrets file (still mode 600), the public half is printed and the private half isn't, and a second run keeps the key.
- No test reaches GitHub, and none holds a real key: keys are made with `ssh-keygen` when the test runs.

## What follows

- **For Hakim, once (docs/setup.md):** create the private repo `7kim/finjan-backup` on GitHub, run the installer on the Pi, and add the public key it prints as a deploy key with **Allow write access**. Then `sudo -u finjan env HOME=/var/lib/finjan /opt/finjan/venv/bin/finjan-backup` once on the Pi and check the commit on GitHub.
- The restore test (#49) rebuilds a hub from `finjan.sql` and checks it against `manifest.json`.
- Migration 0013 revises 0012 (#30's phone sign-in), the newest migration on main when this merged.
