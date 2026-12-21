"""Genie chat over Server-Sent Events, plus the user's saved conversations."""
import json
import time
from collections import defaultdict, deque
from functools import lru_cache

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.genie import Genie
from app.api.deps import current_user
from app.config import get_settings
from app.db import get_db
from app.errors import TwiggyError
from app.models import Conversation, Message, User

router = APIRouter(prefix="/api", tags=["chat"])
_recent: dict[int, deque] = defaultdict(deque)


@lru_cache
def _default_genie() -> Genie:
    s = get_settings()
    return Genie(s, s.internal_base_url)


def get_genie() -> Genie:
    return _default_genie()


def _rate_limit(user_id: int) -> None:
    limit = get_settings().chat_rate_limit_per_min
    now = time.monotonic()
    q = _recent[user_id]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= limit:
        raise TwiggyError("RATE_LIMITED", f"Too many messages: max {limit} per minute.",
                          hint="Wait a few seconds and try again.")
    q.append(now)


def _owned(db: Session, user: User, conversation_id: str) -> Conversation:
    conv = db.get(Conversation, conversation_id)
    if conv is None or conv.user_id != user.id:
        raise TwiggyError("CONVERSATION_NOT_FOUND", "No such conversation.")
    return conv


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = None


@router.post("/chat")
def chat(body: ChatIn, user: User = Depends(current_user), db: Session = Depends(get_db),
         genie: Genie = Depends(get_genie)):
    if body.conversation_id:
        _owned(db, user, body.conversation_id)  # 404 before streaming starts
    _rate_limit(user.id)
    user_id = user.id

    async def stream():
        async for event in genie.run_turn(user_id, body.conversation_id, body.message):
            yield f"event: {event['type']}\ndata: {json.dumps(event, default=str)}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/conversations")
def conversations(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Conversation).where(Conversation.user_id == user.id)
                      .order_by(Conversation.updated_at.desc()).limit(50)).all()
    return {"conversations": [{"id": c.id, "title": c.title, "updated_at": c.updated_at.isoformat()} for c in rows]}


def _display(m: Message) -> dict:
    if m.role == "user" and m.tool_calls is None:
        return {"role": "user", "text": m.content, "tool_calls": []}
    parts = (m.tool_calls or [{}])[0].get("parts", [])
    if m.role == "tool":
        return {"role": "tool", "text": "", "tool_calls": [],
                "tool_results": [{"name": p["function_response"]["name"],
                                  "ok": p["function_response"].get("response", {}).get("ok", True)}
                                 for p in parts if "function_response" in p]}
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    calls = [{"name": p["function_call"]["name"], "args": p["function_call"].get("args", {})}
             for p in parts if "function_call" in p]
    return {"role": "model", "text": text, "tool_calls": calls}


@router.get("/conversations/{conversation_id}/messages")
def messages(conversation_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _owned(db, user, conversation_id)
    rows = db.scalars(select(Message).where(Message.conversation_id == conversation_id).order_by(Message.id)).all()
    return {"messages": [_display(m) for m in rows]}
