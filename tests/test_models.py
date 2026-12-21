import pytest
from sqlalchemy.exc import IntegrityError

from app.models import Cart, Order, User


def test_tables_create_and_roundtrip(db):
    user = User(diet="veg", allergens=["peanut"], city="Bengaluru", default_budget=500,
                lat=12.97, lng=77.59)
    db.add(user)
    db.flush()
    db.add(Cart(user_id=user.id))
    db.add(Order(user_id=user.id, restaurant_id="R001", items=[], total=0,
                 address_snapshot={}, eta_minutes=30, confirmation_id="cf_x"))
    db.commit()

    fetched = db.get(User, user.id)
    assert fetched.allergens == ["peanut"]
    assert fetched.cart.version == 0

    db.add(Order(user_id=user.id, restaurant_id="R001", items=[], total=0,
                 address_snapshot={}, eta_minutes=30, confirmation_id="cf_x"))
    with pytest.raises(IntegrityError):
        db.commit()
