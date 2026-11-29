"""Spike retrieval-ablation: sufficiency per variant from the judge stage, exact McNemar between neighbouring
variants per question type (ADR-0039 B10), and the fact-check route against the whole-chapter baseline.
Stdlib only; reads committed ids and verdicts, writes results/judge.json (ids, counts, p-values; no text).

    python3 spikes/retrieval-ablation/judge_report.py
"""

from __future__ import annotations

import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
RES = HERE / "results"
TYPES = ("exact", "thematic", "fact-check")
PREFIXED = {"V1_prefix", "V2_summaries"}
ROUTE_VARIANT = "V1_prefix"  # the fact-check route as it would be served: spans + the kept context prefixes
PAIRS = [("C_chunks", "V0_spans"), ("V0_spans", "V1_prefix"), ("V1_prefix", "V2_summaries"),
         ("V0_spans", "V3_form"), ("V0_spans", "H_w5"), ("C_chunks", "V1_prefix")]


def mcnemar(b: int, c: int) -> float:
    n = b + c
    return 1.0 if n == 0 else min(1.0, 2 * sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n)


def latest_ok(path: Path) -> dict[str, dict]:
    """The last parsed verdict per item id."""
    out: dict[str, dict] = {}
    if path.exists():
        for line in path.read_text().splitlines():
            r = json.loads(line)
            if r.get("parse_ok"):
                out[r["id"]] = r
    return out


def main() -> None:
    topk = json.loads((RES / "topk.json").read_text())
    verdicts = latest_ok(RES / "paid/judge/calls.jsonl")
    types: dict[str, str] = {}
    suff: dict[str, dict[str, bool]] = {}
    for variant, per_q in topk.items():
        for qid, cards in per_q.items():
            key = f"{qid}|{'P' if variant in PREFIXED else ''}|{','.join(sorted(cards))}"
            if key in verdicts:
                suff.setdefault(variant, {})[qid] = bool(verdicts[key]["sufficient"])
                types[qid] = verdicts[key]["type"]
    counts = {v: {t: {"sufficient": sum(s for q, s in d.items() if types[q] == t),
                      "judged": sum(1 for q in d if types[q] == t)} for t in TYPES} for v, d in suff.items()}
    tests = []
    for base, new in PAIRS:
        for t in TYPES:
            qs = [q for q in suff.get(base, {}) if types[q] == t and q in suff.get(new, {})]
            g = sum(suff[new][q] and not suff[base][q] for q in qs)
            lo = sum(suff[base][q] and not suff[new][q] for q in qs)
            p = mcnemar(g, lo)
            tests.append({"base": base, "new": new, "type": t, "paired": len(qs), "gains": g, "losses": lo,
                          "net": g - lo, "p_exact": round(p, 4), "significant_gain": p < 0.05 and g > lo,
                          "significantly_worse": p < 0.05 and lo > g})
    # fact-check route (L1 spans with the steps kept: context prefixes, V1, after the 2026-11-29 decision) against
    # the whole-chapter proxy of today's whole-section check
    fc = latest_ok(RES / "paid/factcheck/calls.jsonl")
    whole = {r["qid"]: r for r in fc.values()}
    route = {q: s for q, s in suff.get(ROUTE_VARIANT, {}).items() if types[q] == "fact-check"}
    qs = [q for q in route if q in whole]
    g = sum(route[q] and not whole[q]["sufficient"] for q in qs)
    lo = sum(whole[q]["sufficient"] and not route[q] for q in qs)
    factcheck = {"paired": len(qs), "route_better": g, "baseline_better": lo, "net": g - lo,
                 "p_exact": round(mcnemar(g, lo), 4),
                 "replaces_baseline": len(qs) > 0 and not (mcnemar(g, lo) < 0.05 and lo > g) and g - lo >= -2}
    (RES / "judge.json").write_text(json.dumps({"verdicts": len(verdicts), "sufficient": counts, "mcnemar": tests,
                                                "factcheck_route": factcheck}, indent=1))
    for t in tests:
        print(f"{t['base']:>12} -> {t['new']:<13} {t['type']:<10} paired {t['paired']:>2}  "
              f"{t['gains']}/{t['losses']}  p={t['p_exact']}")
    print(json.dumps(counts))
    print(json.dumps(factcheck))


main()
