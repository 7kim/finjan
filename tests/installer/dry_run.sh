#!/bin/bash
# Dry run of the stage 1 installer (#21) in a Debian container, with no Pi.
#
# Runs inside the container that tests/installer/run_in_container.sh starts,
# with the repo mounted read-only at /src. It runs the installer twice with a
# fake xBloom login piped in, then checks that the hub is installed, the units
# are written, valid and set to start on boot, the secrets file is private and
# kept on the second run, and the touchscreen's user can't read it.
# systemd doesn't run in the container, so nothing is started.
set -euo pipefail

readonly FAKE_EMAIL="hakim@example.invalid"
readonly FAKE_PASSWORD='fake "pass" \ 0001'
readonly SECRETS=/var/lib/finjan/.config/finjan/secrets.toml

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

# The installer runs from a clone the user owns, like ~/finjan on the Pi.
rm -rf /root/finjan
cp -a /src /root/finjan

echo "--- first run"
printf '%s\n%s\n' "$FAKE_EMAIL" "$FAKE_PASSWORD" | /root/finjan/deploy/pi/install.sh

check "hub user exists" id finjan
check "screen user exists" id finjan-screen
check "hub user is in the bluetooth group" bash -c 'id -nG finjan | grep -qw bluetooth'
check "screen user is in the video and input groups" \
    bash -c 'id -nG finjan-screen | grep -qw video && id -nG finjan-screen | grep -qw input'
check "hub command installed" test -x /opt/finjan/venv/bin/finjan-hub
check "hub imports" /opt/finjan/venv/bin/python -c 'import finjan.main'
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
    systemd-analyze verify /etc/systemd/system/finjan-hub.service /etc/systemd/system/finjan-screen.service

echo "--- second run, with nothing typed"
echo "FINJAN_MACHINE=simulator" >>/etc/finjan/hub.env
before="$(sha256sum "$SECRETS")"
/root/finjan/deploy/pi/install.sh </dev/null
check "second run keeps the secrets file" test "$(sha256sum "$SECRETS")" = "$before"
check "second run keeps hub.env" grep -qx 'FINJAN_MACHINE=simulator' /etc/finjan/hub.env
check "hub still installed" /opt/finjan/venv/bin/python -c 'import finjan.main'
check "hub still starts on boot" test -L /etc/systemd/system/multi-user.target.wants/finjan-hub.service

echo "--- third run, without the screen"
/root/finjan/deploy/pi/install.sh --no-screen </dev/null
check "screen no longer starts on boot" \
    bash -c '! test -e /etc/systemd/system/multi-user.target.wants/finjan-screen.service'
check "hub still starts on boot" test -L /etc/systemd/system/multi-user.target.wants/finjan-hub.service

echo "--- a bad secrets file is reported and left alone"
chmod 644 "$SECRETS"
status=0
/root/finjan/deploy/pi/install.sh --no-screen </dev/null || status=$?
check "installer still finishes" test "$status" -eq 0
check "bad secrets file left as it was" test "$(stat -c %a "$SECRETS")" = 644

echo "All installer checks passed."
