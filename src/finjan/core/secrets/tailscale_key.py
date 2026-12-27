"""The ``finjan-tailscale-key`` command: hand the Tailscale auth key to the installer (#29).

The installer's stage 2 runs this as the hub's own user, so the secrets file
stays readable by that user alone, and pipes what it prints straight into
``tailscale up --auth-key=file:/dev/stdin``. The key never goes on a command
line, where any user on the Pi could see it, and never into a log.

It prints the key only into a pipe or a file, never to a terminal, so it can't
end up on a screen or in a photo of one. See
``docs/decisions/0023-installer-tailscale.md``.
"""

import sys
from pathlib import Path
from typing import TextIO

from finjan.core.secrets.loader import SecretsError, default_secrets_path, load_secrets
from finjan.core.secrets.startup import EXIT_CONFIG

EXIT_NO_KEY = 66
"""EX_NOINPUT from sysexits.h: the secrets file has no Tailscale auth key."""

EXIT_USAGE = 64
"""EX_USAGE from sysexits.h: asked to print the key to a terminal."""


def main(argv: list[str] | None = None, out: TextIO | None = None) -> int:
    """Print the Tailscale auth key from the secrets file, with no newline.

    Usage: ``finjan-tailscale-key [PATH] | tailscale up --auth-key=file:/dev/stdin``.
    Exits 0 when it printed the key, 66 when the file has none, 78 when the file
    can't be used, and 64 when the output is a terminal.
    """
    args = sys.argv[1:] if argv is None else argv
    stream = out if out is not None else sys.stdout
    if stream.isatty():
        print(
            "finjan-tailscale-key prints a secret, so it only writes into a pipe, never "
            "to a terminal. The installer runs it for you.",
            file=sys.stderr,
        )
        return EXIT_USAGE
    path = Path(args[0]) if args else default_secrets_path()
    try:
        secrets = load_secrets(path)
    except SecretsError as error:
        print(f"Secrets file problem: {error}", file=sys.stderr)
        return EXIT_CONFIG
    key = secrets.tailscale.auth_key
    if key is None:
        print(f"The secrets file {path} has no [tailscale] auth_key.", file=sys.stderr)
        return EXIT_NO_KEY
    stream.write(key.reveal())
    stream.flush()
    return 0
