"""Spike tutor-sources: the offline analysis (no model call, no stack). Runs in the server environment:

    uv run --project server python -I spikes/tutor-sources/analyze.py OUT
    uv run --project server python -I spikes/tutor-sources/analyze.py --self-test

OUT holds run.sh's outputs: tutor.jsonl (driver.py), ledger-before.json, ledger-after.json. The baseline is
P2 (spikes/tutor-retrieval/results.json, rule (e), pre-prefix), read with spikes/prefix-find/analyze.py's
helpers. Applies RESULT.md's pre-registered criteria and pick rule to each variant; writes OUT/summary.json
and prints it.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("prefix_find_analyze", REPO / "spikes/prefix-find/analyze.py")
if _spec is None or _spec.loader is None:
    raise SystemExit("spikes/prefix-find/analyze.py is missing")
pf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pf)

# Pre-registered (RESULT.md "Pre-registration"), fixed before any run of this spike.
VARIANTS = ("e", "g", "w3", "W")  # the order of fewest changes from shipped rule (e)
CHANGES = {"e": 0, "g": 1, "w3": 2, "W": 2}  # equal counts tie; the tie goes to more gold bytes
GOLD_MIN = pf.TUTOR_GOLD_MIN  # 37 of 40
LESS_GOLD_MAX = pf.TUTOR_LESS_GOLD_MAX  # 2 of P2's 34
SOURCES_BYTES_MAX = pf.SOURCES_BYTES_MAX  # 21,000
PROMPT_BYTES_MAX = pf.PROMPT_BYTES_MAX  # 29,000
NEXT = {  # RESULT.md "What a pass leads to"
    "change": "SRV-TUTOR FR-TUTOR-5 spec change to the picked fill, then a paid P3 tutor bench (~$1.1)",
    "e": "shipped rule (e) meets T1 here (the stack drifted from prefix-find): a P3 bench, no fill change",
    "none": "no fill variant meets T1: no spec change, no paid bench",
    "invalid": "the run is invalid: nothing is decided",
}
QUESTION_CELL_BYTES = PROMPT_BYTES_MAX - SOURCES_BYTES_MAX  # 8,000: the prompt cap moves with the budget
BUDGET_ORDER = ("e", "w3")  # the smallest budget whose e meets T1, else the smallest whose w3 does
NEXT_BUDGET = {  # RESULT.md "Budget screen: what a pass leads to"
    "pick": "owner decision on sources_bytes_max / prompt_bytes_max (SRV-TUTOR bounds, REF-TUTOR-9: the"
            " reserve and question_cap_usd), then a paid P3 tutor bench on the 40",
    "none": "no budget up to the largest screened meets T1: no budget change from this screen",
    "invalid": "the run is invalid: nothing is decided",
}


def caps_of(name: str) -> tuple[int, int]:
    """The caps a variant ran under: `x` at the shipped 21,000 / 29,000, `x@B` at B / B + 8,000."""
    if "@" not in name:
        return SOURCES_BYTES_MAX, PROMPT_BYTES_MAX
    b = int(name.split("@", 1)[1])
    return b, b + QUESTION_CELL_BYTES


def variant(rows: dict[str, dict[str, Any]], base: dict[str, dict[str, Any]], name: str) -> dict[str, Any]:
    v = {q: r["variants"][name] for q, r in rows.items()}
    found_p2 = [q for q, b in base.items() if b["gold_in_sources"]]
    less = sorted(q for q in found_p2 if q in v and v[q]["gold_bytes"] < base[q]["gold_bytes"])
    src = pf.paired({q: b["gold_in_sources"] for q, b in base.items()},
                    {q: x["gold_in_sources"] for q, x in v.items()})
    sources_max = max((x["sources_json_bytes"] for x in v.values()), default=None)
    prompt_max = max((x["prompt_bytes"] for x in v.values()), default=None)
    cap_s, cap_p = caps_of(name)
    caps = sources_max is not None and prompt_max is not None and sources_max <= cap_s and prompt_max <= cap_p
    met = len(v) == len(base) and src["now"] >= GOLD_MIN and len(less) <= LESS_GOLD_MAX and caps
    return {
        "gold_in_sources": src, "less_gold_than_p2": less,
        "less_gold_bytes": {q: v[q]["gold_bytes"] - base[q]["gold_bytes"] for q in less},
        "gold_bytes_total": sum(x["gold_bytes"] for x in v.values()),
        "gold_bytes_mean_on_p2_found": pf.mean([v[q]["gold_bytes"] for q in found_p2 if q in v], 0),
        "pages_sent_mean": pf.mean([len(x["pages_sent"]) for x in v.values()], 1),
        "sources_mean": pf.mean([x["sources"] for x in v.values()], 1),
        "sources_json_bytes_max": sources_max, "prompt_bytes_max": prompt_max, "caps_bytes": [cap_s, cap_p],
        "dropped_by_prompt": sum(x["dropped_by_prompt"] for x in v.values()),
        "criteria": {"gold_min": src["now"] >= GOLD_MIN, "less_gold_max": len(less) <= LESS_GOLD_MAX,
                     "caps": caps, "met": met},
    }


def pick(results: dict[str, dict[str, Any]]) -> str | None:
    """The variant meeting all three criteria with the fewest changes from shipped; a tie goes to more gold
    bytes over the 40; none meeting all gives None."""
    passing = [n for n in VARIANTS if results[n]["criteria"]["met"]]
    return min(passing, key=lambda n: (CHANGES[n], -results[n]["gold_bytes_total"]), default=None)


def budget_pick(results: dict[str, dict[str, Any]], budgets: list[int]) -> str | None:
    """The smallest screened budget whose `e` meets T1; else the smallest whose `w3` does; else None."""
    for fill in BUDGET_ORDER:
        for b in sorted(budgets):
            if results.get(f"{fill}@{b}", {}).get("criteria", {}).get("met"):
                return f"{fill}@{b}"
    return None


def analyze(out: Path, tutor_path: Path) -> dict[str, Any]:
    tutor = pf.read_jsonl(out / "tutor.jsonl")
    before = json.loads((out / "ledger-before.json").read_text(encoding="utf-8"))
    after = json.loads((out / "ledger-after.json").read_text(encoding="utf-8"))
    base = pf.tutor_baseline(tutor_path)
    finds = [r for r in tutor if r["kind"] == "find"]
    start = next((r for r in tutor if r["kind"] == "start"), {})
    rows = {r["qid"]: r for r in finds}
    checks = {
        "gate_never_judge": start.get("gate") == "never_judge",
        "judge_ran_false_everywhere": bool(finds) and all(r["judge_ran"] is False for r in finds),
        "ledger_unchanged": bool(before.get("ok") and after.get("ok") and before["rows"] == after["rows"]
                                 and before["usd"] == after["usd"]),
        "all_40_answered": set(rows) == set(base) and not any(r["kind"] == "find_error" for r in tutor),
        "e_is_shipped_everywhere": bool(finds) and all(r["e_is_shipped"] for r in finds),
    }
    valid = all(checks.values())
    budgets = [int(b) for b in start.get("budgets", [])]
    names = [*VARIANTS, *(f"{f}@{b}" for b in budgets for f in BUDGET_ORDER)]
    results = {n: variant(rows, base, n) for n in names}
    chosen = pick(results) if valid else None
    by_budget = budget_pick(results, budgets) if valid else None
    return {
        "spike": "tutor-sources", "model_calls": 0, "valid": valid, "checks": checks,
        "ledger": {"before": before, "after": after}, "policy_version": start.get("policy_version"),
        "gold_in_find": sum(r["gold_in_find"] for r in rows.values()), "variants": results,
        "decision": {"pick": chosen if valid else "run invalid",
                     "next": NEXT["invalid" if not valid else "none" if chosen is None else
                                  "e" if chosen == "e" else "change"]},
        "budget_decision": None if not budgets else {
            "budgets": budgets, "pick": by_budget if valid else "run invalid",
            "next": NEXT_BUDGET["invalid" if not valid else "none" if by_budget is None else "pick"]},
    }


def check(ok: bool, what: str) -> None:
    if not ok:
        raise SystemExit(f"self-test failed: {what}")


def self_test() -> None:
    base = {"a": {"gold_in_sources": True, "gold_bytes": 100},
            "b": {"gold_in_sources": False, "gold_bytes": 0}}

    def row(found: bool, gold: int, sources: int = 20000, prompt: int = 21000) -> dict[str, Any]:
        return {"gold_in_sources": found, "gold_bytes": gold, "pages_sent": [1], "sources": 1,
                "sources_json_bytes": sources, "prompt_bytes": prompt, "dropped_by_prompt": 0}

    rows = {"a": {"variants": {"e": row(True, 90)}}, "b": {"variants": {"e": row(True, 5)}}}
    r = variant(rows, base, "e")
    check(r["less_gold_than_p2"] == ["a"] and r["gold_in_sources"]["now"] == 2, "less and found")
    check(not r["criteria"]["gold_min"] and r["criteria"]["caps"], "criteria on two questions")
    rows["a"]["variants"]["e"] = row(True, 100, prompt=29001)
    check(not variant(rows, base, "e")["criteria"]["caps"], "prompt cap")
    met = {"criteria": {"met": True}}
    fake = {"e": {"criteria": {"met": False}}, "g": {"criteria": {"met": False}},
            "w3": {**met, "gold_bytes_total": 5}, "W": {**met, "gold_bytes_total": 9}}
    check(pick(fake) == "W", "tie goes to more gold bytes")
    fake["g"] = {**met, "gold_bytes_total": 1}
    check(pick(fake) == "g", "fewest changes first")
    check(pick({n: {"criteria": {"met": False}} for n in VARIANTS}) is None, "none")
    check(caps_of("e") == (21000, 29000) and caps_of("w3@27000") == (27000, 35000), "caps per budget")
    rows["a"]["variants"]["e@27000"] = row(True, 100, sources=26000, prompt=34000)
    rows["b"]["variants"]["e@27000"] = row(True, 5, sources=26000, prompt=34000)
    check(variant(rows, base, "e@27000")["criteria"]["caps"], "a larger budget's caps")
    ok, no = {"criteria": {"met": True}}, {"criteria": {"met": False}}
    check(budget_pick({"e@27000": no, "e@35000": ok, "w3@27000": ok}, [27000, 35000]) == "e@35000",
          "e before w3")
    check(budget_pick({"e@27000": no, "w3@35000": ok, "w3@27000": ok}, [35000, 27000]) == "w3@27000",
          "smallest budget")
    check(budget_pick({}, [27000]) is None, "no budget pick")
    p2 = pf.tutor_baseline(pf.TUTOR_BASELINE)
    check(len(p2) == 40 and sum(v["gold_in_sources"] for v in p2.values()) == 34, "P2 baseline 34 of 40")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out", nargs="?")
    ap.add_argument("--tutor-baseline", type=Path, default=pf.TUTOR_BASELINE)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        self_test()
        print(json.dumps({"self_test": "ok"}))
        return 0
    if not a.out:
        ap.error("OUT is required")
    result = analyze(Path(a.out), a.tutor_baseline)
    (Path(a.out) / "summary.json").write_text(json.dumps(result, indent=1, sort_keys=True) + "\n",
                                              encoding="utf-8")
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
