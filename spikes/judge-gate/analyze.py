"""Spike judge-gate: the offline analysis of one run (stdlib only, no model call).

    python3 spikes/judge-gate/analyze.py <results dir>       # reads rows.jsonl, mem.tsv, memory.peak
    python3 spikes/judge-gate/analyze.py --self-test

Variants per channel are combined from the driver's phases (driver.py): margin m and timeout T give, per question,
the score-order response when the gate fires (top-two gap >= m), else the judged response when its judge output
was applied within T, else the expanded unjudged response. never_judge is m = inf, always_judge m = 0.
Decision rule (ADR-0039 B10, docs/progress.yaml V.spike.judge-gate): the cheapest variant (fewest judge calls)
that is not significantly worse than the best (exact two-sided McNemar on sufficiency over all questions,
p >= 0.05), is not worse than the best by more than a net 2 of 30 on any type, and has find p95 < 2.5 s. The
reference (earlier order) is compared with judge-after-selection at the best margin without a timeout; it is not
a candidate. Writes summary.json next to rows.jsonl and prints it.
"""

from __future__ import annotations

import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

TIMEOUTS = (1.5, 2.0, 2.2, 2.5, 3.0, 4.0, 8.0)
P95_LIMIT_S = 2.5
NET_LOSS_MAX = 2
APPLIED = ("live", "recorded")


def mcnemar_p(gains: int, losses: int) -> float:
    """Exact two-sided McNemar: binomial(n = gains + losses, 0.5)."""
    n = gains + losses
    if n == 0:
        return 1.0
    k = min(gains, losses)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2**n
    return min(1.0, 2 * tail)


def p95(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1)]


def load(directory: Path) -> list[dict[str, Any]]:
    rows = []
    for line in (directory / "rows.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def choose(score: dict[str, Any], judged: dict[str, Any] | None, expanded: dict[str, Any] | None,
           margin: float, timeout: float) -> tuple[dict[str, Any], str]:
    """margin inf: never_judge (the gate always fires); 0: always_judge (it never fires); else find's rule
    `separated`: a single candidate (gap inf) or a top-two gap >= margin fires it."""
    gap = score.get("gap")
    fires = margin == math.inf or (margin > 0 and gap is not None and gap >= margin)
    if judged is None or expanded is None or fires:
        return score, "gate"
    applied = judged.get("judge_source") in APPLIED and (judged.get("t_judge_s") or math.inf) <= timeout
    return (judged, "judged") if applied else (expanded, "degraded")


def channel_report(rows: list[dict[str, Any]], channel: str) -> dict[str, Any]:
    finds: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    types: dict[str, str] = {}
    grades: dict[tuple[str, tuple[str, ...]], bool] = {}
    margins: list[float] = []
    for r in rows:
        if r.get("channel") != channel:
            continue
        if r["kind"] == "find":
            finds[r["phase"]][r["qid"]] = r
            types[r["qid"]] = r["type"]
        elif r["kind"] == "grade" and r.get("code") == "ok":
            grades[(r["qid"], tuple(r["cards"]))] = bool(r["sufficient"])
        elif r["kind"] == "best_margin":
            margins = [float(m) for m in r["candidates"]]
    qids = sorted(finds["score"])
    candidates = sorted({0.0, *margins, math.inf})

    def outcome(margin: float, timeout: float) -> dict[str, Any]:
        suff: dict[str, bool] = {}
        times: list[float] = []
        fired = judged_n = applied_n = live_n = 0
        for qid in qids:
            score = finds["score"][qid]
            judged, expanded = finds["judged"].get(qid), finds["expand"].get(qid)
            chosen, how = choose(score, judged, expanded, margin, timeout)
            key = (qid, tuple(chosen["cards"]))
            suff[qid] = grades.get(key, False)
            if how == "gate":
                fired += 1
                times.append(score["t_find_s"])
                continue
            assert judged is not None
            judged_n += 1
            t_judge = judged.get("t_judge_s") or 0.0
            times.append(judged["t_find_s"] - t_judge + min(t_judge, timeout))
            if judged.get("judge_source") == "live":
                live_n += 1
                applied_n += how == "judged"
        by_type: dict[str, int] = defaultdict(int)
        for qid, ok in suff.items():
            by_type[types[qid]] += ok
        return {"margin": margin, "timeout_s": timeout, "sufficient": sum(suff.values()),
                "sufficient_by_type": dict(by_type), "gate_fire_rate": fired / len(qids) if qids else None,
                "judge_calls": judged_n, "judged_path_completion": applied_n / live_n if live_n else None,
                "find_p95_s": p95(times), "_suff": suff}

    variants = [outcome(m, t) for m in candidates for t in TIMEOUTS]
    best = max(variants, key=lambda v: v["sufficient"])

    def compare(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
        gains = sum(a["_suff"][q] and not b["_suff"][q] for q in qids)
        losses = sum(b["_suff"][q] and not a["_suff"][q] for q in qids)
        net_by_type = {t: sum((a["_suff"][q] - b["_suff"][q]) for q in qids if types[q] == t)
                       for t in sorted(set(types.values()))}
        return {"gains": gains, "losses": losses, "p": mcnemar_p(gains, losses), "net_by_type": net_by_type}

    eligible = []
    for v in variants:
        c = compare(v, best)
        v["vs_best"] = c
        ok = (c["p"] >= 0.05 or c["gains"] >= c["losses"]) and min(c["net_by_type"].values(), default=0) >= -NET_LOSS_MAX
        ok = ok and v["find_p95_s"] is not None and v["find_p95_s"] < P95_LIMIT_S
        if ok:
            eligible.append(v)
    pick = min(eligible, key=lambda v: (v["judge_calls"], -v["sufficient"], v["timeout_s"])) if eligible else None

    reference: dict[str, Any] | None = None
    if finds.get("reference"):
        ref_margin = next((float(r["margin"]) for r in rows if r.get("kind") == "best_margin"
                           and r.get("channel") == channel), 0.0)
        after = outcome(ref_margin, math.inf)
        ref_suff = {}
        for qid in qids:
            row = finds["reference"].get(qid)
            chosen = row if row is not None else finds["score"][qid]
            ref_suff[qid] = grades.get((qid, tuple(chosen["cards"])), False)
        c = compare(after, {"_suff": ref_suff})
        block = (c["p"] < 0.05 and c["losses"] > c["gains"]) or min(c["net_by_type"].values(), default=0) < -NET_LOSS_MAX
        reference = {"margin": ref_margin, "after_selection_sufficient": after["sufficient"],
                     "reference_sufficient": sum(ref_suff.values()), "after_vs_reference": c,
                     "block_for_owner": block}

    def public(v: dict[str, Any] | None) -> dict[str, Any] | None:
        return None if v is None else {k: val for k, val in v.items() if not k.startswith("_")}

    return {"questions": len(qids), "best": public(best), "pick": public(pick),
            "variants": [public(v) for v in variants], "reference": reference,
            "slice_sufficiency_mean": _mean([r.get("sufficiency") for r in finds.get("reference", {}).values()])}


def _mean(values: list[Any]) -> float | None:
    found = [float(v) for v in values if isinstance(v, (int, float))]
    return sum(found) / len(found) if found else None


def memory(directory: Path) -> dict[str, Any]:
    units = {"B": 1, "KiB": 2**10, "MiB": 2**20, "GiB": 2**30, "kB": 1e3, "MB": 1e6, "GB": 1e9}
    peak = 0.0
    tsv = directory / "mem.tsv"
    if tsv.exists():
        for line in tsv.read_text(encoding="utf-8").splitlines():
            used = line.split("\t")[-1].split("/")[0].strip()
            for unit in sorted(units, key=len, reverse=True):
                if used.endswith(unit):
                    with_unit = used[: -len(unit)].strip()
                    try:
                        peak = max(peak, float(with_unit) * units[unit])
                    except ValueError:
                        pass
                    break
    cgroup = directory / "memory.peak"
    cgroup_peak = int(cgroup.read_text().strip()) if cgroup.exists() and cgroup.read_text().strip().isdigit() else None
    return {"docker_stats_peak_mib": round(peak / 2**20, 1) if peak else None,
            "cgroup_memory_peak_mib": round(cgroup_peak / 2**20, 1) if cgroup_peak else None}


def analyze(directory: Path) -> dict[str, Any]:
    rows = load(directory)
    start = next((r for r in rows if r["kind"] == "start"), {})
    end = next((r for r in rows if r["kind"] == "end"), {})
    channels = start.get("channels", ["mcp", "tutor"])
    return {"start": start, "end": end, "memory": memory(directory),
            "spend_by_phase": [r for r in rows if r["kind"] == "phase_spend"],
            "errors": sum(r["kind"] == "find_error" for r in rows),
            "channels": {c: channel_report(rows, c) for c in channels}}


def self_test() -> None:
    assert mcnemar_p(0, 0) == 1.0
    assert abs(mcnemar_p(8, 0) - 0.0078125) < 1e-12  # retrieval-ablation's prefixes decision, p = 0.0078
    assert abs(mcnemar_p(0, 3) - 0.25) < 1e-12
    assert p95([float(i) for i in range(1, 101)]) == 95.0
    score = {"gap": 0.2, "cards": ["a"], "t_find_s": 0.1}
    judged = {"judge_source": "live", "t_judge_s": 2.0, "cards": ["b"], "t_find_s": 2.3}
    expanded = {"cards": ["c"], "t_find_s": 0.2}
    assert choose(score, judged, expanded, 0.1, 2.2)[1] == "gate"
    assert choose(score, judged, expanded, 0.3, 2.2)[1] == "judged"
    assert choose(score, judged, expanded, 0.3, 1.5)[1] == "degraded"
    assert choose(score, judged, expanded, math.inf, 2.2)[1] == "gate"  # never_judge
    assert choose({**score, "gap": math.inf}, judged, expanded, 0.0, 2.2)[1] == "judged"  # always_judge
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
    for channel, report in found["channels"].items():
        print(f"[{channel}] best={report['best']} pick={report['pick']} reference={report['reference']}")
    print(f"memory={found['memory']} end={found['end']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
