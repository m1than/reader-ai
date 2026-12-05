"""Spike learner-rules part 1b: the pre-registered H-cap simulation (README.md, "Part 1b"). ADR-0043 Decision 3's
serving model, with `served_as` and `session_kind` read from the events (rules.derive); the baseline (cap 5, no
reserved slot) and ADR-0043 Decision 4's five configurations; the measures of Decision 4 and its recommendation rule.
Writes results/summary-1b.json and prints a summary.

Usage: python3 -I spikes/learner-rules/run1b.py [runs]   (default 1000 runs per configuration, seeds 0..runs-1)
"""

from __future__ import annotations

import dataclasses
import json
import statistics
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from rules import decisions, derive, mastery_window, probe_window, probes  # noqa: E402
from sim import Params, describe, simulate  # noqa: E402

N_DECISIONS = 30  # ADR-0043 Decision 4 (ADR-0041's n)
MAX_MINUTES = 10.0  # ADR-0043 Decision 4 (chosen there)
MINUTES_PER_ITEM = 1.0  # ADR-0041: 1 minute an item
PROBE_SHARE = 0.90  # ADR-0043 revisit_when (3)
BASE = Params(serving="adr0043")
# (cap, reserved mastered slots): the baseline first, then ADR-0043 Decision 4's five in the rule's order.
GRID = [(5, 0), (5, 1), (5, 2), (8, 0), (8, 1), (8, 2)]
CONFIGS = [(f"cap{c}/slots{r}", dataclasses.replace(BASE, recheck_cap=c, reserved_mastered=r)) for c, r in GRID]


def q(xs: list[float], p: float) -> float:
    """Nearest-rank quantile (as part 1's run.py)."""
    s = sorted(xs)
    return s[min(len(s) - 1, max(0, round(p * (len(s) - 1))))]


def one_run(p: Params, seed: int) -> dict[str, Any]:
    raw, _, last = simulate(p, seed)
    evs = derive(raw)  # raises rules.Refused: a void run
    mw = mastery_window(decisions(evs, 3), last + 1)
    days = sorted({int(e["day"]) for e in evs if e["kind"] == "session_start"})
    rc = {d: 0 for d in days}
    rv = {d: 0 for d in days}
    sessions = {d: 0 for d in days}
    for e in evs:
        if e["kind"] == "serve" and e["served_as"] == "recheck":
            rc[int(e["day"])] += 1
        elif e["kind"] == "serve" and e["served_as"] == "review":
            rv[int(e["day"])] += 1
        elif e["kind"] == "session_start":
            sessions[int(e["day"])] += 1
    pw = probe_window(probes(evs), last + 1)
    probed = [pr for pr, st in pw if st == "probed"]
    return {
        "last_day": last, "n3": mw.n, "censored3": mw.censored,
        "minutes": [rc[d] * MINUTES_PER_ITEM for d in days],
        "review_items": [rv[d] for d in days], "two_sessions": sum(1 for d in days if sessions[d] > 1),
        "flags": len(pw), "probed": len(probed),
        "review_first": sum(1 for _, st in pw if st == "review_first"),
        "no_recheck": sum(1 for _, st in pw if st == "no_recheck"),
        "probe_days": [pr.probe.day - pr.day for pr in probed if pr.probe is not None],
        "probe_correct": sum(1 for pr in probed if pr.probe is not None and pr.probe.correct),
    }


def summarise(name: str, p: Params, runs: list[dict[str, Any]]) -> dict[str, Any]:
    n3 = [float(r["n3"]) for r in runs]
    per_run_min = [statistics.mean(r["minutes"]) for r in runs]
    days = [m for r in runs for m in r["minutes"]]
    flags = sum(r["flags"] for r in runs)
    probed = sum(r["probed"] for r in runs)
    rfirst = sum(r["review_first"] for r in runs)
    pdays = [float(d) for r in runs for d in r["probe_days"]]
    unc = sum(r["n3"] for r in runs)
    return {
        "config": name, "params": describe(p), "runs": len(runs), "course_last_day": runs[0]["last_day"],
        "n3_median": statistics.median(n3), "n3_p10": q(n3, 0.1), "n3_p90": q(n3, 0.9),
        "censored_share3": sum(r["censored3"] for r in runs) / max(1, sum(r["censored3"] for r in runs) + unc),
        "minutes_median": statistics.median(per_run_min), "minutes_p90_of_runs": q(per_run_min, 0.9),
        "minutes_day_p50": q(days, 0.5), "minutes_day_p90": q(days, 0.9), "minutes_day_max": max(days),
        "days_over_max_share": sum(1 for m in days if m > MAX_MINUTES) / len(days),
        "review_items_per_day": statistics.mean(x for r in runs for x in r["review_items"]),
        "two_session_day_share": sum(r["two_sessions"] for r in runs) / len(days),
        "flags_per_run_median": statistics.median(float(r["flags"]) for r in runs),
        "probe_before_review_share": probed / max(1, flags),
        "review_first_share": rfirst / max(1, flags),
        "no_recheck_share": 1 - (probed + rfirst) / max(1, flags),
        "probe_before_review_share_of_resolved": probed / max(1, probed + rfirst),
        "probe_days_median": statistics.median(pdays) if pdays else None,
        "probe_days_p90": q(pdays, 0.9) if pdays else None,
        "probe_days_mean": statistics.mean(pdays) if pdays else None,
        "probe_within_1_day_share": sum(1 for d in pdays if d <= 1) / len(pdays) if pdays else None,
        "probe_correct_share": sum(r["probe_correct"] for r in runs) / max(1, probed),
        "meets_bars": statistics.median(n3) >= N_DECISIONS and statistics.median(per_run_min) <= MAX_MINUTES,
    }


def main() -> None:
    n_runs = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    out = []
    for name, p in CONFIGS:
        s = summarise(name, p, [one_run(p, seed) for seed in range(n_runs)])
        out.append(s)
        print(
            f"{name:12} n3 med {s['n3_median']:5.1f} ({s['n3_p10']:.0f}-{s['n3_p90']:.0f}) cens "
            f"{s['censored_share3']:.2f} | min/day med {s['minutes_median']:.2f} p90 {s['minutes_p90_of_runs']:.2f} "
            f"day p90 {s['minutes_day_p90']:.0f} max {s['minutes_day_max']:.0f} >10 {s['days_over_max_share']:.3f} | "
            f"probe-before-review {s['probe_before_review_share']:.3f} (resolved "
            f"{s['probe_before_review_share_of_resolved']:.3f}) review-first {s['review_first_share']:.3f} | "
            f"flag->probe days med {s['probe_days_median']} p90 {s['probe_days_p90']} | meets {s['meets_bars']}",
            flush=True,
        )
    candidates = out[1:]  # ADR-0043 Decision 4's five, in (cap, slots) order
    pick = next((s["config"] for s in candidates if s["meets_bars"]), None)
    rule = {
        "recommendation": pick if pick is not None else "no change",
        "candidates_meeting_bars": [s["config"] for s in candidates if s["meets_bars"]],
        "baseline_meets_bars": out[0]["meets_bars"],
        "revisit_when_3_fires": out[0]["probe_before_review_share"] < PROBE_SHARE,
    }
    print(json.dumps(rule, indent=1))
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "summary-1b.json").write_text(
        json.dumps({"rule": rule, "configs": out}, indent=1) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
