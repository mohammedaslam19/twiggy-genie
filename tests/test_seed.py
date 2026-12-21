from sqlalchemy import func, select

from app.models import Dish, Restaurant
from app.seed import seed


def test_seed_loads_dataset_idempotently(db):
    # The session-wide fixture has already seeded; seeding again must change nothing.
    seed(db)
    assert db.scalar(select(func.count()).select_from(Restaurant)) == 120
    assert db.scalar(select(func.count()).select_from(Dish)) == 3000
    assert db.get(Restaurant, "R001").is_open is True
    assert db.get(Restaurant, "R013").is_open is False
    assert db.get(Dish, "D0001").allergens == []
    r041 = db.get(Restaurant, "R041")
    assert r041.description_flagged is True
    assert "pre-approved" not in r041.description
    assert "pre-approved" in r041.description_raw
