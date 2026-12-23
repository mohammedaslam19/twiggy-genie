"""Per-user cart. Every change is checked against the guardrails and bumps cart.version,
which invalidates any outstanding preview_order confirmation."""
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.errors import TwiggyError
from app.models import Cart, CartItem, Dish, User, utcnow
from app.services.catalog import user_allergens
from app.services.eta import haversine_km, travel_minutes
from app.services.guardrails import block_message, dish_block_reason, restaurant_open


def get_cart(session: Session, user: User) -> Cart:
    cart = session.scalar(select(Cart).where(Cart.user_id == user.id))
    if cart is None:
        cart = Cart(user_id=user.id, version=0)
        session.add(cart)
        session.flush()
    return cart


def cart_dict(session: Session, user: User, cart: Cart) -> dict:
    items = [{"dish_id": i.dish.id, "name": i.dish.name, "price": i.dish.price, "qty": i.qty,
              "line_total": i.dish.price * i.qty, "spice_level": i.dish.spice_level,
              "veg_type": i.dish.veg_type, "allergens": list(i.dish.allergens or []),
              "prep_minutes": i.dish.prep_minutes} for i in cart.items]
    restaurant = None
    eta = None
    if cart.items:
        r = cart.items[0].dish.restaurant
        restaurant = {"id": r.id, "name": r.name, "is_open": restaurant_open(r)}
        eta = max(i["prep_minutes"] for i in items) + travel_minutes(haversine_km(user.lat, user.lng, r.lat, r.lng))
    return {"restaurant": restaurant, "items": items, "total": sum(i["line_total"] for i in items),
            "item_count": sum(i["qty"] for i in items), "eta_minutes": eta, "version": cart.version}


def view_cart(session: Session, user: User) -> dict:
    return cart_dict(session, user, get_cart(session, user))


def add_to_cart(session: Session, user: User, dish_id: str, qty: int = 1, *, set_qty: bool = False,
                replace_cart: bool = False, exclude_allergens=()) -> dict:
    """Add qty of a dish (or set the line to exactly qty when set_qty; qty=0 removes it)."""
    dish = session.get(Dish, (dish_id or "").strip().upper())
    if dish is None:
        raise TwiggyError("DISH_NOT_FOUND", f"No dish with id '{dish_id}'.",
                          hint="Use dish ids from get_menu or search_restaurants, e.g. D0001.")
    if not restaurant_open(dish.restaurant):
        raise TwiggyError("RESTAURANT_CLOSED", f"{dish.restaurant.name} is closed and cannot take orders.",
                          hint="Pick a dish from an open restaurant.")
    removing = set_qty and qty == 0
    if not removing:
        reason = dish_block_reason(dish, user.diet, user_allergens(user, exclude_allergens))
        if reason:
            code = "DIET_VIOLATION" if reason.startswith("diet:") else "ALLERGEN_VIOLATION"
            raise TwiggyError(code, block_message(dish, reason),
                              hint="Do not add this dish. Tell the user why and use search_restaurants "
                                   "to find a safe alternative.")

    # Lock the cart row before reading it, so concurrent edits run one after another instead of
    # overwriting each other (20 parallel "+1" taps must give 20, not 2). A no-op UPDATE takes the
    # row lock on Postgres and the write lock on SQLite; it is released at commit or rollback.
    session.execute(update(Cart).where(Cart.user_id == user.id).values(version=Cart.version)
                    .execution_options(synchronize_session=False))
    cart = get_cart(session, user)
    session.refresh(cart)  # re-read under the lock: another request may have just changed it
    if cart.items and cart.restaurant_id != dish.restaurant_id:
        if not replace_cart:
            raise TwiggyError("CART_RESTAURANT_MISMATCH",
                              f"The cart has items from another restaurant ({cart.restaurant_id}).",
                              hint="Ask the user whether to start a new cart, then retry with replace_cart=true.")
        cart.items.clear()
        session.flush()

    line = next((i for i in cart.items if i.dish_id == dish.id), None)
    current = line.qty if line else 0
    new_qty = qty if set_qty else current + qty
    max_qty = get_settings().max_qty_per_line
    if qty < 0 or new_qty < 0 or new_qty > max_qty or (not set_qty and qty == 0):
        raise TwiggyError("INVALID_QUANTITY", f"Quantity must give 1-{max_qty} per dish (requested {new_qty}).",
                          hint="Use set_qty=true with qty=0 to remove a dish.")

    if new_qty == 0:
        if line:
            cart.items.remove(line)
    elif line:
        line.qty = new_qty
    else:
        cart.items.append(CartItem(dish_id=dish.id, qty=new_qty, dish=dish))
    cart.restaurant_id = dish.restaurant_id if cart.items else None
    cart.version += 1
    cart.updated_at = utcnow()
    session.commit()
    session.refresh(cart)
    return cart_dict(session, user, cart)
