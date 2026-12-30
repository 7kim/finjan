"""The one interface every AI is used through."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol


@dataclass(frozen=True)
class AiMessage:
    """One turn of a conversation: what a person said, or what the AI answered."""

    role: Literal["user", "assistant"]
    text: str


class AiProvider(Protocol):
    """An AI that can answer. The same call for every company's AI."""

    async def reply(self, messages: Sequence[AiMessage], *, system: str | None = None) -> str:
        """Answer the last message. ``messages`` is the whole conversation so far.

        Raises:
            AiKeyRefusedError: The AI doesn't accept the key.
            AiLimitReachedError: The key works, but its limit or credit is used up.
            AiUnavailableError: No answer came for any other reason.
        """
        ...
