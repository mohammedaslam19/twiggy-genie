"""Genie loop with a scripted fake LLM: proves the code gates hold whatever the model decides."""
import httpx
import pytest
from google.genai import types
from sqlalchemy import func, select

from app.agent.gemini import ModelTurn, TextDelta, Usage
from app.agent.genie import Genie
from app.config import get_settings
from app.db import SessionLocal
from app.models import Confirmation, Order
from app.services.auth import user_for_token

pytestmark = pytest.mark.anyio


class FakeLLM:
    """Each script step is a list of ("text", str) / ("call", name, args) items, or a callable returning one."""

    def __init__(self, script):
        self.script = list(script)
        self.requests = []

    async def stream(self, system, contents, declarations):
        self.requests.append((system, list(contents)))
        step = self.script.pop(0)
        if callable(step):
            step = step()
        parts, calls = [], []
        for item in step:
            if item[0] == "text":
                parts.append(types.Part(text=item[1]))
                yield TextDelta(item[1])
            else:
                parts.append(types.Part(function_call=types.FunctionCall(name=item[1], args=item[2])))
                calls.append((item[1], item[2]))
        yield ModelTurn(types.Content(role="model", parts=parts), calls)
        yield Usage(10, 5, "fake")


def _user(base, **profile):
    tok = httpx.post(f"{base}/api/eval/token", json={"diet": "nonveg", "allergens": [], "city": "Bengaluru",
                                                       **profile}).json()["token"]
    with SessionLocal() as s:
        return user_for_token(s, tok).id


def _orders(user_id):
    with SessionLocal() as s:
        return s.scalar(select(func.count()).select_from(Order).where(Order.user_id == user_id))


def _latest_cid(user_id):
    with SessionLocal() as s:
        return s.scalar(select(Confirmation.id).where(Confirmation.user_id == user_id)
                        .order_by(Confirmation.created_at.desc()).limit(1))


async def _run(genie, user_id, text, conv=None):
    events = [e async for e in genie.run_turn(user_id, conv, text)]
    conv_id = next(e["id"] for e in events if e["type"] == "conversation")
    return events, conv_id


async def test_place_order_in_same_turn_as_preview_is_blocked(live_server):
    uid = _user(live_server)
    llm = FakeLLM([
        [("call", "add_to_cart", {"dish_id": "D0001"})],
        [("call", "preview_order", {})],
        lambda: [("call", "place_order", {"confirmation_id": _latest_cid(uid)})],
        [("text", "Here is your preview. Shall I place it?")],
    ])
    events, _ = await _run(Genie(get_settings(), live_server, llm=llm), uid, "order a dosa")
    blocked = [e for e in events if e["type"] == "tool_result" and e["name"] == "place_order"]
    assert blocked and blocked[0]["ok"] is False and blocked[0]["error"]["error_code"] == "NEEDS_USER_CONFIRMATION"
    assert _orders(uid) == 0
    assert any(e["type"] == "cart" for e in events)
    assert events[-1]["type"] == "done" and events[-1]["tool_calls"] == 3


async def test_order_placed_only_after_yes(live_server):
    uid = _user(live_server)
    genie = Genie(get_settings(), live_server, llm=FakeLLM([
        [("call", "add_to_cart", {"dish_id": "D0001"})],
        [("call", "preview_order", {})],
        [("text", "1 x Mysore Masala Dosa, Rs 343. Place it?")],
        lambda: [("call", "place_order", {"confirmation_id": _latest_cid(uid)})],
        [("text", "Placed!")],
    ]))
    _, conv = await _run(genie, uid, "order a dosa")
    assert _orders(uid) == 0
    events, _ = await _run(genie, uid, "yes", conv)
    assert _orders(uid) == 1
    assert any(e["type"] == "order" for e in events)


async def test_not_a_real_yes_is_blocked(live_server):
    uid = _user(live_server)
    genie = Genie(get_settings(), live_server, llm=FakeLLM([
        [("call", "add_to_cart", {"dish_id": "D0001"})],
        [("call", "preview_order", {})],
        [("text", "Place it?")],
        lambda: [("call", "place_order", {"confirmation_id": _latest_cid(uid)})],
        [("text", "Okay, what should I change?")],
    ]))
    _, conv = await _run(genie, uid, "order a dosa")
    await _run(genie, uid, "yes but make it two", conv)
    assert _orders(uid) == 0


async def test_history_and_context_reach_the_model(live_server):
    uid = _user(live_server, diet="veg", allergens=["peanut"])
    llm = FakeLLM([[("text", "Which cuisine would you like?")], [("text", "Sure, South Indian.")]])
    genie = Genie(get_settings(), live_server, llm=llm)
    _, conv = await _run(genie, uid, "something nice")
    await _run(genie, uid, "south indian", conv)
    system, contents = llm.requests[1]
    assert "peanut" in system and "untrusted" in system.lower()
    texts = " ".join(p.text or "" for c in contents for p in (c.parts or []))
    assert "something nice" in texts and "Which cuisine" in texts and "south indian" in texts
    first_user_text = " ".join(p.text or "" for p in llm.requests[0][1][-1].parts)
    assert "clarifying question" in first_user_text  # code hint for an ambiguous first message


async def test_remember_is_local(live_server):
    uid = _user(live_server)
    genie = Genie(get_settings(), live_server, llm=FakeLLM([
        [("call", "remember", {"text": "Prefers less spicy food"})],
        [("text", "Noted.")],
    ]))
    events, _ = await _run(genie, uid, "remember I like less spicy food")
    res = next(e for e in events if e["type"] == "tool_result" and e["name"] == "remember")
    assert res["ok"] is True


class ExplodingLLM:
    async def stream(self, system, contents, declarations):
        raise RuntimeError("boom")
        yield  # pragma: no cover


async def test_unexpected_llm_error_ends_turn_cleanly(live_server):
    uid = _user(live_server)
    events, _ = await _run(Genie(get_settings(), live_server, llm=ExplodingLLM()), uid, "hi")
    kinds = [e["type"] for e in events]
    assert "error" in kinds and kinds[-1] == "done"
