import pytest

from app.errors import TwiggyError
from app.services.cart import add_to_cart, view_cart


def _code(fn, *a, **kw):
    with pytest.raises(TwiggyError) as e:
        fn(*a, **kw)
    return e.value.code


def test_add_increment_and_remove(db, make_user):
    u = make_user(diet="nonveg")
    c = add_to_cart(db, u, "D0001")
    assert c["total"] == 343 and c["version"] == 1 and c["restaurant"]["id"] == "R001"
    c = add_to_cart(db, u, "D0001")
    assert c["items"][0]["qty"] == 2 and c["total"] == 686 and c["version"] == 2
    c = add_to_cart(db, u, "D0001", qty=5, set_qty=True)
    assert c["items"][0]["qty"] == 5
    c = add_to_cart(db, u, "D0001", qty=0, set_qty=True)
    assert c["items"] == [] and c["restaurant"] is None and c["total"] == 0


def test_diet_violation_leaves_cart_untouched(db, make_user):
    u = make_user(diet="veg")
    assert _code(add_to_cart, db, u, "D0002") == "DIET_VIOLATION"
    assert view_cart(db, u)["items"] == []


def test_allergen_violation_from_profile(db, make_user):
    u = make_user(diet="veg", allergens=["peanut"])
    assert _code(add_to_cart, db, u, "D0010") == "ALLERGEN_VIOLATION"


def test_allergen_violation_from_request(db, make_user):
    u = make_user(diet="nonveg")
    assert _code(add_to_cart, db, u, "D0010", exclude_allergens=["peanut"]) == "ALLERGEN_VIOLATION"


def test_closed_restaurant(db, make_user):
    u = make_user(diet="nonveg")
    closed_dish = "D0301"  # R013 (closed) owns D0301..D0325
    assert _code(add_to_cart, db, u, closed_dish) == "RESTAURANT_CLOSED"


def test_unknown_dish(db, make_user):
    assert _code(add_to_cart, db, make_user(), "D9999") == "DISH_NOT_FOUND"


def test_single_restaurant_per_cart(db, make_user):
    u = make_user(diet="nonveg")
    add_to_cart(db, u, "D0001")                     # R001
    assert _code(add_to_cart, db, u, "D0026") == "CART_RESTAURANT_MISMATCH"  # R002
    c = add_to_cart(db, u, "D0026", replace_cart=True)
    assert [i["dish_id"] for i in c["items"]] == ["D0026"] and c["restaurant"]["id"] == "R002"


def test_quantity_limits(db, make_user):
    u = make_user(diet="nonveg")
    assert _code(add_to_cart, db, u, "D0001", qty=21) == "INVALID_QUANTITY"
    assert _code(add_to_cart, db, u, "D0001", qty=-1) == "INVALID_QUANTITY"
    add_to_cart(db, u, "D0001", qty=15)
    assert _code(add_to_cart, db, u, "D0001", qty=6) == "INVALID_QUANTITY"  # would reach 21


def test_carts_are_per_user(db, make_user):
    a, b = make_user(diet="nonveg"), make_user(diet="nonveg")
    add_to_cart(db, a, "D0001")
    assert view_cart(db, b)["items"] == []
    assert view_cart(db, a)["item_count"] == 1


def test_lowercase_dish_id_accepted(db, make_user):
    assert add_to_cart(db, make_user(diet="nonveg"), "d0001")["total"] == 343
