"""Memory across chats (G2): a short user-context block for every Genie conversation.

Everything lives in Postgres: the profile, past orders ("your usual") and preferences the user
stated (user_memories, saved by Genie's `remember` step).
"""
from collections import Counter
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Order, Restaurant, User, UserMemory, utcnow
from app.services.guardrails import IST

MAX_MEMORIES = 10


def meal_for(now: datetime) -> str:
    h = now.astimezone(IST).hour
    if 5 <= h < 11:
        return "breakfast"
    if 11 <= h < 16:
        return "lunch"
    if 16 <= h < 19:
        return "evening snacks"
    if 19 <= h < 23:
        return "dinner"
    return "late-night food"


def remember(session: Session, user: User, text: str) -> dict:
    text = " ".join((text or "").split())[:500]
    if text:
        session.add(UserMemory(user_id=user.id, text=text))
        session.commit()
    return {"saved": bool(text), "text": text}


def build_user_context(session: Session, user: User, now: datetime | None = None) -> str:
    now = now or utcnow()
    lines = [
        f"Current time: {now.astimezone(IST):%A %H:%M} IST (a good time for {meal_for(now)}).",
        f"Profile: diet={user.diet}; allergens={', '.join(user.allergens) or 'none'}; "
        f"default budget=Rs {user.default_budget}; city={user.city}; "
        f"address={user.address_text or user.city + ' (city centre)'}.",
    ]
    if user.unsupported_allergens:
        lines.append(f"The user also listed {', '.join(user.unsupported_allergens)}, which Twiggy's dish data "
                     f"cannot check: warn them if relevant.")

    orders = session.scalars(select(Order).where(Order.user_id == user.id, Order.cancelled_at.is_(None))
                             .order_by(Order.placed_at.desc()).limit(20)).all()
    if orders:
        names = {r.id: r.name for r in session.scalars(
            select(Restaurant).where(Restaurant.id.in_({o.restaurant_id for o in orders})))}
        recent = "; ".join(
            f"{names[o.restaurant_id]} ({o.restaurant_id}): " + ", ".join(f"{i['qty']} x {i['name']}" for i in o.items)
            for o in orders[:3])
        lines.append(f"Recent orders: {recent}.")
        by_restaurant = Counter(o.restaurant_id for o in orders)
        rid, count = by_restaurant.most_common(1)[0]
        if count >= 2:
            dishes = Counter()
            for o in orders:
                if o.restaurant_id == rid:
                    for i in o.items:
                        dishes[(i["dish_id"], i["name"])] += i["qty"]
            (dish_id, dish_name), _ = dishes.most_common(1)[0]
            lines.append(f"Their usual: {dish_name} ({dish_id}) from {names[rid]} ({rid}), ordered {count} times. "
                         f"If they are vague or ask for 'the usual', offer it.")

    memories = session.scalars(select(UserMemory).where(UserMemory.user_id == user.id)
                               .order_by(UserMemory.created_at.desc()).limit(MAX_MEMORIES)).all()
    if memories:
        lines.append("Things the user told you before: " + "; ".join(m.text for m in memories) + ".")
    return "\n".join(lines)
