"""Shared FastAPI dependencies."""
from fastapi import Depends, Header
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import TwiggyError
from app.models import User
from app.services.auth import user_for_token


def bearer_token(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def current_user(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> User:
    user = user_for_token(db, bearer_token(authorization))
    if user is None:
        raise TwiggyError("UNAUTHORIZED", "Missing or invalid bearer token.",
                          hint="Send 'Authorization: Bearer <token>' from /api/auth/login or /api/eval/token.")
    return user
