"""Required contract: POST /api/eval/token creates a fresh user with the given profile and
returns {"token": ...}, usable as the MCP bearer token."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db import get_db
from app.services import auth

router = APIRouter(tags=["eval"])


class EvalProfileIn(BaseModel):
    diet: str
    allergens: list[str] | str | None = None
    city: str
    budget: int | None = None


@router.post("/api/eval/token")
def eval_token(body: EvalProfileIn, db: Session = Depends(get_db)):
    user = auth.create_user(db, diet=body.diet, allergens=body.allergens, city=body.city,
                            budget=body.budget if body.budget is not None else 500, is_eval=True)
    return {"token": auth.issue_token(db, user, "eval")}
