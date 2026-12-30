"""Which AIs the hub is connected to: their keys, tested, saved and removed (#67)."""

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from finjan.core.activity import AiName
from finjan.core.ai.provider import AiMessage, AiProvider
from finjan.core.ai.providers import ClaudeProvider, GeminiProvider
from finjan.core.errors import AiKeyRefusedError, AiUnavailableError, OwnerSetupInvalidError
from finjan.core.secrets import Secret, Secrets, SecretsError, install_log_redaction, save_ai_key

ConnectableAi = Literal[AiName.GEMINI, AiName.CLAUDE]
"""The AIs a key can be saved for. OpenAI joins with #68."""

ORDER: tuple[ConnectableAi, ...] = (AiName.GEMINI, AiName.CLAUDE)
"""Gemini is the default: with both connected, it is the one in use."""

TEST_TIMEOUT_S = 45.0
"""Shorter than the iPhone waits, so a slow AI still gets a clear answer."""

_FIELDS: dict[ConnectableAi, str] = {
    AiName.GEMINI: "gemini_api_key",
    AiName.CLAUDE: "claude_api_key",
}
_TEST = (AiMessage("user", "Reply with the word OK."),)

Build = Callable[[Secret], AiProvider]
Builders = Mapping[ConnectableAi, Build]
REAL: Builders = {
    AiName.GEMINI: GeminiProvider,
    AiName.CLAUDE: ClaudeProvider,
}


@dataclass(frozen=True)
class AiConnection:
    """One AI's state. Never its key."""

    ai: ConnectableAi
    connected: bool
    in_use: bool


class AiConnections:
    """The hub's AI keys. They live only in the secrets file and this process."""

    def __init__(
        self,
        secrets: Secrets,
        secrets_path: Path,
        build: Builders = REAL,
    ) -> None:
        self._secrets = secrets
        self._path = secrets_path
        self._build = build

    def _key(self, ai: ConnectableAi) -> Secret | None:
        key: Secret | None = getattr(self._secrets.ai, _FIELDS[ai])
        return key

    def in_use(self) -> ConnectableAi | None:
        """The AI that answers, or None when none is connected."""
        return next((ai for ai in ORDER if self._key(ai) is not None), None)

    def provider(self) -> AiProvider | None:
        """The AI in use, ready to answer, or None when none is connected."""
        ai = self.in_use()
        key = None if ai is None else self._key(ai)
        return None if ai is None or key is None else self._build[ai](key)

    def status(self) -> list[AiConnection]:
        """Every AI a key can be saved for, the default first."""
        used = self.in_use()
        return [AiConnection(ai, self._key(ai) is not None, ai == used) for ai in ORDER]

    async def connect(self, ai: ConnectableAi, key: str) -> None:
        """Ask the AI one short question with ``key``, and save the key only if it answers.

        A key that fails leaves any earlier key as it was.

        Raises:
            AiKeyRefusedError, AiLimitReachedError, AiUnavailableError: The test failed.
            OwnerSetupInvalidError: The secrets file couldn't be written.
        """
        key = key.strip()
        if not _looks_right(ai, key):
            raise AiKeyRefusedError
        secret = Secret(key)
        try:
            async with asyncio.timeout(TEST_TIMEOUT_S):
                await self._build[ai](secret).reply(_TEST)
        except TimeoutError:
            raise AiUnavailableError from None
        self._save(ai, secret)

    def disconnect(self, ai: ConnectableAi) -> None:
        """Take the key out of the secrets file. Does nothing when there is none."""
        if self._key(ai) is not None:
            self._save(ai, None)

    def _save(self, ai: ConnectableAi, key: Secret | None) -> None:
        # No await in here, so two saves at once can't leave the file and the hub differing.
        try:
            save_ai_key(self._path, _FIELDS[ai], key)
        except (OSError, SecretsError):
            raise OwnerSetupInvalidError(
                "Finjan couldn't change the AI key in its private secrets file."
            ) from None
        setattr(self._secrets.ai, _FIELDS[ai], key)
        install_log_redaction(self._secrets)


def _looks_right(ai: ConnectableAi, key: str) -> bool:
    """Catch a paste that can't be this AI's key, before it is sent to that company.

    ``sk-ant-oat`` is the token of a Claude subscription sign-in, which Finjan never uses
    (R-09).
    """
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        return False
    if ai == AiName.CLAUDE:
        return key.startswith("sk-ant-") and not key.startswith("sk-ant-oat")
    return not key.startswith("sk-")
