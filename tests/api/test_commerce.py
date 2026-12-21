import json

import pytest
from fastapi.testclient import TestClient

from app.api import tracking
from app.config import get_settings
from app.main import create_app


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app()) as c:
        yield c


def _token(client, **profile):
    body = {"diet": "nonveg", "allergens": [], "city": "Bengaluru", **profile}
    return client.post("/api/eval/token", json=body).json()["token"]


def _h(t):
    return {"Authorization": f"Bearer {t}"}


def _place(client, t):
    assert client.post("/api/cart/items", headers=_h(t), json={"dish_id": "D0001", "qty": 1}).status_code == 200
    p = client.post("/api/checkout/preview", headers=_h(t), json={}).json()
    r = client.post("/api/orders", headers=_h(t), json={"confirmation_id": p["confirmation_id"]})
    assert r.status_code == 200, r.text
    return r.json()["order_id"]


def test_full_rest_flow(client):
    t = _token(client)
    res = client.get("/api/restaurants", headers=_h(t), params={"query": "dosa", "max_price": 400}).json()
    assert res["restaurants"]
    menu = client.get("/api/restaurants/R001/menu", headers=_h(t)).json()
    assert any(d["id"] == "D0001" for d in menu["dishes"])
    order_id = _place(client, t)
    o = client.get(f"/api/orders/{order_id}", headers=_h(t)).json()
    assert o["status"] in ("PLACED", "ACCEPTED") and o["total"] == 343
    assert [x["order_id"] for x in client.get("/api/orders", headers=_h(t)).json()["orders"]] == [order_id]
    assert client.get("/api/cart", headers=_h(t)).json()["items"] == []


def test_guardrail_errors_use_envelope(client):
    t = _token(client, diet="veg", allergens=["peanut"])
    r = client.post("/api/cart/items", headers=_h(t), json={"dish_id": "D0010"})
    assert r.status_code == 400
    assert r.json()["ok"] is False and r.json()["error_code"] == "ALLERGEN_VIOLATION"


def test_requires_token(client):
    assert client.get("/api/cart").status_code == 401
    assert client.get("/api/restaurants").status_code == 401


def test_other_users_order_is_404(client):
    order_id = _place(client, _token(client))
    r = client.get(f"/api/orders/{order_id}", headers=_h(_token(client)))
    assert r.status_code == 404


def test_cancel_route(client):
    t = _token(client)
    order_id = _place(client, t)
    assert client.post(f"/api/orders/{order_id}/cancel", headers=_h(t)).json()["status"] == "CANCELLED"


def test_tracking_sse_streams_until_delivered(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "sim_speed", 100000.0)
    monkeypatch.setattr(tracking, "POLL_SECONDS", 0.05)
    t = _token(client)
    order_id = _place(client, t)
    statuses = []
    with client.stream("GET", f"/api/orders/{order_id}/events", params={"token": t}) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        for line in r.iter_lines():
            if line.startswith("data:"):
                statuses.append(json.loads(line[5:])["status"])
    assert statuses and statuses[-1] == "DELIVERED"


def test_tracking_sse_rejects_bad_token(client):
    order_id = _place(client, _token(client))
    assert client.get(f"/api/orders/{order_id}/events", params={"token": "tg_nope"}).status_code == 401
