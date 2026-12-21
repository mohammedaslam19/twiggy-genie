from datetime import datetime, timedelta, timezone

import pytest

from app.errors import TwiggyError
from app.models import Order
from app.services.cart import add_to_cart
from app.services.checkout import place_order, preview_order
from app.services.orders import cancel_order, list_orders, order_status, track_order

NOW = datetime(2026, 12, 22, 7, 0, tzinfo=timezone.utc)


@pytest.fixture
def order(db, make_user):
    u = make_user(diet="nonveg")
    add_to_cart(db, u, "D0001")  # prep 10 min
    p = preview_order(db, u, now=NOW)
    o = place_order(db, u, p["confirmation_id"], now=NOW)
    return u, db.get(Order, o["order_id"])


def at(seconds):
    return NOW + timedelta(seconds=seconds)


def test_lifecycle_at_sim_speed_10(order):
    _, o = order
    assert o.sim_speed == 10 and o.max_prep_minutes == 10
    assert order_status(o, at(5))[0] == "PLACED"
    assert order_status(o, at(7))[0] == "ACCEPTED"        # +1 sim min = 6 s
    assert order_status(o, at(13))[0] == "PREPARING"      # +2 sim min = 12 s
    assert order_status(o, at(73))[0] == "OUT_FOR_DELIVERY"  # +12 sim min = 72 s
    delivered_at = max(o.eta_minutes, 13) * 6
    assert order_status(o, at(delivered_at - 1))[0] == "OUT_FOR_DELIVERY"
    status, timeline = order_status(o, at(delivered_at + 1))
    assert status == "DELIVERED"
    assert [t["status"] for t in timeline] == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def test_track_defaults_to_latest(db, order):
    u, o = order
    t = track_order(db, u, now=at(7))
    assert t["order_id"] == o.id and t["status"] == "ACCEPTED" and t["eta_remaining_minutes"] > 0


def test_track_other_users_order(db, order, make_user):
    _, o = order
    with pytest.raises(TwiggyError) as e:
        track_order(db, make_user(), o.id, now=at(7))
    assert e.value.code == "ORDER_NOT_FOUND"


def test_cancel_before_preparing(db, order):
    u, o = order
    assert cancel_order(db, u, o.id, now=at(7))["status"] == "CANCELLED"
    assert track_order(db, u, o.id, now=at(500))["status"] == "CANCELLED"


def test_cannot_cancel_once_preparing(db, order):
    u, o = order
    with pytest.raises(TwiggyError) as e:
        cancel_order(db, u, o.id, now=at(13))
    assert e.value.code == "CANNOT_CANCEL"


def test_list_orders(db, order):
    u, o = order
    assert [x["order_id"] for x in list_orders(db, u, now=at(7))] == [o.id]
