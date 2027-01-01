#!/bin/bash
# Finjan installer (#21, #29): one command turns a freshly flashed Raspberry
# Pi into a running Finjan hub that starts on boot, on Hakim's tailnet.
#
#   sudo ./deploy/pi/install.sh              # from a clone of the repo, on the Pi
#
# It installs the packages the hub needs, makes the hub's user and the
# touchscreen's user, copies the hub to /opt/finjan, asks for Hakim's xBloom
# login on the Pi and keeps it in the hub's secrets file (mode 600), and starts
# the hub and the full-screen touchscreen on boot.
#
# Stage 2 (#29) installs Tailscale and adds the Pi to the tailnet with the auth
# key from the secrets file, which it asks for once if the file has none. Then
# the hub listens on the local network and the tailnet, and a firewall keeps
# everyone else out. With no key the hub stays on the Pi only.
#
# For the daily backup (#48) it makes the Pi's backup key once, keeps it in the
# secrets file, and prints its public half to add to the backup repo on GitHub.
#
# Running it again is safe: it updates the code, keeps the secrets file and
# hub.env as they are, keeps the Pi on the tailnet without using the key again,
# keeps the backup key, and restarts the hub. See docs/setup.md, docs/decisions/0021-stage-1-installer.md
# and docs/decisions/0023-installer-tailscale.md.
#
# Options:
#   --no-screen      set up the hub only, with no touchscreen (and turn the
#                    touchscreen off if an earlier run set it up)
#   --no-tailscale   leave Tailscale out, and put the hub back on the Pi only
#                    if an earlier run opened it to the tailnet
#   --help           show this text
#
# The weekly restore test is not done here (#49).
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
readonly HUB_DROPIN_DIR=/etc/systemd/system/finjan-hub.service.d
# The Pi's name on the tailnet: http://finjan.<tailnet>.ts.net:8000/
readonly TAILNET_HOSTNAME=finjan
readonly TAILSCALE_KEYRING=/usr/share/keyrings/tailscale-archive-keyring.gpg
readonly TAILSCALE_LIST=/etc/apt/sources.list.d/tailscale.list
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
with_tailscale=1
for arg in "$@"; do
    case "$arg" in
        --no-screen) with_screen=0 ;;
        --no-tailscale) with_tailscale=0 ;;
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

read_hub_port() {
    local line setting=8000 port
    local assignment='^[[:blank:]]*FINJAN_PORT[[:blank:]]*='
    local bare='^[[:blank:]]*([0-9]{1,5})[[:blank:]]*$'
    local single_quoted="^[[:blank:]]*'([0-9]{1,5})'[[:blank:]]*$"
    local double_quoted='^[[:blank:]]*"([0-9]{1,5})"[[:blank:]]*$'

    if [ -f "$CONFIG_DIR/hub.env" ]; then
        # Like systemd, use the last assignment. Never source hub.env as shell.
        while IFS= read -r line || [ -n "$line" ]; do
            line="${line%$'\r'}"
            if [[ $line =~ $assignment ]]; then
                setting="${line#*=}"
            fi
        done <"$CONFIG_DIR/hub.env"
    fi

    if [[ $setting =~ $bare || $setting =~ $single_quoted || $setting =~ $double_quoted ]]; then
        port=$((10#${BASH_REMATCH[1]}))
        if ((port >= 1 && port <= 65535)); then
            printf '%s\n' "$port"
            return
        fi
    fi
    fail "FINJAN_PORT must be a port from 1 to 65535 in $CONFIG_DIR/hub.env."
}
hub_port="$(read_hub_port)"

systemd_running=0
if [ -d /run/systemd/system ]; then
    systemd_running=1
fi

case "$(uname -m)" in
    aarch64 | armv7l | armv8l) ;;
    *) warn "this is not a Raspberry Pi ($(uname -m)). Going on anyway." ;;
esac

# --- Packages -----------------------------------------------------------------

# git and openssh-client: the daily backup pushes to the backup repo over SSH (#48).
packages=(python3 python3-venv rsync curl ca-certificates bluez git openssh-client)
if [ "$with_tailscale" -eq 1 ]; then
    # nft: the firewall that keeps all but the local network and the tailnet out.
    packages+=(nftables)
fi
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

# --- Tailscale's package (stage 2) ---------------------------------------------

# Install Tailscale from its own apt repository, as its install script does,
# unless it is there already. Returns 1, with nothing left half done that
# matters, if it can't.
install_tailscale() {
    if command -v tailscale >/dev/null 2>&1; then
        say "Tailscale is already installed"
        return 0
    fi
    local os codename
    # shellcheck source=/dev/null
    os="$(. /etc/os-release && printf '%s' "${ID:-}")"
    # shellcheck source=/dev/null
    codename="$(. /etc/os-release && printf '%s' "${VERSION_CODENAME:-}")"
    case "$os" in
        debian | raspbian) ;;
        *)
            warn "Tailscale's packages are set up here for Raspberry Pi OS and Debian, not $os."
            return 1
            ;;
    esac
    [ -n "$codename" ] || return 1
    say "Installing Tailscale from pkgs.tailscale.com ($os $codename)"
    install -d -m 755 "$(dirname "$TAILSCALE_KEYRING")" || return 1
    curl -fsSL "https://pkgs.tailscale.com/stable/$os/$codename.noarmor.gpg" \
        -o "$TAILSCALE_KEYRING.new" || return 1
    curl -fsSL "https://pkgs.tailscale.com/stable/$os/$codename.tailscale-keyring.list" \
        -o "$TAILSCALE_LIST.new" || return 1
    chmod 644 "$TAILSCALE_KEYRING.new" "$TAILSCALE_LIST.new" || return 1
    mv "$TAILSCALE_KEYRING.new" "$TAILSCALE_KEYRING" || return 1
    mv "$TAILSCALE_LIST.new" "$TAILSCALE_LIST" || return 1
    apt-get update -qq || return 1
    apt-get install -y -qq tailscale || return 1
}

tailscale_ready=0
if [ "$with_tailscale" -eq 1 ]; then
    if install_tailscale; then
        tailscale_ready=1
        if command -v systemctl >/dev/null 2>&1; then
            systemctl enable tailscaled.service >/dev/null 2>&1 || warn "couldn't set tailscaled to start on boot."
            if [ "$systemd_running" -eq 1 ]; then
                systemctl start tailscaled.service || warn "tailscaled didn't start."
            fi
        fi
    else
        rm -f "$TAILSCALE_KEYRING.new" "$TAILSCALE_LIST.new"
        warn "Tailscale isn't installed, so the hub stays on this Pi only. Run the installer again"
        warn "when the Pi is online, or install Tailscale yourself first (docs/setup.md)."
    fi
fi

# Print one field of `tailscale status --json`: state, dns (the Pi's name on the
# tailnet) or ip (its first tailnet address). Prints nothing if it can't tell.
tailscale_field() {
    { tailscale status --json 2>/dev/null || true; } | python3 -c '
import json, sys
try:
    status = json.load(sys.stdin)
except ValueError:
    sys.exit(0)
me = status.get("Self") or {}
field = sys.argv[1]
if field == "state":
    print(status.get("BackendState", ""))
elif field == "dns":
    print((me.get("DNSName") or "").rstrip("."))
elif field == "ip":
    print(next(iter(me.get("TailscaleIPs") or []), ""))
' "$1"
}

tailscale_state=""
if [ "$tailscale_ready" -eq 1 ]; then
    tailscale_state="$(tailscale_field state)"
fi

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
# If root ever made ~/.local (a database copied in by hand), the hub can't add its
# backup's folder there. -h: never follow a link the hub's user could have put there.
if [ -e "$HUB_HOME/.local" ]; then
    chown -h "$HUB_USER:$HUB_USER" "$HUB_HOME/.local"
fi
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
    --exclude=.git --exclude=.venv --exclude='__pycache__' --exclude=node_modules \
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
# The real xBloom Studio, by its Bluetooth name (docs/setup.md says how to find it):
# FINJAN_MACHINE=xbloom
# FINJAN_BLUETOOTH_NAME=XBLOOM ABC123
# Or try the hub with the simulated xBloom Studio:
# FINJAN_MACHINE=simulator
#
# FINJAN_PORT=8000
# FINJAN_HOST is set by the installer: 127.0.0.1 (this Pi only), or 0.0.0.0 once
# the Pi is on the tailnet, behind the firewall in /etc/finjan/firewall.nft (#29).
# After changing FINJAN_PORT, run the installer again so the firewall follows it.
EOF
    chmod 644 "$CONFIG_DIR/hub.env"
fi

# --- Secrets ------------------------------------------------------------------

say "Checking the secrets file"
setup_args=()
if [ "$tailscale_ready" -eq 1 ] && [ "$tailscale_state" != Running ]; then
    # Not on the tailnet yet: ask for an auth key if the file has none.
    setup_args+=(--ask-tailscale-key)
fi
secrets_status=0
(
    cd /
    runuser -u "$HUB_USER" -- env -i HOME="$HUB_HOME" LANG=C.UTF-8 PATH=/usr/bin:/bin \
        "$VENV_DIR/bin/finjan-secrets-setup" "${setup_args[@]}"
) || secrets_status=$?
if [ "$secrets_status" -ne 0 ]; then
    warn "the secrets file isn't ready (code $secrets_status), so the hub won't start yet."
    warn "Run the installer again to type the xBloom login, or fix the file it named."
fi

# --- The backup key (#48) -------------------------------------------------------

# Made once, by the hub's user, and kept in the secrets file. Only its public
# half is printed: Hakim adds it to the backup repo as a deploy key with write
# access, so it reaches that one repo and nothing else.
backup_public_key=""
if [ "$secrets_status" -eq 0 ]; then
    say "Checking the backup key"
    backup_status=0
    backup_public_key="$(
        cd /
        runuser -u "$HUB_USER" -- env -i HOME="$HUB_HOME" LANG=C.UTF-8 PATH=/usr/bin:/bin \
            "$VENV_DIR/bin/finjan-backup-key"
    )" || backup_status=$?
    if [ "$backup_status" -ne 0 ]; then
        backup_public_key=""
        warn "the backup key couldn't be made (code $backup_status), so the daily backup will fail"
        warn "and say so on the log page. Run the installer again."
    fi
fi

# --- Join the tailnet (stage 2) -------------------------------------------------

# Bring Tailscale up as $TAILNET_HOSTNAME. The auth key goes from the secrets
# file, read by the hub's user, through a pipe, so it is never on a command
# line or in a log. --accept-dns=false keeps the Pi's own DNS as it is.
join_tailnet() {
    local key key_status=0
    local up_args=(up --reset --hostname="$TAILNET_HOSTNAME" --accept-dns=false --timeout=60s)
    if [ "$tailscale_state" = Stopped ]; then
        # Logged in before and turned off: no key needed.
        tailscale "${up_args[@]}"
        return
    fi
    key="$(
        cd /
        runuser -u "$HUB_USER" -- env -i HOME="$HUB_HOME" LANG=C.UTF-8 PATH=/usr/bin:/bin \
            "$VENV_DIR/bin/finjan-tailscale-key"
    )" || key_status=$?
    if [ "$key_status" -ne 0 ] || [ -z "$key" ]; then
        key=""
        warn "the secrets file has no Tailscale auth key (code $key_status), so the Pi isn't on the tailnet."
        warn "Make a one-off key at https://login.tailscale.com/admin/settings/keys, then run the"
        warn "installer again and paste it when asked (docs/setup.md)."
        return 1
    fi
    say "Adding this Pi to the tailnet as $TAILNET_HOSTNAME"
    printf '%s' "$key" | tailscale "${up_args[@]}" --auth-key=file:/dev/stdin
    local status=$?
    key=""
    return "$status"
}

on_tailnet=0
if [ "$tailscale_ready" -eq 1 ]; then
    if [ "$tailscale_state" = Running ]; then
        say "This Pi is already on the tailnet, kept as it is"
        on_tailnet=1
    elif [ "$secrets_status" -ne 0 ]; then
        warn "the secrets file isn't ready, so the Pi wasn't added to the tailnet."
    elif join_tailnet && [ "$(tailscale_field state)" = Running ]; then
        on_tailnet=1
    else
        warn "the Pi isn't on the tailnet, so the hub stays on this Pi only. Check the key"
        warn "isn't spent or expired, then run the installer again."
    fi
fi

# --- Who reaches the hub ------------------------------------------------------

hub_open=0
firewall_port="$hub_port"
if [ "$on_tailnet" -eq 1 ]; then
    hub_open=1
elif [ -f "$HUB_DROPIN_DIR/tailnet.conf" ] && [ "$with_tailscale" -eq 1 ]; then
    if ! grep -Eq "^[[:blank:]]*tcp dport $hub_port counter drop[[:blank:]]*$" \
        "$CONFIG_DIR/firewall.nft"; then
        # Preserve the old rules, but block all hub starts until they can be updated.
        firewall_port=0
    else
        warn "keeping the hub open to the local network and the tailnet, as an earlier run set it."
    fi
    hub_open=1
fi

if [ "$systemd_running" -eq 1 ] && [ -f "$UNIT_DIR/finjan-hub.service" ] &&
    { [ "$hub_open" -eq 1 ] || [ -f "$UNIT_DIR/finjan-firewall.service" ]; }; then
    # Keep the old listener stopped while its firewall changes, even if restart is skipped.
    systemctl stop finjan-hub.service
fi

if [ "$on_tailnet" -eq 1 ]; then
    say "Letting the local network and the tailnet reach the hub on port $hub_port"
    sed "s/@PORT@/$hub_port/g" "$script_dir/finjan-firewall.nft" >"$CONFIG_DIR/firewall.nft.new"
    chmod 644 "$CONFIG_DIR/firewall.nft.new"
    mv "$CONFIG_DIR/firewall.nft.new" "$CONFIG_DIR/firewall.nft"
    install -m 644 "$script_dir/finjan-firewall.service" "$UNIT_DIR/finjan-firewall.service"
fi

if [ "$hub_open" -eq 1 ]; then
    install -d -m 755 "$HUB_DROPIN_DIR"
    sed "s/@PORT@/$firewall_port/g" "$script_dir/finjan-hub-tailnet.conf" >"$HUB_DROPIN_DIR/tailnet.conf.new"
    chmod 644 "$HUB_DROPIN_DIR/tailnet.conf.new"
    mv "$HUB_DROPIN_DIR/tailnet.conf.new" "$HUB_DROPIN_DIR/tailnet.conf"
fi

if [ "$firewall_port" -eq 0 ]; then
    if [ "$systemd_running" -eq 1 ]; then
        systemctl daemon-reload
    fi
    fail "the installed firewall does not guard port $hub_port. Reconnect to Tailscale and rerun the installer, or run it with --no-tailscale."
fi

# --- Start on boot ------------------------------------------------------------

say "Installing the systemd units"
install -m 644 "$script_dir/finjan-hub.service" "$UNIT_DIR/finjan-hub.service"
units=(finjan-hub.service)
if [ "$hub_open" -eq 1 ]; then
    units=(finjan-firewall.service "${units[@]}")
else
    # --no-tailscale, or never opened: the hub listens on this Pi only.
    rm -f "$HUB_DROPIN_DIR/tailnet.conf"
    rmdir "$HUB_DROPIN_DIR" 2>/dev/null || true
fi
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
        if [ "$hub_open" -eq 1 ]; then
            # The firewall first, so the hub is never open without it.
            systemctl restart finjan-firewall.service
        fi
        if [ "$secrets_status" -eq 0 ]; then
            say "Starting the hub"
            systemctl restart "${units[@]}"
        else
            warn "not starting the hub until the secrets file is ready."
        fi
    else
        warn "systemd isn't running here, so nothing was started. It starts on the next boot."
    fi
    if [ "$hub_open" -eq 0 ] && [ -f "$UNIT_DIR/finjan-firewall.service" ]; then
        # The hub is back on 127.0.0.1, so the firewall can go.
        systemctl disable finjan-firewall.service || true
        if [ "$systemd_running" -eq 1 ]; then
            systemctl stop finjan-firewall.service || true
        fi
        rm -f "$UNIT_DIR/finjan-firewall.service" "$CONFIG_DIR/firewall.nft"
        if [ "$systemd_running" -eq 1 ]; then
            systemctl daemon-reload
        fi
    fi
fi

if [ "$with_screen" -eq 1 ] && command -v systemctl >/dev/null 2>&1 &&
    systemctl is-enabled --quiet display-manager.service 2>/dev/null; then
    warn "a desktop login screen is turned on and may take the display from the touchscreen."
    warn "Raspberry Pi OS Lite is the one to flash for the hub (docs/setup.md)."
fi

say "Done. The hub serves http://127.0.0.1:$hub_port/ on this Pi."
if [ "$hub_open" -eq 1 ] && [ "$tailscale_ready" -eq 1 ]; then
    tailnet_name="$(tailscale_field dns)"
    tailnet_ip="$(tailscale_field ip)"
    if [ -n "$tailnet_name" ]; then
        say "On the tailnet: http://$tailnet_name:$hub_port/  (or http://$tailnet_ip:$hub_port/)"
    elif [ -n "$tailnet_ip" ]; then
        say "On the tailnet: http://$tailnet_ip:$hub_port/"
    fi
    say "Set up each iPhone as docs/setup.md says, and turn off key expiry for this Pi"
    say "in the Tailscale admin console, so it stays on the tailnet."
fi
if [ "$with_tailscale" -eq 0 ] && command -v tailscale >/dev/null 2>&1; then
    say "Tailscale is still installed. To take the Pi off the tailnet: sudo tailscale logout"
fi
if [ -n "$backup_public_key" ]; then
    say "Daily backup: add this key to github.com/7kim/finjan-backup, under Settings, Deploy"
    say "keys, Add deploy key, with Allow write access ticked (docs/setup.md). It is public:"
    printf '%s\n' "$backup_public_key"
fi
say "Check it with: systemctl status finjan-hub   and   journalctl -u finjan-hub"
