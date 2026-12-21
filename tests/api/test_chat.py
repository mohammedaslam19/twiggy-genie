import json

import pytest
from fastapi.testclient import TestClient

from app.agent.genie import Genie
from app.api import chat
from app.config import get_settings
from app.main import create_app
from tests.agent.test_genie import FakeLLM


def _events(resp):
    out = []
    for block in resp.text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        out.append((lines.get("event"), json.loads(lines.get("data", "{}"))))
    return out


@pytest.fixture
def client(live_server):
    app = create_app()
    llm = FakeLLM([])
    app.dependency_overrides[chat.get_genie] = lambda: Genie(get_settings(), live_server, llm=llm)
    with TestClient(app) as c:
        c.llm = llm
        yield c


def _token(c):
    return c.post("/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Pune"}).json()["token"]


def test_chat_streams_events_and_continues_conversation(client):
    h = {"Authorization": f"Bearer {_token(client)}"}
    client.llm.script += [[("call", "search_restaurants", {"query": "vada pav"})], [("text", "Found some!")],
                          [("text", "Sure.")]]
    r = client.post("/api/chat", headers=h, json={"message": "vada pav please"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    events = _events(r)
    kinds = [k for k, _ in events]
    assert kinds[0] == "conversation" and "tool_call" in kinds and "text_delta" in kinds and kinds[-1] == "done"
    conv = events[0][1]["id"]

    r2 = client.post("/api/chat", headers=h, json={"conversation_id": conv, "message": "thanks"})
    assert _events(r2)[0][1]["id"] == conv
    convs = client.get("/api/conversations", headers=h).json()["conversations"]
    assert [c["id"] for c in convs] == [conv]
    msgs = client.get(f"/api/conversations/{conv}/messages", headers=h).json()["messages"]
    assert msgs[0] == {"role": "user", "text": "vada pav please", "tool_calls": []}
    assert any(m["tool_calls"] and m["tool_calls"][0]["name"] == "search_restaurants" for m in msgs)
    assert msgs[-1]["role"] == "model" and msgs[-1]["text"] == "Sure."


def test_other_users_conversation_is_404(client):
    a = {"Authorization": f"Bearer {_token(client)}"}
    b = {"Authorization": f"Bearer {_token(client)}"}
    client.llm.script += [[("text", "Hi!")]]
    conv = _events(client.post("/api/chat", headers=a, json={"message": "hi"}))[0][1]["id"]
    assert client.get(f"/api/conversations/{conv}/messages", headers=b).status_code == 404
    assert client.post("/api/chat", headers=b, json={"conversation_id": conv, "message": "x"}).status_code == 404


def test_rate_limit(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "chat_rate_limit_per_min", 2)
    h = {"Authorization": f"Bearer {_token(client)}"}
    client.llm.script += [[("text", "1")], [("text", "2")]]
    assert client.post("/api/chat", headers=h, json={"message": "one"}).status_code == 200
    assert client.post("/api/chat", headers=h, json={"message": "two"}).status_code == 200
    r = client.post("/api/chat", headers=h, json={"message": "three"})
    assert r.status_code == 429 and r.json()["error_code"] == "RATE_LIMITED"


def test_chat_requires_auth(client):
    assert client.post("/api/chat", json={"message": "hi"}).status_code == 401
