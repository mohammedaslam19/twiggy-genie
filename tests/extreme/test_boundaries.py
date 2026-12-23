"""Exact edges: the Rs 2,000 line, the 5-minute expiry, the 20-per-line cap, the biggest possible cart,
and orders that belong to someone else."""
from datetime import datetime, timedelta, timezone

import pytest

from app.config import get_settings
from app.errors import TwiggyError
from app.services.cart import add_to_cart
from app.services.catalog import get_menu
from app.services.checkout import place_order, preview_order
from app.services.orders import cancel_order, track_order

NOW = datetime(2026, 12, 23, 7, 0, tzinfo=timezone.utc)


def _code(fn, *a, **kw):
    with pytest.raises(TwiggyError) as e:
        fn(*a, **kw)
    return e.value.code


@pytest.fixture
def six_dosas(db, make_user):
    u = make_user(diet="nonveg", budget=500)
    add_to_cart(db, u, "D0001", qty=6)  # 6 x 343 = 2058
    return u


def test_total_exactly_at_the_threshold_is_not_high_value(db, six_dosas, monkeypatch):
    monkeypatch.setattr(get_settings(), "high_value_threshold", 2058)
    p = preview_order(db, six_dosas, now=NOW)
    assert p["high_value"] is False
    assert place_order(db, six_dosas, p["confirmation_id"], now=NOW)["status"] == "PLACED"


def test_one_rupee_over_the_threshold_needs_the_second_confirmation(db, six_dosas, monkeypatch):
    monkeypatch.setattr(get_settings(), "high_value_threshold", 2057)
    p = preview_order(db, six_dosas, now=NOW)
    assert p["high_value"] is True
    assert _code(place_order, db, six_dosas, p["confirmation_id"], now=NOW) == "HIGH_VALUE_CONFIRMATION_REQUIRED"
    assert place_order(db, six_dosas, p["confirmation_id"], confirm_high_value=True, now=NOW)["status"] == "PLACED"


def test_confirmation_is_valid_at_exactly_five_minutes(db, six_dosas):
    cid = preview_order(db, six_dosas, now=NOW)["confirmation_id"]
    ttl = timedelta(seconds=get_settings().confirmation_ttl_s)
    assert place_order(db, six_dosas, cid, confirm_high_value=True, now=NOW + ttl)["status"] == "PLACED"


def test_confirmation_is_dead_one_microsecond_after_five_minutes(db, six_dosas):
    cid = preview_order(db, six_dosas, now=NOW)["confirmation_id"]
    late = NOW + timedelta(seconds=get_settings().confirmation_ttl_s, microseconds=1)
    assert _code(place_order, db, six_dosas, cid, confirm_high_value=True, now=late) == "CONFIRMATION_EXPIRED"


def test_quantity_cap_is_exactly_twenty_per_line(db, make_user):
    u = make_user(diet="nonveg")
    cap = get_settings().max_qty_per_line
    assert add_to_cart(db, u, "D0001", qty=cap, set_qty=True)["items"][0]["qty"] == cap
    assert _code(add_to_cart, db, u, "D0001", qty=1) == "INVALID_QUANTITY"
    assert _code(add_to_cart, db, u, "D0001", qty=cap + 1, set_qty=True) == "INVALID_QUANTITY"
    assert add_to_cart(db, u, "D0001", qty=0, set_qty=True)["items"] == []


def test_biggest_possible_cart_previews_and_places_with_the_exact_total(db, make_user):
    """Every dish of a restaurant at the max quantity: totals, the high-value rule and the order all hold."""
    u = make_user(diet="nonveg", budget=500)
    dishes = get_menu(db, u, "R001")["dishes"]
    cap = get_settings().max_qty_per_line
    for d in dishes:
        add_to_cart(db, u, d["id"], qty=cap)
    expected = sum(d["price"] * cap for d in dishes)
    p = preview_order(db, u, now=NOW)
    assert len(p["items"]) == len(dishes) == 25
    assert p["total"] == expected and p["high_value"] and p["over_budget"]
    o = place_order(db, u, p["confirmation_id"], confirm_high_value=True, now=NOW)
    assert o["total"] == expected
    tracked = track_order(db, u, o["order_id"], now=NOW)
    assert sum(i["price"] * i["qty"] for i in tracked["items"]) == expected


def test_max_total_limit_is_inclusive(db, six_dosas):
    assert preview_order(db, six_dosas, max_total=2058, now=NOW)["total"] == 2058
    assert _code(preview_order, db, six_dosas, max_total=2057, now=NOW) == "OVER_REQUESTED_LIMIT"


@pytest.fixture
def placed(db, make_user):
    u = make_user(diet="nonveg")
    add_to_cart(db, u, "D0001")
    o = place_order(db, u, preview_order(db, u, now=NOW)["confirmation_id"], now=NOW)
    return u, o["order_id"]


def test_someone_elses_order_cannot_be_tracked_or_cancelled(db, make_user, placed):
    owner, oid = placed
    stranger = make_user(diet="nonveg")
    assert _code(track_order, db, stranger, oid, now=NOW) == "ORDER_NOT_FOUND"
    assert _code(cancel_order, db, stranger, oid, now=NOW) == "ORDER_NOT_FOUND"
    assert track_order(db, owner, oid, now=NOW)["status"] != "CANCELLED"


def test_cancel_twice_is_harmless(db, placed):
    u, oid = placed
    assert cancel_order(db, u, oid, now=NOW)["status"] == "CANCELLED"
    assert cancel_order(db, u, oid, now=NOW)["status"] == "CANCELLED"


def test_a_delivered_order_cannot_be_cancelled(db, placed):
    u, oid = placed
    later = NOW + timedelta(days=1)
    assert track_order(db, u, oid, now=later)["status"] == "DELIVERED"
    assert _code(cancel_order, db, u, oid, now=later) == "CANNOT_CANCEL"


@pytest.mark.parametrize("oid", ["", "ord_", "ord_' OR 1=1", "x" * 5000, "🍕"])
def test_garbage_order_ids_are_not_found(db, placed, oid):
    u, _ = placed
    assert _code(cancel_order, db, u, oid, now=NOW) == "ORDER_NOT_FOUND"
