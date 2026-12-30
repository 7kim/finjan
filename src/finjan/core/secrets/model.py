"""What the secrets file holds."""

from dataclasses import dataclass, field

from finjan.core.secrets.secret import Secret


@dataclass(frozen=True)
class XBloomLogin:
    """One xBloom account login, with a password wrapped to prevent disclosure."""

    email: str
    password: Secret


@dataclass
class AiKeys:
    """Keys and tokens for the AI providers. Each is optional (stage 4 onwards).

    Not frozen: Setup saves and removes a key while the hub runs (#67).
    """

    gemini_api_key: Secret | None = None
    claude_api_key: Secret | None = None
    openai_api_key: Secret | None = None
    chatgpt_token: Secret | None = None

    def names_set(self) -> list[str]:
        """Return the names of the keys that are set, never their values."""
        return [name for name, value in vars(self).items() if value is not None]


@dataclass(frozen=True)
class TailscaleKeys:
    """The key the installer adds the Pi to the tailnet with (stage 2, #29). Optional.

    Only the installer reads it, once, to run ``tailscale up``. The hub never
    uses it. See ``docs/decisions/0023-installer-tailscale.md``.
    """

    auth_key: Secret | None = None

    def names_set(self) -> list[str]:
        """Return the names of the keys that are set, never their values."""
        return [name for name, value in vars(self).items() if value is not None]


@dataclass(frozen=True)
class BackupKeys:
    """The key the hub pushes the daily backup with (#48). Optional.

    ``deploy_key`` is an SSH private key that the installer makes on the Pi.
    Its public half is added to the backup repo alone, as a deploy key with
    write access, so it reaches nothing else. See
    ``docs/decisions/0027-daily-backup.md``.
    """

    deploy_key: Secret | None = None

    def names_set(self) -> list[str]:
        """Return the names of the keys that are set, never their values."""
        return [name for name, value in vars(self).items() if value is not None]


@dataclass(frozen=True)
class Secrets:
    """Everything in the secrets file."""

    xbloom: dict[str, XBloomLogin] = field(default_factory=dict)
    ai: AiKeys = field(default_factory=AiKeys)
    tailscale: TailscaleKeys = field(default_factory=TailscaleKeys)
    backup: BackupKeys = field(default_factory=BackupKeys)

    def all_secrets(self) -> list[Secret]:
        """Return every secret, for the log redaction."""
        found = [login.password for login in self.xbloom.values()]
        found.extend(value for value in vars(self.ai).values() if value is not None)
        found.extend(value for value in vars(self.tailscale).values() if value is not None)
        found.extend(value for value in vars(self.backup).values() if value is not None)
        return found

    def summary(self) -> dict[str, list[str]]:
        """Say what is set, by name only. Safe to log or show on a settings page."""
        return {
            "xbloom_logins": sorted(self.xbloom),
            "ai_keys": self.ai.names_set(),
            "tailscale_keys": self.tailscale.names_set(),
            "backup_keys": self.backup.names_set(),
        }
