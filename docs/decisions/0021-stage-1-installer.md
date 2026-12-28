# 0021: The stage 1 installer is one script, run from a clone on the Pi

- Status: Accepted; follows the working default for #6 until Hakim confirms the split. To check on a real Pi.
- Date: 27 Dec 2026
- Ticket: #21. Spec: FR-47, NFR-13, NFR-10, Q-10

## Decision

- **One command**, from a clone of the repo on the Pi: `sudo ./deploy/pi/install.sh`. It is plain bash, so a freshly flashed Pi needs only git to get it.
- **Stage 1 only**, following the working default for #6: the hub, its secrets file, starting on boot and after a crash, and the touchscreen full screen on boot (#21 asks for it). Tailscale (#29), the daily backup (#48) and the restore test (#49) wait for stage 2.
- **Where things go:**
  - The code is copied to `/opt/finjan/app` and installed with uv into `/opt/finjan/venv`, from `uv.lock`, with no dev tools and not editable. uv is pinned to the version CI uses and kept in `/opt/finjan/tools`. Everything in `/opt/finjan` belongs to root, so the hub can run its code but not change it.
  - The hub runs as the system user **`finjan`**, home `/var/lib/finjan`, in the `bluetooth` group. Its secrets file is `/var/lib/finjan/.config/finjan/secrets.toml` and its database `/var/lib/finjan/.local/share/finjan/finjan.sqlite3`, the defaults from decisions 0007 and 0004.
  - Settings with no secrets (`FINJAN_MACHINE`, `FINJAN_BLUETOOTH_NAME`, `FINJAN_HOST`, `FINJAN_PORT`) go in `/etc/finjan/hub.env`, written once with everything commented out.
- **The secrets file** is made by a new command, `finjan-secrets-setup`, which the installer runs as `finjan`. It asks for Hakim's xBloom email and password on the Pi (the password isn't shown), writes the file with mode 600 in a folder with mode 700, and checks it with the hub's own loader. It never replaces a file that is there: a good one is kept, and a bad one is reported with exit code 78 and left for a person to fix. The installer then doesn't start the hub.
- **The hub's unit**, `finjan-hub.service`, runs `finjan-hub`, which loads the secrets and turns on log redaction before anything else (decision 0013). It has `Restart=on-failure` with `RestartSec=5`, `StartLimitIntervalSec=0` so it never gives up after a crash, and `RestartPreventExitStatus=78` so a bad secrets file stops it once instead of looping (decision 0007). It can write only in its own home (`ProtectSystem=strict`, `ReadWritePaths=/var/lib/finjan`). It waits for Bluetooth, not the network, because the hub works offline (#22).
- **The touchscreen**, `finjan-screen.service`, runs Chromium in kiosk mode inside **cage**, a Wayland compositor that shows one app full screen, on tty1, in place of the login prompt there. It runs as its own user, **`finjan-screen`** (groups `video`, `render`, `input`), which can't read the secrets file. It waits up to a minute for the hub's health check before it opens `http://127.0.0.1:8000/`. `--no-screen` sets up the hub alone.
- **Running it again is safe:** packages and users are made only if missing, the code and dependencies are brought up to date, the secrets file and `hub.env` are kept as they are, and the hub restarts.
- **Tests without a Pi:** shellcheck on the scripts, pytest on the units and `finjan-secrets-setup`, and a dry run in a fresh `debian:trixie` container (`make installer`, its own CI job). The dry run runs the installer four times with a fake login piped in, and checks the hub installs, the units pass `systemd-analyze verify` and are enabled, the secrets file is private, reads back exactly and is kept, and the screen's user can't read it. systemd doesn't run in the container, so nothing is started there.

## Why

- A script in the repo is versioned and reviewed with the hub it installs. Running it from a clone avoids hosting anything, since the repo is private.
- A system user with its home in `/var/lib` keeps the hub away from the desktop user and lets the existing default paths work unchanged.
- Root-owned code in `/opt` means a bug in the hub can't rewrite the hub.
- Asking for the login in the installer, on the Pi, keeps it out of the repo, the shell history and any chat (NFR-10). Refusing to overwrite means a second run can't lose it.
- cage with Chromium is the smallest way to get one page full screen on boot on Raspberry Pi OS Lite, without a desktop. A separate user keeps the browser away from the secrets.
- A container run catches packaging, permission and idempotency mistakes in CI. It can't catch what only the Pi shows: the display, touch, Bluetooth and boot timing.

## What follows

- **To check on a real Pi** (Hakim): flash Raspberry Pi OS Lite (64-bit), run the installer, then kill the hub process and watch it restart, reboot, and check the screen opens full screen and responds to touch. If the Touch Display 2 shows sideways, the screen needs a rotation setting; that isn't set yet.
- On Raspberry Pi OS with the desktop, the desktop's login screen can take the display. The installer warns about it and changes nothing; the docs say to flash Lite.
- The hub reports no machine until `FINJAN_MACHINE` is set in `hub.env`: `xbloom` with `FINJAN_BLUETOOTH_NAME` for the real one (#162, decision 0013). `FINJAN_MACHINE=simulator` in `hub.env` tries the whole flow with no machine.
- The container dry run uses amd64. An arm64 run waits for a runner that the private repo's plan offers.
- If Hakim changes the split in #6, this record gets a new one that replaces it.
