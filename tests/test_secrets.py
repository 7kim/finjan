"""The secrets file (NFR-10, #13): where it lives, who can read it, and what it holds.

Every value here is fake.
"""

import json
import os
import pickle
from pathlib import Path

import pytest

from finjan.core.secrets import (
    AiKeys,
    Secret,
    Secrets,
    SecretsError,
    SecretsFileInvalidError,
    SecretsFileMissingError,
    SecretsFileUnreadableError,
    SecretsFileUnsafeError,
    code_folder,
    default_secrets_path,
    load_secrets,
)
from finjan.core.secrets.loader import SECRETS_PATH_ENV

FAKE_PASSWORD = "fake-xbloom-pass-0001"
FAKE_GEMINI = "fake-gemini-key-0002"

GOOD_FILE = f"""
[xbloom.hakim]
email = "hakim@example.invalid"
password = "{FAKE_PASSWORD}"

[ai]
gemini_api_key = "{FAKE_GEMINI}"
"""


def write_secrets(folder: Path, text: str, mode: int = 0o600) -> Path:
    path = folder / "secrets.toml"
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)
    return path


# --- Secret -----------------------------------------------------------------


def test_secret_never_prints_its_value() -> None:
    secret = Secret(FAKE_PASSWORD)
    shown = [str(secret), repr(secret), f"{secret}", f"{secret!r}", "%s" % secret]  # noqa: UP031
    for text in shown:
        assert FAKE_PASSWORD not in text
        assert "[redacted]" in text


def test_secret_reveals_on_purpose() -> None:
    assert Secret(FAKE_PASSWORD).reveal() == FAKE_PASSWORD


def test_secret_refuses_json_and_pickle() -> None:
    secret = Secret(FAKE_PASSWORD)
    with pytest.raises(TypeError):
        json.dumps({"password": secret})
    with pytest.raises(TypeError):
        pickle.dumps(secret)


def test_secret_cant_be_empty_or_changed() -> None:
    with pytest.raises(ValueError, match="empty"):
        Secret("")
    secret = Secret(FAKE_PASSWORD)
    with pytest.raises(AttributeError):
        secret._value = "other"


def test_secret_compares_by_value() -> None:
    assert Secret("fake-a") == Secret("fake-a")
    assert Secret("fake-a") != Secret("fake-b")
    assert Secret("fake-a") != "fake-a"
    assert hash(Secret("fake-a")) == hash(Secret("fake-a"))


# --- Loading a good file ------------------------------------------------------


def test_loads_a_good_file(tmp_path: Path) -> None:
    secrets = load_secrets(write_secrets(tmp_path, GOOD_FILE))
    assert secrets.xbloom["hakim"].email == "hakim@example.invalid"
    assert secrets.xbloom["hakim"].password.reveal() == FAKE_PASSWORD
    assert secrets.ai.gemini_api_key == Secret(FAKE_GEMINI)
    assert secrets.ai.claude_api_key is None


def test_read_only_file_is_fine(tmp_path: Path) -> None:
    assert load_secrets(write_secrets(tmp_path, GOOD_FILE, mode=0o400)).xbloom


def test_empty_file_means_nothing_set(tmp_path: Path) -> None:
    secrets = load_secrets(write_secrets(tmp_path, "# nothing yet\n"))
    assert secrets == Secrets()
    assert secrets.all_secrets() == []


def test_summary_names_what_is_set_and_no_values(tmp_path: Path) -> None:
    secrets = load_secrets(write_secrets(tmp_path, GOOD_FILE))
    summary = secrets.summary()
    assert summary == {
        "xbloom_logins": ["hakim"],
        "ai_keys": ["gemini_api_key"],
        "tailscale_keys": [],
        "backup_keys": [],
    }
    dumped = json.dumps(summary)
    assert FAKE_PASSWORD not in dumped
    assert FAKE_GEMINI not in dumped


def test_whole_secrets_object_prints_no_values(tmp_path: Path) -> None:
    secrets = load_secrets(write_secrets(tmp_path, GOOD_FILE))
    for text in (repr(secrets), str(secrets), f"{secrets}"):
        assert FAKE_PASSWORD not in text
        assert FAKE_GEMINI not in text


def test_all_secrets_lists_every_value(tmp_path: Path) -> None:
    secrets = load_secrets(write_secrets(tmp_path, GOOD_FILE))
    assert {s.reveal() for s in secrets.all_secrets()} == {FAKE_PASSWORD, FAKE_GEMINI}


def test_ai_keys_names_set() -> None:
    keys = AiKeys(claude_api_key=Secret("fake-c"), chatgpt_token=Secret("fake-t"))
    assert keys.names_set() == ["claude_api_key", "chatgpt_token"]


# --- Where the file lives -----------------------------------------------------


def test_default_path_follows_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(SECRETS_PATH_ENV, str(tmp_path / "other.toml"))
    assert default_secrets_path() == tmp_path / "other.toml"


def test_default_path_uses_xdg_config_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(SECRETS_PATH_ENV, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert default_secrets_path() == tmp_path / "finjan" / "secrets.toml"


def test_default_path_falls_back_to_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(SECRETS_PATH_ENV, raising=False)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert default_secrets_path() == tmp_path / ".config" / "finjan" / "secrets.toml"


def test_load_uses_default_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(SECRETS_PATH_ENV, str(write_secrets(tmp_path, GOOD_FILE)))
    assert "hakim" in load_secrets().xbloom


def test_code_folder_is_the_repo_in_a_checkout() -> None:
    assert (code_folder() / "pyproject.toml").is_file()


def test_code_folder_is_the_package_when_installed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    package = tmp_path / "site-packages" / "finjan"
    package.mkdir(parents=True)
    monkeypatch.setattr("finjan.__file__", str(package / "__init__.py"))
    assert code_folder() == package


def test_refuses_a_file_in_the_code_folder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr("finjan.core.secrets.loader.code_folder", lambda: tmp_path)
    path = write_secrets(tmp_path, GOOD_FILE)
    with pytest.raises(SecretsFileUnsafeError, match="inside the code folder"):
        load_secrets(path)


def test_refuses_the_real_repo_folder() -> None:
    with pytest.raises(SecretsFileUnsafeError, match="inside the code folder"):
        load_secrets(code_folder() / "secrets.toml")


# --- Who can read it ------------------------------------------------------------


@pytest.mark.parametrize("mode", [0o640, 0o604, 0o644, 0o660, 0o666, 0o610])
def test_refuses_a_file_others_can_reach(tmp_path: Path, mode: int) -> None:
    path = write_secrets(tmp_path, GOOD_FILE, mode=mode)
    with pytest.raises(SecretsFileUnsafeError, match="chmod 600") as caught:
        load_secrets(path)
    assert f"mode {mode:o}" in str(caught.value)


def test_refuses_a_file_owned_by_another_user(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = write_secrets(tmp_path, GOOD_FILE)
    real_uid = os.geteuid()
    monkeypatch.setattr(os, "geteuid", lambda: real_uid + 1)
    with pytest.raises(SecretsFileUnsafeError, match="belongs to another user"):
        load_secrets(path)


def test_refuses_a_link(tmp_path: Path) -> None:
    real = write_secrets(tmp_path, GOOD_FILE)
    link = tmp_path / "link.toml"
    link.symlink_to(real)
    with pytest.raises(SecretsFileUnsafeError, match="is a link"):
        load_secrets(link)


def test_refuses_a_folder(tmp_path: Path) -> None:
    folder = tmp_path / "secrets.toml"
    folder.mkdir(mode=0o700)
    with pytest.raises(SecretsFileUnsafeError, match="not a regular file"):
        load_secrets(folder)


# --- Missing or unreadable ------------------------------------------------------


def test_missing_file_says_where_and_how(tmp_path: Path) -> None:
    path = tmp_path / "secrets.toml"
    with pytest.raises(SecretsFileMissingError) as caught:
        load_secrets(path)
    message = str(caught.value)
    assert str(path) in message
    assert "secrets.example.toml" in message
    assert "chmod 600" in message


def test_unreadable_file_says_so(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = write_secrets(tmp_path, GOOD_FILE)

    def refuse(*_args: object, **_kwargs: object) -> int:
        raise PermissionError

    monkeypatch.setattr(os, "open", refuse)
    with pytest.raises(SecretsFileUnreadableError, match="can't be read by this user"):
        load_secrets(path)


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read any file")
def test_unreadable_file_on_disk(tmp_path: Path) -> None:
    path = write_secrets(tmp_path, GOOD_FILE, mode=0o000)
    with pytest.raises(SecretsFileUnreadableError):
        load_secrets(path)


def test_other_open_errors_are_unreadable(tmp_path: Path) -> None:
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("")
    with pytest.raises(SecretsFileUnreadableError, match="can't be opened"):
        load_secrets(blocker / "secrets.toml")


# --- Bad contents never echo a value ----------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (f'password = "{FAKE_PASSWORD}', "not valid TOML"),
        (f'[xbloom.hakim]\npassword = "{FAKE_PASSWORD}"\n', "has no email"),
        (
            f'[xbloom.hakim]\nemail = "a@example.invalid"\npassword = "{FAKE_PASSWORD}"\n'
            f'pasword = "{FAKE_PASSWORD}"\n',
            "unknown keys: pasword",
        ),
        (
            f'[xbloom.Hakim]\nemail = "a@example.invalid"\npassword = "{FAKE_PASSWORD}"\n',
            "bad profile name",
        ),
        (f'[ai]\ngemini = "{FAKE_PASSWORD}"\n', "unknown keys: gemini"),
        (f'token = "{FAKE_PASSWORD}"\n', "unknown keys: token"),
        ("[ai]\ngemini_api_key = 12345\n", "must be text"),
        ('[ai]\ngemini_api_key = "   "\n', "is empty"),
        (f'xbloom = "{FAKE_PASSWORD}"\n', "must be a table"),
        (f'[xbloom]\nhakim = "{FAKE_PASSWORD}"\n', "must be a table"),
    ],
)
def test_bad_contents_give_a_clear_message_without_values(
    tmp_path: Path, text: str, expected: str
) -> None:
    path = write_secrets(tmp_path, text)
    with pytest.raises(SecretsFileInvalidError, match=expected) as caught:
        load_secrets(path)
    assert FAKE_PASSWORD not in str(caught.value)
    error = caught.value
    assert error.__cause__ is None
    assert error.__context__ is None or error.__suppress_context__


def test_invalid_toml_keeps_the_position(tmp_path: Path) -> None:
    path = write_secrets(tmp_path, f'[ai]\n\ngemini_api_key = = "{FAKE_PASSWORD}"\n')
    with pytest.raises(SecretsFileInvalidError, match=r"\(at line 3, column \d+\)\.$") as caught:
        load_secrets(path)
    assert FAKE_PASSWORD not in str(caught.value)


def test_invalid_toml_at_the_end(tmp_path: Path) -> None:
    path = write_secrets(tmp_path, f'password = "{FAKE_PASSWORD}')
    with pytest.raises(SecretsFileInvalidError, match=r"\(at end of document\)"):
        load_secrets(path)


def test_not_utf8(tmp_path: Path) -> None:
    path = tmp_path / "secrets.toml"
    path.write_bytes(b"\xff\xfe password")
    path.chmod(0o600)
    with pytest.raises(SecretsFileInvalidError, match="UTF-8"):
        load_secrets(path)


def test_every_error_is_a_secrets_error() -> None:
    for kind in (
        SecretsFileMissingError,
        SecretsFileUnreadableError,
        SecretsFileUnsafeError,
        SecretsFileInvalidError,
    ):
        assert issubclass(kind, SecretsError)
