"""Spike mcp-judge: the offline analysis of one run (stdlib only, no model call).

    python3 spikes/mcp-judge/analyze.py <results dir>       # reads rows.jsonl, mem.tsv, memory.peak
    python3 spikes/mcp-judge/analyze.py --self-test

Per variant and judge timeout T (judge-gate's TIMEOUTS): a judged question returns its judged cards when the
judge's output was applied within T, else the expanded unjudged cards (X<budget>); find time at T = (judged find -
judge wait) + min(live judge wait, T). V3 rows replay V1's recorded outputs, so their live judge wait is the V1
row's of the same question. Unjudged variants (V0, V2) have one outcome.

Pre-registered decision rule (RESULT.md): an outcome GAINS when it beats V0 with exact two-sided McNemar p < 0.05
(gains > losses) and loses no type by more than a net 2 of 30 against V0. Among gaining outcomes with find
p95 < 2.5 s, the pick is the most sufficient; a tie goes to the fewest judge USD per query, then the smaller
budget, then the smaller K, then the shorter T. Without a pick, the best gaining outcome over 2.5 s is reported
with its p95 and its distance from 2.5 s. Gains per second and per dollar are reported for every outcome.
"""

from __future__ import annotations

import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "judge-gate"))
from analyze import NET_LOSS_MAX, P95_LIMIT_S, TIMEOUTS, load, mcnemar_p, memory, p95  # noqa: E402

APPLIED = ("live", "recorded")


def outcomes(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, str]]:
    start = next(r for r in rows if r["kind"] == "start")
    finds: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    grades: dict[tuple[str, tuple[str, ...]], bool] = {}
    types: dict[str, str] = {}
    usd: dict[str, float] = {}
    for r in rows:
        if r["kind"] == "find":
            finds[r["channel"]][r["qid"]] = r
            types[r["qid"]] = r["type"]
        elif r["kind"] == "grade" and r.get("code") == "ok":
            grades[(r["qid"], tuple(r["cards"]))] = bool(r["sufficient"])
        elif r["kind"] == "phase_spend":
            usd[r["channel"]] = float(r["usd"])
    qids = sorted(finds["V0"])
    found = []
    for v in start["variants"]:
        own = finds[v["id"]]
        expanded = finds.get("X" + str(v["budget"]), {})
        live = finds.get(v.get("live_from") or v["id"], {})
        for timeout in (TIMEOUTS if v["k"] else (math.inf,)):
            suff: dict[str, bool] = {}
            times: list[float] = []
            applied = 0
            tokens: list[int] = []
            for qid in qids:
                row = own.get(qid)
                if row is None:
                    suff[qid] = False
                    continue
                chosen = row
                if v["k"]:
                    t_judge = row.get("t_judge_s") or 0.0
                    t_live = (live.get(qid) or {}).get("t_judge_s") or math.inf
                    ok = row.get("judge_source") in APPLIED and t_live <= timeout
                    applied += ok
                    chosen = row if ok or qid not in expanded else expanded[qid]
                    times.append(row["t_find_s"] - t_judge + min(t_live, timeout))
                else:
                    times.append(row["t_find_s"])
                tokens.append(chosen["card_tokens"])
                suff[qid] = grades.get((qid, tuple(chosen["cards"])), False)
            by_type: dict[str, int] = defaultdict(int)
            for qid, ok_ in suff.items():
                by_type[types[qid]] += ok_
            calls = len(own) if v["k"] and not v.get("live_from") else 0
            found.append({"id": v["id"], "budget": v["budget"], "k": v["k"], "timeout_s": timeout,
                          "sufficient": sum(suff.values()), "sufficient_by_type": dict(by_type),
                          "find_p95_s": p95(times), "judged_path_completion": applied / len(own) if v["k"] and own
                          else None, "judge_usd_per_query": usd.get(v.get("live_from") or v["id"], 0.0) / len(qids)
                          if v["k"] else 0.0, "live_judge_calls": calls,
                          "card_tokens_mean": sum(tokens) / len(tokens) if tokens else None, "_suff": suff})
    return found, types


def decide(found: list[dict[str, Any]], types: dict[str, str]) -> dict[str, Any]:
    base = next(o for o in found if o["id"] == "V0")
    qids = sorted(base["_suff"])
    for o in found:
        gains = sum(o["_suff"][q] and not base["_suff"][q] for q in qids)
        losses = sum(base["_suff"][q] and not o["_suff"][q] for q in qids)
        net = {t: sum(o["_suff"][q] - base["_suff"][q] for q in qids if types[q] == t) for t in sorted(set(types.values()))}
        o["vs_v0"] = {"gains": gains, "losses": losses, "p": mcnemar_p(gains, losses), "net_by_type": net}
        o["gains"] = (o["id"] != "V0" and gains > losses and o["vs_v0"]["p"] < 0.05
                      and min(net.values(), default=0) >= -NET_LOSS_MAX)
        extra = o["sufficient"] - base["sufficient"]
        dt = (o["find_p95_s"] or 0.0) - (base["find_p95_s"] or 0.0)
        o["extra_sufficient_per_p95_second"] = extra / dt if dt > 0 else None
        o["extra_sufficient_per_usd_1000_queries"] = (extra / (o["judge_usd_per_query"] * 1000)
                                                      if o["judge_usd_per_query"] > 0 else None)
    order = lambda o: (-o["sufficient"], o["judge_usd_per_query"], o["budget"], o["k"] or 0, o["timeout_s"])  # noqa: E731
    gaining = sorted((o for o in found if o["gains"]), key=order)
    within = [o for o in gaining if o["find_p95_s"] is not None and o["find_p95_s"] < P95_LIMIT_S]
    pick = within[0] if within else None
    over = None if pick or not gaining else {**gaining[0], "over_p95_s": round(gaining[0]["find_p95_s"] - P95_LIMIT_S, 3)}
    lever = None if pick is None else ("V3" if pick["id"].startswith("V3") else pick["id"][:2])
    return {"v0": base, "pick": pick, "lever": lever, "best_over_limit": over,
            "outcome": "pick" if pick else ("over_limit" if over else "no_gain")}


def public(o: dict[str, Any] | None) -> dict[str, Any] | None:
    return None if o is None else {k: v for k, v in o.items() if not k.startswith("_")}


def analyze(directory: Path) -> dict[str, Any]:
    rows = load(directory)
    found, types = outcomes(rows)
    decision = decide(found, types)
    return {"start": next(r for r in rows if r["kind"] == "start"), "end": next((r for r in rows if r["kind"] == "end"), {}),
            "memory": memory(directory), "errors": sum(r["kind"] == "find_error" for r in rows),
            "spend_by_phase": [r for r in rows if r["kind"] == "phase_spend"],
            "slice": {v: _slice(rows, v) for v in ("V1k10", "V1k20")},
            "decision": {k: public(v) if isinstance(v, dict) else v for k, v in decision.items()},
            "outcomes": [public(o) for o in found]}


def _slice(rows: list[dict[str, Any]], channel: str) -> dict[str, Any]:
    judged = [r for r in rows if r["kind"] == "find" and r["channel"] == channel]
    cards = [r["slice_cards"] for r in judged if "slice_cards" in r]
    tokens = [r["slice_tokens"] for r in judged if "slice_tokens" in r]
    waits = [r["t_judge_s"] for r in judged if r.get("judge_source") == "live"]
    return {"calls": len(judged), "slice_cards_mean": sum(cards) / len(cards) if cards else None,
            "slice_tokens_max": max(tokens, default=None), "judge_wait_p95_s": p95(waits)}


def self_test() -> None:
    variants = [{"id": "V0", "budget": 2000, "k": None}, {"id": "V2b4000", "budget": 4000, "k": None},
                {"id": "V1k10", "budget": 2000, "k": 10}, {"id": "V3k10b4000", "budget": 4000, "k": 10,
                                                           "live_from": "V1k10"}]
    rows: list[dict[str, Any]] = [{"kind": "start", "variants": variants}]
    for i in range(30):
        qid, t = f"q{i:02}", ("exact", "thematic", "fact-check")[i % 3]
        base = {"kind": "find", "qid": qid, "type": t, "card_tokens": 1900}
        rows += [{**base, "channel": "V0", "cards": [f"a{i}"], "t_find_s": 0.5},
                 {**base, "channel": "V2b4000", "cards": [f"b{i}"], "t_find_s": 0.6},
                 {**base, "channel": "X2000", "cards": [f"x{i}"], "t_find_s": 0.6},
                 {**base, "channel": "X4000", "cards": [f"y{i}"], "t_find_s": 0.6},
                 {**base, "channel": "V1k10", "cards": [f"j{i}"], "t_find_s": 2.5, "t_judge_s": 2.0,
                  "judge_source": "live"},
                 {**base, "channel": "V3k10b4000", "cards": [f"k{i}"], "t_find_s": 0.7, "t_judge_s": 0.05,
                  "judge_source": "recorded"}]
        rows += [{"kind": "grade", "code": "ok", "qid": qid, "cards": [c], "sufficient": s}
                 for c, s in ((f"a{i}", i < 3), (f"b{i}", i < 12), (f"x{i}", i < 3), (f"y{i}", i < 12),
                              (f"j{i}", i < 10), (f"k{i}", i < 15))]
    rows.append({"kind": "phase_spend", "channel": "V1k10", "usd": "0.03"})
    found, types = outcomes(rows)
    d = decide(found, types)
    v3 = [o for o in found if o["id"] == "V3k10b4000" and o["timeout_s"] == 2.2][0]
    assert abs(v3["find_p95_s"] - 2.65) < 1e-9 and v3["sufficient"] == 15  # V1's live 2.0 s wait replaces 0.05
    v1_short = [o for o in found if o["id"] == "V1k10" and o["timeout_s"] == 1.5][0]
    assert v1_short["sufficient"] == 3  # the judge missed 1.5 s: the expanded set
    assert d["pick"]["id"] == "V2b4000" and d["lever"] == "V2", d["pick"]  # V3 gains more but p95 2.65 s > 2.5
    assert abs(mcnemar_p(9, 0) - 0.00390625) < 1e-12
    print("self-test ok")


def main(argv: list[str]) -> int:
    if argv[1:] == ["--self-test"]:
        self_test()
        return 0
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    directory = Path(argv[1])
    found = analyze(directory)
    (directory / "summary.json").write_text(json.dumps(found, indent=2, sort_keys=True, default=str) + "\n",
                                            encoding="utf-8")
    d = found["decision"]
    print(f"mcp-judge: outcome={d['outcome']} lever={d['lever']} pick={d['pick']}")
    print(f"V0={d['v0']} best_over_limit={d['best_over_limit']}")
    print(f"slice={found['slice']} memory={found['memory']} end={found['end']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
