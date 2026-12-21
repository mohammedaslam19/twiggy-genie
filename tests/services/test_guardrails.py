from datetime import datetime, timezone

import pytest

from app.config import get_settings
from app.models import Dish, Restaurant
from app.services.eta import travel_minutes
from app.services.guardrails import dish_block_reason, restaurant_open


def test_veg_user_blocked_from_chicken(db):
    assert dish_block_reason(db.get(Dish, "D0002"), "veg", set()) == "diet:veg"


def test_jain_user_blocked_from_non_jain_dish(db):
    assert db.get(Dish, "D0001").jain_friendly is False
    assert dish_block_reason(db.get(Dish, "D0001"), "jain", set()) == "diet:jain"


def test_eggetarian_allows_egg_dish(db):
    egg_dish = db.query(Dish).filter(Dish.veg_type == "egg").first()
    assert dish_block_reason(egg_dish, "eggetarian", set()) is None
    assert dish_block_reason(egg_dish, "veg", set()) == "diet:veg"


def test_eggetarian_blocks_nonveg(db):
    assert dish_block_reason(db.get(Dish, "D0002"), "eggetarian", set()) == "diet:eggetarian"


def test_allergen_blocked(db):
    assert dish_block_reason(db.get(Dish, "D0010"), "veg", {"peanut"}) == "allergen:peanut"


def test_nonveg_no_allergen_allowed(db):
    assert dish_block_reason(db.get(Dish, "D0002"), "nonveg", set()) is None


def test_travel_minutes():
    assert travel_minutes(10.0) == 24


IST_0100 = datetime(2026, 12, 22, 19, 30, tzinfo=timezone.utc)  # 01:00 IST on the 23rd


def test_restaurant_open_rules(db, monkeypatch):
    assert restaurant_open(db.get(Restaurant, "R013")) is False
    assert restaurant_open(db.get(Restaurant, "R001"), IST_0100) is True  # hours not enforced by default
    monkeypatch.setattr(get_settings(), "enforce_open_hours", True)
    assert restaurant_open(db.get(Restaurant, "R001"), IST_0100) is False  # 10:00-23:00
    assert restaurant_open(db.get(Restaurant, "R010"), IST_0100) is True   # 18:00-02:00 crosses midnight
