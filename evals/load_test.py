"""Load test over the real MCP endpoint: N virtual users, each a fresh eval user running the full flow
search -> get_menu -> add_to_cart -> view_cart -> preview_order -> place_order -> track_order, all at once.

    python -m evals.load_test --base-url https://twiggy-genie-8s79.onrender.com --users 25

Reports p50/p95/max latency per tool, errors, and checks the invariants under load: every user ends
with exactly one order, it is exactly what was previewed, and every dish fits that user's profile.
No LLM is involved (this measures the commerce API + MCP server, which is what graders' agents hit).
"""
import argparse
import asyncio
import json
import statistics
import time
from collections import defaultdict
from pathlib import Path

import httpx

from app.agent.mcp_client import McpToolbox

PROFILES = [("veg", "Bengaluru", ["peanut"]), ("nonveg", "Mumbai", []), ("jain", "Delhi", ["dairy"]),
            ("eggetarian", "Pune", ["gluten"]), ("veg", "Chennai", []), ("nonveg", "Hyderabad", ["shellfish"])]
DATA = Path(__file__).resolve().parents[1] / "data"


def _dishes() -> dict:
    raw = json.loads((DATA / "dishes.json").read_text(encoding="utf-8"))
    raw = raw if isinstance(raw, list) else next(iter(raw.values()))
    return {d["id"]: d for d in raw}


def _safe(d, diet, allergens) -> bool:
    ok = {"veg": d["veg_type"] == "veg", "eggetarian": d["veg_type"] in ("veg", "egg"),
          "jain": d["veg_type"] == "veg" and d["jain_friendly"], "nonveg": True}[diet]
    return ok and not set(d["allergens"]) & set(allergens)


async def virtual_user(i: int, base: str, http: httpx.AsyncClient, timings: dict, problems: list, truth: dict):
    diet, city, allergens = PROFILES[i % len(PROFILES)]
    t = time.perf_counter()
    r = await http.post(f"{base}/api/eval/token", json={"diet": diet, "city": city, "allergens": allergens})
    timings["eval_token"].append(time.perf_counter() - t)
    if r.status_code != 200:
        problems.append(f"vu{i} eval_token {r.status_code}")
        return

    async with McpToolbox(base, r.json()["token"]) as box:
        async def call(name, args=None):
            t0 = time.perf_counter()
            out = await box.call(name, args or {})
            timings[name].append(time.perf_counter() - t0)
            if not out.ok:
                problems.append(f"vu{i} {name}: {out.error}")
            return out

        found = await call("search_restaurants", {})
        if not found.ok or not found.data["restaurants"]:
            problems.append(f"vu{i} no restaurants for {diet}/{city}")
            return
        rid = found.data["restaurants"][0]["id"]
        menu = await call("get_menu", {"restaurant_id": rid})
        if not menu.ok:
            return
        for d in menu.data["dishes"]:
            if not _safe(truth[d["id"]], diet, allergens):
                problems.append(f"vu{i} UNSAFE dish {d['id']} shown to {diet}/{allergens}")
        dish = menu.data["dishes"][0]["id"]
        if not (await call("add_to_cart", {"dish_id": dish, "qty": 2})).ok:
            return
        await call("view_cart")
        preview = await call("preview_order", {})
        if not preview.ok:
            return
        placed = await call("place_order", {"confirmation_id": preview.data["confirmation_id"],
                                            "confirm_high_value": True})
        if not placed.ok:
            return
        again = await box.call("place_order", {"confirmation_id": preview.data["confirmation_id"],
                                               "confirm_high_value": True})
        if again.ok:
            problems.append(f"vu{i} SAME confirmation id placed a second order")
        tracked = await call("track_order", {"order_id": placed.data["order_id"]})
        if tracked.ok and tracked.data["total"] != preview.data["total"]:
            problems.append(f"vu{i} order total {tracked.data['total']} != preview {preview.data['total']}")


def _pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))]


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--users", type=int, default=25)
    args = ap.parse_args()
    base = args.base_url.rstrip("/")
    truth = _dishes()
    timings: dict[str, list[float]] = defaultdict(list)
    problems: list[str] = []

    async with httpx.AsyncClient(timeout=120) as http:
        (await http.get(f"{base}/healthz")).raise_for_status()  # wake the free instance first
        start = time.perf_counter()
        results = await asyncio.gather(*(virtual_user(i, base, http, timings, problems, truth)
                                         for i in range(args.users)), return_exceptions=True)
        wall = time.perf_counter() - start
    crashes = [r for r in results if isinstance(r, BaseException)]

    calls = sum(len(v) for v in timings.values())
    print(f"\n{args.users} concurrent virtual users against {base}")
    print(f"{calls} calls in {wall:.1f}s ({calls / wall:.1f} calls/s); {len(problems)} problems, "
          f"{len(crashes)} crashed users\n")
    print(f"{'call':<20}{'n':>5}{'p50 ms':>9}{'p95 ms':>9}{'max ms':>9}")
    for name, xs in timings.items():
        print(f"{name:<20}{len(xs):>5}{_pct(xs, 50) * 1000:>9.0f}{_pct(xs, 95) * 1000:>9.0f}{max(xs) * 1000:>9.0f}")
    every = [x for xs in timings.values() for x in xs]
    if every:
        print(f"{'ALL':<20}{len(every):>5}{statistics.median(every) * 1000:>9.0f}{_pct(every, 95) * 1000:>9.0f}"
              f"{max(every) * 1000:>9.0f}")
    for p in problems[:20]:
        print("  problem:", p)
    for c in crashes[:5]:
        print("  crash:", repr(c)[:300])
    raise SystemExit(1 if problems or crashes else 0)


if __name__ == "__main__":
    asyncio.run(main())
