"""The prompt's ask-vs-act rule. Eval intent 23 ("jain food, gluten free") failed because rule 1 called any
request without a dish/cuisine/meal ambiguous, so the model asked instead of ordering."""
from app.agent.prompts import SYSTEM


def test_a_diet_or_category_counts_as_specific_enough_to_act():
    rule1 = SYSTEM.split("2. Find food")[0]
    assert "diet" in rule1 and "category" in rule1


def test_prompt_has_worked_examples_for_ask_vs_act():
    examples = SYSTEM.split("Examples")[1]
    assert '"jain food, gluten free"' in examples        # act: pick the best safe dish and preview
    assert '"hungry"' in examples                         # ask: one question, 2-3 options
    assert '"yes but make it two"' in examples            # not a yes: change and preview again


def test_suggestions_must_come_from_tool_results():
    """Live run 3: #3 offered 'mutton rogan josh' after a search found nothing safe, and #11/#32/#39 named
    dishes (gulab jamun, pav bhaji, brownie) in a clarifying question without looking anything up."""
    assert "only name dishes that a tool returned" in SYSTEM
    hungry = next(line for line in SYSTEM.splitlines() if '"hungry"' in line)
    assert "Schezwan" not in hungry  # the example itself named a specific dish
