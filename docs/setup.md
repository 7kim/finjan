# Setup

How to get a working copy of the Finjan hub on a development machine (Fedora or any Linux, macOS, or Windows with WSL). Installing on the Pi comes with the stage 1 installer (#21).

## What you need

- [uv](https://docs.astral.sh/uv/) 0.11 or later. uv installs the right Python for you if the machine doesn't have 3.12 or later.
- `make`
- Go, or nothing: pre-commit builds the gitleaks secret scan with Go and downloads Go itself if it isn't installed.
- git

## First time

```sh
git clone git@github.com:7kim/finjan.git
cd finjan
make install
```

`make install` runs `uv sync --locked` (creates `.venv` from `uv.lock`) and `pre-commit install` (adds the secret scan to every commit).

## Every change

```sh
make check
```

This runs, in order:

| Step | Command | What it checks |
| --- | --- | --- |
| Lint | `uv run ruff check .` | bugs, style, security smells |
| Format | `uv run ruff format --check .` | formatting (`make format` fixes it) |
| Types | `uv run mypy` | strict static types on `src` and `tests` |
| Layers | `uv run lint-imports` | the four-layer rules (NFR-24) |
| Tests | `uv run pytest` | the test suite, with core coverage at 80% or more (NFR-27) |

CI runs the same steps on every push, on Python 3.12 and 3.13, plus a gitleaks scan of the whole history. A red run means don't merge. This is a convention, because the free plan has no branch protection.

## The secret scan

gitleaks runs before every commit and in CI. If it stops a commit, take the secret out; don't bypass the hook. Secrets live only on the Pi, outside the code folder (NFR-10, #13).

## The local database

The hub keeps its data in SQLite at `~/.local/share/finjan/finjan.sqlite3` (or `$XDG_DATA_HOME/finjan/finjan.sqlite3`). Set `FINJAN_DATABASE_PATH` to use another file.

The hub brings the database up to date itself with `finjan.core.storage.migrate`. To add a table:

1. Add the model under `src/finjan/core/storage/` on `Base`.
2. Make the migration: `FINJAN_DATABASE_PATH=/tmp/finjan-dev.sqlite3 uv run alembic upgrade head && FINJAN_DATABASE_PATH=/tmp/finjan-dev.sqlite3 uv run alembic revision --autogenerate -m "add recipes"`
3. Read the generated file in `src/finjan/core/storage/migrations/versions/` and fix what autogenerate got wrong.

A test (`test_models_match_migrations`) fails if a model changes without a migration.

## Updating xbloom-py

xbloom-py is pinned to one version in `pyproject.toml`. Update it on purpose, after a test on the machine (R-12): change the pin, run `uv lock`, change `PINNED_XBLOOM_PY` in `tests/test_about.py`, and note the test in the changelog. See [decision 0003](decisions/0003-xbloom-py-pinned-library.md).

## Reused code

Code copied from a project in section 10 of the spec carries a one-line note above it saying where it came from (NFR-29):

```python
# From xbloom-hub (https://github.com/OWNER/xbloom-hub), commit abc1234, path/to/file.py
```

No credits or license files are needed, because Finjan stays private (R-11). See [decision 0005](decisions/0005-reused-code-notes.md).
