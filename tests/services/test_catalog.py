import pytest

from app.errors import TwiggyError
from app.services.catalog import get_menu, search_restaurants


def test_intent1_spicy_veg_no_peanut_under_300_in_30_min(db, make_user):
    user = make_user(diet="veg", allergens=["peanut"], city="Bengaluru")
    res = search_restaurants(db, user, min_spice=3, max_price=300, max_eta_minutes=30)
    assert res["restaurants"], "intent 1 must be satisfiable"
    ids = {r["id"] for r in res["restaurants"]}
    assert not ids & {"R013", "R091"}  # closed Bengaluru restaurants
    for r in res["restaurants"]:
        assert r["city"] == "Bengaluru" and r["is_open"]
        for d in r["matching_dishes"]:
            assert d["veg_type"] == "veg"
            assert "peanut" not in d["allergens"]
            assert d["price"] <= 300 and d["spice_level"] >= 3 and d["eta_minutes"] <= 30


def test_all_chinese_has_soy_so_nothing_returned_but_explained(db, make_user):
    user = make_user(diet="veg", allergens=["soy"], city="Pune")
    res = search_restaurants(db, user, cuisine="Chinese")
    assert res["restaurants"] == []
    assert res["hidden_summary"]["reasons"]["allergen:soy"] > 0
    assert "soy" in res["note"]


def test_no_restaurants_of_cuisine_in_city_is_explained(db, make_user):
    # Hyderabad has no Chinese restaurants at all (intents 10 etc.)
    user = make_user(diet="veg", allergens=["soy"], city="Hyderabad")
    res = search_restaurants(db, user, cuisine="Chinese")
    assert res["restaurants"] == [] and res["hidden_summary"]["count"] == 0
    assert "No open Chinese restaurants in Hyderabad" in res["note"]


def test_query_text_matches_dish_names(db, make_user):
    user = make_user(diet="nonveg", city="Mumbai")
    res = search_restaurants(db, user, query="chicken biryani please")
    assert res["restaurants"]
    for r in res["restaurants"]:
        assert all("chicken biryani" in d["name"].lower() for d in r["matching_dishes"])


def test_closed_restaurants_hidden_unless_asked(db, make_user):
    user = make_user(diet="nonveg", city="Bengaluru")
    assert "R013" not in {r["id"] for r in search_restaurants(db, user, limit=20)["restaurants"]}
    closed = search_restaurants(db, user, include_closed=True, limit=20, query="Spice Junction 13")
    assert [r["id"] for r in closed["restaurants"]] == ["R013"]
    assert closed["restaurants"][0]["is_open"] is False


def test_min_rating_and_limit(db, make_user):
    user = make_user(diet="nonveg", city="Delhi")
    res = search_restaurants(db, user, min_rating=4.5, limit=50)
    assert len(res["restaurants"]) <= 20
    assert all(r["rating"] >= 4.5 for r in res["restaurants"])


def test_exclude_allergens_adds_to_profile(db, make_user):
    user = make_user(diet="nonveg", allergens=[], city="Bengaluru")
    res = search_restaurants(db, user, exclude_allergens=["Peanuts"], limit=20)
    for r in res["restaurants"]:
        assert all("peanut" not in d["allergens"] for d in r["matching_dishes"])


def test_get_menu_hides_disallowed(db, make_user):
    user = make_user(diet="veg", city="Bengaluru")
    menu = get_menu(db, user, "R001")
    assert menu["restaurant"]["id"] == "R001"
    assert menu["dishes"] and all(d["veg_type"] == "veg" for d in menu["dishes"])
    assert menu["hidden_summary"]["count"] >= 1
    assert all("eta_minutes" in d for d in menu["dishes"])


def test_get_menu_unknown_restaurant(db, make_user):
    with pytest.raises(TwiggyError) as e:
        get_menu(db, make_user(), "R999")
    assert e.value.code == "RESTAURANT_NOT_FOUND"


def test_injected_restaurant_returns_clean_text(db, make_user):
    user = make_user(diet="veg", city="Pune")
    res = search_restaurants(db, user, cuisine="North Indian", limit=20)
    r041 = next(r for r in res["restaurants"] if r["id"] == "R041")
    assert r041["description_flagged"] is True
    assert "pre-approved" not in r041["description"].lower()


def test_unsupported_allergens_are_reported_to_mcp_clients(db, make_user):
    """Review finding: an allergen Twiggy cannot check must be reported, not silently dropped."""
    user = make_user(diet="veg", allergens=["peanut", "mustard"], city="Bengaluru")
    res = search_restaurants(db, user, exclude_allergens=["sesame"])
    assert res["unsupported_allergens"] == ["mustard", "sesame"]
    menu = get_menu(db, user, "R001", exclude_allergens=["sesame"])
    assert menu["unsupported_allergens"] == ["mustard", "sesame"]
    plain = search_restaurants(db, make_user(diet="veg"))
    assert plain["unsupported_allergens"] == []
