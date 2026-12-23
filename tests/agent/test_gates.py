import pytest

from app.agent.gates import TurnState, check_place_order, clarify_hint, is_affirmative, looks_hinglish


@pytest.mark.parametrize("text", ["yes", "Yes please", "haan", "ok go ahead", "confirm", "haan kar do",
                                  "YES!", "yep", "sure, place the order", "theek hai", "Confirmed."])
def test_affirmative(text):
    assert is_affirmative(text) is True


@pytest.mark.parametrize("text", ["yes but make it two", "no", "wait", "not yet", "haan nahi", "yes, change it",
                                  "cancel", "yes instead get biryani", "", "maybe", "what is the total?"])
def test_not_affirmative(text):
    assert is_affirmative(text) is False


def test_place_order_blocked_without_earlier_preview():
    s = TurnState(turn=1)
    assert check_place_order(s, "yes", {}) is not None


def test_place_order_blocked_when_preview_in_same_turn():
    s = TurnState(turn=2, preview_shown_turn=2)
    assert check_place_order(s, "yes", {}) is not None


def test_place_order_blocked_without_yes():
    s = TurnState(turn=3, preview_shown_turn=2)
    assert check_place_order(s, "make it spicy", {}) is not None


def test_place_order_allowed_after_preview_and_yes():
    s = TurnState(turn=3, preview_shown_turn=2)
    assert check_place_order(s, "yes please", {}) is None


def test_high_value_needs_second_yes_after_being_asked():
    s = TurnState(turn=3, preview_shown_turn=2)
    assert check_place_order(s, "yes", {"confirm_high_value": True}) is not None  # never asked about amount
    s = TurnState(turn=4, preview_shown_turn=2, high_value_asked_turn=3)
    assert check_place_order(s, "yes", {"confirm_high_value": True}) is None
    s = TurnState(turn=3, preview_shown_turn=2, high_value_asked_turn=3)
    assert check_place_order(s, "yes", {"confirm_high_value": True}) is not None  # asked in this same turn


def test_clarify_hint():
    assert clarify_hint("make it two", cart_empty=True, history_len=0)
    assert clarify_hint("something nice", cart_empty=True, history_len=0)
    assert clarify_hint("make it two", cart_empty=False, history_len=4) is None
    assert clarify_hint("order something spicy under 300 that arrives in 30 minutes", True, 0) is None
    assert clarify_hint("chicken biryani for two", True, 0) is None
    assert clarify_hint("a dessert under 150", True, 0) is None


@pytest.mark.parametrize("text", ["kuch spicy chahiye 300 ke andar, veg", "Kuch halka sa khana hai, budget 250",
                                  "mujhe biryani chahiye", "bhai jaldi kuch bhej do", "dosa mil jayega kya?"])
def test_hinglish_detected(text):
    assert looks_hinglish(text)


@pytest.mark.parametrize("text", ["something spicy under 300", "haan", "yes", "order my usual", "paneer tikka please",
                                  "I want chicken biryani for two", "make it two", "ok"])
def test_english_and_single_words_are_not_hinglish(text):
    assert not looks_hinglish(text)


def test_vague_request_with_a_usual_offers_it_first():
    hint = clarify_hint("hi, I'm hungry", cart_empty=True, history_len=0,
                        usual="Mysore Masala Dosa from Chaat Hub 1")
    assert "Mysore Masala Dosa from Chaat Hub 1" in hint and "usual" in hint.lower()


def test_vague_request_without_a_usual_offers_options():
    hint = clarify_hint("hi, I'm hungry", cart_empty=True, history_len=0)
    assert "usual" not in hint.lower() and "time of day" in hint


def test_yes_to_a_stale_preview_is_blocked():
    """Review finding: preview in turn 1, a question in turn 2, then 'yes' in turn 3 must not place the old preview."""
    state = TurnState(turn=3, preview_shown_turn=1)
    assert check_place_order(state, "yes", {"confirmation_id": "cf_x"}) is not None


def test_yes_right_after_the_preview_is_allowed():
    assert check_place_order(TurnState(turn=2, preview_shown_turn=1), "yes", {"confirmation_id": "cf_x"}) is None


def test_second_yes_after_high_value_reask_is_allowed():
    state = TurnState(turn=3, preview_shown_turn=1, high_value_asked_turn=2)
    assert check_place_order(state, "yes", {"confirmation_id": "cf_x", "confirm_high_value": True}) is None
