"""Load the secrets when the hub starts, and the ``finjan-secrets-check`` command."""

import sys
from pathlib import Path
from typing import TextIO

from finjan.core.secrets.loader import SecretsError, default_secrets_path, load_secrets
from finjan.core.secrets.model import Secrets

# EX_CONFIG from sysexits.h: "configuration error". The hub's systemd unit
# (#21) sets RestartPreventExitStatus=78, so a missing or unsafe secrets file
# stops the hub with one clear message instead of restarting it in a loop.
EXIT_CONFIG = 78


def load_secrets_or_exit(path: Path | None = None, stream: TextIO | None = None) -> Secrets:
    """Load the secrets, or print why they can't be loaded and exit with code 78."""
    out = stream if stream is not None else sys.stderr
    try:
        return load_secrets(path)
    except SecretsError as error:
        print(f"Finjan can't start: {error}", file=out)
        raise SystemExit(EXIT_CONFIG) from None


def main(argv: list[str] | None = None) -> int:
    """Check the secrets file and say what it holds, by name only.

    Usage: ``finjan-secrets-check [PATH]``. Exits 0 if the file is good, 78 if not.
    """
    args = sys.argv[1:] if argv is None else argv
    path = Path(args[0]) if args else default_secrets_path()
    try:
        secrets = load_secrets(path)
    except SecretsError as error:
        print(f"Secrets file problem: {error}", file=sys.stderr)
        return EXIT_CONFIG
    summary = secrets.summary()
    print(f"Secrets file OK: {path}")
    print(f"xBloom logins: {', '.join(summary['xbloom_logins']) or 'none'}")
    print(f"AI keys set: {', '.join(summary['ai_keys']) or 'none'}")
    print(f"Tailscale keys set: {', '.join(summary['tailscale_keys']) or 'none'}")
    print(f"Backup keys set: {', '.join(summary['backup_keys']) or 'none'}")
    return 0
