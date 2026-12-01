"""Spike rerank-local, the analysis (no model, no stack). Runs in the server environment, from run.sh:

    uv run --project server python -I spikes/rerank-local/score.py DUMP OUT [--arm-e E] [--prefixed T]
    uv run --project server python -I spikes/rerank-local/score.py --self-test

DUMP is dump_driver.py's private file (book text; read in memory only), OUT holds rerank.py's
scores-<device>.jsonl and the ledger snapshots. Per variant (dense order at find's candidates_max, the
control; reranked top 100 or 200, `plain` or `prefixed` input) the cards are filled greedily in the
variant's order with find's own card costs into find's own card budget (budget - envelope estimate); a card
that does not fit is skipped and the fill goes on. Then:
- the 90 brain-eval questions, owner channel without context at 2,000 tokens: gold-page recall, paired with
  the exact McNemar test against prefix-find's arm E (59 of 90) by the pre-registered rule (RESULT.md);
- the 40 tutor questions, channel tutor at 21,000 tokens: the shipped rule (e) `passages` over the filled
  cards and the pack's rows, under the shipped 21,000-byte sources rule: gold_in_sources and gold-page bytes.
Writes OUT/summary.json: ids, counts, bytes, seconds and p-values only.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from pathlib import Path
from typing import Any

from reader.ingest.views import PageRow
from reader.tutor.answer import sources_bytes
from reader.tutor.jobs import passages

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "spikes" / "prefix-find"))
import analyze as pf  # noqa: E402  (mcnemar_p, paired, by_type, sets, page, tutor_baseline)

ARM_E = Path.home() / "reader-live" / "prefix-find-e-1602" / "e.jsonl"  # 59 of 90
PREFIXED_TUTOR = Path.home() / "reader-live" / "prefix-find-1530" / "tutor.jsonl"  # tutor40: 37 of 40

# Pre-registered (RESULT.md "Pre-registration"), fixed before any real candidate was reranked.
B, T = "brain90", "tutor40"
VARIANTS = tuple((how, depth) for how in ("plain", "prefixed") for depth in (100, 200))
ALPHA = 0.05  # family-wise, Holm over the 4 variants
TYPE_NET_LOSS_MAX = 2
P95_MAX_S = 1.0


def fill(order: list[int], costs: list[float], budget: float) -> list[int]:
    left, out = budget, []
    for i in order:
        if costs[i] <= left:
            out.append(i)
            left -= costs[i]
    return out


def order_of(c: dict[str, Any], scores: list[float] | None, depth: int) -> list[int]:
    if scores is None:  # the control: find's dense order, its pool cut at candidates_max
        return list(range(min(depth, len(c["ids"]))))
    return sorted(range(len(scores)), key=lambda i: (-scores[i], i))


def holm(ps: dict[str, float]) -> dict[str, bool]:
    ranked = sorted(ps, key=lambda k: ps[k])
    out, stop = {}, False
    for j, k in enumerate(ranked):
        stop = stop or ps[k] >= ALPHA / (len(ranked) - j)
        out[k] = not stop
    return out


def pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    return round(s[min(len(s) - 1, math.ceil(q * len(s)) - 1)], 3)


def latency(path: Path) -> dict[str, Any]:
    rows = pf.read_jsonl(path)
    out: dict[str, Any] = {"start": rows[0]}
    for how, depth in VARIANTS:
        t = [r["s"] for r in rows[1:] if r["input"] == how and r["depth"] == depth]
        out[f"{how}_{depth}"] = {"n": len(t), "p50_s": pct(t, 0.5), "p95_s": pct(t, 0.95),
                                 "max_s": pct(t, 1.0)}
    return out


def analyze(dump: Path, out: Path, arm_e: Path, prefixed: Path) -> dict[str, Any]:
    sha, gold, types, tgold = pf.sets()
    rows: list[PageRow] = []
    cands: dict[str, dict[str, Any]] = {}
    shipped: dict[str, dict[str, Any]] = {}
    start: dict[str, Any] = {}
    errors = prefixed_rows = 0
    for line in dump.read_text("utf-8").splitlines():
        r = json.loads(line)
        if r["kind"] == "row":
            rows.append(PageRow(r["locator"], r["seq"], r["page"], r["text"], r["quote_sha256"]))
            prefixed_rows += r["prefix"] is not None
        elif r["kind"] == "cands":
            cands[(r["set"], r["qid"])] = r  # the 90 include the 40's ids: a key is (set, id)
        elif r["kind"] == "shipped":
            shipped[(r["set"], r["qid"])] = r
        elif r["kind"] == "start":
            start = r
        elif r["kind"] == "error":
            errors += 1
    scores = {(r["set"], r["qid"], r["input"], r["depth"]): r["scores"]
              for r in pf.read_jsonl(out / "scores-mps.jsonl")[1:]}
    page_of = {r.locator: r.page for r in rows}
    mincontrol = int(start["candidates_max"])
    lb, la = (json.loads((out / f"ledger-{w}.json").read_text("utf-8")) for w in ("before", "after"))
    checks = {
        "gate_never_judge": start.get("gate") == "never_judge",
        "ledger_unchanged": bool(lb.get("ok") and la.get("ok") and lb["rows"] == la["rows"]
                                 and lb["usd"] == la["usd"]),
        "judge_ran_false": bool(shipped) and all(r["judge_ran"] is False for r in shipped.values()),
        "no_context_on_owner_cards": all(r["context_cards"] == 0 for r in shipped.values()
                                         if r["channel"] == "owner"),
        "all_130_dumped": errors == 0 and len(cands) == 130 and len(shipped) == 130,
        "all_scored": all((*k, *v) in scores for k in cands for v in VARIANTS),
    }

    def picked(key: tuple[str, str], variant: tuple[str, int] | None) -> list[str]:
        c = cands[key]
        s = None if variant is None else scores[(*key, *variant)]
        order = order_of(c, s, mincontrol if variant is None else variant[1])
        return [c["ids"][i] for i in fill(order, c["costs"], c["budget"] - c["envelope_tokens"])]

    def tutor(cards: list[str], qid: str) -> dict[str, Any]:
        chosen = passages([{"id": i, "layer": "L1"} for i in cards], rows)
        flat = [s for p in chosen for s in p]
        on_gold = [len(s.text.encode("utf-8")) for s in flat if s.page in tgold[qid]]
        return {"gold_in_sources": bool(on_gold), "gold_bytes": sum(on_gold),
                "sources_json_bytes": sources_bytes(chosen) if chosen else 0}

    b90 = [q for q in gold if (B, q) in cands]
    t40 = [q for q in tgold if (T, q) in cands]
    ref = {r["qid"]: pf.gold_hit(r["cards"], gold[r["qid"]], sha)
           for r in pf.read_jsonl(arm_e) if r["kind"] == "find"}
    p2 = pf.tutor_baseline(pf.TUTOR_BASELINE)
    pre = {r["qid"]: r for r in pf.read_jsonl(prefixed)
           if r.get("kind") == "find" and r.get("set") == "tutor40"}
    fresh_e = {q: pf.gold_hit(shipped[(B, q)]["cards"], gold[q], sha) for q in b90}
    fresh_t = {q: tutor([c for c, layer in zip(shipped[(T, q)]["cards"], shipped[(T, q)]["layers"],
                                               strict=True) if layer == "L1"], q) for q in t40}
    result: dict[str, Any] = {
        "spike": "rerank-local", "model_calls": 0, "valid": all(checks.values()), "checks": checks,
        "start": start,
        "candidates_per_question_min": min(len(c["ids"]) for c in cands.values()),
        "rows": len(rows), "rows_with_prefix": prefixed_rows,
        "candidates_without_row": sum(i not in page_of for c in cands.values() for i in c["ids"]),
        "reference_arm_e": {"recorded": sum(ref.values()), "fresh_shipped": sum(fresh_e.values()),
                            "fresh_vs_recorded": pf.paired(ref, fresh_e)},
        "tutor_reference": {"p2": sum(v["gold_in_sources"] for v in p2.values()),
                            "prefixed_1530": sum(bool(r["gold_in_sources"]) for r in pre.values()),
                            "fresh_shipped_rule_e": sum(v["gold_in_sources"] for v in fresh_t.values())},
        "latency": {d: latency(out / f"scores-{d}.jsonl") for d in ("mps", "cpu")
                    if (out / f"scores-{d}.jsonl").exists()},
        "variants": {},
    }
    found_p2 = [q for q, v in p2.items() if v["gold_in_sources"]]
    for variant in (None, *VARIANTS):
        name = "dense_control" if variant is None else f"{variant[0]}_{variant[1]}"
        hits = {q: any(page_of.get(c) in gold[q] for c in picked((B, q), variant)) for q in b90}
        cmp = pf.paired(ref, hits)
        per = pf.by_type(ref, hits, types)
        tt = {q: tutor(picked((T, q), variant), q) for q in t40}
        result["variants"][name] = {
            "brain90_gold_recall": sum(hits.values()),
            "per_type": {t: sum(v for q, v in hits.items() if types[q] == t) for t in pf.TYPES},
            "vs_arm_e": {**cmp, "per_type_net": {t: v["gains"] - v["losses"] for t, v in per.items()}},
            "type_net_loss_ok": all(v["losses"] - v["gains"] < TYPE_NET_LOSS_MAX for v in per.values()),
            "cards_mean": round(statistics.mean(len(picked((B, q), variant)) for q in b90), 2),
            "tutor40_gold_in_sources": sum(v["gold_in_sources"] for v in tt.values()),
            "tutor40_vs_p2": pf.paired({q: v["gold_in_sources"] for q, v in p2.items()},
                                       {q: v["gold_in_sources"] for q, v in tt.items()}),
            "tutor40_vs_prefixed": pf.paired({q: bool(r["gold_in_sources"]) for q, r in pre.items()},
                                             {q: v["gold_in_sources"] for q, v in tt.items()}),
            "tutor40_less_gold_than_p2": sorted(q for q in found_p2
                                                if tt[q]["gold_bytes"] < p2[q]["gold_bytes"]),
            "tutor40_gold_bytes_mean_on_p2_found": round(statistics.mean(tt[q]["gold_bytes"]
                                                                         for q in found_p2)),
            "tutor40_sources_json_bytes_max": max(v["sources_json_bytes"] for v in tt.values()),
        }
    named = {k: v for k, v in result["variants"].items() if k != "dense_control"}
    ok_holm = holm({k: v["vs_arm_e"]["mcnemar_p"] for k, v in named.items()})
    mps = result["latency"].get("mps", {})
    for k, v in named.items():
        p95 = mps.get(k, {}).get("p95_s")
        v["gate"] = {
            "gain": v["vs_arm_e"]["gains"] > v["vs_arm_e"]["losses"],
            "p_lt_0_05": v["vs_arm_e"]["mcnemar_p"] < ALPHA, "holm": ok_holm[k],
            "type_ok": v["type_net_loss_ok"], "p95_mps_ok": p95 is not None and p95 <= P95_MAX_S,
        }
        v["gate"]["met"] = all(v["gate"].values())
    passing = [k for k, v in named.items() if v["gate"]["met"]]
    chosen = min(passing, key=lambda k: mps[k]["p95_s"]) if passing and result["valid"] else None
    result["decision"] = {"passing": passing, "chosen": chosen, "spec_change": chosen is not None}
    return result


def check(ok: bool, what: str) -> None:
    if not ok:
        raise SystemExit(f"self-test failed: {what}")


def self_test() -> None:
    check(fill([0, 1, 2], [500.0, 1600.0, 400.0], 1000) == [0, 2], "fill skips and goes on")
    check(order_of({"ids": ["a", "b", "c"]}, [0.1, 0.9, 0.9], 200) == [1, 2, 0], "rerank order, ties by rank")
    check(order_of({"ids": list("abcdef")}, None, 4) == [0, 1, 2, 3], "control cut at candidates_max")
    check(holm({"a": 0.01, "b": 0.04}) == {"a": True, "b": True}, "holm passes both")
    check(holm({"a": 0.03, "b": 0.04}) == {"a": False, "b": False}, "holm stops at the first")
    check(pct([1.0, 2.0, 3.0, 4.0], 0.95) == 4.0 and pct([1.0, 2.0, 3.0], 0.5) == 2.0, "percentiles")
    pf.self_test()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dump", nargs="?", type=Path)
    ap.add_argument("out", nargs="?", type=Path)
    ap.add_argument("--arm-e", type=Path, default=ARM_E)
    ap.add_argument("--prefixed", type=Path, default=PREFIXED_TUTOR)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        self_test()
        print(json.dumps({"self_test": "ok"}))
        return 0
    if a.dump is None or a.out is None:
        ap.error("DUMP and OUT are required")
    result = analyze(a.dump, a.out, a.arm_e, a.prefixed)
    (a.out / "summary.json").write_text(json.dumps(result, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
