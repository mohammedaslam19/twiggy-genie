"""Required contract: POST /api/eval/token creates a fresh user with the given profile and
returns {"token": ...}, usable as the MCP bearer token."""
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.errors import TwiggyError
from app.services import auth

router = APIRouter(tags=["eval"])
_recent: dict[str, deque] = defaultdict(deque)  # client address -> recent request times


def _rate_limit(client: str) -> None:
    """Each call creates a user, so cap it per client. Generous: a grader's whole run is ~15 calls."""
    limit = get_settings().eval_token_rate_limit_per_min
    now = time.monotonic()
    q = _recent[client]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= limit:
        raise TwiggyError("RATE_LIMITED", f"Too many eval tokens: max {limit} per minute.",
                          hint="Wait a minute and try again.")
    q.append(now)


class EvalProfileIn(BaseModel):
    diet: str
    allergens: list[str] | str | None = None
    city: str
    budget: int | None = None


@router.post("/api/eval/token")
def eval_token(body: EvalProfileIn, request: Request, db: Session = Depends(get_db)):
    _rate_limit(request.client.host if request.client else "unknown")
    user = auth.create_user(db, diet=body.diet, allergens=body.allergens, city=body.city,
                            budget=body.budget if body.budget is not None else 500, is_eval=True)
    return {"token": auth.issue_token(db, user, "eval")}
