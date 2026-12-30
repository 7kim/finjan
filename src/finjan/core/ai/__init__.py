"""Bring your own AI: one key for the whole hub, one way to talk to any AI (FR-46, #67).

Chat, voice and the AI switcher all call :meth:`AiProvider.reply` and never name a
company's API themselves. See ``docs/decisions/0054-bring-your-own-ai.md``.
"""

from finjan.core.ai.connections import AiConnection, AiConnections, Builders, ConnectableAi
from finjan.core.ai.provider import AiCall, AiMessage, AiProvider, AiReply, AiTool
from finjan.core.ai.providers import ClaudeProvider, GeminiProvider

__all__ = [
    "AiCall",
    "AiConnection",
    "AiConnections",
    "AiMessage",
    "AiProvider",
    "AiReply",
    "AiTool",
    "Builders",
    "ClaudeProvider",
    "ConnectableAi",
    "GeminiProvider",
]
