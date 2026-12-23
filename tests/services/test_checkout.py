from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.errors import TwiggyError
from app.models import Order
from app.services.cart import add_to_cart, view_cart
from app.services.checkout import place_order, preview_order

NOW = datetime(2026, 12, 22, 7, 0, tzinfo=timezone.utc)


def _code(fn, *a, **kw):
    with pytest.raises(TwiggyError) as e:
        fn(*a, **kw)
    return e.value.code


def _orders(db, user):
    return db.scalar(select(func.count()).select_from(Order).where(Order.user_id == user.id))


@pytest.fixture
def buyer(db, make_user):
    u = make_user(diet="nonveg", city="Bengaluru", budget=500)
    add_to_cart(db, u, "D0001")  # ₹343 from R001
    return u


def test_preview_then_place(db, buyer):
    p = preview_order(db, buyer, now=NOW)
    assert p["confirmation_id"].startswith("cf_")
    assert p["total"] == 343 and p["items"][0]["dish_id"] == "D0001"
    assert p["address"]["city"] == "Bengaluru"
    assert p["high_value"] is False and p["over_budget"] is False
    assert "confirm" in p["message"].lower()
    o = place_order(db, buyer, p["confirmation_id"], now=NOW + timedelta(seconds=30))
    assert o["status"] == "PLACED" and o["total"] == 343 and o["order_id"].startswith("ord_")
    assert view_cart(db, buyer)["items"] == []


def test_confirmation_is_single_use(db, buyer):
    cid = preview_order(db, buyer, now=NOW)["confirmation_id"]
    place_order(db, buyer, cid, now=NOW)
    assert _code(place_order, db, buyer, cid, now=NOW) == "CONFIRMATION_USED"
    assert _orders(db, buyer) == 1


def test_other_users_confirmation_rejected(db, buyer, make_user):
    cid = preview_order(db, buyer, now=NOW)["confirmation_id"]
    thief = make_user(diet="nonveg")
    add_to_cart(db, thief, "D0001")
    assert _code(place_order, db, thief, cid, now=NOW) == "CONFIRMATION_INVALID"
    assert _orders(db, thief) == 0 and _orders(db, buyer) == 0


def test_fake_confirmation_rejected(db, buyer):
    assert _code(place_order, db, buyer, "cf_fake", now=NOW) == "CONFIRMATION_INVALID"
    assert _code(place_order, db, buyer, "", now=NOW) == "CONFIRMATION_INVALID"


def test_confirmation_expires_after_5_minutes(db, buyer):
    cid = preview_order(db, buyer, now=NOW)["confirmation_id"]
    assert _code(place_order, db, buyer, cid, now=NOW + timedelta(seconds=301)) == "CONFIRMATION_EXPIRED"
    assert _orders(db, buyer) == 0


@pytest.mark.parametrize("edit", [
    lambda db, u: add_to_cart(db, u, "D0005"),                                  # add a dish
    lambda db, u: add_to_cart(db, u, "D0001", qty=3, set_qty=True),             # change qty
    lambda db, u: add_to_cart(db, u, "D0001", qty=0, set_qty=True),             # remove
    lambda db, u: add_to_cart(db, u, "D0026", replace_cart=True),               # replace cart
], ids=["add", "qty", "remove", "replace"])
def test_cart_change_after_preview_invalidates(db, buyer, edit):
    cid = preview_order(db, buyer, now=NOW)["confirmation_id"]
    edit(db, buyer)
    assert _code(place_order, db, buyer, cid, now=NOW) == "CART_CHANGED"
    assert _orders(db, buyer) == 0


def test_high_value_needs_explicit_second_confirmation(db, make_user):
    u = make_user(diet="nonveg", budget=500)
    add_to_cart(db, u, "D0001", qty=6)  # 6 x 343 = 2058 > 2000
    p = preview_order(db, u, now=NOW)
    assert p["high_value"] is True and "2,000" in p["message"]
    assert _code(place_order, db, u, p["confirmation_id"], now=NOW) == "HIGH_VALUE_CONFIRMATION_REQUIRED"
    assert _orders(db, u) == 0
    o = place_order(db, u, p["confirmation_id"], confirm_high_value=True, now=NOW)
    assert o["total"] == 2058


def test_max_total_enforced(db, buyer):
    assert _code(preview_order, db, buyer, max_total=300, now=NOW) == "OVER_REQUESTED_LIMIT"


def test_over_budget_is_warning_only(db, buyer):
    add_to_cart(db, buyer, "D0001")  # 686 > budget 500
    p = preview_order(db, buyer, now=NOW)
    assert p["over_budget"] is True and "budget" in p["message"].lower()


def test_empty_cart_cannot_preview(db, make_user):
    assert _code(preview_order, db, make_user(), now=NOW) == "CART_EMPTY"


def test_address_comes_from_profile_snapshot(db, buyer):
    p = preview_order(db, buyer, now=NOW)
    o = place_order(db, buyer, p["confirmation_id"], now=NOW)
    order = db.get(Order, o["order_id"])
    assert order.address_snapshot == p["address"]
    assert "Baker Street" not in str(order.address_snapshot)


def b_version(db, preview):
    from app.models import Confirmation
    return db.get(Confirmation, preview["confirmation_id"]).cart_version


def test_two_previews_placed_in_parallel_make_one_order(db, buyer):
    """Review finding: two previews of one cart, placed concurrently, must not both become orders."""
    from sqlalchemy import update
    from app.models import Cart
    from app.services.cart import get_cart
    preview_order(db, buyer, now=NOW)
    b = preview_order(db, buyer, now=NOW)
    cart = get_cart(db, buyer)
    assert cart.version == b_version(db, b)  # this request has read the cart at the previewed version
    cart_id = cart.id
    # Another request places preview A and bumps the cart version behind this session's back.
    db.execute(update(Cart).where(Cart.id == cart_id).values(version=Cart.version + 1),
               execution_options={"synchronize_session": False})
    assert _code(place_order, db, buyer, b["confirmation_id"], now=NOW) == "CART_CHANGED"
    assert _orders(db, buyer) == 0


def test_profile_change_after_preview_blocks_the_order(db, make_user):
    # The user turns vegetarian after previewing a chicken dish: the old preview must not place it.
    u = make_user(diet="nonveg", budget=500)
    add_to_cart(db, u, "D0002")  # Chettinad Chicken
    cid = preview_order(db, u, now=NOW)["confirmation_id"]
    u.diet = "veg"
    db.commit()
    assert _code(place_order, db, u, cid, now=NOW) == "DIET_VIOLATION"
    assert _orders(db, u) == 0


def test_new_allergen_after_preview_blocks_the_order(db, make_user):
    u = make_user(diet="veg", budget=500)
    add_to_cart(db, u, "D0003")  # Rava Upma: gluten, tree_nut
    cid = preview_order(db, u, now=NOW)["confirmation_id"]
    u.allergens = ["tree_nut"]
    db.commit()
    assert _code(place_order, db, u, cid, now=NOW) == "ALLERGEN_VIOLATION"
    assert _orders(db, u) == 0
