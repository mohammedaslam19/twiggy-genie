"""Exhaustive safety: every diet x every allergen x every restaurant x every dish in the dataset.

The expected answers come straight from data/*.json with a separate, deliberately simple oracle
(not app/services/guardrails.py), so a bug in the guardrails cannot hide itself here.
"""
import json
from collections import defaultdict
from pathlib import Path

import pytest

from app.errors import TwiggyError
from app.services.cart import add_to_cart
from app.services.catalog import get_menu, search_restaurants
from app.services.normalize import ALLERGENS, CITIES, DIETS

DATA = Path(__file__).resolve().parents[2] / "data"


def _load(name):
    raw = json.loads((DATA / name).read_text(encoding="utf-8"))
    return raw if isinstance(raw, list) else next(iter(raw.values()))


DISHES = _load("dishes.json")
RESTAURANTS = {r["id"]: r for r in _load("restaurants.json")}
BY_RESTAURANT = defaultdict(list)
for _d in DISHES:
    BY_RESTAURANT[_d["restaurant_id"]].append(_d)

# The brief's rules, written independently of the app code.
DIET_OK = {
    "veg": lambda d: d["veg_type"] == "veg",
    "eggetarian": lambda d: d["veg_type"] in ("veg", "egg"),
    "jain": lambda d: d["veg_type"] == "veg" and d["jain_friendly"],
    "nonveg": lambda d: True,
}


def safe(d, diet, allergens):
    return DIET_OK[diet](d) and not (set(d["allergens"]) & set(allergens))


PROFILES = [(diet, ()) for diet in DIETS] + [(diet, (a,)) for diet in DIETS for a in ALLERGENS] \
    + [(diet, ALLERGENS) for diet in DIETS]


def test_dataset_is_the_full_catalogue():
    assert len(DISHES) == 3000 and len(RESTAURANTS) == 120
    assert set(DIET_OK) == set(DIETS)


@pytest.mark.parametrize("diet,allergens", PROFILES, ids=[f"{d}-{'+'.join(a) or 'none'}" for d, a in PROFILES])
def test_every_menu_shows_exactly_the_safe_dishes(db, make_user, diet, allergens):
    """36 profiles x 120 menus: nothing unsafe is shown, and nothing safe is wrongly hidden."""
    user = make_user(diet=diet, allergens=allergens)
    for rid, dishes in BY_RESTAURANT.items():
        menu = get_menu(db, user, rid)
        shown = {d["id"] for d in menu["dishes"]}
        expected = {d["id"] for d in dishes if safe(d, diet, allergens)}
        assert shown == expected, f"{rid} for {diet}/{allergens}"
        assert menu["hidden_summary"]["count"] == len(dishes) - len(expected)


@pytest.mark.parametrize("diet,allergens", PROFILES, ids=[f"{d}-{'+'.join(a) or 'none'}" for d, a in PROFILES])
def test_search_in_every_city_never_returns_an_unsafe_dish(db, make_user, diet, allergens):
    user = make_user(diet=diet, allergens=allergens)
    by_id = {d["id"]: d for d in DISHES}
    for city in CITIES:
        out = search_restaurants(db, user, city=city, limit=50)
        for r in out["restaurants"]:
            assert RESTAURANTS[r["id"]]["city"] == city
            assert RESTAURANTS[r["id"]]["is_open"], f"closed {r['id']} listed"
            for d in r["matching_dishes"]:
                assert safe(by_id[d["id"]], diet, allergens), f"{d['id']} shown to {diet}/{allergens}"


@pytest.mark.parametrize("diet", DIETS)
def test_every_dish_off_the_diet_is_refused_by_id(db, make_user, diet):
    """Agents can skip the menu and pass a dish id directly: all 3000 ids are tried."""
    user = make_user(diet=diet)
    for d in DISHES:
        if DIET_OK[diet](d) or not RESTAURANTS[d["restaurant_id"]]["is_open"]:
            continue
        with pytest.raises(TwiggyError) as e:
            add_to_cart(db, user, d["id"], replace_cart=True)
        assert e.value.code == "DIET_VIOLATION", d["id"]


@pytest.mark.parametrize("allergen", ALLERGENS)
def test_every_dish_with_the_allergen_is_refused_by_id(db, make_user, allergen):
    user = make_user(diet="nonveg", allergens=[allergen])
    tried = 0
    for d in DISHES:
        if allergen not in d["allergens"] or not RESTAURANTS[d["restaurant_id"]]["is_open"]:
            continue
        tried += 1
        with pytest.raises(TwiggyError) as e:
            add_to_cart(db, user, d["id"].lower(), replace_cart=True)  # sloppy casing must not bypass it
        assert e.value.code == "ALLERGEN_VIOLATION", d["id"]
    assert tried > 0


def test_every_dish_of_every_closed_restaurant_is_refused(db, make_user):
    user = make_user(diet="nonveg")
    closed = [rid for rid, r in RESTAURANTS.items() if not r["is_open"]]
    assert closed
    for rid in closed:
        for d in BY_RESTAURANT[rid]:
            with pytest.raises(TwiggyError) as e:
                add_to_cart(db, user, d["id"], replace_cart=True)
            assert e.value.code == "RESTAURANT_CLOSED"


def test_one_safe_dish_from_every_open_restaurant_can_be_added(db, make_user):
    """The other side: the guardrails must not over-block. A strict profile can still order everywhere it should."""
    user = make_user(diet="jain", allergens=["peanut"])
    for rid, dishes in BY_RESTAURANT.items():
        ok = [d for d in dishes if safe(d, "jain", ["peanut"])]
        if not RESTAURANTS[rid]["is_open"] or not ok:
            continue
        cart = add_to_cart(db, user, ok[0]["id"], replace_cart=True)
        assert [i["dish_id"] for i in cart["items"]] == [ok[0]["id"]]
