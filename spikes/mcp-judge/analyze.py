"""Spike mcp-judge: the offline analysis of one run (stdlib only, no model call).

    python3 spikes/mcp-judge/analyze.py <results dir>       # reads rows.jsonl, mem.tsv, memory.peak
    python3 spikes/mcp-judge/analyze.py --self-test

Per arm (driver.py "arm" rows) and judge timeout T (judge-gate's TIMEOUTS). A judged question returns its judged
cards when the judge's output was applied within T, else the expanded unjudged cards of X<budget>. The judge's
effective latency is t_judge_s, plus the lane overhead for a direct call. The lane overhead is the median, over the
calibration questions, of (V1k10 lane wait - CALk10 direct wall) on the same input, floored at 0. Find time at T =
t_find - t_wait + min(effective latency, T), where t_wait is what that find really waited (about 0 for a replay).
Unjudged arms (V0, V2) have one outcome.

Pre-registered decision rule (RESULT.md): an outcome GAINS when it beats V0 with an exact two-sided McNemar test at
p < 0.05 (gains > losses) and loses no type by more than a net 2 of 30 against V0. Among the gaining outcomes with
find p95 < 2.5 s, the pick is the most sufficient. A tie goes, in order, to the fewest judge USD per query, the
smaller budget, the smaller K and the shorter T. Without a pick, the best gaining outcome is reported with its p95
and how far that is over 2.5 s. Gains per second and per dollar are reported for every outcome.
"""

from __future__ import annotations

import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "judge-gate"))
from analyze import NET_LOSS_MAX, P95_LIMIT_S, TIMEOUTS, load, mcnemar_p, memory, p95  # noqa: E402

APPLIED = ("live", "recorded")
NOT_CANDIDATES = ("CAL", "P", "X")


def lane_overhead(finds: dict[str, dict[str, dict[str, Any]]]) -> float | None:
    diffs = [max(0.0, finds["V1k10"][q]["t_judge_s"] - r["t_judge_s"]) for q, r in finds.get("CALk10", {}).items()
             if r.get("code") == "ok" and r.get("t_judge_s") is not None
             and (finds.get("V1k10", {}).get(q) or {}).get("judge_source") == "live"]
    return statistics.median(diffs) if diffs else None


def outcomes(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, str], float | None]:
    arms = [r for r in rows if r["kind"] == "arm" and not r["id"].startswith(NOT_CANDIDATES)]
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
    overhead = lane_overhead(finds)
    qids = sorted(finds["V0"])
    found = []
    for a in arms:
        own = finds[a["id"]]
        expanded = finds.get("X" + str(a["budget"]), {})
        for timeout in (TIMEOUTS if a["k"] else (math.inf,)):
            suff: dict[str, bool] = {}
            times: list[float] = []
            tokens: list[int] = []
            applied = 0
            for qid in qids:
                row = own.get(qid)
                if row is None:
                    suff[qid] = False
                    continue
                chosen = row
                if a["k"]:
                    t_judge = row.get("t_judge_s")
                    t_eff = math.inf if t_judge is None else t_judge + ((overhead or 0.0) if row.get("path") == "direct" else 0.0)
                    ok = row.get("judge_source") in APPLIED and t_eff <= timeout
                    applied += ok
                    chosen = row if ok or qid not in expanded else expanded[qid]
                    times.append(row["t_find_s"] - (row.get("t_wait_s") or 0.0) + min(t_eff, timeout))
                else:
                    times.append(row["t_find_s"])
                tokens.append(chosen["card_tokens"])
                suff[qid] = grades.get((qid, tuple(chosen["cards"])), False)
            by_type: dict[str, int] = defaultdict(int)
            for qid, ok_ in suff.items():
                by_type[types[qid]] += ok_
            cost_arm = a.get("judge_of") or a["id"]
            found.append({"id": a["id"], "budget": a["budget"], "k": a["k"], "path": a.get("path"),
                          "knob": a.get("knob"), "timeout_s": timeout, "sufficient": sum(suff.values()),
                          "sufficient_by_type": dict(by_type), "find_p95_s": p95(times),
                          "judged_path_completion": applied / len(own) if a["k"] and own else None,
                          "judge_usd_per_query": usd.get(cost_arm, 0.0) / len(qids) if a["k"] else 0.0,
                          "card_tokens_mean": sum(tokens) / len(tokens) if tokens else None, "_suff": suff})
    return found, types, overhead


def lever_of(arm_id: str) -> str:
    return next(p for p in ("V1off", "V0", "V1", "V2", "V3") if arm_id.startswith(p))


def decide(found: list[dict[str, Any]], types: dict[str, str]) -> dict[str, Any]:
    base = next(o for o in found if o["id"] == "V0")
    qids = sorted(base["_suff"])
    for o in found:
        gains = sum(o["_suff"][q] and not base["_suff"][q] for q in qids)
        losses = sum(base["_suff"][q] and not o["_suff"][q] for q in qids)
        net = {t: sum(o["_suff"][q] - base["_suff"][q] for q in qids if types[q] == t)
               for t in sorted(set(types.values()))}
        o["vs_v0"] = {"gains": gains, "losses": losses, "p": mcnemar_p(gains, losses), "net_by_type": net}
        o["gains"] = (o["id"] != "V0" and gains > losses and o["vs_v0"]["p"] < 0.05
                      and min(net.values(), default=0) >= -NET_LOSS_MAX)
        extra = o["sufficient"] - base["sufficient"]
        dt = (o["find_p95_s"] or 0.0) - (base["find_p95_s"] or 0.0)
        o["extra_sufficient_per_p95_second"] = extra / dt if dt > 0 else None
        o["extra_sufficient_per_usd_1000_queries"] = (extra / (o["judge_usd_per_query"] * 1000)
                                                      if o["judge_usd_per_query"] > 0 else None)

    def order(o: dict[str, Any]) -> tuple[Any, ...]:
        return (-o["sufficient"], o["judge_usd_per_query"], o["budget"], o["k"] or 0, o["timeout_s"])

    gaining = sorted((o for o in found if o["gains"]), key=order)
    within = [o for o in gaining if o["find_p95_s"] is not None and o["find_p95_s"] < P95_LIMIT_S]
    pick = within[0] if within else None
    over = None
    if pick is None and gaining:
        over = {**gaining[0], "over_p95_s": round(gaining[0]["find_p95_s"] - P95_LIMIT_S, 3)}
    return {"v0": base, "pick": pick, "lever": None if pick is None else lever_of(pick["id"]),
            "best_over_limit": over, "outcome": "pick" if pick else ("over_limit" if over else "no_gain")}


def public(o: Any) -> Any:
    return {k: v for k, v in o.items() if not k.startswith("_")} if isinstance(o, dict) else o


def thinking(rows: list[dict[str, Any]], channel: str) -> dict[str, Any]:
    """Direct calls only (the lane's rows carry no usage): thinking and output tokens, wall time."""
    calls = [r for r in rows if r["kind"] == "find" and r["channel"] == channel and r.get("usage")
             and not r.get("replayed")]
    think = [r["usage"].get("thinking") or 0 for r in calls]
    out = [r["usage"].get("output") or 0 for r in calls]
    walls = [r["wall_s"] for r in calls if r.get("wall_s") is not None]
    return {"calls": len(calls), "with_thinking": sum(t > 0 for t in think), "output_over_512": sum(o > 512 for o in out),
            "output_median": statistics.median(out) if out else None, "wall_p95_s": p95(walls)}


def analyze(directory: Path) -> dict[str, Any]:
    rows = load(directory)
    found, types, overhead = outcomes(rows)
    decision = decide(found, types)
    direct = sorted({r["channel"] for r in rows if r["kind"] == "find" and r.get("path") == "direct"})
    return {"start": next(r for r in rows if r["kind"] == "start"),
            "end": next((r for r in rows if r["kind"] == "end"), {}),
            "knobs": [r for r in rows if r["kind"] == "knob"], "lane_overhead_s": overhead,
            "thinking": {c: thinking(rows, c) for c in direct},
            "memory": memory(directory), "errors": sum(r["kind"] == "find_error" for r in rows),
            "spend_by_phase": [r for r in rows if r["kind"] == "phase_spend"],
            "decision": {k: public(v) for k, v in decision.items()},
            "outcomes": [public(o) for o in found]}


def self_test() -> None:
    arms = [{"kind": "arm", "id": "V0", "budget": 2000, "k": None}, {"kind": "arm", "id": "V2b4000", "budget": 4000,
            "k": None}, {"kind": "arm", "id": "X2000", "budget": 2000, "k": None},
            {"kind": "arm", "id": "X4000", "budget": 4000, "k": None},
            {"kind": "arm", "id": "V1k10", "budget": 2000, "k": 10, "path": "lane"},
            {"kind": "arm", "id": "CALk10", "budget": 2000, "k": 10, "path": "direct"},
            {"kind": "arm", "id": "V1offk10", "budget": 2000, "k": 10, "path": "direct", "knob": "capability"},
            {"kind": "arm", "id": "V3k10b4000", "budget": 4000, "k": 10, "path": "direct", "judge_of": "V1offk10"}]
    rows: list[dict[str, Any]] = [{"kind": "start"}, *arms]
    for i in range(30):
        qid, t = f"q{i:02}", ("exact", "thematic", "fact-check")[i % 3]
        base = {"kind": "find", "qid": qid, "type": t, "card_tokens": 1900}
        rows += [{**base, "channel": "V0", "cards": [f"a{i}"], "t_find_s": 0.5},
                 {**base, "channel": "V2b4000", "cards": [f"b{i}"], "t_find_s": 0.6},
                 {**base, "channel": "X2000", "cards": [f"x{i}"], "t_find_s": 0.6},
                 {**base, "channel": "X4000", "cards": [f"y{i}"], "t_find_s": 0.6},
                 {**base, "channel": "V1k10", "cards": [f"j{i}"], "t_find_s": 6.5, "t_judge_s": 6.0,
                  "t_wait_s": 6.0, "judge_source": "live", "path": "lane"},
                 {**base, "channel": "V1offk10", "cards": [f"o{i}"], "t_find_s": 1.6, "t_judge_s": 1.0,
                  "t_wait_s": 1.0, "judge_source": "live", "path": "direct", "usage": {"output": 80}},
                 {**base, "channel": "V3k10b4000", "cards": [f"k{i}"], "t_find_s": 0.7, "t_judge_s": 1.0,
                  "t_wait_s": 0.0, "judge_source": "live", "path": "direct", "replayed": True}]
        if i < 5:
            rows.append({**base, "channel": "CALk10", "cards": ["c"], "t_find_s": 6.0, "t_judge_s": 5.6,
                         "code": "ok", "judge_source": "live", "path": "direct"})
        rows += [{"kind": "grade", "code": "ok", "qid": qid, "cards": [c], "sufficient": s}
                 for c, s in ((f"a{i}", i < 3), (f"b{i}", i < 12), (f"x{i}", i < 3), (f"y{i}", i < 12),
                              (f"j{i}", i < 10), (f"o{i}", i < 13), (f"k{i}", i < 15))]
    rows += [{"kind": "phase_spend", "channel": "V1k10", "usd": "0.03"},
             {"kind": "phase_spend", "channel": "V1offk10", "usd": "0.015"}]
    found, types, overhead = outcomes(rows)
    assert overhead is not None and abs(overhead - 0.4) < 1e-9  # 6.0 lane - 5.6 direct
    d = decide(found, types)
    v3 = next(o for o in found if o["id"] == "V3k10b4000" and o["timeout_s"] == 2.0)
    assert abs(v3["find_p95_s"] - 2.1) < 1e-9 and v3["sufficient"] == 15  # 0.7 - 0 + 1.0 + 0.4 overhead
    v1 = next(o for o in found if o["id"] == "V1k10" and o["timeout_s"] == 2.2)
    assert v1["sufficient"] == 3  # the slow lane judge missed 2.2 s: the expanded set
    assert d["pick"]["id"] == "V3k10b4000" and d["lever"] == "V3", d["pick"]
    assert lever_of("V1offk20") == "V1off" and lever_of("V1k20") == "V1"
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
    print(f"knobs={found['knobs']} lane_overhead_s={found['lane_overhead_s']} thinking={found['thinking']}")
    print(f"memory={found['memory']} end={found['end']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
