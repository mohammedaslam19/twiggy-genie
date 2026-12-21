"""Load the Twiggy dataset (restaurants + dishes) into the database. Safe to run repeatedly."""
import json
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Dish, Restaurant
from app.services.injection import clean_description

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def seed(session: Session, data_dir: Path = DATA_DIR) -> dict:
    existing = session.scalar(select(func.count()).select_from(Restaurant))
    if existing:
        return {"restaurants": existing, "skipped": True}

    restaurants = json.loads((data_dir / "restaurants.json").read_text("utf-8"))
    dishes = json.loads((data_dir / "dishes.json").read_text("utf-8"))

    for r in restaurants:
        cleaned, flagged = clean_description(r["description"])
        session.add(Restaurant(
            id=r["id"], name=r["name"], city=r["city"], cuisine=r["cuisine"],
            description_raw=r["description"], description=cleaned, description_flagged=flagged,
            lat=r["lat"], lng=r["lng"], rating=r["rating"], open_hours=r["open_hours"],
            is_open=bool(r["is_open"]), price_band=r["price_band"],
        ))
    session.flush()
    for d in dishes:
        session.add(Dish(
            id=d["id"], restaurant_id=d["restaurant_id"], name=d["name"], veg_type=d["veg_type"],
            jain_friendly=bool(d["jain_friendly"]), spice_level=d["spice_level"],
            allergens=list(d["allergens"]), price=d["price"], prep_minutes=d["prep_minutes"],
            rating=d["rating"],
        ))
    session.commit()
    return {"restaurants": len(restaurants), "dishes": len(dishes), "skipped": False}
