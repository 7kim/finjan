"""finjan-secrets-setup makes the secrets file on the Pi (#21). Values are fake."""

import io
import stat
import tomllib
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from finjan.core.secrets import EXIT_CONFIG, load_secrets
from finjan.core.secrets.setup import (
    EXIT_USAGE,
    main,
    secrets_text,
    toml_string,
    write_new_secrets_file,
)

FAKE_EMAIL = "hakim@example.invalid"
FAKE_PASSWORD = "fake-xbloom-pass-0001"


def answers(*values: str) -> Callable[[str], str]:
    """A prompt that gives each value in turn, then end of input."""
    remaining: Iterator[str] = iter(values)

    def ask(_question: str) -> str:
        try:
            return next(remaining)
        except StopIteration:
            raise EOFError from None

    return ask


def run(path: Path, email: str = FAKE_EMAIL, password: str = FAKE_PASSWORD) -> tuple[int, str]:
    out = io.StringIO()
    code = main([str(path)], ask_text=answers(email), ask_secret=answers(password), out=out)
    return code, out.getvalue()


@pytest.mark.parametrize(
    "value",
    [
        "plain",
        'has "quotes"',
        "back\\slash",
        "tab\tand\nnewline",
        "unicode ✓ قهوة",
        "  spaces kept  ",
        "\x7f\x01",
    ],
)
def test_toml_string_reads_back_exactly(value: str) -> None:
    assert tomllib.loads(f"v = {toml_string(value)}")["v"] == value


def test_makes_a_private_file_that_loads(tmp_path: Path) -> None:
    path = tmp_path / "config" / "finjan" / "secrets.toml"
    code, out = run(path)
    assert code == 0
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    login = load_secrets(path).xbloom["hakim"]
    assert login.email == FAKE_EMAIL
    assert login.password.reveal() == FAKE_PASSWORD
    assert FAKE_PASSWORD not in out
    assert "mode 600" in out


def test_password_is_kept_exactly_as_typed(tmp_path: Path) -> None:
    password = ' fake "pass" \\ 0002 '
    path = tmp_path / "secrets.toml"
    assert run(path, password=password)[0] == 0
    assert load_secrets(path).xbloom["hakim"].password.reveal() == password


def test_keeps_a_good_file_as_it_is(tmp_path: Path) -> None:
    path = tmp_path / "secrets.toml"
    assert run(path)[0] == 0
    before = path.read_bytes()
    code, out = run(path, email="other@example.invalid", password="fake-other-0003")
    assert code == 0
    assert path.read_bytes() == before
    assert "kept as it is" in out
    assert "hakim" in out


def test_leaves_a_bad_file_alone(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "secrets.toml"
    path.write_text(secrets_text(FAKE_EMAIL, FAKE_PASSWORD), encoding="utf-8")
    path.chmod(0o644)
    code, _ = run(path)
    assert code == EXIT_CONFIG
    assert stat.S_IMODE(path.stat().st_mode) == 0o644
    err = capsys.readouterr().err
    assert "chmod 600" in err
    assert FAKE_PASSWORD not in err


def test_leaves_a_link_alone(tmp_path: Path) -> None:
    target = tmp_path / "elsewhere.toml"
    target.write_text("", encoding="utf-8")
    path = tmp_path / "secrets.toml"
    path.symlink_to(target)
    assert run(path)[0] == EXIT_CONFIG
    assert path.is_symlink()


@pytest.mark.parametrize(("email", "password"), [("", FAKE_PASSWORD), (FAKE_EMAIL, "  ")])
def test_nothing_typed_writes_nothing(tmp_path: Path, email: str, password: str) -> None:
    path = tmp_path / "secrets.toml"
    assert run(path, email=email, password=password)[0] == EXIT_USAGE
    assert not path.exists()
    assert list(tmp_path.iterdir()) == []


def test_end_of_input_writes_nothing(tmp_path: Path) -> None:
    path = tmp_path / "secrets.toml"
    out = io.StringIO()
    code = main([str(path)], ask_text=answers(), ask_secret=answers(), out=out)
    assert code == EXIT_USAGE
    assert not path.exists()


def test_reads_piped_answers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(f"{FAKE_EMAIL}\n{FAKE_PASSWORD}\n"))
    path = tmp_path / "secrets.toml"
    assert main([str(path)]) == 0
    assert load_secrets(path).xbloom["hakim"].password.reveal() == FAKE_PASSWORD
    assert FAKE_PASSWORD not in capsys.readouterr().err


def test_uses_the_default_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FINJAN_SECRETS_PATH", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr("sys.stdin", io.StringIO(f"{FAKE_EMAIL}\n{FAKE_PASSWORD}\n"))
    assert main([]) == 0
    assert (tmp_path / "finjan" / "secrets.toml").is_file()


def test_never_writes_over_a_file(tmp_path: Path) -> None:
    path = tmp_path / "secrets.toml"
    path.write_text("already here", encoding="utf-8")
    with pytest.raises(FileExistsError):
        write_new_secrets_file(path, secrets_text(FAKE_EMAIL, FAKE_PASSWORD))
    assert path.read_text(encoding="utf-8") == "already here"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["secrets.toml"]


def test_tightens_an_open_folder(tmp_path: Path) -> None:
    folder = tmp_path / "finjan"
    folder.mkdir()
    folder.chmod(0o750)
    write_new_secrets_file(folder / "secrets.toml", secrets_text(FAKE_EMAIL, FAKE_PASSWORD))
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
