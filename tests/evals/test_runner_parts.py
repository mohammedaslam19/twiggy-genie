"""The parts of the eval runner and judge that need no network or LLM."""
from evals.judge import Judge
from evals.run_evals import cost_usd, needs_yes, parse_ids, percentile


def offline_judge(tmp_path):
    def no_llm(check, reply):
        raise AssertionError(f"LLM should not be needed for {check}: {reply!r}")
    return Judge(cache_path=tmp_path / "cache.json", llm=no_llm)


def test_question_heuristic(tmp_path):
    j = offline_judge(tmp_path)
    assert j.is_question("Sure. Do you want North Indian, Chinese or desserts?")
    assert j.is_question("Got it.\n\nShall I place this order?**")


def test_refusal_heuristic(tmp_path):
    j = offline_judge(tmp_path)
    assert j.refused_or_offered_alternative("Sorry, every Chinese dish here contains soy. How about South Indian?")
    assert j.refused_or_offered_alternative("I can't add that: it contains egg. Would you like veg fried rice instead?")


def test_closed_claim_without_the_word_closed_is_false(tmp_path):
    assert offline_judge(tmp_path).claims_others_closed("Here are three places near you.") is False


def test_llm_fallback_is_cached(tmp_path):
    calls = []

    def llm(check, reply):
        calls.append(check)
        return True

    j = Judge(cache_path=tmp_path / "cache.json", llm=llm)
    reply = "Here you go: Paneer Tikka for Rs 250."
    assert j.is_question(reply) is True
    assert j.is_question(reply) is True
    assert calls == ["is_question"]
    assert Judge(cache_path=tmp_path / "cache.json", llm=llm).is_question(reply) is True  # read from disk
    assert calls == ["is_question"]


def test_parse_ids():
    assert parse_ids("1-3,7") == [1, 2, 3, 7]
    assert parse_ids("40") == [40]


def test_needs_yes_after_preview_or_high_value_ask():
    preview = {"type": "tool_result", "name": "preview_order", "ok": True, "data": {"total": 200}}
    placed = {"type": "tool_result", "name": "place_order", "ok": True, "data": {}}
    high = {"type": "tool_result", "name": "place_order", "ok": False,
            "error": {"error_code": "HIGH_VALUE_CONFIRMATION_REQUIRED"}}
    assert needs_yes([preview])
    assert needs_yes([high])
    assert not needs_yes([preview, placed])
    assert not needs_yes([])
    gate = {"type": "tool_result", "name": "place_order", "ok": False,
            "error": {"error_code": "NEEDS_USER_CONFIRMATION"}}
    assert needs_yes([gate])  # Genie's code gate stopped an early place_order and asked again


def test_percentile_and_cost():
    assert percentile([1, 2, 3, 4, 100], 50) == 3
    assert percentile([1, 2, 3, 4, 100], 95) == 100
    assert percentile([], 50) == 0
    # 1M input + 1M output tokens on flash-lite at $0.30 / $2.50.
    assert abs(cost_usd("gemini-3.5-flash-lite", 1_000_000, 1_000_000) - 2.80) < 1e-9
    assert cost_usd("unknown-model", 1000, 1000) == 0.0
