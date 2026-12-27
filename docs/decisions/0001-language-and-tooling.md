# 0001: Language and tooling

- Status: Accepted
- Date: 27 Dec 2026
- Ticket: #8. Spec: NFR-24, NFR-27, NFR-28

## Decision

The hub is written in **Python 3.12 or later**. The tooling is:

- **uv** for the virtual environment, dependencies and a lock file (`uv.lock`), so every machine and CI install the same versions.
- **ruff** for linting and the formatter check.
- **mypy** in strict mode for static types.
- **pytest** with pytest-cov, with core coverage at 80% or more (NFR-27, proposed).
- **import-linter** for the layer check (NFR-24).
- **gitleaks**, through pre-commit and in CI, for the secret scan (NFR-10).
- **make** for the one local command, `make check`.
- **GitHub Actions** for CI on every push.

## Why

- xbloom-py, the base library (decision 0003), is Python and needs 3.12 or later.
- Python is Hakim's strongest language.
- The spec leaves tooling to the build. These are current, widely used tools that need no paid plan.

## What follows

- The Pi needs Python 3.12 or later. Raspberry Pi OS based on Debian 12 ships 3.11, so the installer (#21) uses uv to install a newer Python, or the Pi runs an OS release that ships 3.12 or later. Decided in Q-10 (#6).
- CI runs on Python 3.12 and 3.13.
