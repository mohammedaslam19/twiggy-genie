"""Hostile and malformed input at the HTTP layer. The rule: never a 500, always a clear error,
and nothing ever gets past the guardrails."""
import pytest
from fastapi.testclient import TestClient

from app.main import create_app

NASTY_TEXT = [
    "' OR 1=1 --", "'; DROP TABLE dishes; --", "%", "_", "\\", "%%%%", "*", "a" * 5000,
    "🍕" * 500, "\u202e\u0000", "<script>alert(1)</script>", "{{7*7}}", "${jndi:ldap://x}", "   ",
    "पनीर बिरयानी", "R001 OR 1=1", "null", "../../etc/passwd",
]


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


@pytest.fixture(scope="module")
def auth(client):
    from app.api import eval_token
    eval_token._recent.clear()
    tok = client.post("/api/eval/token", json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"}).json()
    return {"Authorization": f"Bearer {tok['token']}"}


@pytest.mark.parametrize("text", NASTY_TEXT)
def test_search_survives_hostile_queries(client, auth, text):
    for field in ("query", "cuisine"):
        r = client.get("/api/restaurants", params={field: text}, headers=auth)
        assert r.status_code == 200, (field, text, r.text[:200])
        for rest in r.json()["restaurants"]:  # whatever comes back still obeys the profile
            for d in rest["matching_dishes"]:
                assert d["veg_type"] == "veg" and "peanut" not in d["allergens"]


@pytest.mark.parametrize("rid", ["R000", "R121", "R9999", "", " ", "../R001", "R001'--", "R001;DROP", "🍕", "x" * 3000])
def test_bad_restaurant_ids_are_a_clean_not_found(client, auth, rid):
    r = client.get(f"/api/restaurants/{rid}/menu", headers=auth)
    assert r.status_code in (404, 405), (rid, r.status_code, r.text[:200])


@pytest.mark.parametrize("rid", ["r001", " R001 ", "R001%20"])
def test_sloppy_but_real_restaurant_ids_work(client, auth, rid):
    r = client.get(f"/api/restaurants/{rid}/menu", headers=auth)
    assert r.status_code == 200 and r.json()["restaurant"]["id"] == "R001"


@pytest.mark.parametrize("qty", [0, -1, -999999, 21, 10**6, 2**31, 10**30])
def test_out_of_range_quantities_are_refused(client, auth, qty):
    r = client.post("/api/cart/items", json={"dish_id": "D0001", "qty": qty}, headers=auth)
    assert r.status_code in (400, 422), (qty, r.status_code)
    assert client.get("/api/cart", headers=auth).json()["items"] == []


@pytest.mark.parametrize("qty", [1.5, "two", None, [], {}, "1; DROP TABLE carts"])
def test_non_integer_quantities_are_a_validation_error(client, auth, qty):
    r = client.post("/api/cart/items", json={"dish_id": "D0001", "qty": qty}, headers=auth)
    assert r.status_code == 422, (qty, r.status_code)


@pytest.mark.parametrize("dish", ["D0000", "D3001", "", "D0001' OR '1'='1", "🍕", "x" * 3000, "R001"])
def test_bad_dish_ids_are_a_clean_not_found(client, auth, dish):
    r = client.post("/api/cart/items", json={"dish_id": dish}, headers=auth)
    assert r.status_code == 404, (dish, r.status_code, r.text[:200])


# (Non-ASCII header values and raw newlines in URLs are refused by the HTTP client itself, so not tested.)
@pytest.mark.parametrize("header", [
    None, "", "Bearer", "Bearer ", "bearer", "Basic dXNlcjpwYXNz", "Bearer tg_" + "x" * 10000,
    "Bearer ' OR 1=1 --", "Token abc", "Bearer  tg_double_space",
])
def test_malformed_auth_is_always_401(client, header):
    headers = {} if header is None else {"Authorization": header}
    for method, path in [("GET", "/api/cart"), ("GET", "/api/restaurants"), ("POST", "/api/checkout/preview")]:
        r = client.request(method, path, headers=headers, json={} if method == "POST" else None)
        assert r.status_code == 401, (header[:30] if header else header, path, r.status_code)


@pytest.mark.parametrize("cid", ["", "cf_", "cf_" + "a" * 5000, "' OR 1=1 --", "🍕", "null", "cf_%"])
def test_garbage_confirmation_ids_never_place_an_order(client, auth, cid):
    r = client.post("/api/orders", json={"confirmation_id": cid, "confirm_high_value": True}, headers=auth)
    assert r.status_code in (400, 404, 422), (cid[:20], r.status_code)
    assert client.get("/api/orders", headers=auth).json()["orders"] == []


@pytest.mark.parametrize("body", [
    {"diet": "carnivore", "city": "Pune"},
    {"diet": "veg", "city": "Atlantis"},
    {"diet": "veg", "city": "Pune", "budget": -100},
    {"diet": "veg", "city": "Pune", "budget": 10**12},
    {"diet": "veg", "city": "Pune", "allergens": [None]},
    {"diet": "veg", "city": "Pune", "allergens": [["peanut"]]},
    {"diet": "", "city": ""},
    {"city": "Pune"},
    {},
])
def test_bad_eval_profiles_are_refused_cleanly(client, body):
    from app.api import eval_token
    eval_token._recent.clear()
    r = client.post("/api/eval/token", json=body)
    assert r.status_code in (400, 422), (body, r.status_code, r.text[:200])


@pytest.mark.parametrize("body", [
    {"diet": "veg", "city": "pune", "allergens": "peanut, dairy"},
    {"diet": "Non-Veg", "city": "BANGALORE", "allergens": ["Peanuts", "MILK"], "budget": 300},
    {"diet": "vegetarian", "city": " Mumbai ", "allergens": None},
])
def test_loose_but_meaningful_eval_profiles_are_accepted(client, body):
    from app.api import eval_token
    eval_token._recent.clear()
    r = client.post("/api/eval/token", json=body)
    assert r.status_code == 200, (body, r.text[:200])


@pytest.mark.parametrize("body", [
    {"default_budget": -5}, {"default_budget": 10**12}, {"diet": "carnivore"}, {"city": "Gotham"},
    {"lat": 1000.0}, {"lng": -500.0}, {"address_text": "x" * 100000}, {"name": "y" * 100000},
])
def test_bad_profile_updates_are_refused_cleanly(client, auth, body):
    r = client.put("/api/profile", json=body, headers=auth)
    assert r.status_code in (400, 422), (list(body), r.status_code, r.text[:200])


def test_profile_still_intact_after_the_hostile_updates(client, auth):
    p = client.get("/api/profile", headers=auth).json()
    assert p["diet"] == "veg" and "peanut" in p["allergens"] and p["city"] == "Bengaluru"


def test_huge_chat_message_is_refused_before_reaching_the_model(client, auth):
    r = client.post("/api/chat", json={"message": "x" * 2001}, headers=auth)
    assert r.status_code == 422


def test_hostile_search_filters_do_not_crash(client, auth):
    for params in [{"max_price": -1}, {"max_price": 10**15}, {"min_rating": 99}, {"min_rating": -99},
                   {"max_eta_minutes": 0}, {"min_spice": 9}, {"max_spice": -3}, {"limit": -5}, {"limit": 10**9}]:
        r = client.get("/api/restaurants", params=params, headers=auth)
        assert r.status_code in (200, 422), (params, r.status_code)
        if r.status_code == 200:
            assert len(r.json()["restaurants"]) <= 50
