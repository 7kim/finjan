"""Google Gemini and Claude, each with an API key.

Neither ever puts the company's own error text in an error or a log line, only the
HTTP status: that text can quote the key or the conversation.
"""

import logging
from collections.abc import Sequence
from http import HTTPStatus
from typing import TYPE_CHECKING, Any

import httpx2

from finjan.core.ai.provider import AiCall, AiMessage, AiReply, AiTool
from finjan.core.errors import AiKeyRefusedError, AiLimitReachedError, AiUnavailableError
from finjan.core.secrets import Secret

if TYPE_CHECKING:
    from anthropic.types.beta import BetaMessageParam

GEMINI_MODEL = "gemini-helium"
"""Has a free tier, unlike Gemini Carbon and Neon."""
CLAUDE_MODEL = "claude-opus-5-6"
MAX_TOKENS = 16_000
TIMEOUT_S = 60.0

_GEMINI_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}"

log = logging.getLogger(__name__)


class GeminiProvider:
    """Google Gemini, through ``generateContent``, which keeps no conversation at Google."""

    def __init__(self, key: Secret, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self._key = key
        self._transport = transport
        """Only tests give one, so that they never reach Google."""

    async def reply(
        self,
        messages: Sequence[AiMessage],
        *,
        system: str | None = None,
        tools: Sequence[AiTool] = (),
    ) -> AiReply:
        body: dict[str, Any] = {
            "contents": [
                {
                    "role": "model" if message.role == "assistant" else "user",
                    "parts": [{"text": message.text}],
                }
                for message in messages
            ],
            "generationConfig": {"maxOutputTokens": MAX_TOKENS},
            "store": False,
        }
        if system is not None:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        if tools:
            body["tools"] = [
                {
                    "functionDeclarations": [
                        {
                            "name": tool.name,
                            "description": tool.description,
                            "parametersJsonSchema": tool.schema,
                        }
                        for tool in tools
                    ]
                }
            ]
        try:
            async with httpx2.AsyncClient(timeout=TIMEOUT_S, transport=self._transport) as client:
                answer = await client.post(
                    f"{_GEMINI_URL}:generateContent",
                    headers={"x-goog-api-key": self._key.reveal()},
                    json=body,
                )
        except httpx2.HTTPError as error:
            log.warning("Gemini couldn't be reached: %s", type(error).__name__)
            raise AiUnavailableError from None
        if answer.status_code != HTTPStatus.OK:
            log.warning("Gemini answered with HTTP %d", answer.status_code)
            raise _gemini_error(answer)
        try:
            candidate = answer.json()["candidates"][0]
            parts = candidate["content"]["parts"]
            text = "".join(part.get("text", "") for part in parts if not part.get("thought"))
            calls = [
                AiCall(part["functionCall"]["name"], dict(part["functionCall"].get("args") or {}))
                for part in parts
                if "functionCall" in part
            ]
        except (ValueError, LookupError, TypeError, AttributeError):
            # A blocked prompt or answer has no candidate, or one with no content.
            raise AiUnavailableError from None
        finish = candidate.get("finishReason")
        # Only the first: one card at a time. A cut-off answer's call may be cut off too.
        call = calls[0] if calls and finish == "STOP" else None
        if finish not in {"STOP", "MAX_TOKENS"} or not (text.strip() or call):
            raise AiUnavailableError
        return AiReply(text.strip(), call)


def _gemini_error(
    answer: httpx2.Response,
) -> AiKeyRefusedError | AiLimitReachedError | AiUnavailableError:
    status = answer.status_code
    if status in {HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN}:
        return AiKeyRefusedError()
    if status in {HTTPStatus.PAYMENT_REQUIRED, HTTPStatus.TOO_MANY_REQUESTS}:
        return AiLimitReachedError()
    if status == HTTPStatus.BAD_REQUEST:
        # Google also answers 400 for a wrong key, and for a project with billing off.
        if "API_KEY_INVALID" in answer.text:
            return AiKeyRefusedError()
        if "FAILED_PRECONDITION" in answer.text:
            return AiLimitReachedError()
    return AiUnavailableError()


class ClaudeProvider:
    """Claude, through Anthropic's own library, with an API key. Never a subscription (R-09)."""

    def __init__(self, key: Secret, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self._key = key
        self._transport = transport
        """Only tests give one, so that they never reach Anthropic."""

    async def reply(
        self,
        messages: Sequence[AiMessage],
        *,
        system: str | None = None,
        tools: Sequence[AiTool] = (),
    ) -> AiReply:
        # Loaded on first use: a hub with no Claude key never spends the Pi's memory on it.
        import anthropic  # noqa: PLC0415

        turns: list[BetaMessageParam] = [
            {"role": "assistant", "content": message.text}
            if message.role == "assistant"
            else {"role": "user", "content": message.text}
            for message in messages
        ]
        http = (
            None
            if self._transport is None
            else anthropic.DefaultAsyncHttpxClient(transport=self._transport)
        )
        try:
            async with anthropic.AsyncAnthropic(
                api_key=self._key.reveal(), timeout=TIMEOUT_S, http_client=http
            ) as client:
                answer = await client.beta.messages.create(
                    model=CLAUDE_MODEL,
                    max_tokens=MAX_TOKENS,
                    output_config={"effort": "medium"},
                    # A question the model's safety check declines goes to the next model.
                    betas=["server-side-fallback-2026-07-01"],
                    fallbacks="default",
                    system=anthropic.omit if system is None else system,
                    messages=turns,
                    tools=[
                        {
                            "name": tool.name,
                            "description": tool.description,
                            "input_schema": dict(tool.schema),
                        }
                        for tool in tools
                    ]
                    if tools
                    else anthropic.omit,
                    # One card at a time.
                    tool_choice={"type": "auto", "disable_parallel_tool_use": True}
                    if tools
                    else anthropic.omit,
                )
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as error:
            log.warning("Claude answered with HTTP %d", error.status_code)
            raise AiKeyRefusedError from None
        except (anthropic.RateLimitError, anthropic.PaymentRequiredError) as error:
            log.warning("Claude answered with HTTP %d", error.status_code)
            raise AiLimitReachedError from None
        except anthropic.APIStatusError as error:
            log.warning("Claude answered with HTTP %d", error.status_code)
            if error.type == "billing_error":
                raise AiLimitReachedError from None
            raise AiUnavailableError from None
        except anthropic.APIError as error:
            log.warning("Claude couldn't be reached: %s", type(error).__name__)
            raise AiUnavailableError from None
        text = "".join(block.text for block in answer.content if block.type == "text")
        asked = [
            AiCall(block.name, dict(block.input))
            for block in answer.content
            if block.type == "tool_use" and isinstance(block.input, dict)
        ]
        call = asked[0] if asked and answer.stop_reason == "tool_use" else None
        if answer.stop_reason not in {"end_turn", "max_tokens", "tool_use"} or not (
            text.strip() or call
        ):
            raise AiUnavailableError
        return AiReply(text.strip(), call)
