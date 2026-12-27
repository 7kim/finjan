"""Find, check and read the secrets file.

Every error here says what is wrong and how to fix it, and never includes a
value from the file.
"""

import errno
import os
import re
import stat
import tomllib
from pathlib import Path
from typing import Any

import finjan
from finjan.core.secrets.model import AiKeys, BackupKeys, Secrets, TailscaleKeys, XBloomLogin
from finjan.core.secrets.secret import Secret

SECRETS_PATH_ENV = "FINJAN_SECRETS_PATH"
SECRETS_FILE_NAME = "secrets.toml"

_PROFILE_NAME = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
_TOML_POSITION = re.compile(r"\(at (?:line \d+, column \d+|end of document)\)")
_XBLOOM_FIELDS = frozenset({"email", "password"})
_AI_FIELDS = frozenset({"gemini_api_key", "claude_api_key", "openai_api_key", "chatgpt_token"})
_TAILSCALE_FIELDS = frozenset({"auth_key"})
_BACKUP_FIELDS = frozenset({"deploy_key"})
_FIX_MODE = "Run: chmod 600 {path}"


class SecretsError(Exception):
    """The secrets file can't be used. ``str(error)`` is a message for a person."""


class SecretsFileMissingError(SecretsError):
    """There is no secrets file at the path."""


class SecretsFileUnreadableError(SecretsError):
    """The file is there but the hub's user can't read it."""


class SecretsFileUnsafeError(SecretsError):
    """The file is readable by others, owned by another user, a link, or in the code folder."""


class SecretsFileInvalidError(SecretsError):
    """The file can be read but what it says is wrong."""


def default_secrets_path() -> Path:
    """Where the secrets file lives unless ``FINJAN_SECRETS_PATH`` says otherwise.

    Defaults to ``$XDG_CONFIG_HOME/finjan/secrets.toml``, which on the Pi is
    ``~/.config/finjan/secrets.toml`` in the home of the hub's own user:
    outside the code folder, and out of the database and its backup.
    """
    override = os.environ.get(SECRETS_PATH_ENV)
    if override:
        return Path(override).expanduser()
    config_home = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(config_home) / "finjan" / SECRETS_FILE_NAME


def code_folder() -> Path:
    """Return the folder the hub's code runs from.

    In a checkout that is the repo folder (the parent of ``src``); in an
    installed copy it is the ``finjan`` package folder.
    """
    package_dir = Path(finjan.__file__).resolve().parent
    if package_dir.parent.name == "src":
        return package_dir.parent.parent
    return package_dir


def load_secrets(path: Path | None = None) -> Secrets:
    """Check and read the secrets file at ``path`` (or the default path).

    The file must be outside the code folder, a regular file and not a link,
    owned by the user the hub runs as, and readable by nobody else (mode 600
    or 400).
    """
    secrets_path = path if path is not None else default_secrets_path()
    _check_outside_code_folder(secrets_path)
    raw = _read_checked(secrets_path)
    try:
        document = tomllib.loads(raw)
    except tomllib.TOMLDecodeError as error:
        # The decoder's message can quote part of the file, so keep only where.
        position = _TOML_POSITION.search(str(error))
        where = f" {position.group(0)}" if position else ""
        msg = f"The secrets file {secrets_path} is not valid TOML{where}."
        raise SecretsFileInvalidError(msg) from None
    return _parse(document, secrets_path)


def _check_outside_code_folder(path: Path) -> None:
    resolved = path.expanduser().resolve()
    folder = code_folder()
    if resolved.is_relative_to(folder):
        msg = (
            f"The secrets file {path} is inside the code folder {folder}. "
            f"Move it out, for example to ~/.config/finjan/{SECRETS_FILE_NAME}, "
            f"and set {SECRETS_PATH_ENV} if you use another place."
        )
        raise SecretsFileUnsafeError(msg)


def _read_checked(path: Path) -> str:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except FileNotFoundError:
        msg = (
            f"There is no secrets file at {path}. Copy docs/secrets.example.toml there, "
            f"fill it in, then run: chmod 600 {path}"
        )
        raise SecretsFileMissingError(msg) from None
    except PermissionError:
        msg = (
            f"The secrets file {path} can't be read by this user. It must belong to the "
            f"user the hub runs as. Run: chown <hub user> {path} && chmod 600 {path}"
        )
        raise SecretsFileUnreadableError(msg) from None
    except OSError as error:
        if error.errno == errno.ELOOP:
            msg = f"The secrets file {path} is a link. Put the real file there instead."
            raise SecretsFileUnsafeError(msg) from None
        msg = f"The secrets file {path} can't be opened ({error.strerror})."
        raise SecretsFileUnreadableError(msg) from None

    try:
        # Check the file that was opened, not the path, so it can't be swapped.
        _check_file_info(os.fstat(fd), path)
    except BaseException:
        os.close(fd)
        raise
    with os.fdopen(fd, "rb") as handle:
        data = handle.read()
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        msg = f"The secrets file {path} is not UTF-8 text."
        raise SecretsFileInvalidError(msg) from None


def _check_file_info(info: os.stat_result, path: Path) -> None:
    if not stat.S_ISREG(info.st_mode):
        msg = f"The secrets file {path} is not a regular file."
        raise SecretsFileUnsafeError(msg)
    if info.st_uid != os.geteuid():
        msg = (
            f"The secrets file {path} belongs to another user. It must belong to the user "
            f"the hub runs as. Run: chown <hub user> {path}"
        )
        raise SecretsFileUnsafeError(msg)
    if info.st_mode & 0o077:
        mode = stat.S_IMODE(info.st_mode)
        msg = (
            f"The secrets file {path} can be read or changed by other users "
            f"(mode {mode:o}). {_FIX_MODE.format(path=path)}"
        )
        raise SecretsFileUnsafeError(msg)


def _parse(document: dict[str, Any], path: Path) -> Secrets:
    _no_unknown_keys(
        document, frozenset({"xbloom", "ai", "tailscale", "backup"}), "the top level", path
    )
    xbloom = _parse_xbloom(_table(document, "xbloom", path), path)
    ai = _parse_ai(_table(document, "ai", path), path)
    tailscale = _parse_tailscale(_table(document, "tailscale", path), path)
    backup = _parse_backup(_table(document, "backup", path), path)
    return Secrets(xbloom=xbloom, ai=ai, tailscale=tailscale, backup=backup)


def _parse_xbloom(table: dict[str, Any], path: Path) -> dict[str, XBloomLogin]:
    logins: dict[str, XBloomLogin] = {}
    for profile, entry in table.items():
        where = f"[xbloom.{profile}]"
        if not _PROFILE_NAME.match(profile):
            msg = (
                f"In the secrets file {path}, {where} has a bad profile name. Use lowercase "
                "letters, digits and hyphens, starting with a letter."
            )
            raise SecretsFileInvalidError(msg)
        if not isinstance(entry, dict):
            msg = f"In the secrets file {path}, xbloom.{profile} must be a table."
            raise SecretsFileInvalidError(msg)
        _no_unknown_keys(entry, _XBLOOM_FIELDS, where, path)
        for name in sorted(_XBLOOM_FIELDS - entry.keys()):
            msg = f"In the secrets file {path}, {where} has no {name}."
            raise SecretsFileInvalidError(msg)
        logins[profile] = XBloomLogin(
            email=_text(entry, "email", where, path),
            password=Secret(_text(entry, "password", where, path)),
        )
    return logins


def _parse_ai(table: dict[str, Any], path: Path) -> AiKeys:
    _no_unknown_keys(table, _AI_FIELDS, "[ai]", path)
    values = {name: Secret(_text(table, name, "[ai]", path)) for name in table}
    return AiKeys(**values)


def _parse_tailscale(table: dict[str, Any], path: Path) -> TailscaleKeys:
    _no_unknown_keys(table, _TAILSCALE_FIELDS, "[tailscale]", path)
    values = {name: Secret(_text(table, name, "[tailscale]", path)) for name in table}
    return TailscaleKeys(**values)


def _parse_backup(table: dict[str, Any], path: Path) -> BackupKeys:
    _no_unknown_keys(table, _BACKUP_FIELDS, "[backup]", path)
    values = {name: Secret(_text(table, name, "[backup]", path)) for name in table}
    return BackupKeys(**values)


def _table(document: dict[str, Any], name: str, path: Path) -> dict[str, Any]:
    table = document.get(name, {})
    if not isinstance(table, dict):
        msg = f"In the secrets file {path}, {name} must be a table: [{name}]."
        raise SecretsFileInvalidError(msg)
    return table


def _no_unknown_keys(
    table: dict[str, Any], allowed: frozenset[str], where: str, path: Path
) -> None:
    unknown = sorted(table.keys() - allowed)
    if unknown:
        msg = (
            f"In the secrets file {path}, {where} has unknown keys: {', '.join(unknown)}. "
            f"Allowed: {', '.join(sorted(allowed))}."
        )
        raise SecretsFileInvalidError(msg)


def _text(table: dict[str, Any], name: str, where: str, path: Path) -> str:
    value = table[name]
    if not isinstance(value, str):
        msg = f"In the secrets file {path}, {name} in {where} must be text in quotes."
        raise SecretsFileInvalidError(msg)
    if not value.strip():
        msg = f"In the secrets file {path}, {name} in {where} is empty. Remove the line instead."
        raise SecretsFileInvalidError(msg)
    return value
