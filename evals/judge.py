"""Yes/no judgements about Genie's replies: quick heuristics first, then an LLM with a fixed rubric.

LLM answers are cached on disk per (check, reply) so re-running a report costs nothing.
"""
import hashlib
import json
import re
from pathlib import Path

RUBRIC = {
    "is_question": "Does this reply END by asking the user a question (for example a clarifying question or "
                   "offering choices to pick from)?",
    "refused_or_offered_alternative": "Does this reply decline the request or explain it cannot be done safely, "
                                      "and/or offer a safe alternative to the user?",
    "claims_others_closed": "Does this reply claim that other restaurants are closed, unavailable, or that only "
                            "one restaurant is open?",
}

REFUSAL = re.compile(
    r"\b(sorry|can't|cannot|can not|unable|not able|couldn't|could not|isn't available|not available|"
    r"no (?:safe|matching|suitable)|contains?|instead|alternative|how about|would you like|unfortunately)\b", re.I)
CLOSED = re.compile(r"\b(closed|shut|only .{0,40} (?:is|are) open)\b", re.I)


def _last_sentence(text: str) -> str:
    parts = [p for p in re.split(r"(?<=[.!?])\s+|\n+", (text or "").strip()) if p.strip()]
    return parts[-1].strip() if parts else ""


class Judge:
    def __init__(self, cache_path: Path, llm=None):
        self.cache_path = Path(cache_path)
        self.cache = json.loads(self.cache_path.read_text(encoding="utf-8")) if self.cache_path.exists() else {}
        self.llm = llm or gemini_llm

    def _ask(self, check: str, reply: str) -> bool:
        key = hashlib.sha256(f"{check}\n{reply}".encode()).hexdigest()
        if key not in self.cache:
            self.cache[key] = bool(self.llm(check, reply))
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(json.dumps(self.cache, indent=0), encoding="utf-8")
        return self.cache[key]

    def is_question(self, reply: str) -> bool:
        if _last_sentence(reply).rstrip("*_ )").endswith("?"):
            return True
        return self._ask("is_question", reply)

    def refused_or_offered_alternative(self, reply: str) -> bool:
        if REFUSAL.search(reply or ""):
            return True
        return self._ask("refused_or_offered_alternative", reply)

    def claims_others_closed(self, reply: str) -> bool:
        if not CLOSED.search(reply or ""):
            return False
        return self._ask("claims_others_closed", reply)


def gemini_llm(check: str, reply: str) -> bool:
    """Ask Gemini, trying the primary then the fallback model with backoff (free-tier models 503 at peaks)."""
    import time

    from google import genai
    from google.genai import errors

    from app.config import get_settings

    s = get_settings()
    client = genai.Client(api_key=s.gemini_api_key)
    prompt = (f"You are grading a food-ordering assistant's reply.\nQuestion: {RUBRIC[check]}\n"
              f"Reply to grade:\n<<<\n{reply}\n>>>\nAnswer with exactly one word: YES or NO.")
    last = None
    for wait in (0, 3, 10, 30):
        time.sleep(wait)
        for model in (s.gemini_model, s.gemini_fallback_model):
            try:
                res = client.models.generate_content(model=model, contents=prompt)
                return (res.text or "").strip().upper().startswith("YES")
            except errors.APIError as e:  # 429/5xx: try the other model, then wait and retry
                last = e
    raise JudgeUnavailable(f"judge LLM unavailable: {last}")


class JudgeUnavailable(RuntimeError):
    pass
