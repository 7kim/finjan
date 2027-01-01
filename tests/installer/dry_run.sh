#!/bin/bash
# Dry run of the installer (#21, #29) in a Debian container, with no Pi.
#
# Runs inside the container that tests/installer/run_in_container.sh starts,
# with the repo mounted read-only at /src. It runs the installer several times
# with a fake xBloom login and a fake Tailscale key piped in, then checks that
# the hub is installed, the units are written, valid and set to start on boot,
# the secrets file is private and kept, and the touchscreen's user can't read it.
#
# Tailscale is the mock in tests/installer/mock-tailscale, which never reaches
# Tailscale. The checks follow the fake key from the secrets file into
# `tailscale up` and make sure it is never on a command line or in the output.
# The firewall is loaded for real, in the container's own network namespace.
# systemd doesn't run in the container, so nothing is started.
set -euo pipefail

readonly FAKE_EMAIL="hakim@example.invalid"
readonly FAKE_PASSWORD='fake "pass" \ 0001'
readonly FAKE_TAILSCALE_KEY="tskey-auth-fake-fake-0003"
readonly SECRETS=/var/lib/finjan/.config/finjan/secrets.toml
readonly MOCK=/var/lib/mock-tailscale
readonly OUTPUT=/tmp/install-output.log

# Run the installer with the given input and options, keeping what it printed.
install_with() {
    local input="$1"
    shift
    printf '%s' "$input" | /root/finjan/deploy/pi/install.sh "$@" 2>&1 | tee "$OUTPUT"
}

up_calls() {
    grep -c '^up ' "$MOCK/calls" || true
}

check() {
    local what="$1"
    shift
    if "$@"; then
        printf 'ok: %s\n' "$what"
    else
        printf 'FAILED: %s\n' "$what" >&2
        exit 1
    fi
}

# On a Pi, systemd is there. In the container it is installed but not running,
# so `systemctl enable` works offline and `systemd-analyze verify` can run.
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends systemd >/dev/null

# The mock tailscale, and a tailscaled unit for `systemctl enable` to find. On a
# Pi both come from Tailscale's package.
install -m 755 /src/tests/installer/mock-tailscale /usr/local/bin/tailscale
cat >/etc/systemd/system/tailscaled.service <<'UNIT'
[Unit]
Description=Stand-in for tailscaled in the installer's dry run
[Service]
ExecStart=/bin/true
[Install]
WantedBy=multi-user.target
UNIT
rm -rf "$MOCK"
mkdir -p "$MOCK"
printf '%s' "$FAKE_TAILSCALE_KEY" >"$MOCK/forbidden"

# The installer runs from a clone the user owns, like ~/finjan on the Pi.
rm -rf /root/finjan
cp -a /src /root/finjan

echo "--- first run"
install_with "$(printf '%s\n%s\n%s\n' "$FAKE_EMAIL" "$FAKE_PASSWORD" "$FAKE_TAILSCALE_KEY")"

check "hub user exists" id finjan
check "screen user exists" id finjan-screen
check "hub user is in the bluetooth group" bash -c 'id -nG finjan | grep -qw bluetooth'
check "screen user is in the video and input groups" \
    bash -c 'id -nG finjan-screen | grep -qw video && id -nG finjan-screen | grep -qw input'
check "hub command installed" test -x /opt/finjan/venv/bin/finjan-hub
check "hub imports" /opt/finjan/venv/bin/python -c 'import finjan.main'
check "the new phone app's built files installed" \
    bash -c 'test -s "$(/opt/finjan/venv/bin/python -c "from finjan.api.app import PHONE_APP_DIR as d; print(d)")/assets/app.js"'
check "no Node on the Pi" bash -c '! command -v node && ! find /opt/finjan -name node_modules | grep -q .'
check "dev tools left out" bash -c '! test -e /opt/finjan/venv/bin/pytest'
check "code is owned by root" test "$(stat -c %U /opt/finjan/venv/bin/finjan-hub)" = root
check "hub user can't change the code" bash -c '! runuser -u finjan -- test -w /opt/finjan/venv'
check "secrets folder is mode 700" test "$(stat -c %a /var/lib/finjan/.config/finjan)" = 700
check "secrets file is mode 600" test "$(stat -c %a "$SECRETS")" = 600
check "secrets file belongs to finjan" test "$(stat -c %U "$SECRETS")" = finjan
check "secrets file passes the hub's check" \
    runuser -u finjan -- env -i HOME=/var/lib/finjan /opt/finjan/venv/bin/finjan-secrets-check
check "password reads back exactly as typed" \
    runuser -u finjan -- env -i HOME=/var/lib/finjan FAKE_PASSWORD="$FAKE_PASSWORD" \
    /opt/finjan/venv/bin/python -c '
import os
from finjan.core.secrets import load_secrets
assert load_secrets().xbloom["hakim"].password.reveal() == os.environ["FAKE_PASSWORD"]
'
check "screen user can't read the secrets" bash -c "! runuser -u finjan-screen -- cat $SECRETS 2>/dev/null"
check "hub unit installed" test -f /etc/systemd/system/finjan-hub.service
check "screen unit installed" test -f /etc/systemd/system/finjan-screen.service
check "hub starts on boot" test -L /etc/systemd/system/multi-user.target.wants/finjan-hub.service
check "screen starts on boot" test -L /etc/systemd/system/multi-user.target.wants/finjan-screen.service
check "hub unit doesn't restart on a bad secrets file" \
    grep -qx 'RestartPreventExitStatus=78' /etc/systemd/system/finjan-hub.service
check "screen wrapper installed" test -x /opt/finjan/bin/finjan-screen
check "a browser for the screen" bash -c 'command -v chromium || command -v chromium-browser'
check "cage for the screen" test -x /usr/bin/cage
check "settings file written" test -f /etc/finjan/hub.env
check "units pass systemd-analyze verify" \
    systemd-analyze verify /etc/systemd/system/finjan-hub.service \
    /etc/systemd/system/finjan-screen.service /etc/systemd/system/finjan-firewall.service

echo "--- Tailscale, first run"
check "nftables installed" test -x /usr/sbin/nft
check "the Tailscale key is in the secrets file" \
    runuser -u finjan -- env -i HOME=/var/lib/finjan FAKE_KEY="$FAKE_TAILSCALE_KEY" \
    /opt/finjan/venv/bin/python -c '
import os
from finjan.core.secrets import load_secrets
assert load_secrets().tailscale.auth_key.reveal() == os.environ["FAKE_KEY"]
'
check "tailscaled starts on boot" test -L /etc/systemd/system/multi-user.target.wants/tailscaled.service
check "tailscale up ran once" test "$(up_calls)" -eq 1
check "tailscale up read the key from the secrets file" \
    test "$(cat "$MOCK/key.sha256")" = "$(printf '%s' "$FAKE_TAILSCALE_KEY" | sha256sum | cut -d' ' -f1)"
check "the key came through a pipe" grep -q -- '--auth-key=file:/dev/stdin' "$MOCK/calls"
check "the key was never on a command line" test ! -e "$MOCK/leaked"
check "the key isn't in the installer's output" bash -c "! grep -qF -- '$FAKE_TAILSCALE_KEY' $OUTPUT"
check "the Pi is named finjan on the tailnet" grep -q -- '--hostname=finjan' "$MOCK/calls"
check "the Pi keeps its own DNS" grep -q -- '--accept-dns=false' "$MOCK/calls"
check "the Pi is on the tailnet" test "$(cat "$MOCK/state")" = Running
check "the tailnet address is printed" grep -qF 'http://finjan.example-tailnet.ts.net:8000/' "$OUTPUT"
check "hub listens on every address behind the firewall" \
    grep -qx 'Environment=FINJAN_HOST=0.0.0.0' /etc/systemd/system/finjan-hub.service.d/tailnet.conf
check "hub needs the firewall" \
    grep -qx 'Requires=finjan-firewall.service' /etc/systemd/system/finjan-hub.service.d/tailnet.conf
check "the hub's unit with the drop-in passes systemd-analyze verify" \
    systemd-analyze verify /etc/systemd/system/finjan-hub.service /etc/systemd/system/finjan-firewall.service
check "firewall starts on boot" test -L /etc/systemd/system/sysinit.target.wants/finjan-firewall.service
check "firewall is written for port 8000" grep -q 'tcp dport 8000 counter drop' /etc/finjan/firewall.nft
check "firewall loads" nft -f /etc/finjan/firewall.nft
check "firewall loads again, replacing itself" nft -f /etc/finjan/firewall.nft
check "one firewall table" test "$(nft list tables | grep -c 'inet finjan')" -eq 1
check "firewall lets the tailnet in" bash -c 'nft list table inet finjan | grep -q "tailscale0"'
check "firewall drops the rest" bash -c 'nft list table inet finjan | grep -q "tcp dport 8000 counter packets [0-9]* bytes [0-9]* drop"'
check "the firewall's own stop works" nft delete table inet finjan

echo "--- The backup key (#48)"
check "git and ssh-keygen installed" bash -c 'command -v git && command -v ssh-keygen'
check "the backup key is in the secrets file" \
    runuser -u finjan -- env -i HOME=/var/lib/finjan /opt/finjan/venv/bin/python -c '
from finjan.core.secrets import load_secrets
assert load_secrets().backup.deploy_key.reveal().startswith("-----BEGIN OPENSSH")
'
check "the secrets file is still mode 600" test "$(stat -c %a "$SECRETS")" = 600
check "the public key is printed" grep -q '^ssh-ed25519 [A-Za-z0-9+/=]* finjan-pi-backup$' "$OUTPUT"
check "the private key isn't in the output" bash -c "! grep -q 'PRIVATE KEY' $OUTPUT"
backup_public="$(grep '^ssh-ed25519 ' "$OUTPUT")"

# Trace the live installer path without starting services in this container.
cat >/usr/local/bin/systemctl <<'SYSTEMCTL'
#!/bin/bash
set -euo pipefail
case "$*" in
    'start tailscaled.service') exit 0 ;;
esac
case "$1" in
    stop | start | restart | daemon-reload)
        port=none
        if [ -f /etc/finjan/firewall.nft ]; then
            port="$(sed -n 's/^[[:blank:]]*tcp dport \([0-9]*\) counter drop$/\1/p' /etc/finjan/firewall.nft)"
        fi
        printf '%s port=%s\n' "$*" "$port" >>/tmp/systemctl-calls
        ;;
    *) exec /usr/bin/systemctl --root=/ "$@" ;;
esac
SYSTEMCTL
chmod 755 /usr/local/bin/systemctl
mkdir -p /run/systemd/system

echo "--- second run, with nothing typed"
echo "FINJAN_MACHINE=simulator" >>/etc/finjan/hub.env
printf '%s\n%s\r\n' 'FINJAN_PORT=8000' 'FINJAN_PORT = "08123"' >>/etc/finjan/hub.env
before="$(sha256sum "$SECRETS")"
# As on Hakim's Pi: root made ~/.local, so the backup had nowhere to write (#48).
install -d -m 755 -o root -g root /var/lib/finjan/.local
install_with ""
check "the hub can make its backup folder" runuser -u finjan -- mkdir -p /var/lib/finjan/.local/state/finjan
check "second run keeps the secrets file" test "$(sha256sum "$SECRETS")" = "$before"
check "second run keeps the backup key" test "$(grep '^ssh-ed25519 ' "$OUTPUT")" = "$backup_public"
check "second run doesn't use the key again" test "$(up_calls)" -eq 1
check "the Pi is still on the tailnet" grep -q 'already on the tailnet' "$OUTPUT"
check "firewall follows FINJAN_PORT" grep -q 'tcp dport 8123 counter drop' /etc/finjan/firewall.nft
check "hub stops before firewall rules are replaced" \
    test "$(head -n 1 /tmp/systemctl-calls)" = 'stop finjan-hub.service port=8000'
check "firewall restarts with the new port" \
    grep -qx 'restart finjan-firewall.service port=8123' /tmp/systemctl-calls
check "the tailnet address has the new port" grep -qF 'http://finjan.example-tailnet.ts.net:8123/' "$OUTPUT"
check "second run keeps hub.env" grep -qx 'FINJAN_MACHINE=simulator' /etc/finjan/hub.env
check "hub still installed" /opt/finjan/venv/bin/python -c 'import finjan.main'
check "hub still starts on boot" test -L /etc/systemd/system/multi-user.target.wants/finjan-hub.service

echo "--- already open, with Tailscale unavailable"
echo NeedsLogin >"$MOCK/state"
touch "$MOCK/refuse"
printf "%s\n" "FINJAN_PORT='8123'" >>/etc/finjan/hub.env
install_with "" --no-screen
check "the installer kept the already-open hub" grep -q 'keeping the hub open' "$OUTPUT"
check "firewall still guards the configured port" grep -q 'tcp dport 8123 counter drop' /etc/finjan/firewall.nft
check "hub startup is guarded on that port" \
    grep -qx 'ExecStart=/usr/bin/env FINJAN_FIREWALL_PORT=8123 /opt/finjan/venv/bin/finjan-hub' \
    /etc/systemd/system/finjan-hub.service.d/tailnet.conf

echo "--- fail closed if the port changes with Tailscale unavailable"
: >/tmp/systemctl-calls
printf '%s\n' 'FINJAN_PORT=8124' >>/etc/finjan/hub.env
status=0
install_with "" --no-screen || status=$?
check "installer rejects the changed port" test "$status" -ne 0
check "installer explains the disagreement" grep -q 'installed firewall does not guard port 8124' "$OUTPUT"
check "the old rule remains in place" grep -q 'tcp dport 8123 counter drop' /etc/finjan/firewall.nft
check "the incompatible hub stops and its boot guard rejects all ports" \
    test "$(cat /tmp/systemctl-calls)" = "$(printf '%s\n' 'stop finjan-hub.service port=8123' 'daemon-reload port=8123')"
check "the installer leaves a boot guard on the rejected configuration" \
    grep -qx 'ExecStart=/usr/bin/env FINJAN_FIREWALL_PORT=0 /opt/finjan/venv/bin/finjan-hub' \
    /etc/systemd/system/finjan-hub.service.d/tailnet.conf

echo "--- reject an invalid port instead of opening on the default"
printf '%s\n' 'FINJAN_PORT="65536"' >>/etc/finjan/hub.env
status=0
install_with "" --no-screen || status=$?
check "installer rejects the invalid port" test "$status" -ne 0
check "installer explains the port requirement" grep -q 'FINJAN_PORT must be a port from 1 to 65535' "$OUTPUT"
check "the old rule remains in place" grep -q 'tcp dport 8123 counter drop' /etc/finjan/firewall.nft

printf '%s\n' 'FINJAN_PORT="8123"' >>/etc/finjan/hub.env
rm -f "$MOCK/refuse"
echo Running >"$MOCK/state"

echo "--- third run, without the screen"
install_with "" --no-screen
check "screen no longer starts on boot" \
    bash -c '! test -e /etc/systemd/system/multi-user.target.wants/finjan-screen.service'
check "hub still starts on boot" test -L /etc/systemd/system/multi-user.target.wants/finjan-hub.service

echo "--- without Tailscale"
install_with "" --no-screen --no-tailscale
check "hub is back on this Pi only" test ! -e /etc/systemd/system/finjan-hub.service.d/tailnet.conf
check "firewall no longer starts on boot" test ! -e /etc/systemd/system/sysinit.target.wants/finjan-firewall.service
check "firewall unit taken away" test ! -e /etc/systemd/system/finjan-firewall.service
check "firewall rules taken away" test ! -e /etc/finjan/firewall.nft
check "hub still starts on boot" test -L /etc/systemd/system/multi-user.target.wants/finjan-hub.service
check "it says Tailscale is still installed" grep -q 'Tailscale is still installed' "$OUTPUT"

echo "--- logged out, with a spent key"
echo NeedsLogin >"$MOCK/state"
touch "$MOCK/refuse"
status=0
install_with "" --no-screen || status=$?
check "installer still finishes" test "$status" -eq 0
check "it tried the key from the secrets file" test "$(up_calls)" -eq 4
check "it says the Pi isn't on the tailnet" grep -q "isn't on the tailnet" "$OUTPUT"
check "hub stays on this Pi only" test ! -e /etc/systemd/system/finjan-hub.service.d/tailnet.conf
check "the spent key isn't in the output" bash -c "! grep -qF -- '$FAKE_TAILSCALE_KEY' $OUTPUT"

echo "--- back on the tailnet"
rm -f "$MOCK/refuse"
install_with "" --no-screen
check "it used the key again" test "$(up_calls)" -eq 5
check "hub open to the tailnet again" test -f /etc/systemd/system/finjan-hub.service.d/tailnet.conf
check "firewall starts on boot again" test -L /etc/systemd/system/sysinit.target.wants/finjan-firewall.service
check "the key was never on a command line" test ! -e "$MOCK/leaked"

echo "--- a bad secrets file is reported and left alone"
: >/tmp/systemctl-calls
chmod 644 "$SECRETS"
status=0
install_with "" --no-screen || status=$?
check "installer still finishes" test "$status" -eq 0
check "bad secrets file left as it was" test "$(stat -c %a "$SECRETS")" = 644
check "the firewall still guards the hub" test -f /etc/systemd/system/finjan-hub.service.d/tailnet.conf
check "an invalid secrets file still stops the old hub before firewall changes" \
    test "$(head -n 1 /tmp/systemctl-calls)" = 'stop finjan-hub.service port=8123'
check "an invalid secrets file keeps the old hub stopped" \
    bash -c '! grep -Eq "^(start|restart).*finjan-hub\.service" /tmp/systemctl-calls'

echo "--- without Tailscale, with a bad secrets file"
: >/tmp/systemctl-calls
install_with "" --no-screen --no-tailscale
check "hub stops before its firewall is removed" \
    test "$(head -n 1 /tmp/systemctl-calls)" = 'stop finjan-hub.service port=8123'
check "an invalid secrets file keeps the hub stopped after removing the firewall" \
    bash -c '! grep -Eq "^(start|restart).*finjan-hub\.service" /tmp/systemctl-calls'
check "the old firewall is removed" test ! -e /etc/finjan/firewall.nft

echo "All installer checks passed."
