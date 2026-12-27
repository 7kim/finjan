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
