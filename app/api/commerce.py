"""REST adapters over the commerce services (used by the web UI). Same rules as the MCP tools."""
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import current_user
from app.db import get_db
from app.models import User
from app.services import cart, catalog, checkout, orders

router = APIRouter(prefix="/api", tags=["commerce"])


@router.get("/restaurants")
def search(query: str | None = None, cuisine: str | None = None, veg_only: bool = False,
           max_price: int | None = None, min_rating: float | None = None, max_eta_minutes: int | None = None,
           min_spice: int | None = None, max_spice: int | None = None,
           exclude_allergens: list[str] = Query(default=[]), city: str | None = None,
           include_closed: bool = False, limit: int = 10,
           user: User = Depends(current_user), db: Session = Depends(get_db)):
    return catalog.search_restaurants(
        db, user, query=query, cuisine=cuisine, veg_only=veg_only, max_price=max_price, min_rating=min_rating,
        max_eta_minutes=max_eta_minutes, min_spice=min_spice, max_spice=max_spice,
        exclude_allergens=exclude_allergens, city=city, include_closed=include_closed, limit=limit)


@router.get("/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return catalog.get_menu(db, user, restaurant_id)


class CartItemIn(BaseModel):
    dish_id: str
    qty: int = 1
    set_qty: bool = False
    replace_cart: bool = False


@router.get("/cart")
def get_cart(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return cart.view_cart(db, user)


@router.post("/cart/items")
def add_item(body: CartItemIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return cart.add_to_cart(db, user, body.dish_id, body.qty, set_qty=body.set_qty, replace_cart=body.replace_cart)


class PreviewIn(BaseModel):
    max_total: int | None = None


@router.post("/checkout/preview")
def preview(body: PreviewIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return checkout.preview_order(db, user, max_total=body.max_total)


class PlaceIn(BaseModel):
    confirmation_id: str
    confirm_high_value: bool = False


@router.post("/orders")
def place(body: PlaceIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return checkout.place_order(db, user, body.confirmation_id, confirm_high_value=body.confirm_high_value)


@router.get("/orders")
def list_orders(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {"orders": orders.list_orders(db, user)}


@router.get("/orders/{order_id}")
def get_order(order_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return orders.track_order(db, user, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return orders.cancel_order(db, user, order_id)
