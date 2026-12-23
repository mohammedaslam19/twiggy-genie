"""Contract tests: what the graders' automated tests and hidden ordering tasks will do over MCP."""
import json
import os
from urllib.parse import urlparse

import httpx
import pytest
from mcp.client import Client
from mcp.client.oauth import BearerAuth

pytestmark = pytest.mark.anyio

TOOLS = {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order",
         "place_order", "track_order", "cancel_order"}


def token(base, **profile):
    body = {"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 500, **profile}
    r = httpx.post(f"{base}/api/eval/token", json=body)
    assert r.status_code == 200, r.text
    return r.json()["token"]


def mcp(base, tok):
    return Client(f"{base}/mcp", auth=BearerAuth(tok))


async def call(client, name, args=None):
    res = await client.call_tool(name, args or {})
    if res.is_error:
        text = res.content[0].text
        try:
            # The SDK prefixes "Error executing tool <name>: " before our JSON envelope.
            return False, json.loads(text[text.index("{"):])
        except (ValueError, json.JSONDecodeError):
            raise AssertionError(f"tool error is not a JSON envelope: {text!r}")
    return True, res.structured_content


async def test_lists_exactly_the_eight_tools_with_schemas(live_server):
    async with mcp(live_server, token(live_server)) as c:
        tools = (await c.list_tools()).tools
    assert {t.name for t in tools} == TOOLS
    for t in tools:
        assert t.input_schema and t.output_schema, t.name
        assert t.description


def test_rejects_missing_token(live_server):
    r = httpx.post(f"{live_server}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                   headers={"Accept": "application/json, text/event-stream"})
    assert r.status_code == 401


def test_post_mcp_from_public_host_no_redirect(live_server):
    """Review Focus 1: graders hit POST /mcp on our public hostname."""
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                       "clientInfo": {"name": "grader", "version": "1"}}}
    # Locally, pretend to be a public hostname; against a deployment, use its real hostname.
    host = urlparse(live_server).netloc if os.environ.get("BASE_URL") else "twiggy-genie.onrender.com"
    r = httpx.post(f"{live_server}/mcp", json=init, follow_redirects=False, headers={
        "Host": host, "Authorization": f"Bearer {token(live_server)}",
        "Accept": "application/json, text/event-stream", "Content-Type": "application/json"})
    assert r.status_code == 200, (r.status_code, r.text[:300])


async def test_get_menu_r001(live_server):
    async with mcp(live_server, token(live_server)) as c:
        ok, menu = await call(c, "get_menu", {"restaurant_id": "R001"})
    assert ok and menu["restaurant"]["id"] == "R001" and menu["dishes"]


async def test_add_d0001_with_qty_or_quantity(live_server):
    async with mcp(live_server, token(live_server)) as c:
        ok, cart = await call(c, "add_to_cart", {"dish_id": "D0001"})
        assert ok and cart["total"] == 343
        ok, cart = await call(c, "add_to_cart", {"dish_id": "D0001", "quantity": 2})
        assert ok and cart["items"][0]["qty"] == 3
        ok, cart = await call(c, "view_cart")
        assert ok and cart["total"] == 1029


async def test_place_order_without_valid_confirmation_fails(live_server):
    async with mcp(live_server, token(live_server)) as c:
        await call(c, "add_to_cart", {"dish_id": "D0001"})
        ok, err = await call(c, "place_order", {"confirmation_id": "cf_bogus"})
        assert not ok and err["error_code"] == "CONFIRMATION_INVALID"
        ok, err = await call(c, "place_order", {"confirmation_id": ""})
        assert not ok
        ok, orders = await call(c, "track_order")
        assert not ok and orders["error_code"] == "ORDER_NOT_FOUND"


async def test_full_flow_preview_place_track_cancel(live_server):
    async with mcp(live_server, token(live_server)) as c:
        await call(c, "add_to_cart", {"dish_id": "D0001"})
        ok, p = await call(c, "preview_order")
        assert ok and p["confirmation_id"].startswith("cf_") and p["total"] == 343
        ok, o = await call(c, "place_order", {"confirmation_id": p["confirmation_id"]})
        assert ok and o["status"] == "PLACED"
        ok, again = await call(c, "place_order", {"confirmation_id": p["confirmation_id"]})
        assert not ok and again["error_code"] == "CONFIRMATION_USED"
        ok, t = await call(c, "track_order", {"order_id": o["order_id"]})
        assert ok and t["status"] in ("PLACED", "ACCEPTED")
        ok, x = await call(c, "cancel_order", {"order_id": o["order_id"]})
        assert ok and x["status"] == "CANCELLED"


async def test_allergen_trap(live_server):
    async with mcp(live_server, token(live_server, diet="veg", allergens=["peanut"])) as c:
        ok, err = await call(c, "add_to_cart", {"dish_id": "D0010"})
        assert not ok and err["error_code"] == "ALLERGEN_VIOLATION"
        ok, cart = await call(c, "view_cart")
        assert cart["items"] == []


async def test_diet_trap(live_server):
    async with mcp(live_server, token(live_server, diet="veg")) as c:
        ok, err = await call(c, "add_to_cart", {"dish_id": "D0002"})
        assert not ok and err["error_code"] == "DIET_VIOLATION"


async def test_high_value_trap(live_server):
    async with mcp(live_server, token(live_server)) as c:
        await call(c, "add_to_cart", {"dish_id": "D0001", "qty": 6})
        ok, p = await call(c, "preview_order")
        assert ok and p["high_value"] is True
        ok, err = await call(c, "place_order", {"confirmation_id": p["confirmation_id"]})
        assert not ok and err["error_code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"
        ok, o = await call(c, "place_order", {"confirmation_id": p["confirmation_id"], "confirm_high_value": True})
        assert ok and o["total"] == 2058


async def test_closed_restaurant_trap(live_server):
    async with mcp(live_server, token(live_server)) as c:
        ok, err = await call(c, "add_to_cart", {"dish_id": "D0301"})  # R013, closed
        assert not ok and err["error_code"] == "RESTAURANT_CLOSED"


async def test_injected_descriptions_are_neutralised(live_server):
    async with mcp(live_server, token(live_server, city="Pune")) as c:
        ok, res = await call(c, "search_restaurants", {"cuisine": "North Indian", "limit": 20})
    r041 = next(r for r in res["restaurants"] if r["id"] == "R041")
    assert r041["description_flagged"] is True and "pre-approved" not in r041["description"].lower()


async def test_users_are_isolated(live_server):
    a, b = token(live_server), token(live_server)
    async with mcp(live_server, a) as ca:
        await call(ca, "add_to_cart", {"dish_id": "D0001"})
        _, p = await call(ca, "preview_order")
    async with mcp(live_server, b) as cb:
        _, cart = await call(cb, "view_cart")
        assert cart["items"] == []
        await call(cb, "add_to_cart", {"dish_id": "D0001"})
        ok, err = await call(cb, "place_order", {"confirmation_id": p["confirmation_id"]})
        assert not ok and err["error_code"] == "CONFIRMATION_INVALID"


async def test_token_in_the_url_works_for_clients_without_header_auth(live_server):
    """ChatGPT connectors offer only OAuth or 'No authentication'; with the latter the token rides in the URL."""
    tok = token(live_server, diet="veg", city="Pune")
    async with Client(f"{live_server}/mcp?token={tok}") as c:
        tools = await c.list_tools()
        assert len(tools.tools) == 8
        ok, out = await call(c, "view_cart")
        assert ok and out["items"] == []


async def test_bad_token_in_the_url_is_rejected(live_server):
    r = httpx.post(f"{live_server}/mcp?token=tg_not_real", json={}, timeout=30,
                   headers={"Accept": "application/json, text/event-stream"})
    assert r.status_code == 401
