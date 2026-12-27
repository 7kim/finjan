# Changelog

All notable changes to Finjan are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- Hub repo layout with four layers: driver, core, api and mcp (#8).
- Layer check that fails the build if anything but core imports the driver, if api or mcp import anything but core, or if xBloom code leaves the driver (#8).
- Local SQLite database with Alembic migrations and an empty baseline migration (#8).
- `make check`: ruff lint, ruff format check, mypy strict, layer check and pytest with 80% core coverage (#8).
- GitHub Actions CI running every check and a gitleaks secret scan on every push (#8).
- gitleaks secret scan before every commit via pre-commit (#8).
- xbloom-py pinned at 0.8.0 (#8).
- docs/setup.md and the first decision records (#8).
- Typed recipe model and the machine limits check, run on save, on sync import and before sending, whatever the source (#12). The limits are in `src/finjan/core/recipes/limits.toml` and are still to be verified on the machine (#7, Q-01).
- Secrets file (NFR-10): xBloom logins and AI keys load from `~/.config/finjan/secrets.toml`, outside the code folder. The hub refuses a file that is missing, a link, in the code folder, owned by another user or readable by others (#13).
- A bad secrets file stops the hub with one message and exit code 78 (`EX_CONFIG`) instead of a crash loop (#13).
- Secrets print as `[redacted]` everywhere: `Secret` values, and every log line, traceback and stack once the hub has loaded them (#13).
- Layer check: only core may read secrets, so the API and the MCP server can't return them (#13).
- `finjan-secrets-check` command and `docs/secrets.example.toml` (#13).
- Recipe sync (FR-12): the hub signs in with the xBloom login from the secrets file and keeps a local copy of every recipe, every 30 minutes and on demand (#14).
- Each synced recipe goes through the limits check; one that fails is kept, marked as not brewable with the reason (#14).
- A failed sync is logged and leaves the local copies as they were. Brewing reads only the local copy and checks it again before sending (NFR-14, #14).
- xbloom-py now installs with its `cloud` extra, still pinned at 0.8.0 (#14).
- Hub API v1 (FR-48, NFR-25): FastAPI under `/api/v1` with typed models for every request and response, and the OpenAPI document kept in `docs/api/openapi.json` (`make openapi` writes it) (#18).
- First endpoints: health, machine status (connected, firmware, busy), list and read recipes, and sync now (#18). Machine status reports not connected until the driver is wired in (#9).
- One error format for every error, with a stable code and a plain message, mapped from core errors: outside the limits, not brewable, not found, not on standby, held connection, low water and sync failed (#18).
- Contract tests check the running API against the OpenAPI document in CI (#18).
- `Hub`: the one set of core actions every surface calls (#18).
- `finjan-hub` command: loads the secrets and turns on log redaction first, then the database, the 30-minute recipe sync and the API on 127.0.0.1:8000 (`FINJAN_HOST`, `FINJAN_PORT`) (#18).
- Layer check: the entry point sits above the four layers, and the web framework stays out of core and the driver (#18).
