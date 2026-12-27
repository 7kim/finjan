"""What the secrets file holds."""

from dataclasses import dataclass, field

from finjan.core.secrets.secret import Secret


@dataclass(frozen=True)
class XBloomLogin:
    """One person's xBloom account login. The email is not secret; the password is."""

    email: str
    password: Secret


@dataclass(frozen=True)
class AiKeys:
    """Keys and tokens for the AI providers. Each is optional (stage 4 onwards)."""

    gemini_api_key: Secret | None = None
    claude_api_key: Secret | None = None
    openai_api_key: Secret | None = None
    chatgpt_token: Secret | None = None

    def names_set(self) -> list[str]:
        """Return the names of the keys that are set, never their values."""
        return [name for name, value in vars(self).items() if value is not None]


@dataclass(frozen=True)
class Secrets:
    """Everything in the secrets file."""

    xbloom: dict[str, XBloomLogin] = field(default_factory=dict)
    ai: AiKeys = field(default_factory=AiKeys)

    def all_secrets(self) -> list[Secret]:
        """Return every secret, for the log redaction."""
        found = [login.password for login in self.xbloom.values()]
        found.extend(value for value in vars(self.ai).values() if value is not None)
        return found

    def summary(self) -> dict[str, list[str]]:
        """Say what is set, by name only. Safe to log or show on a settings page."""
        return {"xbloom_logins": sorted(self.xbloom), "ai_keys": self.ai.names_set()}
