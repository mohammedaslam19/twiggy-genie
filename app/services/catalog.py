"""Restaurant search and menus, already filtered by the user's diet and allergens."""
import statistics
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.errors import TwiggyError
from app.models import Dish, Restaurant, User
from app.services.eta import haversine_km, travel_minutes
from app.services.guardrails import dish_block_reason, restaurant_open
from app.services.normalize import normalize_allergens, normalize_city

MAX_LIMIT = 20
MATCHING_DISHES_PER_RESTAURANT = 5
_STOPWORDS = {"food", "please", "some", "me", "i", "want", "order", "a", "an", "the", "for", "dish",
              "something", "get", "to", "eat", "of", "and", "with", "from"}


def user_allergens(user: User, extra=()) -> set[str]:
    """Profile allergens always apply; per-request ones can only add to them."""
    known, _ = normalize_allergens(list(extra or []))
    return set(user.allergens or []) | set(known)


def unsupported_allergens(user: User, extra=()) -> list[str]:
    """Allergens the user named that Twiggy's dish data cannot check (reported, never silently dropped)."""
    _, unknown = normalize_allergens(list(extra or []))
    return sorted(set(user.unsupported_allergens or []) | set(unknown))


def _travel(user: User, r: Restaurant) -> int:
    return travel_minutes(haversine_km(user.lat, user.lng, r.lat, r.lng))


def dish_dict(d: Dish, eta: int | None = None) -> dict:
    out = {"id": d.id, "name": d.name, "veg_type": d.veg_type, "jain_friendly": d.jain_friendly,
           "spice_level": d.spice_level, "allergens": list(d.allergens or []), "price": d.price,
           "prep_minutes": d.prep_minutes, "rating": d.rating}
    if eta is not None:
        out["eta_minutes"] = eta
    return out


def restaurant_dict(r: Restaurant, user: User) -> dict:
    prep = statistics.median(d.prep_minutes for d in r.dishes) if r.dishes else 0
    return {"id": r.id, "name": r.name, "cuisine": r.cuisine, "city": r.city, "rating": r.rating,
            "is_open": restaurant_open(r), "open_hours": r.open_hours, "price_band": r.price_band,
            "distance_km": round(haversine_km(user.lat, user.lng, r.lat, r.lng), 1),
            "eta_minutes": int(prep) + _travel(user, r),
            "description": r.description, "description_flagged": r.description_flagged}


def _tokens(query: str | None) -> list[str]:
    if not query:
        return []
    words = "".join(c if c.isalnum() else " " for c in query.lower()).split()
    return [w for w in words if w not in _STOPWORDS]


def _token_in(token: str, hay: str) -> bool:
    return token in hay or (len(token) > 3 and token.endswith("s") and token[:-1] in hay)


_SPICY = {"spicy", "spice", "hot", "teekha", "tikha", "fiery", "chatpata"}
_VERY = {"very", "extra", "super", "really"}
_MILD = {"mild", "bland", "light"}
_NOT = {"less", "not", "no", "non", "low"}


def _spice_from_words(tokens: list[str]) -> tuple[list[str], int | None, int | None]:
    """'spicy paneer' -> (['paneer'], min_spice=3, None). Spice is a number in the data and never in a
    dish name, so these words would otherwise make a plain query match nothing."""
    words = set(tokens)
    if not words & (_SPICY | _MILD):
        return tokens, None, None
    rest = [t for t in tokens if t not in _SPICY | _MILD | _VERY | _NOT]
    if words & _MILD or words & _NOT:
        return rest, None, 2
    return rest, (4 if words & _VERY else 3), None


def _hits(tokens: list[str], dish: Dish, r: Restaurant) -> int:
    dish_hay = f"{dish.name} {r.cuisine}".lower()
    return sum(_token_in(t, dish_hay) for t in tokens)


def _query_matches(tokens: list[str], dish: Dish, r: Restaurant) -> bool:
    if not tokens:
        return True
    dish_hay = f"{dish.name} {r.cuisine}".lower()
    if all(_token_in(t, dish_hay) for t in tokens):
        return True
    name_hay = r.name.lower()
    return all(_token_in(t, name_hay) for t in tokens)  # searching by restaurant name


def search_restaurants(session: Session, user: User, *, query=None, cuisine=None, veg_only=False,
                       max_price=None, min_rating=None, max_eta_minutes=None, min_spice=None,
                       max_spice=None, exclude_allergens=(), city=None, include_closed=False,
                       limit=10) -> dict:
    city_name = normalize_city(city) if city else user.city
    allergens = user_allergens(user, exclude_allergens)
    tokens, word_min, word_max = _spice_from_words(_tokens(query))
    if min_spice is None and max_spice is None:  # an explicit filter from the caller wins
        min_spice, max_spice = word_min, word_max
    limit = max(1, min(int(limit or 10), MAX_LIMIT))

    stmt = select(Restaurant).where(Restaurant.city == city_name).options(selectinload(Restaurant.dishes))
    if cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(cuisine.strip()))
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= float(min_rating))

    restaurants = [r for r in session.scalars(stmt).all() if include_closed or restaurant_open(r)]
    results, hidden = _collect(restaurants, user, allergens, lambda d, r: _query_matches(tokens, d, r),
                               veg_only, max_price, min_spice, max_spice, max_eta_minutes)
    closest = False
    if not results and len(tokens) > 1:
        # Nothing matches every word ("paneer pizza"): fall back to dishes matching some of them.
        results, hidden = _collect(restaurants, user, allergens, lambda d, r: _hits(tokens, d, r) > 0,
                                   veg_only, max_price, min_spice, max_spice, max_eta_minutes)
        closest = bool(results)
    candidates = len(restaurants)

    results.sort(key=lambda r: (-r["matching_dish_count"], -r["rating"], r["eta_minutes"]))
    note = _empty_note(results, candidates, hidden, cuisine, city_name)
    if closest:
        note = (f"No dish matches every word of '{query}'. These are the closest matches (some of the words); "
                "tell the user that before suggesting one.")
    return {
        "restaurants": results[:limit],
        "total_matches": len(results),
        "hidden_summary": {"count": sum(hidden.values()), "reasons": dict(hidden)},
        "note": note,
        "unsupported_allergens": unsupported_allergens(user, exclude_allergens),
        "applied_filters": {
            "city": city_name, "diet": user.diet, "allergens_excluded": sorted(allergens),
            "query": query, "cuisine": cuisine, "veg_only": veg_only, "max_price": max_price,
            "min_rating": min_rating, "max_eta_minutes": max_eta_minutes, "min_spice": min_spice,
            "max_spice": max_spice, "include_closed": include_closed,
        },
    }


def _collect(restaurants, user, allergens, match, veg_only, max_price, min_spice, max_spice, max_eta_minutes):
    """Safe dishes per restaurant that pass `match` and the filters; unsafe ones are only counted."""
    hidden = Counter()
    results = []
    for r in restaurants:
        travel = _travel(user, r)
        matching = []
        for d in r.dishes:
            eta = d.prep_minutes + travel
            if (not match(d, r)
                    or (veg_only and d.veg_type != "veg")
                    or (max_price is not None and d.price > max_price)
                    or (min_spice is not None and d.spice_level < min_spice)
                    or (max_spice is not None and d.spice_level > max_spice)
                    or (max_eta_minutes is not None and eta > max_eta_minutes)):
                continue
            reason = dish_block_reason(d, user.diet, allergens)
            if reason:
                hidden[reason] += 1
                continue
            matching.append(dish_dict(d, eta))
        if not matching:
            continue
        matching.sort(key=lambda d: (-d["rating"], d["price"]))
        rd = restaurant_dict(r, user)
        rd["matching_dish_count"] = len(matching)
        rd["matching_dishes"] = matching[:MATCHING_DISHES_PER_RESTAURANT]
        results.append(rd)
    return results, hidden


def _empty_note(results, candidates: int, hidden: Counter, cuisine, city: str) -> str | None:
    """Tell the calling agent *why* nothing matched, so it can explain and offer alternatives."""
    if results:
        return None
    if candidates == 0:
        what = f"{cuisine.strip().title()} restaurants" if cuisine else "restaurants matching these filters"
        return f"No open {what} in {city}. Suggest another cuisine or relax filters."
    if hidden:
        why = ", ".join(
            (f"{n} contain {r.split(':')[1].replace('_', ' ')}" if r.startswith("allergen:")
             else f"{n} do not fit the {r.split(':')[1]} diet")
            for r, n in hidden.most_common())
        return (f"Every matching dish was excluded for the user's safety ({why}). Do not offer these; "
                f"explain why and suggest a different dish or cuisine.")
    return "No dishes match these filters. Try relaxing price, spice, ETA or the query."


def get_menu(session: Session, user: User, restaurant_id: str, *, exclude_allergens=(),
             max_price=None, max_spice=None) -> dict:
    r = session.get(Restaurant, (restaurant_id or "").strip().upper())
    if r is None:
        raise TwiggyError("RESTAURANT_NOT_FOUND", f"No restaurant with id '{restaurant_id}'.",
                          hint="Use ids from search_restaurants, e.g. R001.")
    allergens = user_allergens(user, exclude_allergens)
    travel = _travel(user, r)
    hidden = Counter()
    dishes = []
    for d in sorted(r.dishes, key=lambda d: d.id):
        if (max_price is not None and d.price > max_price) or (max_spice is not None and d.spice_level > max_spice):
            continue
        reason = dish_block_reason(d, user.diet, allergens)
        if reason:
            hidden[reason] += 1
            continue
        dishes.append(dish_dict(d, d.prep_minutes + travel))
    return {"restaurant": restaurant_dict(r, user), "dishes": dishes,
            "hidden_summary": {"count": sum(hidden.values()), "reasons": dict(hidden)},
            "unsupported_allergens": unsupported_allergens(user, exclude_allergens)}
