# One command runs every check that CI runs: `make check`.
.PHONY: install check lint format-check types layers test screen web web-check browser installer format openapi

install:
	uv sync --locked
	uv run pre-commit install
	cd web && npm ci && npx playwright install chromium

check: lint format-check types layers test screen web-check browser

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

# The Pi touchscreen's scripts (#20) and the iPhone web app's (#30): a syntax check and
# their tests, with Node 22 or later.
screen:
	node --check src/finjan/api/pi_screen/screen.js
	node --check src/finjan/api/pi_screen/logic.js
	node --check src/finjan/api/pi_screen/rating.js
	node --check src/finjan/api/pi_screen/splash.js
	node --check src/finjan/api/iphone_app/app.js
	node --check src/finjan/api/iphone_app/logic.js
	node --check src/finjan/api/iphone_app/recipes.js
	node --check src/finjan/api/i18n/live.js
	node --check src/finjan/api/i18n/care.js
	node --check src/finjan/api/i18n/cup_taste.js
	node --check src/finjan/api/i18n/adjust.js
	node --check src/finjan/api/i18n/decaf.js
	node --check src/finjan/api/i18n/brew_graph.js
	node --check src/finjan/api/i18n/rinse.js
	node --check src/finjan/api/i18n/water_test.js
	node --check src/finjan/api/iphone_app/rinse_setting.js
	node --check src/finjan/api/iphone_app/screensaver.js
	node --check src/finjan/api/iphone_app/back_button.js
	node --check src/finjan/api/i18n/recipe_column.js
	node --check src/finjan/api/i18n/recipe_lines.js
	node --check src/finjan/api/iphone_app/picks.js
	node --check src/finjan/api/iphone_app/report.js
	node --check src/finjan/api/iphone_app/connect.js
	node --check src/finjan/api/iphone_app/first_recipe.js
	node --check src/finjan/api/iphone_app/cut_off.js
	node --check src/finjan/api/iphone_app/ai.js
	node --check src/finjan/api/iphone_app/chat.js
	node --check src/finjan/api/iphone_app/care.js
	node --check src/finjan/api/iphone_app/supplies.js
	node --check src/finjan/api/iphone_app/tank.js
	node --check src/finjan/api/iphone_app/made.js
	node --check src/finjan/api/i18n/recipe_editor.js
	node --check src/finjan/api/iphone_app/beans.js
	node --check src/finjan/api/iphone_app/beans_logic.js
	node --check src/finjan/api/iphone_app/taste.js
	node --check src/finjan/api/iphone_app/waters.js
	node --check src/finjan/api/iphone_app/dial_in.js
	node --check src/finjan/api/iphone_app/blind_test.js
	node --check src/finjan/api/iphone_app/insights.js
	node --check src/finjan/api/iphone_app/rating.js
	node --check src/finjan/api/iphone_app/shared.js
	node --check src/finjan/api/i18n/shared_recipe.js
	node --check src/finjan/api/i18n/chat_lines.js
	node --check src/finjan/api/i18n/dial_in_lines.js
	node --check src/finjan/api/i18n/report_lines.js
	node --test 'tests/screen/*.test.mjs' 'tests/iphone_app/*.test.mjs' 'tests/i18n/*.test.mjs'

# Build the new phone app (#255) from web/ into src/finjan/api/phone_app/, which is committed:
# the Pi has no Node. Run it after a change in web/, and after `make openapi`.
web:
	cd web && npm run api && npm run build

# The new phone app's types, lint and tests, and that its committed files match the source.
web-check:
	cd web && npm run check:api && npm run types && npm run lint && npm test && npm run check:build

# The new phone app in a browser, on a hub with a simulated machine.
browser:
	cd web && npm run browser -- --project chromium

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
