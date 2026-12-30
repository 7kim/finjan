"""The installer's files (#21, and the Tailscale stage, #29).

These read the systemd units and the scripts in ``deploy/pi``. The full dry
run in a Debian container is ``make installer`` (tests/installer/dry_run.sh),
which CI runs in its own job.
"""

import configparser
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DEPLOY = ROOT / "deploy" / "pi"
SCRIPTS = [
    DEPLOY / "install.sh",
    DEPLOY / "finjan-screen",
    ROOT / "tests" / "installer" / "dry_run.sh",
    ROOT / "tests" / "installer" / "run_in_container.sh",
    ROOT / "tests" / "installer" / "mock-tailscale",
]


def read_unit(name: str) -> dict[str, dict[str, list[str]]]:
    """Read a unit file into section -> key -> every value given (keys can repeat)."""
    unit: dict[str, dict[str, list[str]]] = {}
    section = ""
    for raw in (DEPLOY / name).read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("["):
            section = line.strip("[]")
            unit.setdefault(section, {})
            continue
        key, _, value = line.partition("=")
        unit[section].setdefault(key, []).append(value)
    return unit


def test_unit_parser_matches_configparser() -> None:
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    parser.optionxform = str  # type: ignore[assignment,method-assign]
    parser.read(DEPLOY / "finjan-hub.service", encoding="utf-8")
    assert set(parser.sections()) == set(read_unit("finjan-hub.service"))


def test_hub_starts_on_boot_and_restarts_after_a_crash() -> None:
    unit = read_unit("finjan-hub.service")
    service = unit["Service"]
    assert service["ExecStart"] == ["/opt/finjan/venv/bin/finjan-hub"]
    assert service["Restart"] == ["on-failure"]
    assert service["User"] == ["finjan"]
    assert unit["Install"]["WantedBy"] == ["multi-user.target"]
    assert unit["Unit"]["StartLimitIntervalSec"] == ["0"]


def test_hub_does_not_restart_on_a_bad_secrets_file() -> None:
    from finjan.core.secrets import EXIT_CONFIG

    service = read_unit("finjan-hub.service")["Service"]
    assert service["RestartPreventExitStatus"] == [str(EXIT_CONFIG)]


def test_hub_writes_only_in_its_home() -> None:
    service = read_unit("finjan-hub.service")["Service"]
    assert service["ProtectSystem"] == ["strict"]
    assert service["ReadWritePaths"] == ["/var/lib/finjan"]
    assert service["Environment"][0] == "HOME=/var/lib/finjan"
    assert service["NoNewPrivileges"] == ["yes"]


def test_screen_runs_full_screen_as_its_own_user() -> None:
    unit = read_unit("finjan-screen.service")
    service = unit["Service"]
    assert service["User"] == ["finjan-screen"]
    assert service["ExecStart"] == ["/usr/bin/cage -s -- /opt/finjan/bin/finjan-screen"]
    assert service["Restart"] == ["always"]
    assert service["TTYPath"] == ["/dev/tty1"]
    assert "finjan-hub.service" in unit["Unit"]["Wants"]
    assert unit["Install"]["WantedBy"] == ["multi-user.target"]


def test_screen_opens_the_hub_in_kiosk_mode() -> None:
    text = (DEPLOY / "finjan-screen").read_text(encoding="utf-8")
    assert "--kiosk" in text
    assert 'url="http://127.0.0.1:${port}/"' in text
    assert "/api/v1/health" in text


def test_installer_uses_the_ci_uv_version() -> None:
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    installer = (DEPLOY / "install.sh").read_text(encoding="utf-8")
    pin = next(line for line in installer.splitlines() if line.startswith("readonly UV_VERSION="))
    version = pin.partition("=")[2]
    assert f'"uv=={version}"' in ci


def test_installer_installs_without_dev_tools_and_from_the_lock() -> None:
    installer = (DEPLOY / "install.sh").read_text(encoding="utf-8")
    assert "sync --locked --no-dev --no-editable" in installer
    assert "finjan-secrets-setup" in installer


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda path: path.name)
def test_scripts_are_executable(script: Path) -> None:
    assert script.stat().st_mode & stat.S_IXUSR


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda path: path.name)
def test_scripts_pass_shellcheck(script: Path) -> None:
    shellcheck = shutil.which("shellcheck")
    if shellcheck is None:
        pytest.skip("shellcheck is not installed (the Pi installer CI job runs it too)")
    result = subprocess.run([shellcheck, str(script)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout


def test_installer_help_runs_without_root() -> None:
    result = subprocess.run(
        ["/bin/bash", str(DEPLOY / "install.sh"), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert "sudo ./deploy/pi/install.sh" in result.stdout
    assert "set -euo" not in result.stdout


def test_installer_refuses_an_unknown_option() -> None:
    result = subprocess.run(
        ["/bin/bash", str(DEPLOY / "install.sh"), "--bogus"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "unknown option --bogus" in result.stderr


# --- Stage 2: Tailscale (#29) ---------------------------------------------------


def test_installer_has_a_no_tailscale_option() -> None:
    result = subprocess.run(
        ["/bin/bash", str(DEPLOY / "install.sh"), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert "--no-tailscale" in result.stdout


def test_the_auth_key_never_goes_on_a_command_line() -> None:
    installer = (DEPLOY / "install.sh").read_text(encoding="utf-8")
    assert "finjan-tailscale-key" in installer
    assert "--auth-key=file:/dev/stdin" in installer
    # The only --auth-key is the one that reads a file.
    assert installer.count("--auth-key") == 1
    assert "--ask-tailscale-key" in installer


def test_the_pi_joins_with_its_own_name_and_keeps_its_dns() -> None:
    installer = (DEPLOY / "install.sh").read_text(encoding="utf-8")
    assert "readonly TAILNET_HOSTNAME=finjan" in installer
    assert "--accept-dns=false" in installer


def test_hub_opens_only_with_the_firewall() -> None:
    unit = read_unit("finjan-hub-tailnet.conf")
    assert unit["Unit"]["Requires"] == ["finjan-firewall.service"]
    assert unit["Unit"]["After"] == ["finjan-firewall.service"]
    assert unit["Service"]["Environment"] == ["FINJAN_HOST=0.0.0.0"]
    assert unit["Service"]["ExecStart"] == [
        "",
        "/usr/bin/env FINJAN_FIREWALL_PORT=@PORT@ /opt/finjan/venv/bin/finjan-hub",
    ]


def test_firewall_loads_before_the_network_and_the_hub() -> None:
    unit = read_unit("finjan-firewall.service")
    assert unit["Unit"]["DefaultDependencies"] == ["no"]
    before = unit["Unit"]["Before"][0].split()
    assert "network-pre.target" in before
    assert "finjan-hub.service" in before
    service = unit["Service"]
    assert service["Type"] == ["oneshot"]
    assert service["RemainAfterExit"] == ["yes"]
    assert service["ExecStart"] == ["/usr/sbin/nft -f /etc/finjan/firewall.nft"]
    assert service["ExecStop"] == ["/usr/sbin/nft delete table inet finjan"]
    assert unit["Install"]["WantedBy"] == ["sysinit.target"]


def firewall_rules() -> list[str]:
    text = (DEPLOY / "finjan-firewall.nft").read_text(encoding="utf-8")
    return [line.strip() for line in text.splitlines() if line.strip().startswith("tcp dport")]


def test_firewall_lets_in_only_the_pi_the_tailnet_and_the_home_network() -> None:
    assert firewall_rules() == [
        'tcp dport @PORT@ iifname { "lo", "tailscale0" } accept',
        "tcp dport @PORT@ ip saddr @local_network_v4 accept",
        "tcp dport @PORT@ ip6 saddr @local_network_v6 accept",
        "tcp dport @PORT@ counter drop",
    ]


def test_firewall_home_network_is_private_addresses_only() -> None:
    text = (DEPLOY / "finjan-firewall.nft").read_text(encoding="utf-8")
    assert "10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 169.254.0.0/16" in text
    assert "fc00::/7, fe80::/10" in text
    # Tailscale's own range comes in on tailscale0 only, never by address.
    assert "100.64.0.0/10" not in text


def test_firewall_replaces_itself_and_touches_nothing_else() -> None:
    text = (DEPLOY / "finjan-firewall.nft").read_text(encoding="utf-8")
    assert "flush ruleset" not in text
    lines = [line for line in text.splitlines() if line and not line.startswith("#")]
    assert lines[:2] == ["table inet finjan", "delete table inet finjan"]
    assert "policy accept;" in text


def test_firewall_follows_the_hubs_port() -> None:
    installer = (DEPLOY / "install.sh").read_text(encoding="utf-8")
    assert "s/@PORT@/$hub_port/g" in installer
    assert "FINJAN_PORT" in installer
