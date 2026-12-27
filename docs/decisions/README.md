# Decision records

One short file per design decision (NFR-28). Each says what was decided, why, and what follows. A decision that changes later gets a new record that replaces the old one; the old one stays, marked as replaced.

| Id | Decision | Status |
| --- | --- | --- |
| [0001](0001-language-and-tooling.md) | The hub is written in Python 3.12+, with uv, ruff, mypy, pytest and import-linter | Accepted |
| [0002](0002-q11-start-stage-1-fresh.md) | Q-11: start stage 1 fresh | Working default, waiting on Hakim (#3) |
| [0003](0003-xbloom-py-pinned-library.md) | Q-14: build on xbloom-py as a pinned library | Working default, waiting on Hakim (#4) |
| [0004](0004-local-database-sqlite.md) | The local database is SQLite with Alembic migrations | Accepted |
| [0005](0005-reused-code-notes.md) | Copied code carries a one-line note of where it came from | Accepted |
| [0006](0006-machine-driver-link.md) | The driver opens the Bluetooth link only when needed and reads a held link from the connect error | Accepted, to check on the machine |
| [0007](0007-simulated-studio.md) | A simulated xBloom Studio stands in for the machine behind the driver interface | Accepted, to check against the machine |
| [0008](0008-brew-commands.md) | Load and start are separate steps, each sent once and acknowledged; brew events come from the machine's own notifications | Accepted, to check on the machine |
