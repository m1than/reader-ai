"""Spike retrieval-search: the host part (no model call). Runs in the server environment:

    uv run --project server python -I spikes/retrieval-search/analyze.py --split
    ... http_find.py --questions-json | uv run ... analyze.py --driver-input   # stdout: driver.py's stdin
    uv run --project server python -I spikes/retrieval-search/analyze.py OUT
    uv run --project server python -I spikes/retrieval-search/analyze.py --self-test

--split prints the pre-registered split (RESULT.md "Split"). --driver-input adds the split, the plan and the
source of spikes/tutor-sources/driver.py to the questions, and REMOVES the gold pages of the 30 holdout
questions, so the search inside the worker cannot see them. OUT holds run.sh's outputs (search.jsonl,
ledger-before.json, ledger-after.json); the analysis re-derives the driver's selection from the rows, then
applies RESULT.md's pre-registered rules and writes OUT/summary.json. Reuses spikes/prefix-find/analyze.py
(gold hits, pairing, exact McNemar, the P2 baseline).
"""

from __future__ import annotations

import argparse
import hashlib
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
TS_DRIVER = REPO / "spikes" / "tutor-sources" / "driver.py"

# Pre-registered (RESULT.md), fixed before any run of this spike.
SEED = 20261201
HOLDOUT_PER_TYPE = 10  # 30 of the 90 (10 per type); the 40 tutor questions are touched only by the finalists
RUNG0_PER_TYPE = 10  # rung 0: 30 of the 60 train questions; rung 1: all 60
PLAN = {"seed": SEED, "n_random": 79, "keep_rung1": 32, "finalists": 3, "max_seconds": 1800}
CONFIGS_MAX = 1 + 20 + 79 + 1  # shipped, 20 one-knob variants, 79 random, the tutor-only rrf config
ALPHA = 0.05
TYPE_NET_LOSS_MAX = 2
FILLS = ("e", "g", "w3", "W")  # spikes/tutor-sources' variants, in its order of fewest changes
FILL_CHANGES = {"e": 0, "g": 1, "w3": 2, "W": 2}


def split(types: dict[str, str]) -> dict[str, list[str]]:
    """Per type, ids ordered by sha256(seed:id): the first 10 holdout, the next 10 rung 0, the rest rung 1."""
    out: dict[str, list[str]] = {"holdout": [], "rung0": [], "rung1": []}
    for t in pf.TYPES:
        ids = sorted((q for q, ty in types.items() if ty == t),
                     key=lambda q: hashlib.sha256(f"{SEED}:{q}".encode()).hexdigest())
        out["holdout"] += ids[:HOLDOUT_PER_TYPE]
        out["rung0"] += ids[HOLDOUT_PER_TYPE:HOLDOUT_PER_TYPE + RUNG0_PER_TYPE]
        out["rung1"] += ids[HOLDOUT_PER_TYPE + RUNG0_PER_TYPE:]
    return {k: sorted(v) for k, v in out.items()}


def driver_input(questions: dict[str, Any]) -> dict[str, Any]:
    brain = questions["sets"]["brain90"]
    parts = split({q["id"]: q["type"] for q in brain})
    hidden = set(parts["holdout"])
    return {
        "material_sha256": questions["material_sha256"],
        "brain90": [{**q, "gold_pages": None} if q["id"] in hidden else q for q in brain],
        "tutor40": questions["sets"]["tutor40"], "split": parts, "plan": PLAN,
        "tutor_sources_driver": TS_DRIVER.read_text(encoding="utf-8"),
    }


def rank(ids: list[str], hits: dict[str, int], changes: dict[str, int]) -> list[str]:
    """Train order (driver.py's, re-derived): more gold hits, then fewer knobs changed, then the id."""
    return sorted(ids, key=lambda c: (-hits[c], changes[c], c))


def holm(pvalues: dict[str, float]) -> dict[str, float]:
    """Holm step-down adjusted p-values (family = the finalists)."""
    order = sorted(pvalues, key=lambda c: (pvalues[c], c))
    m, running, out = len(order), 0.0, {}
    for i, c in enumerate(order):
        running = max(running, min(1.0, (m - i) * pvalues[c]))
        out[c] = round(running, 4)
    return out


def owner_hits(rows: list[dict[str, Any]], cfg: str, ids: list[str], gold: dict[str, set[int]],
               sha: str) -> dict[str, bool]:
    got = {r["qid"]: r for r in rows if r["cfg"] == cfg and r["qid"] in ids}
    return {q: pf.gold_hit(got[q]["cards"], gold[q], sha) for q in ids if q in got}


def tutor_fill(rows: dict[str, dict[str, Any]], base: dict[str, dict[str, Any]], fill: str) -> dict[str, Any]:
    v = {q: r["variants"][fill] for q, r in rows.items()}
    found_p2 = [q for q, b in base.items() if b["gold_in_sources"]]
    less = sorted(q for q in found_p2 if q in v and v[q]["gold_bytes"] < base[q]["gold_bytes"])
    found = sum(x["gold_in_sources"] for x in v.values())
    caps = bool(v) and all(x["sources_json_bytes"] <= pf.SOURCES_BYTES_MAX
                           and x["prompt_bytes"] <= pf.PROMPT_BYTES_MAX for x in v.values())
    return {"gold_in_sources": found, "less_gold_than_p2": less, "caps": caps,
            "gold_bytes_total": sum(x["gold_bytes"] for x in v.values()),
            "t1_met": len(v) == len(base) and found >= pf.TUTOR_GOLD_MIN
            and len(less) <= pf.TUTOR_LESS_GOLD_MAX and caps}


def analyze(out: Path) -> dict[str, Any]:
    sha, gold, types, _ = pf.sets()
    parts = split(types)
    train = parts["rung0"] + parts["rung1"]
    rows = pf.read_jsonl(out / "search.jsonl")
    lb = json.loads((out / "ledger-before.json").read_text(encoding="utf-8"))
    la = json.loads((out / "ledger-after.json").read_text(encoding="utf-8"))
    start = next((r for r in rows if r["kind"] == "start"), {})
    configs = {r["id"]: r for r in rows if r["kind"] == "config"}
    rungs = {r["rung"]: r for r in rows if r["kind"] == "rung"}
    owner = [r for r in rows if r["kind"] == "find"]
    tutor = [r for r in rows if r["kind"] == "tutor"]
    final = next((r for r in rows if r["kind"] == "finalists"), {})
    shipped = next((c for c, r in configs.items() if r["source"] == "shipped"), "")
    changes = {c: r["changes"] for c, r in configs.items()}
    finalists: list[str] = final.get("ids", [])

    def hits(cfg: str, ids: list[str]) -> dict[str, bool]:
        return owner_hits(owner, cfg, ids, gold, sha)

    def sizes(cfg: str) -> dict[str, Any]:  # objective (A)'s second measure, over the config's finds
        got = [r for r in owner if r["cfg"] == cfg]
        return {"cards_mean": pf.mean([len(r["cards"]) for r in got], 2),
                "tokens_mean": pf.mean([sum(r["card_tokens"]) for r in got], 1)}

    r0 = [c for c, r in configs.items() if r["source"] in ("ofat", "random")]
    r0_rank = rank(r0, {c: sum(hits(c, parts["rung0"]).values()) for c in r0}, changes)
    kept = r0_rank[: PLAN["keep_rung1"]]
    r1_rank = rank(kept, {c: sum(hits(c, train).values()) for c in kept}, changes)
    tutor_cfgs = {r["cfg"] for r in tutor}
    checks = {
        "gate_never_judge": start.get("gate") == "never_judge" and all(
            r.get("gate") == "never_judge" for r in configs.values()),
        "judge_never_ran": bool(owner) and all(r["judge_ran"] is False for r in owner + tutor),
        "gate_skip_everywhere": all(r["judge_skip"] == "gate" for r in owner),
        "not_degraded": all(r["degraded"] is False for r in owner + tutor),
        "one_brain_version": len({r["brain_version"] for r in owner}) == 1,
        "ledger_unchanged": bool(lb.get("ok") and la.get("ok") and lb["rows"] == la["rows"]
                                 and lb["usd"] == la["usd"]),
        "no_errors": not any(r["kind"] in ("find_error", "timeout", "refused") for r in rows),
        "ended": any(r["kind"] == "end" for r in rows),
        "configs_within_plan": 0 < len(configs) <= CONFIGS_MAX,
        "selection_reproduced": rungs.get(0, {}).get("kept") == kept
        and finalists == r1_rank[: PLAN["finalists"]],
        "holdout_complete": all(len(hits(c, parts["holdout"])) == len(parts["holdout"])
                                for c in [shipped, *finalists]),
        "tutor_complete": all(sum(1 for r in tutor if r["cfg"] == c) == 40 for c in tutor_cfgs)
        and {shipped, *finalists} <= tutor_cfgs,
        "e_is_shipped_everywhere": bool(tutor) and all(r["e_is_shipped"] for r in tutor),
    }
    valid = all(checks.values())
    every = sorted(gold)
    base_all, base_hold = hits(shipped, every), hits(shipped, parts["holdout"])
    tbase = pf.tutor_baseline(pf.TUTOR_BASELINE)

    def tutor_of(cfg: str) -> dict[str, Any]:
        got = {r["qid"]: r for r in tutor if r["cfg"] == cfg}
        return {f: tutor_fill(got, tbase, f) for f in FILLS}

    tutor_res = {c: tutor_of(c) for c in sorted(tutor_cfgs)}
    ship_e = tutor_res.get(shipped, {}).get("e", {})
    p_all: dict[str, float] = {}
    report: dict[str, Any] = {}
    for c in finalists:
        hold = hits(c, parts["holdout"])
        on90 = pf.paired(base_all, hits(c, every))
        ph = pf.paired(base_hold, hold)
        per = pf.by_type(base_hold, hold, {q: types[q] for q in parts["holdout"]})
        te = tutor_res.get(c, {}).get("e", {})
        p_all[c] = on90["mcnemar_p"]
        report[c] = {
            "knobs": configs[c]["knobs"], "changes": changes[c], "train60": sum(hits(c, train).values()),
            "holdout": ph, "holdout_per_type": per, "on90": on90, **sizes(c),
            "holdout_gain_ok": ph["now"] - ph["baseline"] >= 0,
            "holdout_type_ok": all(v["losses"] - v["gains"] < TYPE_NET_LOSS_MAX for v in per.values()),
            "tutor_guard_ok": bool(te and ship_e) and te["gold_in_sources"] >= ship_e["gold_in_sources"]
            and len(te["less_gold_than_p2"]) <= len(ship_e["less_gold_than_p2"]) and te["caps"],
        }
    adjusted = holm(p_all)
    for c in finalists:
        x = report[c]
        x["holm_p"] = adjusted[c]
        x["on90_ok"] = x["on90"]["gains"] > x["on90"]["losses"] and adjusted[c] < ALPHA
        x["passes"] = x["holdout_gain_ok"] and x["holdout_type_ok"] and x["on90_ok"] and x["tutor_guard_ok"]
    pick_a = next((c for c in finalists if report[c]["passes"]), None) if valid else None
    tutor_pass = [(c, f) for c, res in tutor_res.items() for f in FILLS if res[f]["t1_met"]]
    pick_b = min(tutor_pass, key=lambda cf: (changes[cf[0]] + FILL_CHANGES[cf[1]],
                                             -tutor_res[cf[0]][cf[1]]["gold_bytes_total"], cf)) \
        if valid and tutor_pass else None
    return {
        "spike": "retrieval-search", "model_calls": 0, "valid": valid, "checks": checks,
        "ledger": {"before": lb, "after": la}, "split_seed": SEED, "configs": len(configs),
        "finds": len(owner) + len(tutor),
        "seconds": next((r.get("t_s") for r in rows if r["kind"] == "end"), None),
        "shipped": {"id": shipped, "train60": sum(hits(shipped, train).values()),
                    "holdout": sum(base_hold.values()), "on90": sum(base_all.values()), **sizes(shipped)},
        "rung0_top": [{"cfg": c, "gold": sum(hits(c, parts["rung0"]).values())} for c in r0_rank[:10]],
        "rung1_top": [{"cfg": c, "gold": sum(hits(c, train).values())} for c in r1_rank[:10]],
        "finalists": report, "tutor": tutor_res,
        "decision": {"mcp_pick": pick_a if valid else "run invalid",
                     "tutor_pick": list(pick_b) if pick_b else (None if valid else "run invalid")},
    }


def check(ok: bool, what: str) -> None:
    if not ok:
        raise SystemExit(f"self-test failed: {what}")


def self_test() -> None:
    _, gold, types, _ = pf.sets()
    parts = split(types)
    check(sorted(parts["holdout"] + parts["rung0"] + parts["rung1"]) == sorted(gold), "split covers the 90")
    check(all(len(v) == 30 for v in parts.values()), "30 / 30 / 30")
    check(all(sum(types[q] == t for q in parts["holdout"]) == 10 for t in pf.TYPES), "stratified")
    check(split(types) == parts, "deterministic")
    ranked = rank(["b", "a", "c"], {"a": 5, "b": 5, "c": 6}, {"a": 2, "b": 1, "c": 9})
    check(ranked == ["c", "b", "a"], "rank: gold, then fewer changes")
    h = holm({"x": 0.01, "y": 0.04, "z": 0.03})
    check(h == {"x": 0.03, "z": 0.06, "y": 0.06}, f"holm {h}")
    base = {"a": {"gold_in_sources": True, "gold_bytes": 100},
            "b": {"gold_in_sources": False, "gold_bytes": 0}}
    v = {"gold_in_sources": True, "gold_bytes": 50, "sources_json_bytes": 20000, "prompt_bytes": 21000}
    t = tutor_fill({"a": {"variants": {"e": v}}, "b": {"variants": {"e": v}}}, base, "e")
    check(t["less_gold_than_p2"] == ["a"] and t["gold_in_sources"] == 2 and t["caps"], "tutor fill")
    q = {"material_sha256": "s", "sets": {"tutor40": [], "brain90": [
        {"id": i, "type": types[i], "gold_pages": [1], "question": "?"} for i in gold]}}
    hidden = [x for x in driver_input(q)["brain90"] if x["gold_pages"] is None]
    check(sorted(x["id"] for x in hidden) == parts["holdout"], "holdout gold removed")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out", nargs="?")
    ap.add_argument("--split", action="store_true")
    ap.add_argument("--driver-input", action="store_true", help="stdin: http_find.py --questions-json")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        self_test()
        print(json.dumps({"self_test": "ok"}))
        return 0
    if a.split:
        print(json.dumps({"seed": SEED, **split(pf.sets()[2])}))
        return 0
    if a.driver_input:
        sys.stdout.write(json.dumps(driver_input(json.loads(sys.stdin.read())), ensure_ascii=False))
        return 0
    if not a.out:
        ap.error("OUT is required")
    result = analyze(Path(a.out))
    (Path(a.out) / "summary.json").write_text(json.dumps(result, indent=1, sort_keys=True) + "\n",
                                              encoding="utf-8")
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
