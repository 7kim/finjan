"""The ``finjan-secrets-setup`` command: make the secrets file on the Pi (#21).

The stage 1 installer runs this as the hub's own user. It asks for Hakim's
xBloom login on the Pi itself and writes the secrets file with mode 600, so
the login never passes through the repo, a ticket or a chat (NFR-10).

It never replaces a file that is already there: running the installer again
keeps the login as it is. A file that is there but can't be used is reported,
with exit code 78, and left alone for a person to fix.
"""

import getpass
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

from finjan.core.secrets.loader import SecretsError, default_secrets_path, load_secrets
from finjan.core.secrets.startup import EXIT_CONFIG

PROFILE = "hakim"
"""The one xBloom login stage 1 needs. The brother's comes in stage 2 (#41)."""

EXIT_USAGE = 64
"""EX_USAGE from sysexits.h: nothing usable was typed."""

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


def secrets_text(email: str, password: str) -> str:
    """The secrets file for one xBloom login."""
    return (
        "# Finjan secrets file (NFR-10), written by finjan-secrets-setup.\n"
        "# Only the hub's user may read it. Never copy it into the repo.\n"
        "# See docs/secrets.example.toml for the other keys.\n"
        "\n"
        f"[xbloom.{PROFILE}]\n"
        f"email = {toml_string(email)}\n"
        f"password = {toml_string(password)}\n"
    )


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


def main(
    argv: list[str] | None = None,
    ask_text: Prompt | None = None,
    ask_secret: Prompt | None = None,
    out: TextIO | None = None,
) -> int:
    """Make the secrets file if it is missing, asking for the xBloom login.

    Usage: ``finjan-secrets-setup [PATH]``. Exits 0 when the file is there and
    good (made now or before), 78 when a file is there but can't be used, and
    64 when no email or password was typed.
    """
    args = sys.argv[1:] if argv is None else argv
    stream = out if out is not None else sys.stdout
    path = Path(args[0]) if args else default_secrets_path()

    if path.exists() or path.is_symlink():
        try:
            secrets = load_secrets(path)
        except SecretsError as error:
            print(f"Secrets file problem: {error}", file=sys.stderr)
            print("The file was left as it is. Fix it, then run this again.", file=sys.stderr)
            return EXIT_CONFIG
        logins = ", ".join(secrets.summary()["xbloom_logins"]) or "none"
        print(f"Secrets file already there, kept as it is: {path}", file=stream)
        print(f"xBloom logins: {logins}", file=stream)
        return 0

    if ask_text is None or ask_secret is None:
        if sys.stdin.isatty():
            ask_text = ask_text or input
            ask_secret = ask_secret or getpass.getpass
        else:
            piped = _line_from(sys.stdin)
            ask_text = ask_text or piped
            ask_secret = ask_secret or piped

    print(f"Hakim's xBloom login, kept only on this Pi in {path}", file=stream)
    email = _ask(ask_text, "xBloom email: ").strip()
    if "@" not in email:
        print("No email typed. Nothing was written. Run the installer again.", file=sys.stderr)
        return EXIT_USAGE
    password = _ask(ask_secret, "xBloom password (not shown): ")
    if not password.strip():
        print("No password typed. Nothing was written. Run the installer again.", file=sys.stderr)
        return EXIT_USAGE

    write_new_secrets_file(path, secrets_text(email, password))
    try:
        load_secrets(path)
    except SecretsError as error:  # pragma: no cover - the text above always loads
        print(f"Secrets file problem: {error}", file=sys.stderr)
        return EXIT_CONFIG
    print(f"Secrets file written: {path} (mode 600)", file=stream)
    return 0
