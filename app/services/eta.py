"""Distances and delivery ETA.

ETA = prep time + travel time, where travel = straight-line distance / TRAVEL_SPEED_KMPH.
The brief only says "distance-based travel"; one tunable speed keeps it explainable.
"""
import math

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Restaurant

EARTH_DIAMETER_KM = 12742.0


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p = math.pi / 180
    a = (math.sin((lat2 - lat1) * p / 2) ** 2
         + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lng2 - lng1) * p / 2) ** 2)
    return EARTH_DIAMETER_KM * math.asin(math.sqrt(a))


_CENTROIDS: dict[str, tuple[float, float]] = {}  # restaurants are static, so cache per city


def city_centroid(session: Session, city: str) -> tuple[float, float]:
    """Default delivery point for a user who only gave a city: the mean of its restaurants."""
    if city not in _CENTROIDS:
        lat, lng = session.execute(
            select(func.avg(Restaurant.lat), func.avg(Restaurant.lng)).where(Restaurant.city == city)
        ).one()
        _CENTROIDS[city] = (round(lat, 5), round(lng, 5))
    return _CENTROIDS[city]


def travel_minutes(km: float) -> int:
    return math.ceil(km / get_settings().travel_speed_kmph * 60)
