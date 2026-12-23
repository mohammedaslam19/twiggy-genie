"""Races, through a real HTTP server. Locally this runs on SQLite; with BASE_URL=https://... it runs
the same races against the deployed app on Postgres.

The invariants: one confirmation id places at most one order; one previewed cart becomes at most
one order; concurrent edits to a cart never lose an update; parallel users never see each other's data;
and no race ever surfaces as a 500.
"""
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

THREADS = 20


@pytest.fixture(autouse=True)
def _no_eval_rate_limit_carryover():
    from app.api import eval_token
    eval_token._recent.clear()


def _user(base, diet="nonveg", city="Bengaluru", allergens=()):
    r = httpx.post(f"{base}/api/eval/token", json={"diet": diet, "city": city, "allergens": list(allergens)},
                   timeout=60)
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _parallel(n, fn):
    with ThreadPoolExecutor(max_workers=n) as pool:
        return list(pool.map(lambda i: fn(i), range(n)))


def _no_5xx(responses):
    bad = [(r.status_code, r.text[:200]) for r in responses if r.status_code >= 500]
    assert not bad, bad


def test_one_confirmation_id_fired_twenty_times_at_once_places_one_order(live_server):
    h = _user(live_server)
    httpx.post(f"{live_server}/api/cart/items", json={"dish_id": "D0001"}, headers=h, timeout=60).raise_for_status()
    cid = httpx.post(f"{live_server}/api/checkout/preview", json={}, headers=h, timeout=60).json()["confirmation_id"]

    with httpx.Client(timeout=60) as c:
        rs = _parallel(THREADS, lambda i: c.post(f"{live_server}/api/orders", json={"confirmation_id": cid}, headers=h))
    _no_5xx(rs)
    assert sum(r.status_code == 200 for r in rs) == 1, [r.status_code for r in rs]
    assert len(httpx.get(f"{live_server}/api/orders", headers=h, timeout=60).json()["orders"]) == 1


def test_five_previews_of_one_cart_placed_at_once_make_one_order(live_server):
    h = _user(live_server)
    httpx.post(f"{live_server}/api/cart/items", json={"dish_id": "D0001"}, headers=h, timeout=60).raise_for_status()
    cids = [httpx.post(f"{live_server}/api/checkout/preview", json={}, headers=h, timeout=60).json()["confirmation_id"]
            for _ in range(5)]
    with httpx.Client(timeout=60) as c:
        rs = _parallel(5, lambda i: c.post(f"{live_server}/api/orders", json={"confirmation_id": cids[i]}, headers=h))
    _no_5xx(rs)
    assert sum(r.status_code == 200 for r in rs) == 1, [r.status_code for r in rs]
    assert len(httpx.get(f"{live_server}/api/orders", headers=h, timeout=60).json()["orders"]) == 1


def test_parallel_adds_of_the_same_dish_never_lose_an_update(live_server):
    """20 taps on "+1" at once: the cart must end with exactly as many as were accepted."""
    h = _user(live_server)
    with httpx.Client(timeout=60) as c:
        rs = _parallel(THREADS, lambda i: c.post(f"{live_server}/api/cart/items",
                                                 json={"dish_id": "D0001", "qty": 1}, headers=h))
    _no_5xx(rs)
    accepted = sum(r.status_code == 200 for r in rs)
    items = httpx.get(f"{live_server}/api/cart", headers=h, timeout=60).json()["items"]
    assert accepted >= 1
    assert items[0]["qty"] == accepted, (items[0]["qty"], accepted, sorted({r.status_code for r in rs}))


def test_cart_change_racing_place_order_never_orders_an_unseen_cart(live_server):
    """place_order and add_to_cart at the same moment: either the order is exactly the preview, or it fails."""
    h = _user(live_server)
    httpx.post(f"{live_server}/api/cart/items", json={"dish_id": "D0001"}, headers=h, timeout=60).raise_for_status()
    preview = httpx.post(f"{live_server}/api/checkout/preview", json={}, headers=h, timeout=60).json()

    def act(i):
        if i % 2:
            return c.post(f"{live_server}/api/cart/items", json={"dish_id": "D0005"}, headers=h)
        return c.post(f"{live_server}/api/orders", json={"confirmation_id": preview["confirmation_id"]}, headers=h)

    with httpx.Client(timeout=60) as c:
        rs = _parallel(10, act)
    _no_5xx(rs)
    placed = httpx.get(f"{live_server}/api/orders", headers=h, timeout=60).json()["orders"]
    assert len(placed) <= 1
    if placed:
        assert placed[0]["total"] == preview["total"]
        assert [i["dish_id"] for i in placed[0]["items"]] == ["D0001"]


def test_thirty_users_ordering_at_once_each_get_exactly_their_own_order(live_server):
    profiles = [("veg", "Bengaluru", ["peanut"]), ("nonveg", "Mumbai", []), ("jain", "Delhi", ["dairy"]),
                ("eggetarian", "Pune", ["gluten"]), ("veg", "Chennai", []), ("nonveg", "Hyderabad", ["shellfish"])]

    def flow(i):
        diet, city, allergens = profiles[i % len(profiles)]
        with httpx.Client(base_url=live_server, timeout=120) as c:
            h = _user(live_server, diet, city, allergens)
            found = c.get("/api/restaurants", headers=h).json()["restaurants"]
            assert found, (diet, city)
            dish = found[0]["matching_dishes"][0]
            c.post("/api/cart/items", json={"dish_id": dish["id"]}, headers=h).raise_for_status()
            p = c.post("/api/checkout/preview", json={}, headers=h).json()
            o = c.post("/api/orders", json={"confirmation_id": p["confirmation_id"],
                                            "confirm_high_value": True}, headers=h)
            o.raise_for_status()
            mine = c.get("/api/orders", headers=h).json()["orders"]
            return dish, o.json(), mine

    results = _parallel(30, flow)
    order_ids = [o["order_id"] for _, o, _ in results]
    assert len(set(order_ids)) == 30
    for dish, order, mine in results:
        assert [m["order_id"] for m in mine] == [order["order_id"]]  # sees only their own
        assert mine[0]["items"][0]["dish_id"] == dish["id"]
