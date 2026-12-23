"""Genie loop with a scripted fake LLM: proves the code gates hold whatever the model decides."""
import httpx
import pytest
from google.genai import types
from sqlalchemy import func, select

from app.agent.gemini import GenieBusy, ModelTurn, TextDelta, Usage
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
        self.declarations = []

    async def stream(self, system, contents, declarations):
        self.requests.append((system, list(contents)))
        self.declarations.append(list(declarations))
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


async def test_usual_order_reaches_the_model_in_a_new_conversation(live_server):
    """G2: after two orders from one restaurant, a fresh chat's system prompt offers 'the usual' (no LLM needed)."""
    from app.models import User
    from app.services.cart import add_to_cart
    from app.services.checkout import place_order, preview_order

    uid = _user(live_server, diet="nonveg", city="Bengaluru")
    with SessionLocal() as s:
        user = s.get(User, uid)
        for _ in range(2):
            add_to_cart(s, user, "D0001")
            place_order(s, user, preview_order(s, user)["confirmation_id"])
    llm = FakeLLM([[("text", "Hi! Your usual from Chaat Hub 1?")]])
    await _run(Genie(get_settings(), live_server, llm=llm), uid, "hi")
    system, _ = llm.requests[0]
    assert "Their usual:" in system and "Chaat Hub 1" in system and "Mysore Masala Dosa" in system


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


class BusyLLM:
    async def stream(self, system, contents, declarations):
        raise GenieBusy("429 RESOURCE_EXHAUSTED")
        yield  # pragma: no cover  (makes this an async generator)


async def test_quota_exhausted_tells_user_genie_is_busy(live_server):
    # The LLM error is raised inside the MCP client's task group, which wraps it in an ExceptionGroup.
    uid = _user(live_server)
    events, _ = await _run(Genie(get_settings(), live_server, llm=BusyLLM()), uid, "hi")
    errors = [e["message"] for e in events if e["type"] == "error"]
    assert errors and "busy" in errors[0].lower()
    assert events[-1]["type"] == "done"


class SilentLLM:
    """The model stream ended without a reply (seen when the API cuts a response off)."""
    async def stream(self, system, contents, declarations):
        return
        yield  # pragma: no cover


async def test_empty_model_stream_tells_user_genie_is_busy(live_server):
    uid = _user(live_server)
    events, _ = await _run(Genie(get_settings(), live_server, llm=SilentLLM()), uid, "hi")
    errors = [e["message"] for e in events if e["type"] == "error"]
    assert errors and "busy" in errors[0].lower()
    assert events[-1]["type"] == "done"


async def test_tool_budget_exhausted_answers_from_results_instead_of_giving_up(live_server):
    """Eval intent 20: the model kept searching. At the limit Genie must answer (tools off), not say 'got stuck'."""
    from app.agent.genie import MAX_TOOL_STEPS
    from app.models import Message

    uid = _user(live_server, city="Mumbai")
    search = [("call", "search_restaurants", {"cuisine": "Desserts"})]
    final = "There are no dessert places in Mumbai on Twiggy. Would you like a South Indian sweet dish instead?"
    llm = FakeLLM([search] * (MAX_TOOL_STEPS + 1) + [[("text", final)]])
    events, conv = await _run(Genie(get_settings(), live_server, llm=llm), uid, "a dessert under 150")

    text = "".join(e["text"] for e in events if e["type"] == "text_delta")
    assert "got stuck" not in text
    assert final in text
    assert llm.declarations[-1] == []            # the last call could only answer, not call tools
    assert "tool budget" in str(llm.requests[-1][1][-1])  # and was told why
    assert events[-1]["type"] == "done"
    with SessionLocal() as s:                    # history stays valid: no unanswered function call is saved
        last = s.scalars(select(Message).where(Message.conversation_id == conv).order_by(Message.id.desc())).first()
    assert last.role == "model" and "function_call" not in str(last.tool_calls)


async def test_high_value_order_goes_through_when_model_jumps_ahead(live_server):
    """Eval intent 101: the model sent confirm_high_value=true on the FIRST yes. Genie must block that and ask,
    and the user's SECOND yes must then place the order (it used to stay blocked forever)."""
    uid = _user(live_server, city="Mumbai")  # D0001 Mysore Masala Dosa, Rs 343 x 7 = Rs 2401
    place = lambda: [("call", "place_order", {"confirmation_id": _latest_cid(uid), "confirm_high_value": True})]  # noqa: E731
    genie = Genie(get_settings(), live_server, llm=FakeLLM([
        [("call", "add_to_cart", {"dish_id": "D0001", "qty": 7})],
        [("call", "preview_order", {})],
        [("text", "7 x Mysore Masala Dosa, Rs 2401. Place it?")],
        place,                                                   # turn 2: too early, must be blocked
        [("text", "That is Rs 2401, above Rs 2,000. Please confirm this amount.")],
        place,                                                   # turn 3: second yes, must go through
        [("text", "Placed!")],
    ]))
    _, conv = await _run(genie, uid, "order 7 dosas")
    events, _ = await _run(genie, uid, "yes", conv)
    blocked = [e for e in events if e["type"] == "tool_result" and e["name"] == "place_order"]
    assert blocked[0]["ok"] is False and _orders(uid) == 0
    events, _ = await _run(genie, uid, "yes", conv)
    assert _orders(uid) == 1, [e for e in events if e["type"] == "tool_result"]


def _first_user_note(llm):
    return " ".join(p.text or "" for p in llm.requests[0][1][-1].parts)


async def test_hinglish_message_gets_a_reply_in_hinglish_note(live_server):
    uid = _user(live_server, diet="veg")
    llm = FakeLLM([[("text", "Haan, dekhta hoon!")]])
    await _run(Genie(get_settings(), live_server, llm=llm), uid, "kuch spicy chahiye 300 ke andar")
    assert "Hinglish" in _first_user_note(llm)


async def test_english_message_gets_no_hinglish_note(live_server):
    uid = _user(live_server, diet="veg")
    llm = FakeLLM([[("text", "Sure!")]])
    await _run(Genie(get_settings(), live_server, llm=llm), uid, "something spicy under 300")
    assert "Hinglish" not in _first_user_note(llm)


async def test_vague_hello_offers_the_usual(live_server):
    from app.models import User
    from app.services.cart import add_to_cart
    from app.services.checkout import place_order, preview_order

    uid = _user(live_server, diet="nonveg", city="Bengaluru")
    with SessionLocal() as s:
        user = s.get(User, uid)
        for _ in range(2):
            add_to_cart(s, user, "D0001")
            place_order(s, user, preview_order(s, user)["confirmation_id"])
    llm = FakeLLM([[("text", "Your usual Mysore Masala Dosa from Chaat Hub 1?")]])
    await _run(Genie(get_settings(), live_server, llm=llm), uid, "hi, I'm hungry")
    note = _first_user_note(llm)
    assert "usual" in note.lower() and "Mysore Masala Dosa from Chaat Hub 1" in note
