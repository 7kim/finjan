"""Secrets: xBloom logins, AI keys, the Tailscale auth key and the backup key, in one file (NFR-10).

The file lives outside the code folder, belongs to the hub's own user and
can be read by nobody else. See ``docs/decisions/0007-secrets-file.md``.

- :func:`load_secrets` reads and checks the file.
- :func:`load_secrets_or_exit` does the same at hub start, and on a problem
  prints one clear message and exits with :data:`EXIT_CONFIG`, which the
  hub's systemd unit does not restart on, so there is no crash loop.
- :func:`install_log_redaction` makes every log line print secrets as
  ``[redacted]``.
- :class:`Secret` holds one value and prints as ``[redacted]``.

Only core may import this package. The API and the MCP server are kept out of
it by the layer check, so they can never read or return a secret.
"""

from finjan.core.secrets.ai_keys import save_ai_key
from finjan.core.secrets.loader import (
    SECRETS_FILE_NAME,
    SECRETS_PATH_ENV,
    SecretsError,
    SecretsFileInvalidError,
    SecretsFileMissingError,
    SecretsFileUnreadableError,
    SecretsFileUnsafeError,
    code_folder,
    default_secrets_path,
    load_secrets,
)
from finjan.core.secrets.model import AiKeys, BackupKeys, Secrets, TailscaleKeys, XBloomLogin
from finjan.core.secrets.redaction import (
    install_log_redaction,
    redact,
    uninstall_log_redaction,
)
from finjan.core.secrets.secret import REDACTED, Secret
from finjan.core.secrets.startup import EXIT_CONFIG, load_secrets_or_exit

__all__ = [
    "EXIT_CONFIG",
    "REDACTED",
    "SECRETS_FILE_NAME",
    "SECRETS_PATH_ENV",
    "AiKeys",
    "BackupKeys",
    "Secret",
    "Secrets",
    "SecretsError",
    "SecretsFileInvalidError",
    "SecretsFileMissingError",
    "SecretsFileUnreadableError",
    "SecretsFileUnsafeError",
    "TailscaleKeys",
    "XBloomLogin",
    "code_folder",
    "default_secrets_path",
    "install_log_redaction",
    "load_secrets",
    "load_secrets_or_exit",
    "redact",
    "save_ai_key",
    "uninstall_log_redaction",
]
