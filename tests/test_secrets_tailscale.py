"""The Tailscale auth key in the secrets file, for the installer's stage 2 (#29).

The key is read by ``finjan-tailscale-key`` and asked for by
``finjan-secrets-setup --ask-tailscale-key``. Every value here is fake.
"""

import io
import logging
import stat
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from finjan.core.secrets import (
    EXIT_CONFIG,
    SecretsFileInvalidError,
    install_log_redaction,
    load_secrets,
    tailscale_key,
    uninstall_log_redaction,
)
from finjan.core.secrets import setup as secrets_setup
from finjan.core.secrets import startup as secrets_check

FAKE_EMAIL = "hakim@example.invalid"
FAKE_PASSWORD = "fake-xbloom-pass-0001"
FAKE_KEY = "tskey-auth-fake-fake-0003"


def answers(*values: str) -> Callable[[str], str]:
    """A prompt that gives each value in turn, then end of input."""
    remaining: Iterator[str] = iter(values)

    def ask(_question: str) -> str:
        try:
            return next(remaining)
        except StopIteration:
            raise EOFError from None

    return ask


def write_file(folder: Path, text: str) -> Path:
    path = folder / "secrets.toml"
    path.write_text(text, encoding="utf-8")
    path.chmod(0o600)
    return path


def setup(path: Path, *secret_answers: str, text: str = FAKE_EMAIL) -> tuple[int, str]:
    out = io.StringIO()
    code = secrets_setup.main(
        ["--ask-tailscale-key", str(path)],
        ask_text=answers(text),
        ask_secret=answers(*secret_answers),
        out=out,
    )
    return code, out.getvalue()


class Pipe(io.StringIO):
    """Stands in for the pipe into ``tailscale up``."""

    def isatty(self) -> bool:
        return False


class Terminal(io.StringIO):
    """Stands in for a terminal."""

    def isatty(self) -> bool:
        return True


# --- The loader ---------------------------------------------------------------


def test_reads_the_auth_key(tmp_path: Path) -> None:
    path = write_file(tmp_path, f'[tailscale]\nauth_key = "{FAKE_KEY}"\n')
    secrets = load_secrets(path)
    assert secrets.tailscale.auth_key is not None
    assert secrets.tailscale.auth_key.reveal() == FAKE_KEY
    assert secrets.summary()["tailscale_keys"] == ["auth_key"]
    assert FAKE_KEY not in repr(secrets)


def test_no_tailscale_table_means_no_key(tmp_path: Path) -> None:
    secrets = load_secrets(write_file(tmp_path, ""))
    assert secrets.tailscale.auth_key is None
    assert secrets.summary()["tailscale_keys"] == []


def test_unknown_tailscale_key_is_refused(tmp_path: Path) -> None:
    path = write_file(tmp_path, '[tailscale]\napi_key = "fake"\n')
    with pytest.raises(SecretsFileInvalidError, match=r"\[tailscale\] has unknown keys: api_key"):
        load_secrets(path)


def test_the_auth_key_is_redacted_in_logs(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    secrets = load_secrets(write_file(tmp_path, f'[tailscale]\nauth_key = "{FAKE_KEY}"\n'))
    install_log_redaction(secrets)
    try:
        with caplog.at_level(logging.INFO):
            logging.getLogger("finjan.test").info("key is %s", FAKE_KEY)
    finally:
        uninstall_log_redaction()
    assert FAKE_KEY not in caplog.text


def test_check_command_names_the_tailscale_key(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_file(tmp_path, f'[tailscale]\nauth_key = "{FAKE_KEY}"\n')
    assert secrets_check.main([str(path)]) == 0
    out = capsys.readouterr().out
    assert "Tailscale keys set: auth_key" in out
    assert FAKE_KEY not in out


# --- finjan-secrets-setup --ask-tailscale-key ----------------------------------


def test_new_file_gets_the_login_and_the_key(tmp_path: Path) -> None:
    path = tmp_path / "secrets.toml"
    code, out = setup(path, FAKE_PASSWORD, FAKE_KEY)
    assert code == 0
    secrets = load_secrets(path)
    assert secrets.xbloom["hakim"].password.reveal() == FAKE_PASSWORD
    assert secrets.tailscale.auth_key is not None
    assert secrets.tailscale.auth_key.reveal() == FAKE_KEY
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert FAKE_KEY not in out


def test_new_file_without_a_key_when_skipped(tmp_path: Path) -> None:
    path = tmp_path / "secrets.toml"
    code, out = setup(path, FAKE_PASSWORD, "")
    assert code == 0
    assert load_secrets(path).tailscale.auth_key is None
    assert "stays off the tailnet" in out


def test_end_of_input_skips_the_key(tmp_path: Path) -> None:
    path = tmp_path / "secrets.toml"
    assert setup(path, FAKE_PASSWORD)[0] == 0
    assert load_secrets(path).tailscale.auth_key is None


def test_the_key_is_added_to_a_file_that_is_there(tmp_path: Path) -> None:
    original = secrets_setup.secrets_text(FAKE_EMAIL, FAKE_PASSWORD)
    path = write_file(tmp_path, original)
    code, out = setup(path, FAKE_KEY)
    assert code == 0
    text = path.read_text(encoding="utf-8")
    assert text.startswith(original)
    key = load_secrets(path).tailscale.auth_key
    assert key is not None
    assert key.reveal() == FAKE_KEY
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert "Tailscale auth key added" in out
    assert FAKE_KEY not in out


def test_a_file_with_no_newline_at_the_end_still_loads(tmp_path: Path) -> None:
    path = write_file(tmp_path, "# no newline at the end")
    assert setup(path, FAKE_KEY)[0] == 0
    assert load_secrets(path).tailscale.auth_key is not None


def test_a_file_with_a_key_is_not_asked_again(tmp_path: Path) -> None:
    path = write_file(tmp_path, f'[tailscale]\nauth_key = "{FAKE_KEY}"\n')
    before = path.read_bytes()
    code, out = setup(path, "tskey-auth-other-0004")
    assert code == 0
    assert path.read_bytes() == before
    assert "Tailscale auth key" not in out


def test_without_the_flag_nothing_is_asked(tmp_path: Path) -> None:
    path = write_file(tmp_path, secrets_setup.secrets_text(FAKE_EMAIL, FAKE_PASSWORD))
    before = path.read_bytes()
    out = io.StringIO()
    code = secrets_setup.main(
        [str(path)], ask_text=answers(), ask_secret=answers(FAKE_KEY), out=out
    )
    assert code == 0
    assert path.read_bytes() == before


def test_something_that_isnt_a_key_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_file(tmp_path, secrets_setup.secrets_text(FAKE_EMAIL, FAKE_PASSWORD))
    before = path.read_bytes()
    code, _ = setup(path, "my-password-by-mistake")
    assert code == secrets_setup.EXIT_USAGE
    assert path.read_bytes() == before
    err = capsys.readouterr().err
    assert "tskey-" in err
    assert "my-password-by-mistake" not in err


def test_a_new_file_isnt_written_when_the_key_is_wrong(tmp_path: Path) -> None:
    path = tmp_path / "secrets.toml"
    assert setup(path, FAKE_PASSWORD, "not-a-key")[0] == secrets_setup.EXIT_USAGE
    assert not path.exists()


def test_a_file_that_breaks_is_cut_back(tmp_path: Path) -> None:
    # An empty [tailscale] table loads, but a second one would not.
    original = "[tailscale]\n"
    path = write_file(tmp_path, original)
    with pytest.raises(SecretsFileInvalidError, match="left as it was"):
        secrets_setup.add_tailscale_key(path, FAKE_KEY)
    assert path.read_text(encoding="utf-8") == original


def test_a_file_that_breaks_gives_exit_78(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_file(tmp_path, "[tailscale]\n")
    assert setup(path, FAKE_KEY)[0] == EXIT_CONFIG
    assert FAKE_KEY not in capsys.readouterr().err


def test_an_open_file_is_not_added_to(tmp_path: Path) -> None:
    path = write_file(tmp_path, "")
    path.chmod(0o644)
    assert setup(path, FAKE_KEY)[0] == EXIT_CONFIG
    assert path.read_text(encoding="utf-8") == ""


def test_adding_never_follows_a_link(tmp_path: Path) -> None:
    target = write_file(tmp_path, "")
    link = tmp_path / "link.toml"
    link.symlink_to(target)
    with pytest.raises(OSError, match="link"):
        secrets_setup.add_tailscale_key(link, FAKE_KEY)
    assert target.read_text(encoding="utf-8") == ""


# --- finjan-tailscale-key -------------------------------------------------------


def test_prints_the_key_into_a_pipe(tmp_path: Path) -> None:
    path = write_file(tmp_path, f'[tailscale]\nauth_key = "{FAKE_KEY}"\n')
    pipe = Pipe()
    assert tailscale_key.main([str(path)], out=pipe) == 0
    assert pipe.getvalue() == FAKE_KEY


def test_never_prints_the_key_to_a_terminal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_file(tmp_path, f'[tailscale]\nauth_key = "{FAKE_KEY}"\n')
    terminal = Terminal()
    assert tailscale_key.main([str(path)], out=terminal) == tailscale_key.EXIT_USAGE
    assert terminal.getvalue() == ""
    assert FAKE_KEY not in capsys.readouterr().err


def test_says_when_there_is_no_key(tmp_path: Path) -> None:
    path = write_file(tmp_path, "")
    pipe = Pipe()
    assert tailscale_key.main([str(path)], out=pipe) == tailscale_key.EXIT_NO_KEY
    assert pipe.getvalue() == ""


def test_a_bad_file_gives_exit_78(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = write_file(tmp_path, f'[tailscale]\nauth_key = "{FAKE_KEY}"\n')
    path.chmod(0o644)
    pipe = Pipe()
    assert tailscale_key.main([str(path)], out=pipe) == EXIT_CONFIG
    assert pipe.getvalue() == ""
    assert FAKE_KEY not in capsys.readouterr().err
