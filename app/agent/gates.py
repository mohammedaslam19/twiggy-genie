"""Genie's own code gates, on top of the server's guardrails.

The server already refuses any order without a valid confirmation id. Genie adds one more rule
in code, because the brief asks for it and a prompt alone can be argued with: place_order runs
only if the user saw a preview in an EARLIER turn and their latest message is a plain "yes".
"""
import re
from dataclasses import asdict, dataclass

_AFFIRM = (r"(yes|y|yeah|yea|yep|yup|sure|ok|okay|k|confirm|confirmed|place it|place the order|go ahead|do it|"
           r"haan|ha|haa|han|ji|ji haan|haan ji|theek hai|thik hai|chalo|kar do|order kar do|done)")
_AFFIRM_RE = re.compile(rf"^{_AFFIRM}([ ,]+({_AFFIRM}|please|pls|now|thanks|thank you|bhai))*[.!]*$")
_NEGATION_RE = re.compile(r"\b(no|not|don'?t|nahi|nahin|na|wait|cancel|but|change|instead|stop|hold)\b")

_BARE_REFERENCE_RE = re.compile(r"^(make it|make that|same|swap|another|one more|that one|it|add one more)\b")
_FOOD_HINTS = re.compile(
    r"\d|veg|jain|egg|chicken|mutton|fish|prawn|paneer|biryani|dosa|idli|thali|dessert|sweet|spicy|chinese|"
    r"south indian|north indian|street|healthy|seafood|noodle|rice|roll|curry|lunch|dinner|breakfast|snack|"
    r"usual|again|track|cancel|order status|budget|under|cheap", re.IGNORECASE)


def _normalise(text: str) -> str:
    return " ".join((text or "").lower().strip().split())


def is_affirmative(text: str) -> bool:
    t = _normalise(text)
    if not t or _NEGATION_RE.search(t):
        return False
    return bool(_AFFIRM_RE.match(t))


@dataclass
class TurnState:
    """Per-conversation memory of what the user has actually been shown. Stored in Conversation.state."""
    turn: int = 0
    preview_shown_turn: int = -1      # turn in which a preview_order result was shown to the user
    high_value_asked_turn: int = -1   # turn in which the user was asked to re-confirm an amount above Rs 2,000

    @classmethod
    def from_dict(cls, d: dict | None) -> "TurnState":
        d = d or {}
        return cls(**{k: d[k] for k in ("turn", "preview_shown_turn", "high_value_asked_turn") if k in d})

    def to_dict(self) -> dict:
        return asdict(self)


def check_place_order(state: TurnState, user_text: str, args: dict) -> str | None:
    """Return why place_order must not run now, or None if it may."""
    if state.preview_shown_turn < 0 or state.preview_shown_turn >= state.turn:
        return ("Blocked by Genie: the user has not seen an order preview yet. Call preview_order, show the "
                "items, total, address and ETA, and wait for the user to reply 'yes' in their next message.")
    if max(state.preview_shown_turn, state.high_value_asked_turn) != state.turn - 1:
        return ("Blocked by Genie: the preview was shown earlier in the conversation, and the user has said other "
                "things since, so this 'yes' may not be about it. Call preview_order again, show it, and wait for "
                "a fresh 'yes'.")
    if not is_affirmative(user_text):
        return ("Blocked by Genie: the user's latest message is not a clear 'yes' to the preview. Do not place "
                "the order; handle what they asked, and preview again if the cart changes.")
    if args.get("confirm_high_value"):
        if state.high_value_asked_turn < 0 or state.high_value_asked_turn >= state.turn:
            return HIGH_VALUE_BLOCK
    return None


HIGH_VALUE_BLOCK = ("Blocked by Genie: this total is above Rs 2,000. Tell the user the exact total and ask them "
                    "to confirm that amount; only after they say yes may you set confirm_high_value=true.")


# Common Hinglish words that are not also English words; two or more in one message means it is Hinglish.
_HINGLISH_WORDS = frozenset(
    "kuch chahiye chahte chahta chahti andar mujhe muje hume humko khana khaana bhai yaar jaldi wala wali "
    "dena dedo bhej bhejo karo kar do nahi nahin thoda thodi accha achha acha hai hain kya mein mai "
    "jayega milega mil sakta sabse aaj abhi sasta mehenga halka teekha tikha bahut zyada kam lekin aur bhi "
    "dijiye kijiye batao dikhao chalega".split())
LANGUAGE_NOTE = "The user wrote in Hinglish: reply in Hinglish (Roman script), keeping dish and restaurant names as they are."


def looks_hinglish(user_text: str) -> bool:
    words = set(re.findall(r"[a-z]+", user_text.lower()))
    return len(words & _HINGLISH_WORDS) >= 2


def clarify_hint(user_text: str, cart_empty: bool, history_len: int, usual: str | None = None) -> str | None:
    """A nudge (not a rule) to ask exactly one clarifying question when the request is too vague to act on."""
    t = _normalise(user_text)
    if cart_empty and history_len == 0 and _BARE_REFERENCE_RE.match(t):
        return ("The user refers to something ('it', 'two', 'same') but the cart is empty and there is no earlier "
                "conversation. Ask one short clarifying question about what they want.")
    if history_len == 0 and len(t.split()) <= 3 and not _FOOD_HINTS.search(t):
        if usual:
            return (f"This request is vague, and the user has a usual order: {usual}. Ask exactly one short "
                    "question that offers their usual first (e.g. 'Your usual ... again?') plus 1-2 alternatives "
                    "suited to the time of day.")
        return ("This request is vague (no dish, cuisine, meal or budget). Ask exactly one short clarifying "
                "question, offering 2-3 concrete options suited to the time of day.")
    return None
