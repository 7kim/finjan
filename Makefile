# One command runs every check that CI runs: `make check`.
.PHONY: install check lint format-check types layers test format openapi

install:
	uv sync --locked
	uv run pre-commit install

check: lint format-check types layers test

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

format:
	uv run ruff format .
	uv run ruff check --fix .

# Write the OpenAPI document kept in the repo, after a change to a route or a model.
openapi:
	uv run python -m finjan.api.openapi docs/api/openapi.json
