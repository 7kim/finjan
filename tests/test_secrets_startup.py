"""A bad secrets file stops the hub with one clear message (NFR-10, #13). Values are fake."""

import io
from pathlib import Path

import pytest

from finjan.core.secrets import EXIT_CONFIG, load_secrets_or_exit
from finjan.core.secrets.loader import SECRETS_PATH_ENV
from finjan.core.secrets.startup import main

FAKE_PASSWORD = "fake-xbloom-pass-0001"
GOOD_FILE = f"""
[xbloom.hakim]
email = "hakim@example.invalid"
password = "{FAKE_PASSWORD}"

[ai]
claude_api_key = "fake-claude-key-0003"
"""


def write_secrets(folder: Path, text: str, mode: int = 0o600) -> Path:
    path = folder / "secrets.toml"
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)
    return path


def test_exit_code_is_ex_config() -> None:
    assert EXIT_CONFIG == 78


def test_good_file_loads(tmp_path: Path) -> None:
    secrets = load_secrets_or_exit(write_secrets(tmp_path, GOOD_FILE))
    assert "hakim" in secrets.xbloom


def test_missing_file_exits_with_a_message(tmp_path: Path) -> None:
    stream = io.StringIO()
    with pytest.raises(SystemExit) as caught:
        load_secrets_or_exit(tmp_path / "secrets.toml", stream=stream)
    assert caught.value.code == EXIT_CONFIG
    assert caught.value.__context__ is None or caught.value.__suppress_context__
    message = stream.getvalue()
    assert message.startswith("Finjan can't start: There is no secrets file at ")
    assert "Traceback" not in message
    assert message.count("\n") == 1


def test_unsafe_file_exits_to_stderr(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = write_secrets(tmp_path, GOOD_FILE, mode=0o644)
    with pytest.raises(SystemExit) as caught:
        load_secrets_or_exit(path)
    assert caught.value.code == EXIT_CONFIG
    err = capsys.readouterr().err
    assert "chmod 600" in err
    assert FAKE_PASSWORD not in err


def test_check_command_says_what_is_set(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = write_secrets(tmp_path, GOOD_FILE)
    assert main([str(path)]) == 0
    out = capsys.readouterr().out
    assert f"Secrets file OK: {path}" in out
    assert "xBloom logins: hakim" in out
    assert "AI keys set: claude_api_key" in out
    assert FAKE_PASSWORD not in out
    assert "fake-claude-key" not in out


def test_check_command_with_nothing_set(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(write_secrets(tmp_path, ""))]) == 0
    out = capsys.readouterr().out
    assert "xBloom logins: none" in out
    assert "AI keys set: none" in out


def test_check_command_uses_default_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(SECRETS_PATH_ENV, str(write_secrets(tmp_path, GOOD_FILE)))
    monkeypatch.setattr("sys.argv", ["finjan-secrets-check"])
    assert main() == 0
    assert "Secrets file OK" in capsys.readouterr().out


def test_check_command_reports_a_problem(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(tmp_path / "nope.toml")]) == EXIT_CONFIG
    assert "Secrets file problem: There is no secrets file" in capsys.readouterr().err
