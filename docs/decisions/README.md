# Decision records

One short file per design decision (NFR-28). Each says what was decided, why, and what follows. A decision that changes later gets a new record that replaces the old one; the old one stays, marked as replaced.

| Id | Decision | Status |
| --- | --- | --- |
| [0001](0001-language-and-tooling.md) | The hub is written in Python 3.12+, with uv, ruff, mypy, pytest and import-linter | Accepted |
| [0002](0002-q11-start-stage-1-fresh.md) | Q-11: start stage 1 fresh | Working default, waiting on Hakim (#3) |
| [0003](0003-xbloom-py-pinned-library.md) | Q-14: build on xbloom-py as a pinned library | Working default, waiting on Hakim (#4) |
| [0004](0004-local-database-sqlite.md) | The local database is SQLite with Alembic migrations | Accepted |
| [0005](0005-reused-code-notes.md) | Copied code carries a one-line note of where it came from | Accepted |
| [0006](0006-recipe-limits-check.md) | One limits check, with the limits in a config file | Accepted; limits wait on #7 |
| [0007](0007-secrets-file.md) | Secrets live in one TOML file on the Pi that only the hub's user can read | Accepted |
| [0010](0010-recipe-sync.md) | Recipe sync keeps a local copy of every recipe, every 30 minutes and on demand | Accepted; interval is a working default |
| [0011](0011-hub-api-v1.md) | Hub API v1 is FastAPI under /api/v1, with one error format and the OpenAPI document in the repo | Accepted; port and machine status before #9 are working defaults |
