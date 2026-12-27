# One command runs every check that CI runs: `make check`.
.PHONY: install check lint format-check types layers test screen installer format openapi

install:
	uv sync --locked
	uv run pre-commit install

check: lint format-check types layers test screen

lint:
	uv run ruff check .

format-check:
	uv run ruff format --check .

types:
	uv run mypy

layers:
	uv run lint-imports

test:
	uv run pytest

# The Pi touchscreen's scripts (#20): a syntax check and their tests, with Node 22 or later.
screen:
	node --check src/finjan/api/pi_screen/screen.js
	node --check src/finjan/api/pi_screen/logic.js
	node --test 'tests/screen/*.test.mjs'

# The Pi installer (#21, #29): shellcheck, then a dry run in a Debian container. Needs Docker.
installer:
	shellcheck deploy/pi/install.sh deploy/pi/finjan-screen tests/installer/*.sh tests/installer/mock-tailscale
	tests/installer/run_in_container.sh

format:
	uv run ruff format .
	uv run ruff check --fix .

# Write the OpenAPI document kept in the repo, after a change to a route or a model.
openapi:
	uv run python -m finjan.api.openapi docs/api/openapi.json
