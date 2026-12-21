import pytest

from app.agent.gates import TurnState, check_place_order, clarify_hint, is_affirmative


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
