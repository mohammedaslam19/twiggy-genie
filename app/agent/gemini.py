"""Thin wrapper over the Gemini API: streaming, tool declarations, retries and model fallback."""
import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import httpx
from google import genai
from google.genai import errors, types

from app.config import Settings

RETRYABLE = {429, 500, 503, 504}
BACKOFF_SECONDS = (1, 2)  # short: on overload, fall back to the other model quickly
REQUEST_TIMEOUT_MS = 60_000


class GenieBusy(Exception):
    """Gemini is rate-limited or unavailable on every model we tried."""


@dataclass
class TextDelta:
    text: str


@dataclass
class ModelTurn:
    """The full model message (kept verbatim, including thought signatures, for the next request)."""
    content: types.Content
    function_calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)


@dataclass
class Usage:
    input_tokens: int
    output_tokens: int
    model: str


def to_gemini_declarations(tools) -> list[types.FunctionDeclaration]:
    """MCP tool -> Gemini function declaration, reusing the MCP input JSON Schema as-is."""
    return [types.FunctionDeclaration(name=t.name, description=t.description or "",
                                      parameters_json_schema=t.input_schema) for t in tools]


class GeminiChat:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._client = genai.Client(api_key=settings.gemini_api_key,
                                    http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS))

    def _config(self, system: str, declarations) -> types.GenerateContentConfig:
        return types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(function_declarations=declarations)] if declarations else None,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=0.2,
        )

    async def stream(self, system: str, contents: list[types.Content], declarations) -> AsyncIterator:
        """Yield TextDelta*, then one ModelTurn and one Usage. Retries before any output, then falls back."""
        models = [self.settings.gemini_model]
        if self.settings.gemini_fallback_model and self.settings.gemini_fallback_model not in models:
            models.append(self.settings.gemini_fallback_model)
        config = self._config(system, declarations)
        last_error: Exception | None = None
        for model in models:
            for delay in (*BACKOFF_SECONDS, None):
                emitted = False
                try:
                    parts: list[types.Part] = []
                    usage = None
                    stream = await self._client.aio.models.generate_content_stream(
                        model=model, contents=contents, config=config)
                    async for chunk in stream:
                        if chunk.usage_metadata:
                            usage = chunk.usage_metadata
                        cand = chunk.candidates[0] if chunk.candidates else None
                        for part in (cand.content.parts if cand and cand.content and cand.content.parts else []):
                            parts.append(part)
                            if part.text and not part.thought:
                                emitted = True
                                yield TextDelta(part.text)
                    calls = [(p.function_call.name, dict(p.function_call.args or {}))
                             for p in parts if p.function_call]
                    yield ModelTurn(types.Content(role="model", parts=parts or [types.Part(text="")]), calls)
                    yield Usage(getattr(usage, "prompt_token_count", 0) or 0,
                                (getattr(usage, "candidates_token_count", 0) or 0)
                                + (getattr(usage, "thoughts_token_count", 0) or 0), model)
                    return
                except (errors.APIError, httpx.TransportError) as e:
                    last_error = e
                    # Timeouts / connection drops are retryable like 429/503; bad requests are not.
                    retryable = isinstance(e, httpx.TransportError) or e.code in RETRYABLE
                    if emitted and retryable:
                        # Text already reached the user; retrying would duplicate it.
                        raise GenieBusy(f"interrupted mid-reply: {e}") from e
                    if not retryable:
                        raise
                    if delay is None:
                        break  # this model is exhausted; try the fallback model
                    await asyncio.sleep(delay)
        raise GenieBusy(str(last_error))
