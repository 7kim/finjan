# Setup

How to get a working copy of the Finjan hub on a development machine (Fedora or any Linux, macOS, or Windows with WSL). Installing on the Pi is in [Installing on the Pi](#installing-on-the-pi).

## What you need

- [uv](https://docs.astral.sh/uv/) 0.11 or later. uv installs the right Python for you if the machine doesn't have 3.12 or later.
- `make`
- Go, or nothing: pre-commit builds the gitleaks secret scan with Go and downloads Go itself if it isn't installed.
- git
- Node 22 or later, for the Pi touchscreen's script tests (`make screen`)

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
| Screen | `make screen` | the Pi touchscreen's scripts, with Node 22 or later (#20) |

CI runs the same steps on every push, on Python 3.12 and 3.13, plus a gitleaks scan of the whole history. A red run means don't merge. This is a convention, because the free plan has no branch protection.

## The secret scan

gitleaks runs before every commit and in CI. If it stops a commit, take the secret out; don't bypass the hook. Secrets live only on the Pi, outside the code folder (NFR-10, #13).

## The secrets file

xBloom passwords and AI keys live in one file, by default `~/.config/finjan/secrets.toml` (or `$XDG_CONFIG_HOME/finjan/secrets.toml`). Set `FINJAN_SECRETS_PATH` to use another file. [secrets.example.toml](secrets.example.toml) shows the layout. To make one:

```sh
install -d -m 700 ~/.config/finjan
install -m 600 docs/secrets.example.toml ~/.config/finjan/secrets.toml
# put the real values in, then:
uv run finjan-secrets-check
```

The hub won't start if the file is missing, in the code folder, a link, owned by another user, or readable by anyone but its owner. It prints one line saying how to fix it and exits with code 78, which the systemd unit doesn't restart on. `finjan-secrets-check` makes the same checks and lists what is set, by name only.

In code, each value is a `Secret` that prints as `[redacted]`; call `reveal()` only where the value goes to the machine or the AI. Once the hub has loaded the file, every log line prints the values as `[redacted]`. Only `finjan.core` may import `finjan.core.secrets`; the layer check keeps the API and the MCP server out. Tests use fake values only. See [decision 0007](decisions/0007-secrets-file.md).

## The local database

The hub keeps its data in SQLite at `~/.local/share/finjan/finjan.sqlite3` (or `$XDG_DATA_HOME/finjan/finjan.sqlite3`). Set `FINJAN_DATABASE_PATH` to use another file.

The hub brings the database up to date itself with `finjan.core.storage.migrate`. To add a table:

1. Add the model under `src/finjan/core/storage/` on `Base`.
2. Make the migration: `FINJAN_DATABASE_PATH=/tmp/finjan-dev.sqlite3 uv run alembic upgrade head && FINJAN_DATABASE_PATH=/tmp/finjan-dev.sqlite3 uv run alembic revision --autogenerate -m "add recipes"`
3. Read the generated file in `src/finjan/core/storage/migrations/versions/` and fix what autogenerate got wrong.

A test (`test_models_match_migrations`) fails if a model changes without a migration.

## Recipe sync

The hub keeps a local copy of every recipe in Hakim's xBloom account, in the `synced_recipes` table, and brews only from that copy. It syncs every 30 minutes and on demand, with the login from the secrets file. A recipe outside the machine limits is kept and marked not brewable, with the reason. Tests never reach xBloom: they use a fake account or canned answers in `tests/fixtures/xbloom_account/`, and a fixture refuses any real HTTP session. See [decision 0010](decisions/0010-recipe-sync.md).

The brother's recipes sync the same way, from his own account, into his own list (#41). Add his login to the secrets file as an `[xbloom.brother]` table (the example file shows it), then restart the hub. Each account syncs on its own, so one failing never stops the other. `GET /api/v1/profiles/brother/recipes` lists his recipes and `POST /api/v1/profiles/brother/recipes/sync` syncs them now. Set `FINJAN_BROTHER_NAME` to the name his profile shows; until then it shows "Brother". See [decision 0019](decisions/0019-brother-xbloom-login.md).

## The hub API

`uv run finjan-hub` starts the hub: it loads the secrets file, brings the database up to date, starts the recipe sync and serves the API on `http://127.0.0.1:8000/api/v1` (`FINJAN_HOST` and `FINJAN_PORT` change it). Try `curl http://127.0.0.1:8000/api/v1/health`. Set `FINJAN_MACHINE=simulator` to run it on the simulated xBloom Studio; unset, it reports no machine.

Every route is under `/api/v1`, takes and returns typed models in `src/finjan/api/models.py`, and calls only `finjan.core.hub.Hub`. Every error has one shape, `{"error": {"code", "message", "details"}}`, with a stable code from `finjan.core.errors`.

After changing a route or a model, run `make openapi` to update [docs/api/openapi.json](api/openapi.json). The contract tests in `tests/test_api_contract.py` start the API on a local port and check every answer against that document, and fail if the file is out of date or a new operation has no case. See [decision 0013](decisions/0013-hub-api-v1.md).

## The activity log

Every request that changes something says where it came from: a `Finjan-Surface` header (`pi`, `iphone`, `gahwaji`, `mcp`, `widget`, `alexa` or `schedule`) and, where an AI was involved, a `Finjan-AI` header (`gemini`, `openai`, `claude` or `codex`). The hub never guesses them, so a change without the surface is refused. For example: `curl -X POST -H 'Finjan-Surface: pi' http://127.0.0.1:8000/api/v1/recipes/sync`.

Each such action writes one entry to the `activity_log` table, whether it worked or failed with a code. Read it at `GET /api/v1/activity`, filtered with `?profile=` and `?surface=`, or open `http://127.0.0.1:8000/log` in the Pi's browser for a simple page. See [decision 0018](decisions/0018-activity-log.md).

## Updating xbloom-py

xbloom-py is pinned to one version in `pyproject.toml`. Update it on purpose, after a test on the machine (R-12): change the pin, run `uv lock`, change `PINNED_XBLOOM_PY` in `tests/test_about.py`, and note the test in the changelog. See [decision 0003](decisions/0003-xbloom-py-pinned-library.md).

## Reused code

Code copied from a project in section 10 of the spec carries a one-line note above it saying where it came from (NFR-29):

```python
# From xbloom-hub (https://github.com/OWNER/xbloom-hub), commit abc1234, path/to/file.py
```

No credits or license files are needed, because Finjan stays private (R-11). See [decision 0005](decisions/0005-reused-code-notes.md).

## The Pi touchscreen

`uv run finjan-hub` also serves the basic touchscreen (#20) at `http://127.0.0.1:8000/`, which opens `/screen/`. To try it with no machine:

```sh
FINJAN_MACHINE=simulator uv run finjan-hub
```

Then open `http://127.0.0.1:8000/` in a browser. On the Pi, a browser in kiosk mode opens the same address on the 5-inch Touch Display 2 (the installer sets that up, see [Installing on the Pi](#installing-on-the-pi)). The screen is touch only and loads nothing from the internet. Its files are in `src/finjan/api/pi_screen/`, with no build step; it calls only API v1.

Its scripts have their own tests, run with Node 22 or later:

```sh
make screen   # node --check and node --test 'tests/screen/*.test.mjs'
```

`make check` runs them too, and CI runs them in the `Pi touchscreen scripts` job. See [decision 0020](decisions/0020-basic-pi-touchscreen.md).

## Installing on the Pi

One command turns a freshly flashed Raspberry Pi into a running hub that starts on boot (#21). Flash **Raspberry Pi OS Lite (64-bit)**: the desktop's login screen can take the display from the touchscreen. Then, on the Pi:

```sh
sudo apt install -y git
git clone https://github.com/7kim/finjan.git
cd finjan
sudo ./deploy/pi/install.sh
```

The repo is private, so git asks for your GitHub login or a token. The installer:

1. installs the packages the hub needs (Python, BlueZ, and cage and Chromium for the screen),
2. makes the `finjan` user, which runs the hub (home `/var/lib/finjan`, in the `bluetooth` group), and the `finjan-screen` user, which runs the screen and can't read the secrets,
3. copies the hub to `/opt/finjan` and installs it from `uv.lock`, with no dev tools; the code belongs to root,
4. asks for Hakim's xBloom email and password and writes them to `/var/lib/finjan/.config/finjan/secrets.toml` (mode 600). The password isn't shown, and the login stays on the Pi,
5. writes `/etc/finjan/hub.env` for settings with no secrets (`FINJAN_MACHINE`, `FINJAN_PORT`, `FINJAN_HOST`),
6. installs and starts `finjan-hub.service` and `finjan-screen.service`, both on boot.

`sudo ./deploy/pi/install.sh --no-screen` sets up the hub alone. Stage 2 (Tailscale, the daily backup and the restore test) is not in it yet (#6).

**Running it again is safe.** It updates the code and dependencies, keeps the secrets file and `hub.env` as they are, and restarts the hub. To update the hub: `git pull`, then run it again. To change the xBloom login, edit the secrets file as `finjan` (`sudo -u finjan nano /var/lib/finjan/.config/finjan/secrets.toml`), or move it away and run the installer again.

**Checking it:**

```sh
systemctl status finjan-hub finjan-screen
journalctl -u finjan-hub -f
sudo -u finjan env HOME=/var/lib/finjan /opt/finjan/venv/bin/finjan-secrets-check
```

The hub restarts by itself 5 seconds after a crash, with no limit. A bad secrets file stops it with exit code 78 and one line in the journal saying how to fix it; it isn't restarted. Fix the file, then `sudo systemctl restart finjan-hub`.

Until the real machine is wired in, the hub reports no machine. To try the whole flow with the simulated xBloom Studio, put `FINJAN_MACHINE=simulator` in `/etc/finjan/hub.env` and restart the hub.

**Testing the installer without a Pi:** `make installer` runs shellcheck on the scripts, then runs the installer four times in a fresh Debian container with a fake login and checks the result. It needs Docker, and CI runs it in the `Pi installer dry run` job. The units and scripts are in `deploy/pi/`. See [decision 0021](decisions/0021-stage-1-installer.md).
