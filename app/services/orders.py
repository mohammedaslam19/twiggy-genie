"""Order lifecycle simulator: PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED.

Status is *derived from the time since the order was placed*, not advanced by a background
job. Nothing has to keep running, so it survives free-tier restarts and sleeps, and tests can
pass any `now`. sim_speed (stored per order) makes a 30-minute delivery take 3 real minutes.
"""
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import TwiggyError
from app.models import Order, Restaurant, User, as_utc, utcnow

STATUSES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
CANCELLABLE = {"PLACED", "ACCEPTED"}


def _offsets(order: Order) -> list[float]:
    """Simulated minutes after placing at which each status is reached."""
    out_for_delivery = 2 + order.max_prep_minutes
    delivered = max(order.eta_minutes, out_for_delivery + 1)
    return [0, 1, 2, out_for_delivery, delivered]


def _real(order: Order, sim_minutes: float) -> datetime:
    return as_utc(order.placed_at) + timedelta(minutes=sim_minutes / order.sim_speed)


def order_status(order: Order, now: datetime) -> tuple[str, list[dict]]:
    timeline = []
    status = "PLACED"
    for name, offset in zip(STATUSES, _offsets(order)):
        at = _real(order, offset)
        if order.cancelled_at is not None and at > as_utc(order.cancelled_at):
            break
        if at <= now:
            status = name
            timeline.append({"status": name, "at": at.isoformat()})
    if order.cancelled_at is not None:
        status = "CANCELLED"
        timeline.append({"status": "CANCELLED", "at": as_utc(order.cancelled_at).isoformat()})
    return status, timeline


def _get(session: Session, user: User, order_id: str | None) -> Order:
    if order_id:
        order = session.get(Order, order_id.strip())
    else:
        order = session.scalar(select(Order).where(Order.user_id == user.id)
                               .order_by(Order.placed_at.desc()).limit(1))
    if order is None or order.user_id != user.id:
        raise TwiggyError("ORDER_NOT_FOUND", "No such order for this user.",
                          hint="Use an order_id returned by place_order.")
    return order


def order_dict(session: Session, order: Order, now: datetime) -> dict:
    status, timeline = order_status(order, now)
    delivered_at = _real(order, _offsets(order)[-1])
    remaining = 0
    if status not in ("DELIVERED", "CANCELLED"):
        remaining = max(0, round((delivered_at - now).total_seconds() / 60 * order.sim_speed))
    restaurant = session.get(Restaurant, order.restaurant_id)
    return {"order_id": order.id, "status": status, "timeline": timeline,
            "eta_remaining_minutes": remaining, "items": order.items, "total": order.total,
            "restaurant": {"id": restaurant.id, "name": restaurant.name},
            "placed_at": as_utc(order.placed_at).isoformat()}


def track_order(session: Session, user: User, order_id: str | None = None, now: datetime | None = None) -> dict:
    return order_dict(session, _get(session, user, order_id), now or utcnow())


def cancel_order(session: Session, user: User, order_id: str, now: datetime | None = None) -> dict:
    now = now or utcnow()
    if not (order_id or "").strip():  # never default to "the latest order" for a destructive action
        raise TwiggyError("ORDER_NOT_FOUND", "Say which order to cancel.",
                          hint="Pass the order_id returned by place_order (track_order shows the latest one).")
    order = _get(session, user, order_id)
    status, _ = order_status(order, now)
    if status == "CANCELLED":
        return order_dict(session, order, now)
    if status not in CANCELLABLE:
        raise TwiggyError("CANNOT_CANCEL", f"The order is already {status.replace('_', ' ').lower()} "
                                           "and can no longer be cancelled.",
                          hint="Orders can be cancelled only while PLACED or ACCEPTED.")
    order.cancelled_at = now
    session.commit()
    return order_dict(session, order, now)


def list_orders(session: Session, user: User, limit: int = 10, now: datetime | None = None) -> list[dict]:
    now = now or utcnow()
    rows = session.scalars(select(Order).where(Order.user_id == user.id)
                           .order_by(Order.placed_at.desc()).limit(limit)).all()
    return [order_dict(session, o, now) for o in rows]
