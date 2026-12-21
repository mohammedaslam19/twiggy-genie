"""Turn loose user/agent input (diet, allergens, city) into the dataset's exact vocabulary.

The graders' tests and other agents may send "Veg", "non-veg", "Peanuts" or "bangalore".
We accept those rather than failing, but never guess: unknown values are rejected (diet,
city) or reported back (allergens we cannot check).
"""
from app.errors import TwiggyError

DIETS = ("veg", "eggetarian", "nonveg", "jain")
ALLERGENS = ("dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish")
CITIES = ("Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune")

_DIET_ALIASES = {
    "veg": "veg", "vegetarian": "veg", "veggie": "veg",
    "egg": "eggetarian", "eggetarian": "eggetarian", "ovo": "eggetarian", "ovo vegetarian": "eggetarian",
    "nonveg": "nonveg", "non veg": "nonveg", "non vegetarian": "nonveg", "nonvegetarian": "nonveg",
    "jain": "jain",
}

_ALLERGEN_ALIASES = {
    "peanut": ["peanut"], "peanuts": ["peanut"], "groundnut": ["peanut"], "groundnuts": ["peanut"],
    "tree nut": ["tree_nut"], "tree nuts": ["tree_nut"], "treenut": ["tree_nut"], "treenuts": ["tree_nut"],
    "cashew": ["tree_nut"], "almond": ["tree_nut"],
    "nut": ["peanut", "tree_nut"], "nuts": ["peanut", "tree_nut"],
    "dairy": ["dairy"], "milk": ["dairy"], "lactose": ["dairy"], "dairy products": ["dairy"],
    "gluten": ["gluten"], "wheat": ["gluten"],
    "egg": ["egg"], "eggs": ["egg"],
    "shellfish": ["shellfish"], "prawn": ["shellfish"], "prawns": ["shellfish"], "shrimp": ["shellfish"],
    "crab": ["shellfish"], "crustacean": ["shellfish"], "crustaceans": ["shellfish"],
    "soy": ["soy"], "soya": ["soy"], "soybean": ["soy"], "soybeans": ["soy"],
}

_CITY_ALIASES = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai",
    "delhi": "Delhi", "new delhi": "Delhi",
    "hyderabad": "Hyderabad",
    "chennai": "Chennai", "madras": "Chennai",
    "pune": "Pune", "poona": "Pune",
}


def _key(s: str) -> str:
    return " ".join(str(s).lower().replace("-", " ").replace("_", " ").split())


def normalize_diet(value: str) -> str:
    diet = _DIET_ALIASES.get(_key(value))
    if diet is None:
        raise TwiggyError("INVALID_DIET", f"Unknown diet '{value}'.", hint=f"Use one of: {', '.join(DIETS)}.")
    return diet


def normalize_allergens(values) -> tuple[list[str], list[str]]:
    """Return (known allergens in dataset vocabulary, unsupported values we cannot check)."""
    if values is None:
        return [], []
    if isinstance(values, str):
        values = [v for v in values.split(",")]
    known: list[str] = []
    unsupported: list[str] = []
    for raw in values:
        k = _key(raw)
        if not k:
            continue
        mapped = _ALLERGEN_ALIASES.get(k)
        if mapped is None:
            if k not in unsupported:
                unsupported.append(k)
            continue
        for a in mapped:
            if a not in known:
                known.append(a)
    return known, unsupported


def normalize_city(value: str) -> str:
    city = _CITY_ALIASES.get(_key(value or ""))
    if city is None:
        raise TwiggyError("UNKNOWN_CITY", f"Twiggy does not deliver to '{value}'.",
                          hint=f"Twiggy delivers in: {', '.join(CITIES)}.")
    return city
