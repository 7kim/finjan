"""The one interface every AI is used through."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol


@dataclass(frozen=True)
class AiMessage:
    """One turn of a conversation: what a person said, or what the AI answered."""

    role: Literal["user", "assistant"]
    text: str


@dataclass(frozen=True)
class AiTool:
    """Something the AI may ask Finjan to do."""

    name: str
    description: str
    schema: Mapping[str, Any]
    """The JSON Schema of its input."""


@dataclass(frozen=True)
class AiCall:
    """The AI asking for a tool. Nothing has run, and its input isn't checked yet."""

    tool: str
    given: Mapping[str, Any]


@dataclass(frozen=True)
class AiReply:
    """What the AI answered. ``text`` can be empty only beside a ``call``."""

    text: str
    call: AiCall | None = None


class AiProvider(Protocol):
    """An AI that can answer. The same call for every company's AI."""

    async def reply(
        self,
        messages: Sequence[AiMessage],
        *,
        system: str | None = None,
        tools: Sequence[AiTool] = (),
    ) -> AiReply:
        """Answer the last message, or ask for one of ``tools``. ``messages`` is the whole
        conversation so far.

        Raises:
            AiKeyRefusedError: The AI doesn't accept the key.
            AiLimitReachedError: The key works, but its limit or credit is used up.
            AiUnavailableError: No answer came for any other reason.
        """
        ...
