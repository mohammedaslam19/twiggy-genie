"""Sign up and log in."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.profile import profile_dict
from app.db import get_db
from app.services import auth

router = APIRouter(prefix="/api/auth", tags=["auth"])


class SignupIn(BaseModel):
    email: str = Field(min_length=3, max_length=255, pattern=r".+@.+")
    password: str = Field(min_length=8, max_length=128)
    name: str | None = None
    city: str
    diet: str
    allergens: list[str] = []
    default_budget: int = 500
    address_text: str | None = None
    lat: float | None = None
    lng: float | None = None


class LoginIn(BaseModel):
    email: str
    password: str


@router.post("/signup")
def signup(body: SignupIn, db: Session = Depends(get_db)):
    user = auth.create_user(db, email=body.email, password=body.password, name=body.name, diet=body.diet,
                            allergens=body.allergens, city=body.city, budget=body.default_budget,
                            address_text=body.address_text, lat=body.lat, lng=body.lng)
    return {"token": auth.issue_token(db, user, "session"), "user": profile_dict(user)}


@router.post("/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = auth.authenticate(db, body.email, body.password)
    return {"token": auth.issue_token(db, user, "session"), "user": profile_dict(user)}
