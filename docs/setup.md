# Setup

How to get a working copy of the Finjan hub on a development machine (Fedora or any Linux, macOS, or Windows with WSL). Installing on the Pi is in [Installing on the Pi](#installing-on-the-pi).

## What you need

- [uv](https://docs.astral.sh/uv/) 0.11 or later. uv installs the right Python for you if the machine doesn't have 3.12 or later.
- `make`
- Go, or nothing: pre-commit builds the gitleaks secret scan with Go and downloads Go itself if it isn't installed.
- git
- Node 22.12 or later, for the screens' tests and to build the new phone app. The Pi needs none.

## First time

```sh
git clone git@github.com:7kim/finjan.git
cd finjan
make install
```

`make install` runs `uv sync --locked` (creates `.venv` from `uv.lock`), `pre-commit install` (adds the secret scan to every commit), and in `web/`, `npm ci` and the download of a test browser.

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
| New phone app | `make web-check` | its API types, strict types, lint, component tests, and that its built files match the source (#255) |
| Browser | `make browser` | signs in and opens every tab on a hub with a simulated machine, in Chromium. CI also runs it in WebKit, the iPhone's browser (#255) |

CI runs the same steps on every push, on Python 3.12 and 3.13, plus a gitleaks scan of the whole history. A red run means don't merge. This is a convention, because the free plan has no branch protection.

## The secret scan

gitleaks runs before every commit and in CI. If it stops a commit, take the secret out; don't bypass the hook. Secrets live only on the Pi, outside the code folder (NFR-10, #13).

## The secrets file

xBloom passwords, AI keys, the Tailscale auth key and the backup key live in one file, by default `~/.config/finjan/secrets.toml` (or `$XDG_CONFIG_HOME/finjan/secrets.toml`). Set `FINJAN_SECRETS_PATH` to use another file. [secrets.example.toml](secrets.example.toml) shows the layout. To make one:

```sh
install -d -m 700 ~/.config/finjan
install -m 600 docs/secrets.example.toml ~/.config/finjan/secrets.toml
# put the real values in, then:
uv run finjan-secrets-check
```

With the owner signed in to the Finjan web app, **Setup** edits either household profile's display
name and xBloom login. Save a login to sync that profile's recipes immediately. Setup shows that
the login was saved, the last successful sync and any error from the latest attempt separately.
A name saved here takes precedence over `FINJAN_BROTHER_NAME` after restart.

On a Pi installed with `--no-tailscale`, open the web app on the Pi itself at
`http://127.0.0.1:8000/app/`. Use the local **Phones** page at `http://127.0.0.1:8000/phones` to
make a sign-in code for the owner, then enter it in the web app and open **Setup**. On a phone,
use the usual Finjan tailnet address. Changing a login in Setup preserves the other secrets and
rewrites the file in standard TOML layout.

**The AI key** is in Setup too, once for the whole hub: a Google Gemini key (the default, made at
aistudio.google.com) or a Claude API key (made at platform.claude.com). Finjan asks the AI one short
question with the key and saves it only if it answers. On Gemini's free tier Google can use what is
sent to improve its products; a key from a project with billing on avoids that. A Claude
subscription can't be used. See [decision 0054](decisions/0054-bring-your-own-ai.md).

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

`uv run finjan-hub` starts the hub: it loads the secrets file, brings the database up to date, starts the recipe sync and serves the API on `http://127.0.0.1:8000/api/v1` (`FINJAN_HOST` and `FINJAN_PORT` change it). Try `curl http://127.0.0.1:8000/api/v1/health`. Set `FINJAN_MACHINE=simulator` to run it on the simulated xBloom Studio, or `xbloom` for [the real one](#connecting-the-real-xbloom-studio); unset, it reports no machine.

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

This repo is public, so copy only code whose license allows that, and add the project's copyright and license text to [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) in the same pull request. See [decision 0005](decisions/0005-reused-code-notes.md).

## The Pi touchscreen

`uv run finjan-hub` also serves the basic touchscreen (#20) at `http://127.0.0.1:8000/`, which opens `/screen/`. To try it with no machine:

```sh
FINJAN_MACHINE=simulator uv run finjan-hub
```

Then open `http://127.0.0.1:8000/` in a browser. On the Pi, a browser in kiosk mode opens the same address on the 5-inch Touch Display 2 (the installer sets that up, see [Installing on the Pi](#installing-on-the-pi)). The screen is touch only and loads nothing from the internet. Its files are in `src/finjan/api/pi_screen/`, with no build step; it calls only API v1.

**The startup animation (#225).** It plays once each time the browser starts, for five seconds at most; a tap skips it. To see it again, close the browser and open it. See [decision 0071](decisions/0071-startup-animation.md).

**The screensaver (#217).** After 2 minutes with no touch the Pi shows Celestial Orbit with the clock. The first touch only wakes the screen, with First Roast, and connects to the machine; a second tap skips the animation. See decisions [0063](decisions/0063-screensaver-and-kept-link.md) and [0072](decisions/0072-orbit-screensaver.md).

**Brewing from the Pi (#32).** The screen opens on **Who's brewing?**. Tap your name, so the brew counts for you, then your usual on top of your recipes, then **It's ready** (or tick beans, filter, water and cup and tap **Brew**). That's three taps for the usual. To pick your usual, tap one of your recipes and **Make this my usual**. After a finished brew, **Done** goes back to the names, and so does 90 seconds with no tap. See [decision 0032](decisions/0032-pi-brew-flow.md).

**Beans (#51).** On the iPhone, open **Beans** on the home screen and tap **Add a bag**: the name and weight are needed, and the origin, roast date and price if you have them. The first bag is the one each brew takes its dose from; tap **Use this bag** on another to switch. The Pi's idle screen shows the grams left in that bag, and says **running low** below the level you set on the iPhone (50 g to start). See [decision 0043](decisions/0043-bean-bags.md).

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

The installer:

1. installs the packages the hub needs (Python, BlueZ, and cage and Chromium for the screen),
2. makes the `finjan` user, which runs the hub (home `/var/lib/finjan`, in the `bluetooth` group), and the `finjan-screen` user, which runs the screen and can't read the secrets,
3. copies the hub to `/opt/finjan` and installs it from `uv.lock`, with no dev tools; the code belongs to root,
4. asks for Hakim's xBloom email and password and writes them to `/var/lib/finjan/.config/finjan/secrets.toml` (mode 600). The password isn't shown, and the login stays on the Pi,
5. writes `/etc/finjan/hub.env` for settings with no secrets (`FINJAN_MACHINE`, `FINJAN_BLUETOOTH_NAME`, `FINJAN_PORT`),
6. installs Tailscale, asks for a Tailscale auth key (not shown, Enter skips it), keeps it in the same secrets file, and adds the Pi to the tailnet as `finjan` (see [Tailscale](#tailscale-the-tailnet-and-the-iphones)),
7. once the Pi is on the tailnet, opens the hub to the home network and the tailnet only, behind its own firewall (`finjan-firewall.service`),
8. installs and starts `finjan-hub.service` and `finjan-screen.service`, both on boot.

`sudo ./deploy/pi/install.sh --no-screen` sets up the hub alone. `--no-tailscale` leaves Tailscale out and keeps the hub on the Pi only. The installer makes the daily backup's key (#48); the weekly restore test needs nothing more from it, because the hub runs it (#49).

**Running it again is safe.** It updates the code and dependencies, keeps the secrets file and `hub.env` as they are, keeps the Pi on the tailnet without using the key again, and restarts the hub. To update the hub: `git pull`, then run it again. To change the xBloom login, edit the secrets file as `finjan` (`sudo -u finjan nano /var/lib/finjan/.config/finjan/secrets.toml`), or move it away and run the installer again.

**Changing the port:** Set `FINJAN_PORT` to a decimal port from 1 to 65535 in
`/etc/finjan/hub.env`. Single and double quotes are accepted. On a tailnet installation,
rerun the installer before restarting the hub so it can update the firewall. If the
firewall still guards the old port, the hub refuses to start on the new one.

**Checking it:**

```sh
systemctl status finjan-hub finjan-screen
journalctl -u finjan-hub -f
sudo -u finjan env HOME=/var/lib/finjan /opt/finjan/venv/bin/finjan-secrets-check
```

The hub restarts by itself 5 seconds after a crash, with no limit. A bad secrets file stops it with exit code 78 and one line in the journal saying how to fix it; it isn't restarted. Fix the file, then `sudo systemctl restart finjan-hub`.

Until you set a machine, the hub reports none. To try the whole flow with the simulated xBloom Studio, put `FINJAN_MACHINE=simulator` in `/etc/finjan/hub.env` and restart the hub. For the real one, see [Connecting the real xBloom Studio](#connecting-the-real-xbloom-studio).

**Testing the installer without a Pi:** `make installer` runs shellcheck on the scripts, then runs the installer several times in a fresh Debian container with a fake login, a fake Tailscale key and a mock `tailscale` that never reaches Tailscale, and checks the result, the firewall included. It needs Docker, and CI runs it in the `Pi installer dry run` job. The units and scripts are in `deploy/pi/`. See [decision 0021](decisions/0021-stage-1-installer.md) and [decision 0023](decisions/0023-installer-tailscale.md).

### Connecting the real xBloom Studio

The hub finds the machine by its Bluetooth name (#162). The steps below haven't been tried on the real machine yet.

1. Turn the xBloom Studio on, near the Pi. Close the xBloom app on every phone: the machine takes one Bluetooth connection at a time, and it usually can't be found while a phone holds it.
2. On the Pi, find its name. It looks like `XBLOOM ABC123`:

   ```sh
   bluetoothctl --timeout 20 scan on | grep -i xbloom
   ```

   If nothing shows, check that Bluetooth is on with `bluetoothctl show` (it should say `Powered: yes`; `bluetoothctl power on` turns it on), then scan again. If the machine shows under another name, leave out the `grep` to see every device.
3. Put both lines in `/etc/finjan/hub.env` (`sudo nano /etc/finjan/hub.env`), with the name exactly as it showed, on a line of its own with no comment after it. Take out any other `FINJAN_MACHINE` line:

   ```sh
   FINJAN_MACHINE=xbloom
   FINJAN_BLUETOOTH_NAME=XBLOOM ABC123
   ```

4. Restart the hub: `sudo systemctl restart finjan-hub`. With no name, it stops with exit code 78 and one line in the journal saying so.

The hub connects on the first touch of the Pi, or when a brew needs the machine, and lets go 15 minutes after the last brew or touch (#217). The xBloom app can't connect until then: tap **Disconnect** on the Pi to free the machine at once. `connected` in `curl http://127.0.0.1:8000/api/v1/machine` says whether the hub holds it now, and the firmware shows after the first connect.

**The first brews: stand by the machine.** Start with a recipe that only pours water (grind 0), with a cup in place. Check that it loads, starts, shows live on the Pi and stops from the Pi, and that the machine status then shows the firmware. Only then brew with beans. If something goes wrong, stop the brew at the machine and read `journalctl -u finjan-hub`. To go back, set `FINJAN_MACHINE=simulator` or take both lines out, and restart the hub.

### Tailscale: the tailnet and the iPhones

The iPhones and computers reach the hub through Tailscale, on Hakim's tailnet (NFR-08, #29). Phones and the touchscreen at home reach it on the home network too, so it works when the internet is down. Nothing else reaches it: the firewall drops every other address. Everything here fits Tailscale's free Personal plan (NFR-20): it uses no tags, access rule changes, Funnel, Serve or subnet routes.

**Before the installer, once (Hakim):**

1. Sign in to the [Tailscale admin console](https://login.tailscale.com/admin) with your account.
2. Open **Settings > Keys** and choose **Generate auth key**. Leave **Reusable** off, so the key works once; a short expiry, like 1 day, is fine. Leave **Ephemeral** off, or the Pi drops off the tailnet when it goes offline. Copy the key. It starts with `tskey-`.
3. Run the installer on the Pi and paste the key when it asks. It isn't shown and stays only in the Pi's secrets file. Don't paste it anywhere else.
4. Back in the admin console, open **Machines**, find `finjan`, and choose **Disable key expiry**, so the Pi stays on the tailnet (by default it would have to log in again after 180 days).

The installer ends by printing the hub's tailnet address, like `http://finjan.<your-tailnet>.ts.net:8000/`. **Machines** in the admin console shows the same name.

To add the key later, run the installer again: it asks while the Pi isn't on the tailnet. If the key was spent or expired, make a new one and replace `auth_key` in the `[tailscale]` table of the secrets file (`sudo -u finjan nano /var/lib/finjan/.config/finjan/secrets.toml`), then run the installer again.

**On each iPhone:**

1. Install **Tailscale** from the App Store.
2. Sign in. Hakim signs in with his own account. For his brother, Hakim either invites him in the admin console (**Users > Invite users**) or shares only the Pi with him (**Machines > finjan > Share**); then the brother signs in with his own account and accepts. Sharing shows him only the Pi.
3. Allow the VPN configuration when iOS asks, and leave Tailscale connected.
4. Open the tailnet address in Safari.

### The iPhone web app

Finjan on the iPhone is a web app (#30, decision 0026). It works over Tailscale only, so set up Tailscale on the phone first (above).

**Once on each iPhone:**

1. With Tailscale on, open `http://finjan.<your-tailnet>.ts.net:8000/app/` in Safari.
2. Tap **Share**, then **Add to Home Screen**, then **Add**. Leave **Open as Web App** on if iOS shows it.
3. Open **Finjan** from the Home Screen. It opens full screen and asks for a code.
4. On the Pi's touchscreen, tap **Phones**, then **Sign in Hakim's phone** (or the brother's). Type the 6-digit code on the phone. It works once, for 10 minutes.
5. The app says "Hello, Hakim". From now on it opens on your own profile, with no picker.

Sign in from the app on the Home Screen, not from Safari: iOS keeps the Home Screen app's sign-in apart from Safari's.

**Signing out or replacing a phone:** on the phone, **Sign out of this phone**. For a lost, sold or replaced phone, tap **Phones** on the Pi and **Sign out** next to it, then sign the new phone in with a new code. A signed-out phone asks for a new code next time.

**Checking it** (the test in #30): on both iPhones, add to Home Screen, open, and see the right name. With Tailscale off, the app says to turn it on.

On a computer, `uv run finjan-hub` with `FINJAN_MACHINE=simulator` serves the app at `http://127.0.0.1:8000/app/`; open the Phones page at `http://127.0.0.1:8000/phones` to make a code.

### The new phone app, being built

The app that will replace it is at `/next/` (#255, [decision 0086](decisions/0086-new-phone-app.md)). A phone signed in to one is signed in to both, in the same browser; an icon on the Home Screen has its own sign-in. Its tabs are empty until their tickets, so keep using `/app/`.

Its source is in `web/`, in TypeScript and React. The built files in `src/finjan/api/phone_app/` are committed, because the Pi has no Node:

```sh
make web        # build it, after a change in web/ or to the API; commit the result
make web-check  # types, lint, tests, and that the committed build is up to date
```

To work on it, start a hub with made-up data and then Vite, which shows each change as you save:

```sh
uv run python -m tests.phone_hub 8000
npm run dev --prefix web    # in a second terminal; open http://localhost:5173/next/
```

The Phones page at `http://127.0.0.1:8000/phones` makes the sign-in code. To add a shadcn/ui part, run `npx shadcn@latest add <part>` in `web/`, then give it the sizes in `button.tsx` and remove what isn't used. If two branches both changed the built files, merge the source and run `make web`.

### Brewing your usual from the iPhone

The app's home shows your usual with a **Brew** button (#34, decision 0030). The brew counts for the phone's own profile: the hub takes it from the phone's sign-in, never from a picker.

1. Tap **Brew**. The ready check comes first: tick **Beans**, **Filter**, **Water** and **Cup** once each is in place, then tap **Brew**. Or tap **Skip the check this once** when you know it is ready.
2. If the machine is busy, the app says your brew's place in the queue. Keep the app open: when its turn comes, it asks the ready check again, since the cup and filter of the brew before it may still be in.
3. The app says when the machine has started, and when your coffee is ready.

**When the tank reads low** (#39, decision 0039): a low tank has about 270 ml left. If your recipe needs more, the Pi and the app say **Not enough water?** with the water it needs, before anything reaches the machine. Fill the tank and brew again, or tap **Brew anyway**: the machine may run out part way and end the brew.

**Picking your usual:** on the Pi, tap your name, then one of your recipes, then **Make this my usual** (#32). From a terminal on the Pi it also works: list your recipes, then set one by its `id`:

```sh
curl -s http://127.0.0.1:8000/api/v1/profiles/hakim/recipes
curl -s -X PUT http://127.0.0.1:8000/api/v1/profiles/hakim/usual \
  -H 'Finjan-Surface: pi' -H 'Content-Type: application/json' -d '{"recipe_id": "<id>"}'
```

Use `brother` in place of `hakim` for the brother's usual. With no usual, the app says so and shows no **Brew** button.

**Checking it** (the test in #34): on each iPhone, first against the simulator (`FINJAN_MACHINE=simulator` on a computer or the Pi), then the real machine:

- The home shows your usual and **Brew**.
- **Brew** stays off until all four are ticked, and **Skip the check this once** brews anyway.
- With the machine busy (start a brew on the Pi first), the phone's brew waits, then asks the ready check again at its turn.
- On the Pi, the activity log (`http://127.0.0.1:8000/log`) shows the brew under your own profile, from `iphone`, and the brother's phone shows his.

**Checking it** (the test in #29): on mobile data, with Tailscale on, the address opens the web app; with Tailscale off, it doesn't. On the Pi:

```sh
tailscale status
systemctl status finjan-firewall
sudo nft list table inet finjan
```

**Taking it out:** `sudo ./deploy/pi/install.sh --no-tailscale` puts the hub back on the Pi only and removes the firewall. Tailscale stays installed and logged in; `sudo tailscale logout` takes the Pi off the tailnet.

### Claude and Codex on a computer

Claude Code and Codex can read your recipes, beans and brews, and brew or save after you confirm (#79, decision 0080). The computer needs Tailscale, on the same tailnet as the Pi.

1. In the phone app, under **This phone**, tap **Connect Claude**, then **Connect a computer**. It shows one line with a one-time code, which works for 10 minutes.
2. On the computer, type that line in a terminal and press Enter. It needs `bash`, `curl` and Claude Code, so on Windows run it in WSL:

   ```bash
   curl -s http://finjan.<your-tailnet>.ts.net:8000/connect | bash -s 123456
   ```

   For Codex, get the link by hand with a code from the same place, then add it to `~/.codex/config.toml`:

   ```bash
   FINJAN=http://finjan.<your-tailnet>.ts.net:8000
   curl -s -o /dev/null -c - -X POST "$FINJAN/api/v1/phone/sign-in" \
     -H 'Content-Type: application/json' -H 'Finjan-Surface: mcp' -H 'Finjan-AI: codex' \
     -d '{"code":"123456"}' | awk '$6=="finjan_phone"{print $7}'
   ```

   ```toml
   [mcp_servers.finjan]
   url = "http://finjan.<your-tailnet>.ts.net:8000/mcp"
   http_headers = { "Authorization" = "Bearer <the link>", "Finjan-AI" = "codex" }
   ```

3. Start a new Claude Code session and ask "What's my usual coffee?"

The link is a password for that person's Finjan. Keep it on that computer. To end it, tap **Remove** next to the computer in the phone app, or sign it out under **Phones** on the Pi. Claude Code asks before each tool; keep that on for `confirm`.

### The daily backup

Once a day the hub pushes its data to the private repo `7kim/finjan-backup` (FR-50, #48): the database as SQL text, `finjan.sql`, and a `manifest.json`. Never code or secrets: a secret scan runs first, and stops the backup if it finds anything. It only ever adds commits, and never force-pushes. A failed backup shows in red at the top of the log page (`/log`), in `GET /api/v1/backup`, and in `journalctl -u finjan-hub`. See [decision 0027](decisions/0027-daily-backup.md).

**Once (Hakim):**

1. On GitHub, create a new **private** repository named `finjan-backup` under `7kim`. It can be empty.
2. Run the installer on the Pi. It makes the Pi's backup key and ends by printing a line that starts with `ssh-ed25519` and ends with `finjan-pi-backup`. That line is the public half and is safe to copy. The private half stays in the Pi's secrets file. To print the line again: `sudo -u finjan env HOME=/var/lib/finjan /opt/finjan/venv/bin/finjan-backup-key`.
3. In the repo on GitHub, open **Settings > Deploy keys > Add deploy key**. Title it `Finjan Pi`, paste the line, tick **Allow write access**, and choose **Add key**. A deploy key reaches only this repo.
4. Check it on the Pi, with a backup now: `sudo -u finjan env HOME=/var/lib/finjan /opt/finjan/venv/bin/finjan-backup`. It prints the commit it pushed; the repo on GitHub shows it.

**Checking it** (the test in #48): run `finjan-backup` twice and see two commits on GitHub, each with only `finjan.sql` and `manifest.json`. GitHub's SSH host keys are pinned in `src/finjan/core/backup/github_known_hosts`; their fingerprints are in decision 0027, to compare with [GitHub's published list](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints).

### The weekly restore test

Once a week the hub proves the backup can bring Finjan back (NFR-12, #49). It clones `7kim/finjan-backup` into a temporary folder with the Pi's backup key (read only), restores the newest `finjan.sql` into a temporary database, checks it against `manifest.json`, compares the record counts with the live database, then starts a second hub on that copy with the simulated xBloom Studio, on the Pi only, and checks it serves every profile's recipes and the brew history. The second hub gets no secrets, so it can't reach xBloom, and it never points at the backup repo. Everything temporary is removed when the test ends. See [decision 0028](decisions/0028-restore-test.md).

A failed test shows in red at the top of the log page (`/log`), in `GET /api/v1/backup/restore-test` (with the counts it compared, table by table), and in `journalctl -u finjan-hub`. It tries again a day later. It also fails when the newest backup is more than two days old, because then the daily backup isn't keeping up.

**Once (Hakim), after the daily backup works:** run the test by hand on the Pi and check it passes, before stage 2 is called done:

```
sudo -u finjan env HOME=/var/lib/finjan /opt/finjan/venv/bin/finjan-restore-test
```

It prints `Restore test passed`, the backup commit, and each table's rows in the backup and live. From then on the hub runs it every 7 days by itself, counted from the last run, so a restart keeps the week. A Pi that was off when it was due runs it 30 minutes after it starts.

**Checking it** (the test in #49): run it by hand once, then after a week open `/log` (no red warning) or `GET /api/v1/backup/restore-test` and see a `weekly` run with `ok: true`.
