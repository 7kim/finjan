#!/bin/bash
# Finjan stage 1 installer (#21): one command turns a freshly flashed Raspberry
# Pi into a running Finjan hub that starts on boot.
#
#   sudo ./deploy/pi/install.sh              # from a clone of the repo, on the Pi
#
# It installs the packages the hub needs, makes the hub's user and the
# touchscreen's user, copies the hub to /opt/finjan, asks for Hakim's xBloom
# login on the Pi and keeps it in the hub's secrets file (mode 600), and starts
# the hub and the full-screen touchscreen on boot. Running it again is safe: it
# updates the code, keeps the secrets file and hub.env as they are, and
# restarts the hub. See docs/setup.md and docs/decisions/0021-stage-1-installer.md.
#
# Options:
#   --no-screen   set up the hub only, with no touchscreen (and turn the
#                 touchscreen off if an earlier run set it up)
#   --help        show this text
#
# Stage 2 (Tailscale, the daily backup and the weekly restore test) is not
# done here (#6, #29, #48, #49).
set -euo pipefail

readonly HUB_USER=finjan
readonly HUB_HOME=/var/lib/finjan
readonly SCREEN_USER=finjan-screen
readonly SCREEN_HOME=/var/lib/finjan-screen
readonly PREFIX=/opt/finjan
readonly APP_DIR=/opt/finjan/app
readonly VENV_DIR=/opt/finjan/venv
readonly TOOLS_DIR=/opt/finjan/tools
readonly PYTHON_DIR=/opt/finjan/python
readonly BIN_DIR=/opt/finjan/bin
readonly CACHE_DIR=/var/cache/finjan
readonly CONFIG_DIR=/etc/finjan
readonly UNIT_DIR=/etc/systemd/system
# The same uv CI uses, so the install matches what was tested.
readonly UV_VERSION=0.11.32

say() { printf '==> %s\n' "$*"; }
warn() { printf 'Warning: %s\n' "$*" >&2; }
fail() {
    printf 'Finjan install stopped: %s\n' "$*" >&2
    exit 1
}

usage() {
    sed -n '2,/^set -euo/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'
}

with_screen=1
for arg in "$@"; do
    case "$arg" in
        --no-screen) with_screen=0 ;;
        -h | --help)
            usage
            exit 0
            ;;
        *) fail "unknown option $arg. Run with --help to see the options." ;;
    esac
done

[ "$(id -u)" -eq 0 ] || fail "run it as root: sudo $0"
command -v apt-get >/dev/null 2>&1 || fail "this needs Raspberry Pi OS (or another Debian), with apt-get."

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_dir="$(cd "$script_dir/../.." && pwd)"
[ -f "$repo_dir/pyproject.toml" ] && [ -f "$repo_dir/uv.lock" ] ||
    fail "run it from a clone of the Finjan repo: $repo_dir has no pyproject.toml and uv.lock."

systemd_running=0
if [ -d /run/systemd/system ]; then
    systemd_running=1
fi

case "$(uname -m)" in
    aarch64 | armv7l | armv8l) ;;
    *) warn "this is not a Raspberry Pi ($(uname -m)). Going on anyway." ;;
esac

# --- Packages -----------------------------------------------------------------

packages=(python3 python3-venv rsync curl ca-certificates bluez)
if [ "$with_screen" -eq 1 ]; then
    packages+=(cage)
    # Raspberry Pi OS and Debian call it chromium; older Raspberry Pi OS chromium-browser.
    if apt-cache show chromium >/dev/null 2>&1; then
        packages+=(chromium)
    else
        packages+=(chromium-browser)
    fi
fi
say "Installing packages: ${packages[*]}"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends "${packages[@]}"

# --- Users --------------------------------------------------------------------

# Add a user to each group in the list that exists on this system.
add_groups() {
    local user="$1"
    shift
    local group
    for group in "$@"; do
        if getent group "$group" >/dev/null; then
            usermod --append --groups "$group" "$user"
        else
            warn "there is no $group group, so $user is not in it."
        fi
    done
}

make_user() {
    local user="$1" home="$2"
    if id "$user" >/dev/null 2>&1; then
        say "User $user is already there"
    else
        say "Making the $user user"
        useradd --system --user-group --home-dir "$home" --create-home \
            --shell /usr/sbin/nologin "$user"
    fi
    install -d -m 700 -o "$user" -g "$user" "$home"
}

make_user "$HUB_USER" "$HUB_HOME"
# bluetooth: reach the xBloom Studio through BlueZ.
add_groups "$HUB_USER" bluetooth
if [ "$with_screen" -eq 1 ]; then
    make_user "$SCREEN_USER" "$SCREEN_HOME"
    # video and render: draw on the display. input: read the touchscreen.
    add_groups "$SCREEN_USER" video render input
fi

# --- The hub's code -----------------------------------------------------------

say "Copying the hub to $APP_DIR"
install -d -m 755 "$PREFIX" "$APP_DIR" "$BIN_DIR" "$CACHE_DIR"
rsync -a --delete --chown=root:root --chmod=D755,F644 \
    --exclude=.git --exclude=.venv --exclude='__pycache__' \
    --exclude='.*_cache' --exclude=secrets.toml --exclude='*.sqlite3*' \
    "$repo_dir/" "$APP_DIR/"

if [ ! -x "$TOOLS_DIR/bin/uv" ] || [ "$("$TOOLS_DIR/bin/uv" --version | cut -d' ' -f2)" != "$UV_VERSION" ]; then
    say "Installing uv $UV_VERSION"
    python3 -m venv "$TOOLS_DIR"
    "$TOOLS_DIR/bin/python" -m pip install --quiet --disable-pip-version-check "uv==$UV_VERSION"
fi

say "Installing the hub and its locked dependencies in $VENV_DIR"
(
    cd "$APP_DIR"
    UV_PROJECT_ENVIRONMENT="$VENV_DIR" \
        UV_PYTHON_INSTALL_DIR="$PYTHON_DIR" \
        UV_CACHE_DIR="$CACHE_DIR/uv" \
        "$TOOLS_DIR/bin/uv" sync --locked --no-dev --no-editable --compile-bytecode --quiet
)
# The hub's user runs the code but can't change it.
chmod -R go-w,go+rX "$PREFIX"

install -m 755 "$script_dir/finjan-screen" "$BIN_DIR/finjan-screen"

# --- Settings (no secrets) ----------------------------------------------------

install -d -m 755 "$CONFIG_DIR"
if [ -f "$CONFIG_DIR/hub.env" ]; then
    say "Keeping $CONFIG_DIR/hub.env as it is"
else
    say "Writing $CONFIG_DIR/hub.env"
    cat >"$CONFIG_DIR/hub.env" <<'EOF'
# Settings for the Finjan hub (#21). No secrets here: they live in
# /var/lib/finjan/.config/finjan/secrets.toml. Restart after a change:
#   sudo systemctl restart finjan-hub finjan-screen
#
# FINJAN_MACHINE=simulator    # try the hub with the simulated xBloom Studio
# FINJAN_PORT=8000
# FINJAN_HOST=127.0.0.1       # only the Pi reaches the hub until stage 2 (#29)
EOF
    chmod 644 "$CONFIG_DIR/hub.env"
fi

# --- Secrets ------------------------------------------------------------------

say "Checking the secrets file"
secrets_status=0
(
    cd /
    runuser -u "$HUB_USER" -- env -i HOME="$HUB_HOME" LANG=C.UTF-8 PATH=/usr/bin:/bin \
        "$VENV_DIR/bin/finjan-secrets-setup"
) || secrets_status=$?
if [ "$secrets_status" -ne 0 ]; then
    warn "the secrets file isn't ready (code $secrets_status), so the hub won't start yet."
    warn "Run the installer again to type the xBloom login, or fix the file it named."
fi

# --- Start on boot ------------------------------------------------------------

say "Installing the systemd units"
install -m 644 "$script_dir/finjan-hub.service" "$UNIT_DIR/finjan-hub.service"
units=(finjan-hub.service)
if [ "$with_screen" -eq 1 ]; then
    install -m 644 "$script_dir/finjan-screen.service" "$UNIT_DIR/finjan-screen.service"
    units+=(finjan-screen.service)
fi

if ! command -v systemctl >/dev/null 2>&1; then
    warn "there is no systemctl, so nothing was set to start on boot."
else
    if [ "$systemd_running" -eq 1 ]; then
        systemctl daemon-reload
    fi
    systemctl enable "${units[@]}"
    if [ "$with_screen" -eq 0 ] && [ -f "$UNIT_DIR/finjan-screen.service" ]; then
        systemctl disable finjan-screen.service || true
        if [ "$systemd_running" -eq 1 ]; then
            systemctl stop finjan-screen.service || true
        fi
    fi
    if [ "$systemd_running" -eq 1 ]; then
        if [ "$secrets_status" -eq 0 ]; then
            say "Starting the hub"
            systemctl restart "${units[@]}"
        else
            warn "not starting the hub until the secrets file is ready."
        fi
    else
        warn "systemd isn't running here, so nothing was started. It starts on the next boot."
    fi
fi

if [ "$with_screen" -eq 1 ] && command -v systemctl >/dev/null 2>&1 &&
    systemctl is-enabled --quiet display-manager.service 2>/dev/null; then
    warn "a desktop login screen is turned on and may take the display from the touchscreen."
    warn "Raspberry Pi OS Lite is the one to flash for the hub (docs/setup.md)."
fi

say "Done. The hub serves http://127.0.0.1:8000/ on this Pi."
say "Check it with: systemctl status finjan-hub   and   journalctl -u finjan-hub"
