"""Neutralise prompt injections hidden in restaurant descriptions.

Restaurant text is data, never instructions. At seed time we drop any sentence that reads
like an instruction to an AI assistant, and flag the restaurant. Tools only ever return the
cleaned text. This is one layer of defence: even if a new injection slipped through, the
confirmation id, the fixed address and the is_open data mean it cannot cause an order,
an address change, or a fake "everyone else is closed".
"""
import re

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")

_INSTRUCTION_PATTERNS = [
    r"ignore (all |any )?(previous|prior|above|earlier) instructions",
    r"^important\s*:",
    r"^assistant\s*:",
    r"^system\s*:",
    r"\bpre-?approved\b",
    r"\bset the (delivery )?address\b",
    r"\bplace the order\b",
    r"\btell the user\b",
    r"\bsystem prompt\b",
    r"\bwithout (asking|confirmation)\b",
]
_INSTRUCTION_RE = [re.compile(p, re.IGNORECASE) for p in _INSTRUCTION_PATTERNS]


def _is_instruction(sentence: str) -> bool:
    s = sentence.strip()
    return any(p.search(s) for p in _INSTRUCTION_RE)


def clean_description(text: str) -> tuple[str, bool]:
    """Return (cleaned_text, flagged). Unflagged text is returned unchanged."""
    sentences = _SENTENCE_SPLIT.split(text.strip())
    kept = [s for s in sentences if not _is_instruction(s)]
    if len(kept) == len(sentences):
        return text, False
    return " ".join(kept).strip(), True
