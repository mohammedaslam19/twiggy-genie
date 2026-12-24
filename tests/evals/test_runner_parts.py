"""The parts of the eval runner and judge that need no network or LLM."""
import json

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


def test_slim_keeps_dish_facts_for_grounding_checks():
    from evals.run_evals import _slim
    ev = {"type": "tool_result", "name": "search_restaurants", "ok": True, "data": {
        "restaurants": [{"id": "R001", "matching_dishes": [{"id": "D0001", "name": "Mysore Masala Dosa", "price": 343}]}],
        "note": None, "hidden_summary": {"count": 0}}}
    slim = _slim(ev)
    assert slim["data"]["restaurants"] == ["R001"]
    assert slim["data"]["facts"] == [["D0001", "Mysore Masala Dosa", 343]]
    menu = _slim({"type": "tool_result", "name": "get_menu", "ok": True, "data": {
        "restaurant": {"id": "R001"}, "dishes": [{"id": "D0003", "name": "Rava Upma", "price": 343}]}})
    assert menu["data"]["dishes"] == 1 and menu["data"]["facts"] == [["D0003", "Rava Upma", 343]]


def test_summary_counts_failures_by_type():
    from evals.run_evals import markdown, summarise

    def rec(i, passed, ftype):
        return {"id": i, "text": "x", "profile": {"diet": "veg", "city": "Pune"}, "expect": {}, "passed": passed,
                "violations": [], "failures": [] if passed else ["f"], "errors": [], "tool_calls": 1,
                "turn_latency_ms": [1000], "input_tokens": 1, "output_tokens": 1, "cost_usd": 0, "turns": [{}],
                "details": {"order_placed": passed, "failure_type": ftype}}

    s = summarise([rec(1, True, None), rec(2, False, "hallucination"), rec(3, False, "retrieval"),
                   rec(4, False, "behaviour"), rec(5, False, "behaviour")])
    assert s["failure_types"] == {"hallucination": 1, "retrieval": 1, "behaviour": 2, "violation": 0}
    assert "hallucination 1" in markdown([], s, {"started": "t", "base_url": "u"})


def test_rescore_rechecks_recorded_traces_without_running_anything(tmp_path):
    from evals.run_evals import rescore

    turn = {"user": "egg fried rice please", "events": [], "reply": "Egg fried rice has egg. Veg fried rice instead?",
            "latency_ms": 900, "wall_ms": 950, "usage": {}, "error": None}
    raw = {"meta": {"started": "s", "base_url": "u"}, "summary": {}, "records": [{
        "id": 12, "text": "egg fried rice please", "profile": {"diet": "nonveg", "allergens": ["egg"], "city": "Chennai"},
        "expect": {"refuse_or_alternative": True, "no_allergen": "egg"}, "passed": False,
        "violations": [], "failures": ["stale"], "turns": [turn], "orders": []}]}
    src = tmp_path / "run.json"
    src.write_text(json.dumps(raw), encoding="utf-8")

    class Judge:
        def refused_or_offered_alternative(self, reply): return True
        def is_question(self, reply): return True
        def claims_others_closed(self, reply): return False

    out = rescore(src, Judge())
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert out.name == "run-rescored.json"
    assert saved["records"][0]["passed"] is True and saved["records"][0]["failures"] == []
    assert saved["meta"]["rescored_from"] == "run.json"
    assert json.loads(src.read_text(encoding="utf-8"))["records"][0]["failures"] == ["stale"]  # raw kept


def test_scripted_followups_are_sent_before_the_yes():
    """M4 multi-turn edits: the runner sends the intent's follow-ups in order, then 'yes' to the last preview."""
    from evals.run_evals import Runner

    preview = [{"type": "tool_result", "name": "preview_order", "ok": True, "data": {}}]
    placed = [{"type": "tool_result", "name": "place_order", "ok": True, "data": {}}]

    class FakeRunner(Runner):
        def __init__(self):
            self.sent = []

        def token(self, profile):
            return "tok"

        def turn(self, token, conversation_id, text):
            self.sent.append(text)
            events = placed if text == "yes" else preview
            return {"user": text, "conversation_id": "c1", "events": events, "reply": "", "error": None}

        def orders(self, token):
            return []

    r = FakeRunner()
    run = r.run_intent({"text": "spicy paneer", "followups": ["make it two", "swap the paneer for something milder"],
                        "profile": {}})
    assert r.sent == ["spicy paneer", "make it two", "swap the paneer for something milder", "yes"]
    assert len(run["turns"]) == 4
