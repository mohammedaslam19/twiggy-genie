"""The signed-in user's profile, and MCP tokens for connecting external assistants."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import current_user
from app.db import get_db
from app.models import User
from app.services import auth

router = APIRouter(prefix="/api/profile", tags=["profile"])


def profile_dict(user: User) -> dict:
    warnings = [f"Twiggy cannot check for '{a}'; dish data only lists: dairy, gluten, soy, peanut, "
                f"tree_nut, egg, shellfish." for a in (user.unsupported_allergens or [])]
    return {
        "id": user.id, "email": user.email, "name": user.name, "diet": user.diet,
        "allergens": user.allergens, "unsupported_allergens": user.unsupported_allergens or [],
        "default_budget": user.default_budget, "address_text": user.address_text,
        "city": user.city, "lat": user.lat, "lng": user.lng, "warnings": warnings,
    }


class ProfileIn(BaseModel):
    name: str | None = None
    diet: str | None = None
    allergens: list[str] | None = None
    default_budget: int | None = None
    city: str | None = None
    address_text: str | None = None
    lat: float | None = None
    lng: float | None = None


@router.get("")
def get_profile(user: User = Depends(current_user)):
    return profile_dict(user)


@router.put("")
def update_profile(body: ProfileIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    auth.apply_profile(db, user, name=body.name, diet=body.diet, allergens=body.allergens,
                       budget=body.default_budget, city=body.city, address_text=body.address_text,
                       lat=body.lat, lng=body.lng)
    db.commit()
    return profile_dict(user)


@router.post("/mcp-token")
def new_mcp_token(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {"token": auth.issue_token(db, user, "mcp")}
