import httpx
import pytest
from google.genai import errors, types

from app.agent import gemini
from app.agent.gemini import GeminiChat, GenieBusy, ModelTurn, TextDelta
from app.config import Settings

pytestmark = pytest.mark.anyio


class _Stream:
    def __init__(self, text):
        self.text = text

    def __aiter__(self):
        async def gen():
            yield types.GenerateContentResponse(candidates=[types.Candidate(
                content=types.Content(role="model", parts=[types.Part(text=self.text)]))])
        return gen()


def _chat(monkeypatch, behaviour):
    """behaviour: model name -> exception to raise, or text to return."""
    monkeypatch.setattr(gemini.asyncio, "sleep", _no_sleep)
    chat = GeminiChat(Settings(gemini_api_key="x", gemini_model="primary", gemini_fallback_model="fallback",
                               _env_file=None))
    calls = []

    async def fake(model, contents, config):
        calls.append(model)
        b = behaviour[model]
        if isinstance(b, Exception):
            raise b
        return _Stream(b)

    monkeypatch.setattr(chat._client.aio.models, "generate_content_stream", fake)
    return chat, calls


async def _no_sleep(_):
    return None


async def _collect(chat):
    return [e async for e in chat.stream("sys", [], [])]


def _overloaded():
    return errors.ServerError(503, {"error": {"code": 503, "message": "high demand", "status": "UNAVAILABLE"}})


async def test_overloaded_primary_falls_back(monkeypatch):
    chat, calls = _chat(monkeypatch, {"primary": _overloaded(), "fallback": "hello"})
    events = await _collect(chat)
    assert [e.text for e in events if isinstance(e, TextDelta)] == ["hello"]
    assert any(isinstance(e, ModelTurn) for e in events)
    assert calls == ["primary"] * 3 + ["fallback"]


async def test_timeout_falls_back(monkeypatch):
    chat, calls = _chat(monkeypatch, {"primary": httpx.ReadTimeout("slow"), "fallback": "ok"})
    events = await _collect(chat)
    assert [e.text for e in events if isinstance(e, TextDelta)] == ["ok"]
    assert calls[-1] == "fallback"


async def test_everything_down_raises_busy(monkeypatch):
    chat, _ = _chat(monkeypatch, {"primary": _overloaded(), "fallback": _overloaded()})
    with pytest.raises(GenieBusy):
        await _collect(chat)


async def test_bad_request_is_not_retried(monkeypatch):
    bad = errors.ClientError(400, {"error": {"code": 400, "message": "bad schema", "status": "INVALID_ARGUMENT"}})
    chat, calls = _chat(monkeypatch, {"primary": bad, "fallback": "never"})
    with pytest.raises(errors.ClientError):
        await _collect(chat)
    assert calls == ["primary"]


class _BrokenStream:
    def __aiter__(self):
        async def gen():
            yield types.GenerateContentResponse(candidates=[types.Candidate(
                content=types.Content(role="model", parts=[types.Part(text="Here is")]))])
            raise _overloaded()
        return gen()


async def test_failure_after_partial_text_raises_busy(monkeypatch):
    chat, calls = _chat(monkeypatch, {"primary": "unused", "fallback": "unused"})

    async def fake(model, contents, config):
        calls.append(model)
        return _BrokenStream()

    monkeypatch.setattr(chat._client.aio.models, "generate_content_stream", fake)
    with pytest.raises(GenieBusy):
        await _collect(chat)
    assert calls == ["primary"]  # no retry once text reached the user
