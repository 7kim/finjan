"""The ``finjan-secrets-setup`` command: make the secrets file on the Pi (#21).

The stage 1 installer runs this as the hub's own user. It asks for Hakim's
xBloom login on the Pi itself and writes the secrets file with mode 600, so
the login never passes through the repo, a ticket or a chat (NFR-10).

It never replaces a file that is already there: running the installer again
keeps the login as it is. A file that is there but can't be used is reported,
with exit code 78, and left alone for a person to fix.

With ``--ask-tailscale-key`` it also asks for a Tailscale auth key, for the
installer's stage 2 (#29), when the file has none. Pressing Enter skips it. A
key typed for a file that is already there is added to the end of that file,
and nothing else in it changes. See ``docs/decisions/0023-installer-tailscale.md``.
"""

import getpass
import os
import stat
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

from finjan.core.secrets.edit import secrets_edit_lock
from finjan.core.secrets.loader import (
    SecretsError,
    SecretsFileInvalidError,
    SecretsFileUnsafeError,
    default_secrets_path,
    load_secrets,
)
from finjan.core.secrets.startup import EXIT_CONFIG

PROFILE = "hakim"
"""The one xBloom login stage 1 needs. The brother's comes in stage 2 (#41)."""

EXIT_USAGE = 64
"""EX_USAGE from sysexits.h: nothing usable was typed."""

ASK_TAILSCALE_KEY = "--ask-tailscale-key"
TAILSCALE_KEY_PREFIX = "tskey-"
"""Every Tailscale auth key starts with this, so a paste of something else is caught."""

Prompt = Callable[[str], str]


def toml_string(value: str) -> str:
    """Return ``value`` as a TOML basic string, quotes included.

    Backslashes, quotes and control characters are escaped, so any password
    reads back exactly as typed.
    """
    out = ['"']
    for char in value:
        if char == "\\":
            out.append("\\\\")
        elif char == '"':
            out.append('\\"')
        elif ord(char) < 0x20 or ord(char) == 0x7F:
            out.append(f"\\u{ord(char):04X}")
        else:
            out.append(char)
    out.append('"')
    return "".join(out)


def secrets_text(email: str, password: str, tailscale_key: str | None = None) -> str:
    """The secrets file for one xBloom login, and the Tailscale auth key if given."""
    text = (
        "# Finjan secrets file (NFR-10), written by finjan-secrets-setup.\n"
        "# Only the hub's user may read it. Never copy it into the repo.\n"
        "# See docs/secrets.example.toml for the other keys.\n"
        "\n"
        f"[xbloom.{PROFILE}]\n"
        f"email = {toml_string(email)}\n"
        f"password = {toml_string(password)}\n"
    )
    if tailscale_key is not None:
        text += tailscale_text(tailscale_key)
    return text


def tailscale_text(key: str) -> str:
    """The ``[tailscale]`` table holding the auth key, with a blank line before it."""
    return (
        "\n"
        "# Adds this Pi to the tailnet once, in the installer (#29). Spent after that.\n"
        "[tailscale]\n"
        f"auth_key = {toml_string(key)}\n"
    )


def backup_text(key: str) -> str:
    """The ``[backup]`` table holding the backup's deploy key, with a blank line before it."""
    return (
        "\n"
        "# Pushes the daily backup to the backup repo, and reaches nothing else (#48).\n"
        "[backup]\n"
        f"deploy_key = {toml_string(key)}\n"
    )


def add_tailscale_key(path: Path, key: str) -> None:
    """Add the ``[tailscale]`` table to the end of the secrets file at ``path``.

    See :func:`append_table` for how the file is checked and kept safe.
    """
    append_table(path, tailscale_text(key), "The Tailscale key")


def add_backup_key(path: Path, key: str) -> None:
    """Add the ``[backup]`` table, with the backup's deploy key, to the end of the file (#48).

    See :func:`append_table` for how the file is checked and kept safe.
    """
    append_table(path, backup_text(key), "The backup key")


def append_table(path: Path, text: str, what: str) -> None:
    """Add ``text``, one new table, to the end of the secrets file at ``path``.

    The file is opened without following links and checked like the loader
    checks it (a regular file of this user, mode 600 or 400) before anything is
    written. If the file doesn't load afterwards, for example because it already
    has that table, it is cut back to what it was and a :class:`SecretsError`
    says why. ``what`` names the value in that message.
    """
    flags = os.O_RDWR | os.O_APPEND | os.O_NOFOLLOW | os.O_CLOEXEC
    with secrets_edit_lock(path), os.fdopen(os.open(path, flags), "r+b") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            msg = f"The secrets file {path} isn't a private file of this user. Nothing was added."
            raise SecretsFileUnsafeError(msg)
        size = info.st_size
        handle.seek(size)
        ending = b""
        if size:
            handle.seek(size - 1)
            if handle.read(1) != b"\n":
                ending = b"\n"
        handle.write(ending + text.encode("utf-8"))
        handle.flush()
        os.fsync(handle.fileno())
        try:
            load_secrets(path)
        except SecretsError as error:
            handle.truncate(size)
            handle.flush()
            os.fsync(handle.fileno())
            msg = f"{what} wasn't added, and the file was left as it was. {error}"
            raise SecretsFileInvalidError(msg) from None


def write_new_secrets_file(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` with mode 600, and never over a file already there.

    The folder is made with mode 700 if it is missing. The text goes to a new
    temporary file first and is then linked into place, so a half-written file
    never sits at ``path`` and an existing one is never replaced.
    """
    folder = path.parent
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    temporary = folder / f".{path.name}.{os.getpid()}.new"
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _ask(prompt: Prompt, question: str) -> str:
    try:
        return prompt(question)
    except EOFError:
        return ""


def _line_from(stream: TextIO) -> Prompt:
    """Read one line per question, for when the answers are piped in."""

    def read(question: str) -> str:
        print(question, end="", file=sys.stderr, flush=True)
        line = stream.readline()
        if not line:
            raise EOFError
        return line.rstrip("\r\n")

    return read


def _ask_tailscale_key(prompt: Prompt, stream: TextIO) -> str | None:
    """Ask for the Tailscale auth key. None when it was skipped; raises on a bad paste."""
    print("Tailscale auth key, to add this Pi to the tailnet (docs/setup.md).", file=stream)
    key = _ask(prompt, "Tailscale auth key (not shown, Enter to skip): ").strip()
    if not key:
        print("No Tailscale key typed. The Pi stays off the tailnet for now.", file=stream)
        return None
    if not key.startswith(TAILSCALE_KEY_PREFIX):
        msg = f"That isn't a Tailscale auth key: they start with {TAILSCALE_KEY_PREFIX}."
        raise ValueError(msg)
    return key


def main(
    argv: list[str] | None = None,
    ask_text: Prompt | None = None,
    ask_secret: Prompt | None = None,
    out: TextIO | None = None,
) -> int:
    """Make the secrets file if it is missing, asking for the xBloom login.

    Usage: ``finjan-secrets-setup [--ask-tailscale-key] [PATH]``. Exits 0 when
    the file is there and good (made now or before), 78 when a file is there but
    can't be used, and 64 when no email or password was typed, or what was typed
    as the Tailscale key isn't one.
    """
    args = list(sys.argv[1:] if argv is None else argv)
    want_tailscale = ASK_TAILSCALE_KEY in args
    args = [arg for arg in args if arg != ASK_TAILSCALE_KEY]
    stream = out if out is not None else sys.stdout
    path = Path(args[0]) if args else default_secrets_path()

    if ask_text is None or ask_secret is None:
        if sys.stdin.isatty():
            ask_text = ask_text or input
            ask_secret = ask_secret or getpass.getpass
        else:
            piped = _line_from(sys.stdin)
            ask_text = ask_text or piped
            ask_secret = ask_secret or piped

    if path.exists() or path.is_symlink():
        return _keep_file(path, want_tailscale, ask_secret, stream)
    return _make_file(path, want_tailscale, ask_text, ask_secret, stream)


def _keep_file(path: Path, want_tailscale: bool, ask_secret: Prompt, stream: TextIO) -> int:
    """Check the file that is there, and add the Tailscale key to it if asked and missing."""
    try:
        secrets = load_secrets(path)
    except SecretsError as error:
        print(f"Secrets file problem: {error}", file=sys.stderr)
        print("The file was left as it is. Fix it, then run this again.", file=sys.stderr)
        return EXIT_CONFIG
    logins = ", ".join(secrets.summary()["xbloom_logins"]) or "none"
    print(f"Secrets file already there, kept as it is: {path}", file=stream)
    print(f"xBloom logins: {logins}", file=stream)
    if not want_tailscale or secrets.tailscale.auth_key is not None:
        return 0
    try:
        key = _ask_tailscale_key(ask_secret, stream)
        if key is not None:
            add_tailscale_key(path, key)
            print(f"Tailscale auth key added to {path}", file=stream)
    except ValueError as error:
        print(f"{error} Nothing was added. Run the installer again.", file=sys.stderr)
        return EXIT_USAGE
    except SecretsError as error:
        print(f"Secrets file problem: {error}", file=sys.stderr)
        return EXIT_CONFIG
    return 0


def _make_file(
    path: Path, want_tailscale: bool, ask_text: Prompt, ask_secret: Prompt, stream: TextIO
) -> int:
    """Ask for the xBloom login, and the Tailscale key if asked, and write a new file."""
    print(f"Hakim's xBloom login, kept only on this Pi in {path}", file=stream)
    email = _ask(ask_text, "xBloom email: ").strip()
    if "@" not in email:
        print("No email typed. Nothing was written. Run the installer again.", file=sys.stderr)
        return EXIT_USAGE
    password = _ask(ask_secret, "xBloom password (not shown): ")
    if not password.strip():
        print("No password typed. Nothing was written. Run the installer again.", file=sys.stderr)
        return EXIT_USAGE
    try:
        key = _ask_tailscale_key(ask_secret, stream) if want_tailscale else None
    except ValueError as error:
        print(f"{error} Nothing was written. Run the installer again.", file=sys.stderr)
        return EXIT_USAGE

    write_new_secrets_file(path, secrets_text(email, password, key))
    try:
        load_secrets(path)
    except SecretsError as error:  # pragma: no cover - the text above always loads
        print(f"Secrets file problem: {error}", file=sys.stderr)
        return EXIT_CONFIG
    print(f"Secrets file written: {path} (mode 600)", file=stream)
    return 0
