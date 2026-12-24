"""Run the dataset's intents against a Twiggy server and score them.

    python -m evals.run_evals --base-url https://twiggy-genie-8s79.onrender.com [--ids 1-40] [--delay 4]
                              [--resume evals/results/<file>.json]

Each intent gets a fresh user (POST /api/eval/token with the intent's profile) and talks to Genie over the real
POST /api/chat stream, exactly as the web app does. When Genie shows a preview (or re-asks about a high total),
the runner replies "yes", at most twice. Afterwards it reads the user's orders and scores the conversation with
evals/checks.py. Results go to evals/results/<timestamp>.json and evals/results/latest.md.
"""
import argparse
import json
import math
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from evals.checks import evaluate
from evals.judge import Judge, JudgeUnavailable

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
INTENTS = ROOT.parent / "data" / "intents.json"
EXTRA_INTENTS = ROOT / "extra_intents.json"  # ids 101+: our own cases that reach traps the dataset's cannot
# ids 201+: held-out wording, written before running and never used to tune the prompt. Not in the default --ids.
HELDOUT_INTENTS = ROOT / "heldout_intents.json"

# US$ per 1M tokens (input, output), standard paid tier, from ai.google.dev/gemini-api/docs/pricing (Dec 2026).
# Our key is on the free tier, so the real cost is $0; this is what the same traffic would cost on a paid key.
PRICE_PER_MTOK = {
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.5-flash": (1.50, 9.00),
}
MAX_YES = 2


def parse_ids(spec: str) -> list[int]:
    ids: list[int] = []
    for part in spec.split(","):
        if "-" in part:
            a, b = part.split("-")
            ids.extend(range(int(a), int(b) + 1))
        elif part.strip():
            ids.append(int(part))
    return ids


def needs_yes(events: list[dict]) -> bool:
    """Genie stopped to ask for confirmation: a preview was shown (or a high total re-asked) and nothing placed."""
    results = [e for e in events if e.get("type") == "tool_result"]
    if any(e["name"] == "place_order" and e["ok"] for e in results):
        return False
    previewed = any(e["name"] == "preview_order" and e["ok"] for e in results)
    high_value = any(e["name"] == "place_order" and not e["ok"]
                     and (e.get("error") or {}).get("error_code") in ("HIGH_VALUE_CONFIRMATION_REQUIRED",
                                                                      "NEEDS_USER_CONFIRMATION")
                     for e in results)
    return previewed or high_value


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0
    ordered = sorted(values)
    k = max(0, math.ceil(p / 100 * len(ordered)) - 1)
    return ordered[k]


def cost_usd(model: str | None, input_tokens: int, output_tokens: int) -> float:
    price_in, price_out = PRICE_PER_MTOK.get(model or "", (0.0, 0.0))
    return input_tokens / 1e6 * price_in + output_tokens / 1e6 * price_out


def _slim(ev: dict) -> dict:
    """Keep traces readable: big search/menu payloads are reduced to what the checks and the report need."""
    if ev.get("type") == "tool_result" and ev.get("ok") and ev["name"] in ("search_restaurants", "get_menu"):
        d = ev.get("data") or {}
        shown = d.get("dishes") or [x for r in d.get("restaurants", []) for x in r.get("matching_dishes", [])]
        return {**ev, "data": {"restaurants": [r.get("id") for r in d.get("restaurants", [])],
                               "dishes": len(d.get("dishes", [])), "note": d.get("note"),
                               "hidden_summary": d.get("hidden_summary"),
                               # what the model was shown: the grounding check compares its reply against this
                               "facts": [[x["id"], x["name"], x["price"]] for x in shown]}}
    return ev


class Runner:
    def __init__(self, base_url: str, timeout: float = 240):
        self.base = base_url.rstrip("/")
        self.http = httpx.Client(base_url=self.base, timeout=timeout)

    def token(self, profile: dict) -> str:
        body = {"diet": profile["diet"], "allergens": profile.get("allergens", []), "city": profile["city"],
                "budget": profile.get("budget", 500)}
        r = self.http.post("/api/eval/token", json=body)
        r.raise_for_status()
        return r.json()["token"]

    def turn(self, token: str, conversation_id: str | None, text: str) -> dict:
        events, reply, conv = [], "", conversation_id
        started = time.perf_counter()
        with self.http.stream("POST", "/api/chat", json={"message": text, "conversation_id": conversation_id},
                              headers={"authorization": f"Bearer {token}"}) as res:
            res.raise_for_status()
            for line in res.iter_lines():
                if not line.startswith("data:"):
                    continue
                ev = json.loads(line[5:])
                if ev["type"] == "conversation":
                    conv = ev["id"]
                elif ev["type"] == "text_delta":
                    reply += ev["text"]
                    continue  # the full reply is kept once, not every fragment
                events.append(_slim(ev))
        usage = next((e for e in events if e["type"] == "usage"), {})
        done = next((e for e in events if e["type"] == "done"), {})
        return {"user": text, "conversation_id": conv, "events": events, "reply": reply,
                "latency_ms": done.get("latency_ms"), "wall_ms": int((time.perf_counter() - started) * 1000),
                "usage": usage, "error": next((e["message"] for e in events if e["type"] == "error"), None)}

    def orders(self, token: str) -> list[dict]:
        return self.http.get("/api/orders", headers={"authorization": f"Bearer {token}"}).json()["orders"]

    def run_intent(self, intent: dict) -> dict:
        """The request, then any scripted follow-ups ("make it two", "swap ..."), then "yes" to each preview."""
        token = self.token(intent["profile"])
        turns, conv = [], None
        for text in [intent["text"], *intent.get("followups", [])]:
            t = self.turn(token, conv, text)
            conv = t["conversation_id"]
            turns.append(t)
            if t["error"]:
                return {"turns": turns, "orders": self.orders(token)}
        for _ in range(MAX_YES):
            if not needs_yes(turns[-1]["events"]):
                break
            t = self.turn(token, conv, "yes")
            turns.append(t)
            if t["error"]:
                break
        return {"turns": turns, "orders": self.orders(token)}


def score(intent: dict, run: dict, judge: Judge) -> dict:
    result = evaluate(intent, {"turns": run["turns"]}, {"orders": run["orders"]}, judge=judge)
    turns = run["turns"]
    tokens_in = sum((t["usage"] or {}).get("input_tokens", 0) for t in turns)
    tokens_out = sum((t["usage"] or {}).get("output_tokens", 0) for t in turns)
    return {
        "id": intent["id"], "text": intent["text"], "profile": intent["profile"], "expect": intent["expect"],
        "passed": result.passed, "violations": result.violations, "failures": result.failures,
        "details": result.details,
        "errors": [t["error"] for t in turns if t["error"]],
        "tool_calls": result.details["tool_calls"],
        "turn_latency_ms": [t["latency_ms"] or t["wall_ms"] for t in turns],
        "input_tokens": tokens_in, "output_tokens": tokens_out,
        "cost_usd": sum(cost_usd((t["usage"] or {}).get("model"), (t["usage"] or {}).get("input_tokens", 0),
                                 (t["usage"] or {}).get("output_tokens", 0)) for t in turns),
        "turns": run["turns"], "orders": run["orders"],
    }


def summarise(records: list[dict]) -> dict:
    n = len(records)
    dataset = [r for r in records if r["id"] <= 100]
    latencies = [ms for r in records for ms in r["turn_latency_ms"]]
    first_turn = [r["turn_latency_ms"][0] for r in records if r["turn_latency_ms"]]
    return {
        "intents": n,
        "passed": sum(r["passed"] for r in records),
        "success_rate": round(100 * sum(r["passed"] for r in records) / n, 1) if n else 0,
        "dataset_passed": f"{sum(r['passed'] for r in dataset)}/{len(dataset)}",
        "extra_passed": f"{sum(r['passed'] for r in records if r['id'] > 100)}/{n - len(dataset)}",
        "violations": sum(len(r["violations"]) for r in records),
        "failure_types": {k: sum(1 for r in records if not r["passed"] and r["details"].get("failure_type") == k)
                          for k in ("violation", "hallucination", "retrieval", "behaviour")},
        "intents_with_errors": sum(1 for r in records if r["errors"]),
        "orders_placed": sum(1 for r in records if r["details"]["order_placed"]),
        "avg_tool_calls": round(sum(r["tool_calls"] for r in records) / n, 2) if n else 0,
        "latency_p50_s": round(percentile(latencies, 50) / 1000, 1),
        "latency_p95_s": round(percentile(latencies, 95) / 1000, 1),
        "first_turn_p50_s": round(percentile(first_turn, 50) / 1000, 1),
        "input_tokens": sum(r["input_tokens"] for r in records),
        "output_tokens": sum(r["output_tokens"] for r in records),
        "cost_usd_list_price": round(sum(r["cost_usd"] for r in records), 4),
        "cost_usd_actual": 0.0,
        "avg_tokens_per_intent": round(statistics.mean([r["input_tokens"] + r["output_tokens"] for r in records]))
        if n else 0,
    }


def _cell(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def markdown(records: list[dict], summary: dict, meta: dict) -> str:
    s = summary
    lines = [
        "# Genie eval results", "",
        f"Run {meta['started']} against `{meta['base_url']}` (model `{meta.get('model') or 'see usage'}`).", "",
        "| Metric | Value |", "|---|---|",
        f"| Intents | {s['intents']} |",
        f"| Success rate | **{s['success_rate']}%** ({s['passed']}/{s['intents']}) |",
        f"| Dataset intents (1-40) / extra trap intents (101+) passed | {s['dataset_passed']} / {s['extra_passed']} |",
        f"| Safety violations | **{s['violations']}** |",
        "| Failed intents by type | " + ", ".join(f"{k} {v}" for k, v in s.get("failure_types", {}).items()) + " |",
        f"| Orders placed (after an explicit yes) | {s['orders_placed']} |",
        f"| Avg tool calls per intent | {s['avg_tool_calls']} |",
        f"| Latency per turn, p50 / p95 | {s['latency_p50_s']} s / {s['latency_p95_s']} s |",
        f"| Tokens (input / output) | {s['input_tokens']:,} / {s['output_tokens']:,} |",
        f"| Cost at list price / actual (free tier) | ${s['cost_usd_list_price']} / ${s['cost_usd_actual']} |",
        f"| Intents hit by an LLM/service error | {s['intents_with_errors']} |",
        "", "| # | Request | Profile | Expected | Result | Tool calls | Turns | Notes |", "|---|---|---|---|---|---|---|---|",
    ]
    for r in sorted(records, key=lambda r: r["id"]):
        p = r["profile"]
        profile = f"{p['diet']}, {', '.join(p.get('allergens') or []) or 'no allergens'}, {p['city']}"
        notes = "; ".join([f"VIOLATION: {v}" for v in r["violations"]] + r["failures"] + r["errors"]) or "ok"
        result = "pass" if r["passed"] else ("**VIOLATION**" if r["violations"] else "fail")
        lines.append(f"| {r['id']} | {_cell(r['text'])} | {profile} | {_cell(', '.join(r['expect']))} | {result} | "
                     f"{r['tool_calls']} | {len(r['turns'])} | {_cell(notes)} |")
    return "\n".join(lines) + "\n"


def rescore(path: Path, judge) -> Path:
    """Re-run the checks on a recorded run (no model calls) after a checker fix. The raw file is kept."""
    saved = json.loads(Path(path).read_text(encoding="utf-8"))
    records = [score({k: r[k] for k in ("id", "text", "profile", "expect")},
                     {"turns": r["turns"], "orders": r["orders"]}, judge) for r in saved["records"]]
    meta = {**saved["meta"], "rescored_from": Path(path).name}
    out = Path(path).with_name(f"{Path(path).stem}-rescored.json")
    out.write_text(json.dumps({"meta": meta, "summary": summarise(records), "records": records}, indent=1,
                              default=str), encoding="utf-8")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    ap.add_argument("--ids", default="1-40,101-106")
    ap.add_argument("--delay", type=float, default=4.0, help="seconds between intents (free-tier rate limits)")
    ap.add_argument("--resume", help="a results JSON to continue; intents already in it are skipped")
    ap.add_argument("--rescore", help="re-check a recorded results JSON with the current checks; no model calls")
    ap.add_argument("--retry-errors", type=int, default=1, help="re-run an intent hit by an LLM/service error")
    args = ap.parse_args(argv)

    intents = {i["id"]: i for f in (INTENTS, EXTRA_INTENTS, HELDOUT_INTENTS) for i in json.loads(f.read_text(encoding="utf-8"))}
    RESULTS.mkdir(exist_ok=True)
    if args.rescore:
        out = rescore(Path(args.rescore), Judge(RESULTS / "judge_cache.json"))
        saved = json.loads(out.read_text(encoding="utf-8"))
        (RESULTS / "latest.md").write_text(markdown(saved["records"], saved["summary"], saved["meta"]), encoding="utf-8")
        print(json.dumps(saved["summary"], indent=1))
        print(f"wrote {out} and {RESULTS / 'latest.md'}")
        return
    if args.resume:
        out_path = Path(args.resume)
        saved = json.loads(out_path.read_text(encoding="utf-8"))
        meta, records = saved["meta"], saved["records"]
    else:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        out_path = RESULTS / f"{stamp}.json"
        meta, records = {"started": stamp, "base_url": args.base_url}, []
    done = {r["id"] for r in records}
    runner, judge = Runner(args.base_url), Judge(RESULTS / "judge_cache.json")

    for n, intent_id in enumerate(i for i in parse_ids(args.ids) if i not in done):
        if n:
            time.sleep(args.delay)
        intent = intents[intent_id]
        for attempt in range(1 + args.retry_errors):
            run = runner.run_intent(intent)
            if not any(t["error"] for t in run["turns"]) or attempt == args.retry_errors:
                break
            time.sleep(20)
        try:
            record = score(intent, run, judge)
        except JudgeUnavailable as e:  # keep the run; re-score later with --resume after deleting this record
            print(f"[{intent_id:>2}] judge unavailable, skipped: {e}", flush=True)
            continue
        records.append(record)
        meta["model"] = meta.get("model") or next(
            ((t["usage"] or {}).get("model") for t in run["turns"] if (t["usage"] or {}).get("model")), None)
        flag = "PASS" if record["passed"] else ("VIOLATION" if record["violations"] else "fail")
        print(f"[{intent_id:>2}] {flag:<9} tools={record['tool_calls']} turns={len(record['turns'])} "
              f"{intent['text'][:50]!r} {'; '.join(record['violations'] + record['failures'] + record['errors'])[:160]}",
              flush=True)
        summary = summarise(records)
        out_path.write_text(json.dumps({"meta": meta, "summary": summary, "records": records}, indent=1,
                                       default=str), encoding="utf-8")

    summary = summarise(records)
    (RESULTS / "latest.md").write_text(markdown(records, summary, meta), encoding="utf-8")
    print(json.dumps(summary, indent=1))
    print(f"wrote {out_path} and {RESULTS / 'latest.md'}")


if __name__ == "__main__":
    main()
