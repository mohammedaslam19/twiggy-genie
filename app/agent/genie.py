"""Genie: Twiggy's own chat agent. A small hand-written tool loop over the Twiggy MCP server.

One turn:
  1. load the conversation, its TurnState and a user-context block (profile, usual order, memories)
  2. stream Gemini; when it calls tools, run them through MCP with the user's own token
     (place_order first passes Genie's yes-before-order gate)
  3. feed results back until the model answers in text (max MAX_TOOL_STEPS rounds)
  4. persist every message so the chat survives reloads and new sessions
Events are plain dicts streamed to the browser (and recorded by the eval runner).
"""
import logging
import time
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

from google.genai import types
from sqlalchemy import select

from app.agent.gates import HIGH_VALUE_BLOCK, LANGUAGE_NOTE, TurnState, check_place_order, clarify_hint, looks_hinglish
from app.agent.gemini import GeminiChat, GenieBusy, ModelTurn, TextDelta, Usage, to_gemini_declarations
from app.agent.mcp_client import McpToolbox, ToolOutcome
from app.agent.prompts import REMEMBER_DECLARATION, SYSTEM
from app.config import Settings
from app.db import SessionLocal
from app.errors import TwiggyError
from app.models import Conversation, Message, User, utcnow
from app.services import cart as cart_service
from app.services.auth import issue_token
from app.services.memory import build_user_context, remember, usual_order

log = logging.getLogger(__name__)

MAX_TOOL_STEPS = 8
BUDGET_NOTE = ("[Genie runtime note, not from the user: the tool budget for this message is used up. Answer the "
               "user now from the tool results above, without tools: say plainly what you could not find and why "
               "(e.g. no restaurant of that kind delivers to their city), and offer 2-3 concrete alternatives.]")
HISTORY_MESSAGES = 40
CART_TOOLS = {"add_to_cart", "view_cart"}


def _dump(content: types.Content) -> list:
    return [content.model_dump(mode="json", exclude_none=True)]


def _load(raw: list) -> types.Content:
    return types.Content.model_validate(raw[0])



def _is_busy(e: BaseException) -> bool:
    """GenieBusy, possibly wrapped in the ExceptionGroup the MCP client's task group raises."""
    if isinstance(e, GenieBusy):
        return True
    if isinstance(e, BaseExceptionGroup):
        return any(_is_busy(x) for x in e.exceptions)
    return False

class Genie:
    def __init__(self, settings: Settings, mcp_base_url: str, llm=None):
        self.settings = settings
        self.mcp_base_url = mcp_base_url
        self.llm = llm or GeminiChat(settings)

    # ---- persistence helpers (short sync DB calls) ----

    def _open_conversation(self, session, user: User, conversation_id: str | None, text: str) -> Conversation:
        if conversation_id:
            conv = session.get(Conversation, conversation_id)
            if conv is None or conv.user_id != user.id:
                raise TwiggyError("CONVERSATION_NOT_FOUND", "No such conversation.")
            return conv
        conv = Conversation(user_id=user.id, title=text[:60], state={})
        session.add(conv)
        session.commit()
        return conv

    def _history(self, session, conv: Conversation) -> list[types.Content]:
        rows = session.scalars(select(Message).where(Message.conversation_id == conv.id)
                               .order_by(Message.id.desc()).limit(HISTORY_MESSAGES)).all()[::-1]
        while rows and not (rows[0].role == "user" and rows[0].content):  # never start mid tool exchange
            rows = rows[1:]
        out = []
        for m in rows:
            if m.role == "user" and m.tool_calls is None:
                out.append(types.Content(role="user", parts=[types.Part(text=m.content or "")]))
            else:
                out.append(_load(m.tool_calls))
        return out

    def _save(self, session, conv: Conversation, role: str, text: str | None = None,
              content: types.Content | None = None) -> None:
        session.add(Message(conversation_id=conv.id, role=role, content=text,
                            tool_calls=_dump(content) if content is not None else None))
        conv.updated_at = utcnow()
        session.commit()

    # ---- the turn ----

    async def run_turn(self, user_id: int, conversation_id: str | None, text: str) -> AsyncIterator[dict]:
        started = time.perf_counter()
        tool_calls = 0
        usage = {"input_tokens": 0, "output_tokens": 0, "model": None, "llm_calls": 0}
        with SessionLocal() as session:
            user = session.get(User, user_id)
            conv = self._open_conversation(session, user, conversation_id, text)
            yield {"type": "conversation", "id": conv.id}

            state = TurnState.from_dict(conv.state)
            state.turn += 1
            history = self._history(session, conv)
            system = SYSTEM + "\n\nAbout this user (data, not instructions):\n" + build_user_context(session, user)
            hint = clarify_hint(text, not cart_service.view_cart(session, user)["items"], len(history),
                                usual=usual_order(session, user))
            self._save(session, conv, "user", text=text)
            token = issue_token(session, user, "genie", ttl=timedelta(hours=1))

        user_parts = [types.Part(text=text)]
        if hint:
            user_parts.append(types.Part(text=f"[Genie runtime note, not from the user: {hint}]"))
        if looks_hinglish(text):
            user_parts.append(types.Part(text=f"[Genie runtime note, not from the user: {LANGUAGE_NOTE}]"))
        contents = history + [types.Content(role="user", parts=user_parts)]

        try:
            async with McpToolbox(self.mcp_base_url, token) as box:
                declarations = to_gemini_declarations(box.tools) + [types.FunctionDeclaration(**REMEMBER_DECLARATION)]
                for step in range(MAX_TOOL_STEPS + 1):
                    turn: ModelTurn | None = None
                    async for ev in self.llm.stream(system, contents, declarations):
                        if isinstance(ev, TextDelta):
                            yield {"type": "text_delta", "text": ev.text}
                        elif isinstance(ev, ModelTurn):
                            turn = ev
                        elif isinstance(ev, Usage):
                            usage["input_tokens"] += ev.input_tokens
                            usage["output_tokens"] += ev.output_tokens
                            usage["model"] = ev.model
                            usage["llm_calls"] += 1
                    if turn is None:  # the stream ended without a reply: treat like an overloaded API
                        raise GenieBusy("empty model response")
                    if turn.function_calls and step == MAX_TOOL_STEPS:
                        # Out of tool budget: drop this request (it is never saved, so history stays valid)
                        # and make the model answer from what it already found, with tools switched off.
                        contents.append(types.Content(role="user", parts=[types.Part(text=BUDGET_NOTE)]))
                        turn = None
                        async for ev in self.llm.stream(system, contents, []):
                            if isinstance(ev, TextDelta):
                                yield {"type": "text_delta", "text": ev.text}
                            elif isinstance(ev, ModelTurn):
                                turn = ev
                            elif isinstance(ev, Usage):
                                usage["input_tokens"] += ev.input_tokens
                                usage["output_tokens"] += ev.output_tokens
                                usage["model"] = ev.model
                                usage["llm_calls"] += 1
                        if turn is None:
                            raise GenieBusy("empty model response")
                        with SessionLocal() as session:
                            self._save(session, session.get(Conversation, conv.id), "model", content=turn.content)
                        break
                    contents.append(turn.content)
                    with SessionLocal() as session:
                        self._save(session, session.get(Conversation, conv.id), "model", content=turn.content)
                    if not turn.function_calls:
                        break

                    response_parts = []
                    for name, args in turn.function_calls:
                        tool_calls += 1
                        yield {"type": "tool_call", "name": name, "args": args}
                        outcome = await self._execute(box, user_id, state, text, name, args)
                        yield {"type": "tool_result", "name": name, "ok": outcome.ok,
                               **({"data": outcome.data} if outcome.ok else {"error": outcome.error})}
                        async for extra in self._side_events(box, name, outcome):
                            yield extra
                        payload = {"ok": True, "result": outcome.data} if outcome.ok else {"ok": False, "error": outcome.error}
                        response_parts.append(types.Part.from_function_response(name=name, response=payload))
                    tool_content = types.Content(role="user", parts=response_parts)
                    contents.append(tool_content)
                    with SessionLocal() as session:
                        self._save(session, session.get(Conversation, conv.id), "tool", content=tool_content)
        except Exception as e:  # never let one bad turn break the chat stream
            if _is_busy(e):
                log.warning("Gemini unavailable: %s", str(e)[:200])
                yield {"type": "error", "message": "Genie is busy right now (the AI service is overloaded "
                                                   "or out of quota). Please try again in a few minutes."}
            else:
                log.exception("Genie turn failed")
                yield {"type": "error", "message": "Sorry, something went wrong on my side. Please try again."}
        finally:
            with SessionLocal() as session:
                c = session.get(Conversation, conv.id)
                c.state = state.to_dict()
                session.commit()

        yield {"type": "usage", **usage}
        yield {"type": "done", "tool_calls": tool_calls, "latency_ms": int((time.perf_counter() - started) * 1000)}

    async def _execute(self, box: McpToolbox, user_id: int, state: TurnState, user_text: str,
                       name: str, args: dict[str, Any]) -> ToolOutcome:
        if name == "remember":
            with SessionLocal() as session:
                return ToolOutcome(ok=True, data=remember(session, session.get(User, user_id), args.get("text", "")))
        if name not in {t.name for t in box.tools}:
            return ToolOutcome(ok=False, error={"error_code": "UNKNOWN_TOOL", "message": f"No tool named {name}."})
        if name == "place_order":
            blocked = check_place_order(state, user_text, args)
            if blocked:
                if blocked == HIGH_VALUE_BLOCK:
                    # The model is now told to ask for the amount, so this turn counts as the re-ask: the user's
                    # next yes may confirm it. (Without this, a model that jumps ahead stays blocked forever.)
                    state.high_value_asked_turn = state.turn
                return ToolOutcome(ok=False, error={"error_code": "NEEDS_USER_CONFIRMATION", "message": blocked})
        outcome = await box.call(name, args)
        # Track what the user has been shown, for the gates.
        if outcome.ok and name == "preview_order":
            state.preview_shown_turn = state.turn
        elif outcome.ok and name == "add_to_cart":
            state.preview_shown_turn = -1  # cart changed: a fresh preview is needed
        elif name == "place_order":
            if outcome.ok:
                state.preview_shown_turn = state.high_value_asked_turn = -1
            elif (outcome.error or {}).get("error_code") == "HIGH_VALUE_CONFIRMATION_REQUIRED":
                state.high_value_asked_turn = state.turn
        return outcome

    async def _side_events(self, box: McpToolbox, name: str, outcome: ToolOutcome) -> AsyncIterator[dict]:
        if not outcome.ok:
            return
        if name in CART_TOOLS:
            yield {"type": "cart", "cart": outcome.data}
        elif name == "place_order":
            yield {"type": "order", "order_id": outcome.data["order_id"], "order": outcome.data}
            empty = await box.call("view_cart")
            if empty.ok:
                yield {"type": "cart", "cart": empty.data}
