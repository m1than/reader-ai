"""Spike retrieval-search: the host part (no model call). Runs in the server environment:

    uv run --project server python -I spikes/retrieval-search/analyze.py --split
    ... http_find.py --questions-json | uv run ... analyze.py --driver-input   # stdout: driver.py's stdin
    uv run --project server python -I spikes/retrieval-search/analyze.py OUT
    uv run --project server python -I spikes/retrieval-search/analyze.py --self-test

--split prints the pre-registered split (RESULT.md "Split"). --driver-input adds the split, the plan and the
source of spikes/tutor-sources/driver.py to the questions, and REMOVES the gold pages of the 30 holdout
questions and of all 40 tutor questions (each tutor question is also a brain-eval question; 12 of them are in
the holdout), so the worker cannot see them; both are scored here. OUT holds run.sh's outputs (search.jsonl,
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
HOLDOUT_PER_TYPE = 10  # 30 of the 90 (10 per type)
RUNG0_PER_TYPE = 10  # rung 0: 30 of the 60 train questions; rung 1: all 60
PLAN = {"seed": SEED, "n_random": 85, "keep_rung1": 32, "finalists": 3, "max_seconds": 1800}
CONFIGS_MAX = 1 + 14 + 85  # shipped, 14 one-knob variants, 85 random draws
HOLDOUT_NET_GAIN_MIN = 3  # a candidate: holdout gains - losses >= 3 against shipped
TYPE_NET_LOSS_MAX = 2  # and no type with losses - gains >= 2 on the holdout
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


def tutor_in_holdout(holdout: list[str]) -> list[str]:
    """The tutor ids whose question text is a brain-eval holdout question's text."""
    yaml = pf.YAML(typ="safe")
    brain = {str(q["question"]).strip(): q["id"]
             for q in yaml.load(pf.BRAIN_SET.read_text(encoding="utf-8"))["questions"]}
    tutor = yaml.load(pf.TUTOR_SET.read_text(encoding="utf-8"))["questions"]
    return sorted(q["id"] for q in tutor if brain.get(str(q["question"]).strip()) in set(holdout))


def driver_input(questions: dict[str, Any]) -> dict[str, Any]:
    brain = questions["sets"]["brain90"]
    parts = split({q["id"]: q["type"] for q in brain})
    hidden = set(parts["holdout"])
    return {
        "material_sha256": questions["material_sha256"],
        "brain90": [{**q, "gold_pages": None} if q["id"] in hidden else q for q in brain],
        "tutor40": [{**q, "gold_pages": None} for q in questions["sets"]["tutor40"]],
        "split": parts, "plan": PLAN, "tutor_sources_driver": TS_DRIVER.read_text(encoding="utf-8"),
    }


def select(ids: list[str], hits: dict[str, int], changes: dict[str, int], sig: dict[str, Any],
           shipped: str) -> list[str]:
    """driver.py's dedupe and rank, re-derived: one config per identical card output (fewest changes, then the
    lowest id; shipped's output is dropped), then more gold hits, fewer changes, the id."""
    taken = {sig[shipped]}
    unique: list[str] = []
    for c in sorted(ids, key=lambda c: (changes[c], c)):
        if sig[c] not in taken:
            taken.add(sig[c])
            unique.append(c)
    return sorted(unique, key=lambda c: (-hits[c], changes[c], c))


def tutor_fill(rows: dict[str, dict[str, Any]], base: dict[str, dict[str, Any]], tgold: dict[str, set[int]],
               fill: str, ids: list[str]) -> dict[str, Any]:
    """Fill `fill` on the tutor ids `ids`, scored from the per-page bytes against the gold pages and P2."""
    v = {q: rows[q]["variants"][fill] for q in ids if q in rows}
    gb = {q: sum(x["page_bytes"].get(str(p), 0) for p in tgold[q]) for q, x in v.items()}
    found = {q: any(str(p) in x["page_bytes"] for p in tgold[q]) for q, x in v.items()}
    less = sorted(q for q in v if base[q]["gold_in_sources"] and gb[q] < base[q]["gold_bytes"])
    caps = bool(v) and all(x["sources_json_bytes"] <= pf.SOURCES_BYTES_MAX
                           and x["prompt_bytes"] <= pf.PROMPT_BYTES_MAX for x in v.values())
    return {"n": len(v), "gold_in_sources": sum(found.values()), "less_gold_than_p2": less, "caps": caps,
            "gold_bytes_total": sum(gb.values()),
            "t1_met": len(v) == 40 and sum(found.values()) >= pf.TUTOR_GOLD_MIN
            and len(less) <= pf.TUTOR_LESS_GOLD_MAX and caps}


def analyze(out: Path) -> dict[str, Any]:
    sha, gold, types, tgold = pf.sets()
    parts = split(types)
    train = parts["rung0"] + parts["rung1"]
    t_hold = tutor_in_holdout(parts["holdout"])
    t_train = sorted(set(tgold) - set(t_hold))
    rows = pf.read_jsonl(out / "search.jsonl")
    lb = json.loads((out / "ledger-before.json").read_text(encoding="utf-8"))
    la = json.loads((out / "ledger-after.json").read_text(encoding="utf-8"))
    start = next((r for r in rows if r["kind"] == "start"), {})
    configs = {r["id"]: r for r in rows if r["kind"] == "config"}
    rungs = {r["rung"]: r for r in rows if r["kind"] == "rung"}
    owner = [r for r in rows if r["kind"] == "find"]
    tutor = [r for r in rows if r["kind"] == "tutor"]
    finalists: list[str] = next((r for r in rows if r["kind"] == "finalists"), {}).get("ids", [])
    shipped = next((c for c, r in configs.items() if r["source"] == "shipped"), "")
    changes = {c: r["changes"] for c, r in configs.items()}
    by = {(r["cfg"], r["qid"]): r for r in owner}

    def hits(cfg: str, ids: list[str]) -> dict[str, bool]:
        return {q: pf.gold_hit(by[(cfg, q)]["cards"], gold[q], sha) for q in ids if (cfg, q) in by}

    def sig(ids: list[str], qids: list[str]) -> dict[str, str]:
        return {c: json.dumps([by[(c, q)]["cards"] if (c, q) in by else None for q in qids]) for c in ids}

    def gold_chars(cfg: str, ids: list[str]) -> int:  # served characters of the cards on gold pages
        return sum(n for q in ids if (cfg, q) in by for c, n in zip(by[(cfg, q)]["cards"],
                   by[(cfg, q)]["card_chars"], strict=True) if pf.page(c, sha) in gold[q])

    def sizes(cfg: str) -> dict[str, Any]:  # objective (A)'s second measure, over the config's finds
        got = [r for r in owner if r["cfg"] == cfg]
        return {"cards_mean": pf.mean([len(r["cards"]) for r in got], 2),
                "tokens_mean": pf.mean([sum(r["card_tokens"]) for r in got], 1)}

    searched = [c for c, r in configs.items() if r["source"] in ("shipped", "ofat", "random")]
    g0 = {c: sum(hits(c, parts["rung0"]).values()) for c in searched}
    r0 = select([c for c in searched if c != shipped], g0, changes, sig(searched, parts["rung0"]), shipped)
    kept = r0[: PLAN["keep_rung1"]]
    r1 = select(kept, {c: sum(hits(c, train).values()) for c in kept}, changes, sig([shipped, *kept], train),
                shipped)
    contexts_ok = all(r["context_cards"] == 0 for r in owner
                      if not configs.get(r["cfg"], {}).get("knobs", {}).get("owner_card_context", True))
    checks = {
        "gate_never_judge": start.get("gate") == "never_judge" and all(
            r.get("gate") == "never_judge" for r in configs.values()),
        "judge_never_ran": bool(owner) and all(r["judge_ran"] is False for r in owner + tutor),
        "gate_skip_everywhere": all(r["judge_skip"] == "gate" for r in owner),
        "not_degraded": all(r["degraded"] is False for r in owner + tutor),
        "one_brain_version": len({r["brain_version"] for r in owner}) == 1,
        "policy_version_per_row": all(r["policy_version"] == configs.get(r["cfg"], {}).get("policy_version")
                                      for r in owner + tutor),
        "no_context_when_off": contexts_ok,
        "ledger_unchanged": bool(lb.get("ok") and la.get("ok") and lb["rows"] == la["rows"]
                                 and lb["usd"] == la["usd"]),
        "no_errors": not any(r["kind"] in ("failed", "timeout", "refused") for r in rows),
        "ended": any(r["kind"] == "end" for r in rows),
        "configs_within_plan": 0 < len(configs) <= CONFIGS_MAX,
        "selection_reproduced": rungs.get(0, {}).get("kept") == kept and finalists == r1[: PLAN["finalists"]],
        "holdout_complete": all(len(hits(c, parts["holdout"])) == 30 for c in [shipped, *finalists]),
        "tutor_complete": all(sum(r["cfg"] == c for r in tutor) == 40 for c in [shipped, *finalists]),
        "tutor_split_28_12": len(t_hold) == 12 and len(t_train) == 28,
        "e_is_shipped_everywhere": bool(tutor) and all(r["e_is_shipped"] for r in tutor),
    }
    valid = all(checks.values())
    every = sorted(gold)
    base_all, base_hold = hits(shipped, every), hits(shipped, parts["holdout"])
    tbase = pf.tutor_baseline(pf.TUTOR_BASELINE)

    def tutor_of(cfg: str, fills: tuple[str, ...]) -> dict[str, Any]:
        got = {r["qid"]: r for r in tutor if r["cfg"] == cfg}
        return {f: {"all40": tutor_fill(got, tbase, tgold, f, sorted(tgold)),
                    "train28": tutor_fill(got, tbase, tgold, f, t_train),
                    "holdout12": tutor_fill(got, tbase, tgold, f, t_hold)} for f in fills}

    tutor_res = {shipped: tutor_of(shipped, FILLS), **{c: tutor_of(c, ("e",)) for c in finalists}}
    ship_e = tutor_res[shipped]["e"]["all40"]
    report: dict[str, Any] = {}
    for c in finalists:
        hold = hits(c, parts["holdout"])
        ph = pf.paired(base_hold, hold)
        per = pf.by_type(base_hold, hold, {q: types[q] for q in parts["holdout"]})
        te = tutor_res[c]["e"]["all40"]
        x = {
            "knobs": configs[c]["knobs"], "changes": changes[c], "train60": sum(hits(c, train).values()),
            "holdout": ph, "holdout_per_type": per, "on90_descriptive": pf.paired(base_all, hits(c, every)),
            **sizes(c), "holdout_gold_chars": gold_chars(c, parts["holdout"]),
            "holdout_net_gain_ok": ph["gains"] - ph["losses"] >= HOLDOUT_NET_GAIN_MIN,
            "holdout_type_ok": all(v["losses"] - v["gains"] < TYPE_NET_LOSS_MAX for v in per.values()),
            "gold_chars_ok": gold_chars(c, parts["holdout"]) >= gold_chars(shipped, parts["holdout"]),
            "tutor_guard_ok": te["gold_in_sources"] >= ship_e["gold_in_sources"]
            and len(te["less_gold_than_p2"]) <= len(ship_e["less_gold_than_p2"]) and te["caps"],
            "owner_decision_2": configs[c]["knobs"]["owner_card_context"] is False,
        }
        x["candidate"] = x["holdout_net_gain_ok"] and x["holdout_type_ok"] and x["gold_chars_ok"] \
            and x["tutor_guard_ok"]
        report[c] = x
    candidate = next((c for c in finalists if report[c]["candidate"]), None) if valid else None
    passing = [(c, f) for c, res in tutor_res.items() for f, v in res.items() if v["all40"]["t1_met"]]
    tutor_screen = min(passing, key=lambda cf: (changes[cf[0]] + FILL_CHANGES[cf[1]],
                                                -tutor_res[cf[0]][cf[1]]["all40"]["gold_bytes_total"], cf)) \
        if valid and passing else None
    return {
        "spike": "retrieval-search", "model_calls": 0, "valid": valid, "checks": checks,
        "ledger": {"before": lb, "after": la}, "split_seed": SEED, "configs": len(configs),
        "finds": len(owner) + len(tutor),
        "seconds": next((r.get("t_s") for r in rows if r["kind"] == "end"), None),
        "shipped": {"id": shipped, "train60": sum(hits(shipped, train).values()),
                    "holdout": sum(base_hold.values()), "on90": sum(base_all.values()), **sizes(shipped),
                    "holdout_gold_chars": gold_chars(shipped, parts["holdout"])},
        "rung0_unique": len(r0), "rung1_unique": len(r1),
        "rung0_top": [{"cfg": c, "gold": sum(hits(c, parts["rung0"]).values())} for c in r0[:10]],
        "rung1_top": [{"cfg": c, "gold": sum(hits(c, train).values())} for c in r1[:10]],
        "finalists": report, "tutor": tutor_res, "tutor_holdout_ids": t_hold,
        "decision": {
            "mcp_candidate_unconfirmed": candidate if valid else "run invalid",
            "mcp_candidate_owner_decision_2": bool(candidate and report[candidate]["owner_decision_2"]),
            "tutor_screen_result": list(tutor_screen) if tutor_screen
            else (None if valid else "run invalid"),
            "next": "no spec change from this screen; a candidate needs a paid sufficiency run"
                    " (spikes/mcp-judge grader) on fresh pairing, a tutor screen result the paid P3 bench",
        },
    }


def check(ok: bool, what: str) -> None:
    if not ok:
        raise SystemExit(f"self-test failed: {what}")


def self_test() -> None:
    _, gold, types, tgold = pf.sets()
    parts = split(types)
    check(sorted(parts["holdout"] + parts["rung0"] + parts["rung1"]) == sorted(gold), "split covers the 90")
    check(all(len(v) == 30 for v in parts.values()), "30 / 30 / 30")
    check(all(sum(types[q] == t for q in parts["holdout"]) == 10 for t in pf.TYPES), "stratified")
    check(split(types) == parts, "deterministic")
    check(len(tutor_in_holdout(parts["holdout"])) == 12, "12 tutor questions are brain holdout questions")
    sig = {"a": "1", "b": "1", "c": "2", "s": "0", "d": "0"}
    ranked = select(["a", "b", "c", "d"], {"a": 5, "b": 5, "c": 5, "d": 9},
                    {"a": 2, "b": 1, "c": 1, "d": 1}, sig, "s")
    check(ranked == ["b", "c"], f"dedupe and rank {ranked}")
    base = {"a": {"gold_in_sources": True, "gold_bytes": 100},
            "b": {"gold_in_sources": False, "gold_bytes": 0}}
    v = {"page_bytes": {"3": 50}, "sources_json_bytes": 20000, "prompt_bytes": 21000}
    t = tutor_fill({"a": {"variants": {"e": v}}, "b": {"variants": {"e": v}}}, base, {"a": {3}, "b": {4}},
                   "e", ["a", "b"])
    check(t["less_gold_than_p2"] == ["a"] and t["gold_in_sources"] == 1 and t["caps"], f"tutor fill {t}")
    q = {"material_sha256": "s", "sets": {
        "tutor40": [{"id": i, "gold_pages": [1], "question": "?"} for i in tgold],
        "brain90": [{"id": i, "type": types[i], "gold_pages": [1], "question": "?"} for i in gold]}}
    made = driver_input(q)
    hidden = [x for x in made["brain90"] if x["gold_pages"] is None]
    check(sorted(x["id"] for x in hidden) == parts["holdout"], "holdout gold removed")
    check(all(x["gold_pages"] is None for x in made["tutor40"]), "tutor gold removed")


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
        parts = split(pf.sets()[2])
        print(json.dumps({"seed": SEED, **parts, "tutor_holdout": tutor_in_holdout(parts["holdout"])}))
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
