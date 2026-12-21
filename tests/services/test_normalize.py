import pytest

from app.errors import TwiggyError
from app.services.normalize import normalize_allergens, normalize_city, normalize_diet


@pytest.mark.parametrize("raw,expected", [
    ("veg", "veg"), ("Veg", "veg"), ("vegetarian", "veg"),
    ("egg", "eggetarian"), ("eggetarian", "eggetarian"), ("ovo", "eggetarian"),
    ("nonveg", "nonveg"), ("non-veg", "nonveg"), ("non_veg", "nonveg"), ("Non Vegetarian", "nonveg"),
    ("jain", "jain"), (" JAIN ", "jain"),
])
def test_normalize_diet(raw, expected):
    assert normalize_diet(raw) == expected


def test_normalize_diet_rejects_unknown():
    with pytest.raises(TwiggyError) as e:
        normalize_diet("carnivore")
    assert e.value.code == "INVALID_DIET"


def test_normalize_allergens_maps_synonyms():
    known, unsupported = normalize_allergens(
        ["Peanuts", "tree nuts", "milk", "Wheat", "eggs", "Prawn", "soya", "sesame", "dairy"])
    assert known == ["peanut", "tree_nut", "dairy", "gluten", "egg", "shellfish", "soy"]
    assert unsupported == ["sesame"]


def test_normalize_allergens_nuts_means_both():
    known, _ = normalize_allergens(["nuts"])
    assert set(known) == {"peanut", "tree_nut"}


def test_normalize_allergens_accepts_none_and_string():
    assert normalize_allergens(None) == ([], [])
    assert normalize_allergens("peanut, soy") == (["peanut", "soy"], [])


@pytest.mark.parametrize("raw,expected", [
    ("Bengaluru", "Bengaluru"), ("bangalore", "Bengaluru"), ("Bengaluru ", "Bengaluru"),
    ("bombay", "Mumbai"), ("New Delhi", "Delhi"), ("madras", "Chennai"), ("Poona", "Pune"),
    ("HYDERABAD", "Hyderabad"),
])
def test_normalize_city(raw, expected):
    assert normalize_city(raw) == expected


def test_normalize_city_unknown():
    with pytest.raises(TwiggyError) as e:
        normalize_city("Atlantis")
    assert e.value.code == "UNKNOWN_CITY"
    assert "Bengaluru" in e.value.hint
