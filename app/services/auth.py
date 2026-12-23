"""Users, password hashing and API tokens.

One opaque token type serves the web app and the MCP server. Only the SHA-256 of a token is
stored, so a database leak does not leak usable tokens.
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from pwdlib import PasswordHash
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import TwiggyError
from app.models import ApiToken, Cart, User, as_utc
from app.services.eta import city_centroid
from app.services.normalize import normalize_allergens, normalize_city, normalize_diet

TOKEN_TTL = timedelta(days=30)
_hasher = PasswordHash.recommended()


def _sha256(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# Bounds: the budget column is a 32-bit integer in Postgres, and the address is copied into every preview,
# order and model prompt, so neither may be unbounded.
MAX_BUDGET = 1_000_000
MAX_ADDRESS = 300
MAX_NAME = 100


def _bounded(text: str, limit: int, field: str) -> str | None:
    text = text.strip()
    if len(text) > limit:
        raise TwiggyError("INVALID_INPUT", f"{field} is too long (max {limit} characters).")
    return text or None


def apply_profile(session: Session, user: User, *, diet=None, allergens=None, city=None, budget=None,
                  address_text=None, lat=None, lng=None, name=None) -> User:
    """Validate and set profile fields. Only fields that are passed (not None) change."""
    if diet is not None:
        user.diet = normalize_diet(diet)
    if allergens is not None:
        user.allergens, user.unsupported_allergens = normalize_allergens(allergens)
    if city is not None:
        user.city = normalize_city(city)
        if lat is None or lng is None:
            user.lat, user.lng = city_centroid(session, user.city)
    if (lat is not None and not -90 <= float(lat) <= 90) or (lng is not None and not -180 <= float(lng) <= 180):
        raise TwiggyError("INVALID_INPUT", "lat must be -90..90 and lng -180..180.")
    if lat is not None and lng is not None:
        user.lat, user.lng = float(lat), float(lng)
    if budget is not None:
        if not 0 < int(budget) <= MAX_BUDGET:
            raise TwiggyError("INVALID_INPUT", f"Budget must be a positive number of rupees, at most {MAX_BUDGET:,}.")
        user.default_budget = int(budget)
    if address_text is not None:
        user.address_text = _bounded(address_text, MAX_ADDRESS, "address_text")
    if name is not None:
        user.name = _bounded(name, MAX_NAME, "name")
    return user


def create_user(session: Session, *, email: str | None = None, password: str | None = None,
                diet: str, allergens=None, city: str, budget: int | None = 500,
                address_text: str | None = None, lat=None, lng=None, name: str | None = None,
                is_eval: bool = False) -> User:
    user = User(email=email.strip().lower() if email else None,
                password_hash=_hasher.hash(password) if password else None,
                is_eval_user=is_eval, allergens=[], unsupported_allergens=[])
    apply_profile(session, user, diet=diet, allergens=allergens or [], city=city,
                  budget=budget if budget is not None else 500, address_text=address_text,
                  lat=lat, lng=lng, name=name)
    session.add(user)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise TwiggyError("EMAIL_TAKEN", "An account with this email already exists.", hint="Log in instead.")
    session.add(Cart(user_id=user.id))
    session.commit()
    return user


def authenticate(session: Session, email: str, password: str) -> User:
    user = session.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None or not user.password_hash or not _hasher.verify(password, user.password_hash):
        raise TwiggyError("INVALID_CREDENTIALS", "Email or password is incorrect.")
    return user


def issue_token(session: Session, user: User, kind: str, ttl: timedelta = TOKEN_TTL) -> str:
    token = f"tg_{secrets.token_urlsafe(32)}"
    # Genie issues a token every turn; drop this user's expired ones so the table doesn't grow forever.
    session.execute(delete(ApiToken).where(ApiToken.user_id == user.id,
                                           ApiToken.expires_at < datetime.now(timezone.utc)))
    session.add(ApiToken(user_id=user.id, token_sha256=_sha256(token), kind=kind,
                         expires_at=datetime.now(timezone.utc) + ttl))
    session.commit()
    return token


def user_for_token(session: Session, token: str | None) -> User | None:
    if not token:
        return None
    row = session.scalar(select(ApiToken).where(ApiToken.token_sha256 == _sha256(token)))
    if row is None or row.revoked_at is not None or as_utc(row.expires_at) < datetime.now(timezone.utc):
        return None
    return session.get(User, row.user_id)
