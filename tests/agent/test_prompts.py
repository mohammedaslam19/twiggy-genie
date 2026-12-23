"""The prompt's ask-vs-act rule. Eval intent 23 ("jain food, gluten free") failed because rule 1 called any
request without a dish/cuisine/meal ambiguous, so the model asked instead of ordering."""
from app.agent.prompts import SYSTEM


def test_a_diet_or_category_counts_as_specific_enough_to_act():
    rule1 = SYSTEM.split("2. Find food")[0]
    assert "diet" in rule1 and "category" in rule1


def _examples_block() -> str:
    return SYSTEM.split("Examples (ask vs act):")[1].split("\n\n")[0]


def test_prompt_has_worked_examples_for_ask_vs_act():
    examples = _examples_block()
    assert examples.count("-> act") >= 2 and "-> ask ONE question" in examples and "-> not a yes" in examples


def test_no_prompt_example_is_copied_from_the_eval_set():
    """Examples tuned on the golden set would pass the eval and fail on real users' wording. The only
    eval phrases allowed in the prompt are the ones the brief itself names as required behaviour (M4)."""
    import json
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    intents = json.loads((root / "data" / "intents.json").read_text(encoding="utf-8")) + \
        json.loads((root / "evals" / "extra_intents.json").read_text(encoding="utf-8")) + \
        json.loads((root / "evals" / "heldout_intents.json").read_text(encoding="utf-8"))
    texts = [i["text"].lower() for i in intents]
    from_the_brief = {"make it two"}
    utterances = re.findall(r'"([^"]+)"(?: \([^)]*\))? ->', _examples_block())  # the user's words, not tool args
    assert len(utterances) >= 4
    for quote in utterances:
        q = quote.lower()
        leaked = [t for t in texts if q in t or t in q]
        assert not leaked or q in from_the_brief, f"prompt example {quote!r} copies eval intents {leaked}"


def test_suggestions_must_come_from_tool_results():
    """Live run 3: #3 offered 'mutton rogan josh' after a search found nothing safe, and #11/#32/#39 named
    dishes (gulab jamun, pav bhaji, brownie) in a clarifying question without looking anything up."""
    assert "only name dishes that a tool returned" in SYSTEM
    ask = next(line for line in _examples_block().splitlines() if "-> ask ONE question" in line)
    assert "Schezwan" not in ask  # an example must not itself name a dish nobody looked up
