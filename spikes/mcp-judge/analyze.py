"""Spike mcp-judge: the offline analysis of one run (stdlib only, no model call).

    python3 spikes/mcp-judge/analyze.py <results dir>       # reads rows.jsonl, mem.tsv, memory.peak
    python3 spikes/mcp-judge/analyze.py --self-test

Per arm (driver.py "arm" rows) and judge timeout T (judge-gate's TIMEOUTS). A judged question returns its judged
cards when the judge's output was applied within T, else the expanded unjudged cards of X<budget>. The judge's
effective latency is t_judge_s, plus the lane overhead for a direct call. The lane overhead is the median, over the
calibration questions, of (V1k10 lane wait - CALk10 direct wall) on the same input, floored at 0. A direct arm's
latency is therefore approximate. Find time at T = t_find - t_wait + min(effective latency, T), where t_wait is what
that find really waited (about 0 for a memo replay). Rows the lane answered from a recorded output
(judge_source recorded) carry no live latency: they are left out of p95 and counted. Unjudged arms (V0, V2) have one
outcome. A card set whose grade never came back ok is MISSING, never insufficient.

Pre-registered decision rule (RESULT.md):
- No decision when the run stopped at its cap, or when V0 misses more than MISSING_MAX of its grades.
- An outcome is a candidate when it misses at most MISSING_MAX of its grades.
- A candidate GAINS when it beats V0 with an exact two-sided McNemar test at p < 0.05 (gains > losses), and loses no
  type by more than a net 2 against V0. Both tests count only the questions graded ok in both.
- Among the gaining outcomes with find p95 < 2.5 s, the pick is the most sufficient. A tie goes, in order, to the
  fewest judge USD per query, the smaller budget, the smaller K and the shorter T.
- Without a pick, the best gaining outcome is reported with its p95 and how far that is over 2.5 s.
- Gains per second and per dollar are reported for every outcome.
"""

from __future__ import annotations

import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "judge-gate"))
from analyze import NET_LOSS_MAX, P95_LIMIT_S, TIMEOUTS, load, mcnemar_p, memory, p95  # noqa: E402

APPLIED = ("live", "recorded")
NOT_CANDIDATES = ("CAL", "P", "X")
MISSING_MAX = 0.10


def lane_overhead(finds: dict[str, dict[str, dict[str, Any]]]) -> float | None:
    diffs = [max(0.0, finds["V1k10"][q]["t_judge_s"] - r["t_judge_s"]) for q, r in finds.get("CALk10", {}).items()
             if r.get("code") == "ok" and r.get("t_judge_s") is not None
             and (finds.get("V1k10", {}).get(q) or {}).get("judge_source") == "live"]
    return statistics.median(diffs) if diffs else None


def outcomes(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, str], float | None]:
    arms = [r for r in rows if r["kind"] == "arm" and not r["id"].startswith(NOT_CANDIDATES)]
    finds: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    # A graded set is (question, card ids, whether the arm serves context), as driver.py grade_key: the same ids
    # with and without context are different sets for the grader. Rows before the flag existed carry context.
    ctx_of = {r["id"]: bool(r.get("card_context", True)) for r in rows if r["kind"] == "arm"}
    grades: dict[tuple[str, tuple[str, ...], bool], bool] = {}
    types: dict[str, str] = {}
    usd: dict[str, float] = {}
    for r in rows:
        if r["kind"] == "find":
            finds[r["channel"]][r["qid"]] = r
            types[r["qid"]] = r["type"]
        elif r["kind"] == "grade" and r.get("code") == "ok":
            grades[(r["qid"], tuple(r["cards"]), bool(r.get("ctx", True)))] = bool(r["sufficient"])
        elif r["kind"] == "phase_spend":
            usd[r["channel"]] = float(r["usd"])
    overhead = lane_overhead(finds)
    qids = sorted(types)
    found = []
    for a in arms:
        own = finds[a["id"]]
        x_id = "X" + str(a["budget"])
        expanded = finds.get(x_id, {})
        for timeout in (TIMEOUTS if a["k"] else (math.inf,)):
            suff: dict[str, bool | None] = {}
            times: list[float] = []
            tokens: list[int] = []
            applied = recorded = 0
            for qid in qids:
                row = own.get(qid)
                if row is None:
                    suff[qid] = None
                    continue
                chosen, source = row, a["id"]
                if a["k"]:
                    t_judge = row.get("t_judge_s")
                    direct = row.get("path") == "direct"
                    t_eff = math.inf if t_judge is None else t_judge + ((overhead or 0.0) if direct else 0.0)
                    ok = row.get("judge_source") in APPLIED and t_eff <= timeout
                    applied += ok
                    chosen, source = (row, a["id"]) if ok or qid not in expanded else (expanded[qid], x_id)
                    if row.get("judge_source") == "recorded":
                        recorded += 1  # no live latency
                    else:
                        times.append(row["t_find_s"] - (row.get("t_wait_s") or 0.0) + min(t_eff, timeout))
                else:
                    times.append(row["t_find_s"])
                tokens.append(chosen["card_tokens"])
                suff[qid] = grades.get((qid, tuple(chosen["cards"]), ctx_of.get(source, True)))
            graded = [v for v in suff.values() if v is not None]
            by_type: dict[str, int] = defaultdict(int)
            for qid, ok_ in suff.items():
                by_type[types[qid]] += bool(ok_)
            cost_arm = a.get("judge_of") or a["id"]
            found.append({"id": a["id"], "budget": a["budget"], "k": a["k"], "path": a.get("path"),
                          "knob": a.get("knob"), "knob_rule": a.get("knob_rule"), "timeout_s": timeout,
                          "sufficient": sum(graded), "graded": len(graded), "missing_share": 1 - len(graded) / len(qids),
                          "sufficient_by_type": dict(by_type), "find_p95_s": p95(times),
                          "latency_basis": ("direct wall + lane overhead (approximate)" if a.get("path") == "direct"
                                            else "lane wait" if a["k"] else "find"),
                          "recorded_rows_excluded": recorded,
                          "judged_path_completion": applied / len(own) if a["k"] and own else None,
                          "judge_usd_per_query": usd.get(cost_arm, 0.0) / len(qids) if a["k"] else 0.0,
                          "card_tokens_mean": sum(tokens) / len(tokens) if tokens else None, "_suff": suff})
    return found, types, overhead


def lever_of(arm_id: str) -> str:
    return next(p for p in ("V1off", "V0", "V1", "V2", "V3", "E0", "E3", "E4") if arm_id.startswith(p))


def paired(o: dict[str, Any], base: dict[str, Any], types: dict[str, str]) -> dict[str, Any]:
    """o against base on the questions graded ok in both: gains, losses, exact McNemar p, net per type."""
    both = [q for q in base["_suff"] if base["_suff"][q] is not None and o["_suff"].get(q) is not None]
    gains = sum(bool(o["_suff"][q]) and not base["_suff"][q] for q in both)
    losses = sum(bool(base["_suff"][q]) and not o["_suff"][q] for q in both)
    net = {t: sum(bool(o["_suff"][q]) - bool(base["_suff"][q]) for q in both if types[q] == t)
           for t in sorted(set(types.values()))}
    return {"pairs": len(both), "gains": gains, "losses": losses, "p": mcnemar_p(gains, losses), "net_by_type": net}


E_PAIRS = (("E0", "V0", True), ("E3k10", "V1offk10", True), ("E4k10b4000", "V1offk10", False))  # (arm, base, gates)
E_NET_LOSS_MAX = 1  # "no type loses a net 2 or more"


def thinking_rows(rows: list[dict[str, Any]]) -> int:
    """Model calls (grades and direct judge calls) that reported thinking > 0: in mode e the knob is hardcoded with no
    probe, so any one of them makes the run invalid."""
    return sum((((r.get("usage") or {}).get("thinking")) or 0) > 0 for r in rows
               if r["kind"] == "grade" or (r["kind"] == "find" and not r.get("replayed")))


E_READING = ("non-inferiority at low power: 'preferred' means no significant loss on 90 paired questions, not "
             "equivalence; read gains, losses, pairs and the type nets")


def e_decide(found: list[dict[str, Any]], types: dict[str, str], stopped_at_cap: bool,
             thinking: int = 0) -> dict[str, Any]:
    """Arm E (RESULT.md): an arm without context is preferred over its with-context base unless it is significantly
    worse (losses > gains, exact McNemar p < 0.05) or a type loses a net 2 or more; judged arms as returned (T 8.0).
    No decision at the cap, above MISSING_MAX missing, or when any call thought (the knob did not hold)."""
    at = {o["id"]: o for o in found if o["timeout_s"] in (math.inf, 8.0)}
    report: dict[str, Any] = {}
    for arm_id, base_id, gates in E_PAIRS:
        if arm_id not in at or base_id not in at:
            continue
        o, base = at[arm_id], at[base_id]
        c = paired(o, base, types)
        valid = (not stopped_at_cap and thinking == 0
                 and max(o["missing_share"], base["missing_share"]) <= MISSING_MAX)
        worse = c["losses"] > c["gains"] and c["p"] < 0.05
        preferred = valid and not worse and min(c["net_by_type"].values(), default=0) >= -E_NET_LOSS_MAX
        report[arm_id] = {"base": base_id, "gates": gates, "sufficient": o["sufficient"],
                          "base_sufficient": base["sufficient"], "graded": o["graded"],
                          "base_graded": base["graded"], **c, "thinking_rows": thinking, "reading": E_READING,
                          "verdict": ("no_decision" if not valid else "preferred" if preferred else "not_preferred")}
    return report


def decide(found: list[dict[str, Any]], types: dict[str, str], stopped_at_cap: bool) -> dict[str, Any]:
    base = next(o for o in found if o["id"] == "V0")
    for o in found:
        o["vs_v0"] = paired(o, base, types)
        gains, losses, net = o["vs_v0"]["gains"], o["vs_v0"]["losses"], o["vs_v0"]["net_by_type"]
        o["candidate"] = o["missing_share"] <= MISSING_MAX
        o["gains"] = (o["id"] != "V0" and o["candidate"] and gains > losses and o["vs_v0"]["p"] < 0.05
                      and min(net.values(), default=0) >= -NET_LOSS_MAX)
        extra = gains - losses
        dt = (o["find_p95_s"] or 0.0) - (base["find_p95_s"] or 0.0)
        o["extra_sufficient_per_p95_second"] = extra / dt if dt > 0 else None
        o["extra_sufficient_per_usd_1000_queries"] = (extra / (o["judge_usd_per_query"] * 1000)
                                                      if o["judge_usd_per_query"] > 0 else None)
    if stopped_at_cap or base["missing_share"] > MISSING_MAX:
        why = "stopped_at_cap" if stopped_at_cap else f"V0 missing {base['missing_share']:.0%} of its grades"
        return {"v0": base, "pick": None, "lever": None, "best_over_limit": None, "outcome": "no_decision",
                "why": why}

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


def calls_report(rows: list[dict[str, Any]], channel: str) -> dict[str, Any]:
    """A judged arm's slice sizes, judge sources and, for direct calls, thinking and output tokens."""
    judged = [r for r in rows if r["kind"] == "find" and r["channel"] == channel]
    live = [r for r in judged if not r.get("replayed")]
    usage = [r["usage"] for r in live if r.get("usage")]
    out = [u.get("output") or 0 for u in usage]
    return {"rows": len(judged), "slice_cards": dict(sorted(Counter(r.get("slice_cards") for r in judged).items(),
                                                            key=lambda kv: (kv[0] is None, kv[0] or 0))),
            "judge_source": dict(Counter(str(r.get("judge_source")) for r in judged)),
            "codes": dict(Counter(str(r.get("code")) for r in live if "code" in r)),
            "thinking_reported": sum("thinking" in u for u in usage),
            "with_thinking": sum((u.get("thinking") or 0) > 0 for u in usage),
            "output_over_512": sum(o > 512 for o in out), "output_median": statistics.median(out) if out else None,
            "wall_p95_s": p95([r["wall_s"] for r in live if r.get("wall_s") is not None])}


def grades_report(rows: list[dict[str, Any]]) -> dict[str, Any]:
    grades = [r for r in rows if r["kind"] == "grade"]
    return {"attempts": len(grades), "codes": dict(Counter(str(r.get("code")) for r in grades)),
            "retries": sum(r.get("attempt") == 2 for r in grades)}


def analyze(directory: Path) -> dict[str, Any]:
    rows = load(directory)
    end = next((r for r in rows if r["kind"] == "end"), {})
    found, types, overhead = outcomes(rows)
    decision = decide(found, types, bool(end.get("stopped_at_cap")) or not end)
    judged = sorted({r["id"] for r in rows if r["kind"] == "arm" and r.get("k")})
    return {"start": next(r for r in rows if r["kind"] == "start"), "end": end,
            "prefixes": next((r for r in rows if r["kind"] == "prefixes"), None),
            "knobs": [r for r in rows if r["kind"] == "knob"],
            "grader": next((r for r in rows if r["kind"] == "grader"), None),
            "lane_overhead_s": overhead, "calls": {c: calls_report(rows, c) for c in judged},
            "grades": grades_report(rows),
            "memory": memory(directory), "errors": sum(r["kind"] == "find_error" for r in rows),
            "spend_by_phase": [r for r in rows if r["kind"] == "phase_spend"],
            "decision": {k: public(v) for k, v in decision.items()},
            "mode": "e" if any(r["kind"] == "arm" and r["id"].startswith("E") for r in rows) else "levers",
            "thinking_rows": thinking_rows(rows),
            "arm_e": e_decide(found, types, bool(end.get("stopped_at_cap")) or not end, thinking_rows(rows)),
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
                  "t_wait_s": 6.0, "judge_source": "recorded" if i == 29 else "live", "path": "lane",
                  "slice_cards": 10},
                 {**base, "channel": "V1offk10", "cards": [f"o{i}"], "t_find_s": 1.6, "t_judge_s": 1.0,
                  "t_wait_s": 1.0, "judge_source": "live", "path": "direct", "usage": {"output": 80, "thinking": 0},
                  "code": "ok", "slice_cards": 10},
                 {**base, "channel": "V3k10b4000", "cards": [f"k{i}"], "t_find_s": 0.7, "t_judge_s": 1.0,
                  "t_wait_s": 0.0, "judge_source": "live", "path": "direct", "replayed": True}]
        if i < 5:
            rows.append({**base, "channel": "CALk10", "cards": ["c"], "t_find_s": 6.0, "t_judge_s": 5.6,
                         "code": "ok", "judge_source": "live", "path": "direct"})
        sets = [(f"a{i}", i < 3), (f"b{i}", i < 12), (f"x{i}", i < 3), (f"y{i}", i < 12), (f"j{i}", i < 10),
                (f"o{i}", i < 13), (f"k{i}", i < 15)]
        rows += [{"kind": "grade", "code": "ok", "qid": qid, "cards": [c], "sufficient": s} for c, s in sets
                 if not (c.startswith("b") and i >= 26)]  # V2's last 4 grades failed: missing, not insufficient
        rows += [{"kind": "grade", "code": "sdk_error", "qid": qid, "cards": [f"b{i}"]}] if i >= 26 else []
    rows += [{"kind": "phase_spend", "channel": "V1k10", "usd": "0.03"},
             {"kind": "phase_spend", "channel": "V1offk10", "usd": "0.015"}, {"kind": "end", "stopped_at_cap": False}]
    found, types, overhead = outcomes(rows)
    assert overhead is not None and abs(overhead - 0.4) < 1e-9  # 6.0 lane - 5.6 direct
    d = decide(found, types, False)
    v3 = next(o for o in found if o["id"] == "V3k10b4000" and o["timeout_s"] == 2.0)
    assert abs(v3["find_p95_s"] - 2.1) < 1e-9 and v3["sufficient"] == 15  # 0.7 - 0 + 1.0 + 0.4 overhead
    v1 = next(o for o in found if o["id"] == "V1k10" and o["timeout_s"] == 2.2)
    assert v1["sufficient"] == 3 and v1["recorded_rows_excluded"] == 1  # the slow judge missed 2.2 s
    v2 = next(o for o in found if o["id"] == "V2b4000")
    assert v2["graded"] == 26 and v2["missing_share"] > MISSING_MAX and not v2["candidate"]
    assert v2["vs_v0"]["pairs"] == 26
    assert d["pick"]["id"] == "V3k10b4000" and d["lever"] == "V3", d["pick"]
    assert decide(found, types, True)["outcome"] == "no_decision"
    assert lever_of("V1offk20") == "V1off" and lever_of("V1k20") == "V1"
    assert calls_report(rows, "V1offk10")["thinking_reported"] == 30
    e_rows: list[dict[str, Any]] = [{"kind": "start"}, {"kind": "arm", "id": "V0", "budget": 2000, "k": None},
                                    {"kind": "arm", "id": "E0", "budget": 2000, "k": None, "card_context": False},
                                    {"kind": "arm", "id": "V1offk10", "budget": 2000, "k": 10, "path": "direct"},
                                    {"kind": "arm", "id": "E3k10", "budget": 2000, "k": 10, "path": "direct",
                                     "card_context": False}]
    for i in range(30):
        qid, t = f"q{i:02}", ("exact", "thematic", "fact-check")[i % 3]
        base = {"kind": "find", "qid": qid, "type": t, "card_tokens": 1900, "t_find_s": 0.5}
        judged = {"t_judge_s": 1.0, "t_wait_s": 1.0, "judge_source": "live", "path": "direct"}
        # E0 returns the SAME card ids as V0: only the context flag tells the two graded sets apart
        e_rows += [{**base, "channel": "V0", "cards": [f"a{i}"]}, {**base, "channel": "E0", "cards": [f"a{i}"]},
                   {**base, **judged, "channel": "V1offk10", "cards": [f"o{i}"]},
                   {**base, **judged, "channel": "E3k10", "cards": [f"f{i}"]}]
        e_rows += [{"kind": "grade", "code": "ok", "qid": qid, "cards": [c], "ctx": ctx, "sufficient": s}
                   for c, ctx, s in ((f"a{i}", True, i < 10), (f"a{i}", False, i < 12), (f"o{i}", True, i < 15),
                                     (f"f{i}", False, i < 15 and i not in (0, 3)))]  # E3 loses 2 exact questions
    e_found, e_types, _ = outcomes(e_rows)
    e = e_decide(e_found, e_types, False)
    assert e["E0"]["verdict"] == "preferred" and e["E0"]["gains"] == 2 and e["E0"]["pairs"] == 30, e["E0"]
    assert e["E3k10"]["verdict"] == "not_preferred" and e["E3k10"]["net_by_type"]["exact"] == -2, e["E3k10"]
    assert e_decide(e_found, e_types, True)["E0"]["verdict"] == "no_decision"
    assert e_decide(e_found, e_types, False, thinking=1)["E0"]["verdict"] == "no_decision"
    assert thinking_rows([{"kind": "grade", "usage": {"thinking": 7}}, {"kind": "grade", "usage": {"thinking": 0}},
                          {"kind": "find", "usage": {"thinking": 3}, "replayed": True}]) == 1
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
    if found["mode"] == "e":  # the levers rule does not apply to this run; summary.json still holds its fields
        print(f"arm E (pre-registered; {E_READING}); calls that thought: {found['thinking_rows']}")
        for arm_id, r in found["arm_e"].items():
            print(f"  {arm_id} vs {r['base']}: {r['verdict']} ({'gates' if r['gates'] else 'reported only'}); "
                  f"{r['sufficient']} vs {r['base_sufficient']} sufficient, pairs {r['pairs']}, gains {r['gains']}, "
                  f"losses {r['losses']}, p {r['p']:.3g}, nets {r['net_by_type']}")
    else:
        print(f"mcp-judge: outcome={d['outcome']} lever={d['lever']} pick={d['pick']} why={d.get('why')}")
        print(f"V0={d['v0']} best_over_limit={d['best_over_limit']}")
    print(f"prefixes={found['prefixes']} knobs={found['knobs']} grader={found['grader']} "
          f"lane_overhead_s={found['lane_overhead_s']}")
    print(f"calls={found['calls']} grades={found['grades']}")
    print(f"memory={found['memory']} end={found['end']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
