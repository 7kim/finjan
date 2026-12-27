# 0004: The local database is SQLite with Alembic migrations

- Status: Accepted
- Date: 27 Dec 2026
- Ticket: #8. Spec: NFR-11, NFR-12, NFR-14

## Decision

- The hub stores its data in one **SQLite** file, by default `~/.local/share/finjan/finjan.sqlite3`, set by `FINJAN_DATABASE_PATH`. It sits outside the code folder.
- **SQLAlchemy 2** models, with **Alembic** migrations in `src/finjan/core/storage/migrations`.
- The hub runs migrations itself at start (`finjan.core.storage.migrate`), so a reinstall or a restore brings an old file up to date.
- Connections turn on foreign keys and the write-ahead log (WAL), and wait up to 5 seconds for a lock.
- The database belongs to the core layer. The API and the MCP server reach data only through core actions.

## Why

- SQLite needs no server, suits a Raspberry Pi, and is one file, which makes the daily add-only export (NFR-11) and the restore test (NFR-12) simple.
- WAL lets the screen, the API and the scheduler read while a brew is being saved.
- Alembic gives versioned, reviewable schema changes, and `alembic check` (run by a test) catches a model changed without a migration.

## What follows

- The first migration, `0001`, is an empty baseline. Later tickets add their tables in new migrations.
- The backup ticket (#48) exports from this file.
