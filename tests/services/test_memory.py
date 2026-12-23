from datetime import datetime, timezone

from app.services.cart import add_to_cart
from app.services.checkout import place_order, preview_order
from app.services.memory import build_user_context, remember

NOW = datetime(2026, 12, 22, 7, 0, tzinfo=timezone.utc)  # 12:30 IST, lunch


def _order(db, user, dish="D0001"):
    add_to_cart(db, user, dish)
    p = preview_order(db, user, now=NOW)
    place_order(db, user, p["confirmation_id"], now=NOW)


def test_context_has_profile_and_time(db, make_user):
    u = make_user(diet="veg", allergens=["peanut"], city="Bengaluru", budget=400)
    ctx = build_user_context(db, u, NOW)
    assert "veg" in ctx and "peanut" in ctx and "Bengaluru" in ctx and "400" in ctx
    assert "lunch" in ctx.lower()


def test_usual_after_two_orders_from_same_restaurant(db, make_user):
    u = make_user(diet="nonveg")
    _order(db, u)
    assert "usual" not in build_user_context(db, u, NOW).lower()
    _order(db, u)
    ctx = build_user_context(db, u, NOW)
    assert "usual" in ctx.lower() and "Chaat Hub 1" in ctx and "Mysore Masala Dosa" in ctx


def test_remembered_preferences_appear(db, make_user):
    u = make_user()
    remember(db, u, "Likes it less spicy")
    assert "Likes it less spicy" in build_user_context(db, u, NOW)


def test_usual_order_needs_two_orders_from_one_restaurant(db, make_user):
    from app.services.memory import usual_order
    u = make_user(diet="nonveg")
    _order(db, u)
    assert usual_order(db, u) is None
    _order(db, u)
    assert usual_order(db, u) == "Mysore Masala Dosa from Chaat Hub 1"
