import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app()) as c:
        yield c


def _email():
    return f"u{uuid.uuid4().hex[:10]}@example.com"


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_healthz(client):
    # Shows which database engine is in use (never the URL), so a deploy can be checked from outside.
    assert client.get("/healthz").json() == {"ok": True, "db": "sqlite"}


def test_eval_token_normalises_profile(client):
    r = client.post("/api/eval/token", json={"diet": "Veg", "allergens": ["Peanuts"], "city": "bangalore"})
    assert r.status_code == 200
    token = r.json()["token"]
    assert token.startswith("tg_")
    p = client.get("/api/profile", headers=_auth(token)).json()
    assert p["diet"] == "veg"
    assert p["allergens"] == ["peanut"]
    assert p["city"] == "Bengaluru"
    assert p["default_budget"] == 500
    assert p["lat"] == pytest.approx(12.968, abs=0.01)
    assert p["lng"] == pytest.approx(77.587, abs=0.01)


def test_eval_token_contract_shape(client):
    r = client.post("/api/eval/token", json={"diet": "jain", "allergens": [], "city": "Mumbai", "budget": 800})
    assert set(r.json()) == {"token"}
    p = client.get("/api/profile", headers=_auth(r.json()["token"])).json()
    assert p["default_budget"] == 800 and p["diet"] == "jain"


def test_eval_token_reports_unsupported_allergen(client):
    r = client.post("/api/eval/token", json={"diet": "veg", "allergens": ["sesame"], "city": "Pune"})
    p = client.get("/api/profile", headers=_auth(r.json()["token"])).json()
    assert p["allergens"] == []
    assert p["unsupported_allergens"] == ["sesame"]
    assert any("sesame" in w for w in p["warnings"])


def test_eval_token_unknown_city(client):
    r = client.post("/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Atlantis"})
    assert r.status_code == 422
    assert r.json()["error_code"] == "UNKNOWN_CITY"


def test_signup_login_roundtrip(client):
    email = _email()
    r = client.post("/api/auth/signup", json={
        "email": email, "password": "secret123", "name": "Asha", "city": "Delhi",
        "diet": "nonveg", "allergens": ["egg"], "default_budget": 600, "address_text": "CP, Delhi"})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["email"] == email
    r = client.post("/api/auth/login", json={"email": email.upper(), "password": "secret123"})
    assert r.status_code == 200
    p = client.get("/api/profile", headers=_auth(r.json()["token"])).json()
    assert p["allergens"] == ["egg"] and p["address_text"] == "CP, Delhi"


def test_login_wrong_password(client):
    email = _email()
    client.post("/api/auth/signup", json={"email": email, "password": "secret123", "city": "Delhi", "diet": "veg"})
    r = client.post("/api/auth/login", json={"email": email, "password": "nope-nope"})
    assert r.status_code == 401


def test_signup_duplicate_email(client):
    email = _email()
    body = {"email": email, "password": "secret123", "city": "Delhi", "diet": "veg"}
    assert client.post("/api/auth/signup", json=body).status_code == 200
    assert client.post("/api/auth/signup", json=body).status_code == 409


def test_signup_short_password(client):
    r = client.post("/api/auth/signup", json={"email": _email(), "password": "short", "city": "Delhi", "diet": "veg"})
    assert r.status_code == 422


def test_profile_requires_token(client):
    assert client.get("/api/profile").status_code == 401
    assert client.get("/api/profile", headers=_auth("tg_bogus")).status_code == 401


def test_tokens_are_isolated(client):
    a = client.post("/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Pune"}).json()["token"]
    b = client.post("/api/eval/token", json={"diet": "nonveg", "allergens": [], "city": "Chennai"}).json()["token"]
    assert client.get("/api/profile", headers=_auth(a)).json()["city"] == "Pune"
    assert client.get("/api/profile", headers=_auth(b)).json()["city"] == "Chennai"


def test_profile_update(client):
    t = client.post("/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Pune"}).json()["token"]
    r = client.put("/api/profile", headers=_auth(t), json={"diet": "jain", "allergens": ["gluten"], "default_budget": 900,
                                                            "city": "Mumbai", "address_text": "Bandra"})
    assert r.status_code == 200
    p = client.get("/api/profile", headers=_auth(t)).json()
    assert (p["diet"], p["allergens"], p["default_budget"], p["city"]) == ("jain", ["gluten"], 900, "Mumbai")
    assert p["lat"] == pytest.approx(19.059, abs=0.01)


def test_mcp_token(client):
    t = client.post("/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Pune"}).json()["token"]
    m = client.post("/api/profile/mcp-token", headers=_auth(t)).json()["token"]
    assert m != t
    assert client.get("/api/profile", headers=_auth(m)).json()["city"] == "Pune"
