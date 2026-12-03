"""Spike learner-rules: the pre-registered simulation (README.md). Writes results/summary.json and prints a summary.

Usage: python3 -I spikes/learner-rules/run.py [runs]   (default 1000 runs per configuration, seeds 0..runs-1)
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

from rules import decisions, flags, gap_window, mastery_window, wilson_lower  # noqa: E402
from sim import Params, describe, simulate  # noqa: E402

STREAKS = (2, 3, 4, 5)
N_MASTERY = 30  # ADR-0041
N_FLAGS = 20  # ADR-0041
LB = 0.80  # ADR-0041
WEEKS = 26
BASE = Params()
CONFIGS: list[tuple[str, Params]] = [
    ("baseline", BASE),
    ("slip=0.03", dataclasses.replace(BASE, slip=0.03)),
    ("slip=0.05", dataclasses.replace(BASE, slip=0.05)),
    ("slip=0.15", dataclasses.replace(BASE, slip=0.15)),
    ("guess=0", dataclasses.replace(BASE, guess=0.0)),
    ("forget=0", dataclasses.replace(BASE, forget=0.0)),
    ("forget=0.03", dataclasses.replace(BASE, forget=0.03)),
    ("teaches=5", dataclasses.replace(BASE, teaches=5)),
    ("teaches=10", dataclasses.replace(BASE, teaches=10)),
    ("items=3", dataclasses.replace(BASE, items_per_concept=3)),
    ("5 days/week", dataclasses.replace(BASE, sessions_per_week=5)),
    ("prior=0.1", dataclasses.replace(BASE, p_prior=0.1)),
    ("prior=0.6", dataclasses.replace(BASE, p_prior=0.6)),
]


def q(xs: list[float], p: float) -> float:
    s = sorted(xs)
    return s[min(len(s) - 1, max(0, round(p * (len(s) - 1))))]


def one_run(p: Params, seed: int) -> dict[str, Any]:
    events, truth = simulate(p, seed)
    ds = {k: decisions(events, k) for k in STREAKS}
    fs = flags(events)
    weeks: list[dict[str, Any]] = []
    for w in range(1, WEEKS + 1):
        end = 7 * w
        mw = {k: mastery_window(ds[k], end) for k in STREAKS}
        passing = [k for k in STREAKS if mw[k].n >= N_MASTERY and wilson_lower(mw[k].hits, mw[k].n) >= LB]
        d3 = [d for d in ds[3] if d.day < end and d.nxt is not None and d.nxt.day < end]
        gv = gap_window(fs, end)
        inc = [v for v in gv if not v.excluded]
        weeks.append({
            "n": {k: mw[k].n for k in STREAKS}, "hits": {k: mw[k].hits for k in STREAKS},
            "censored3": mw[3].censored, "reserved3": mw[3].reserved_n, "first3": mw[3].first_n,
            "first_hits3": mw[3].first_hits, "known3": sum(1 for d in d3 if truth[d.seq]),
            "passing": passing, "selected": passing[0] if passing else None,
            "flags": len(gv), "included": len(inc), "short": sum(v.short for v in inc),
            "review_between": sum(v.review_between for v in inc), "fa": sum(v.false_alarm for v in inc),
            "true_fa": sum(1 for v in inc if truth[v.flag.seq]),
            "attempts_flags": sum(1 for v in gv if v.flag.why == "attempts"),
        })
    rechecks = [e for e in events if e["served_as"] == "recheck"]
    study_days = len({e["day"] for e in events})
    per_day: dict[int, int] = {}
    for e in rechecks:
        per_day[e["day"]] = per_day.get(e["day"], 0) + 1
    return {
        "weeks": weeks,
        "recheck_per_day": len(rechecks) / max(1, study_days),
        "cap_full_share": sum(1 for v in per_day.values() if v >= BASE.recheck_cap) / max(1, study_days),
    }


def summarise(name: str, p: Params, runs: list[dict[str, Any]]) -> dict[str, Any]:
    def col(w: int, f: Any) -> list[float]:
        return [f(r["weeks"][w - 1]) for r in runs]

    per_week: list[dict[str, Any]] = []
    for w in range(1, WEEKS + 1):
        n3 = col(w, lambda x: x["n"][3])
        inc = col(w, lambda x: x["included"])
        per_week.append({
            "week": w,
            "n3_median": statistics.median(n3), "n3_p10": q(n3, 0.1), "n3_p90": q(n3, 0.9),
            "included_flags_median": statistics.median(inc),
            "p_pass": {k: sum(1 for r in runs if k in r["weeks"][w - 1]["passing"]) / len(runs) for k in STREAKS},
            "p_none_pass": sum(1 for r in runs if not r["weeks"][w - 1]["passing"]) / len(runs),
            "p_n30_any": sum(1 for r in runs if max(r["weeks"][w - 1]["n"].values()) >= N_MASTERY) / len(runs),
            "p_flags20": sum(1 for r in runs if r["weeks"][w - 1]["included"] >= N_FLAGS) / len(runs),
            "p_gap_move": sum(
                1 for r in runs
                if r["weeks"][w - 1]["included"] >= N_FLAGS
                and r["weeks"][w - 1]["fa"] > r["weeks"][w - 1]["included"] / 2
            ) / len(runs),
            "selected": {str(k): sum(1 for r in runs if r["weeks"][w - 1]["selected"] == k) / len(runs)
                         for k in (*STREAKS, None)},
        })

    def first_week(key: str, bound: float) -> int | None:
        return next((int(x["week"]) for x in per_week if float(x[key]) >= bound), None)

    def pooled(w: int) -> dict[str, Any]:
        tot = {k: sum(r["weeks"][w - 1][k] for r in runs) for k in (
            "censored3", "reserved3", "first3", "first_hits3", "known3", "flags", "included", "short",
            "review_between", "fa", "true_fa", "attempts_flags")}
        n3 = sum(r["weeks"][w - 1]["n"][3] for r in runs)
        h3 = sum(r["weeks"][w - 1]["hits"][3] for r in runs)
        prec = {k: sum(r["weeks"][w - 1]["hits"][k] for r in runs) / max(1, sum(r["weeks"][w - 1]["n"][k] for r in runs))
                for k in STREAKS}
        inc = max(1, tot["included"])
        return {
            "precision": prec, "known_share3": tot["known3"] / max(1, n3), "n3": n3, "hits3": h3,
            "censored_share3": tot["censored3"] / max(1, tot["censored3"] + n3),
            "first_exposure_share3": tot["first3"] / max(1, n3),
            "first_exposure_precision3": tot["first_hits3"] / tot["first3"] if tot["first3"] else None,
            "flags": tot["flags"], "excluded_share": 1 - tot["included"] / max(1, tot["flags"]),
            "fa_rate": tot["fa"] / inc, "true_fa_rate": tot["true_fa"] / inc,
            "review_between_share": tot["review_between"] / inc, "short_share": tot["short"] / inc,
            "attempts_flag_share": tot["attempts_flags"] / max(1, tot["flags"]),
        }

    return {
        "config": name, "params": describe(p), "runs": len(runs),
        "recheck_per_study_day": statistics.mean(r["recheck_per_day"] for r in runs),
        "recheck_cap_full_share": statistics.mean(r["cap_full_share"] for r in runs),
        "first_week_n3_median_30": first_week("n3_median", N_MASTERY),
        "first_week_flags_median_20": first_week("included_flags_median", N_FLAGS),
        "week4": per_week[3], "week8": per_week[7], "week26": per_week[25],
        "pooled_week4": pooled(4), "pooled_week26": pooled(26),
        "per_week": per_week,
    }


def main() -> None:
    n_runs = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    out = []
    for name, p in CONFIGS:
        s = summarise(name, p, [one_run(p, seed) for seed in range(n_runs)])
        out.append(s)
        w4, w26, pw = s["week4"], s["week26"], s["pooled_week26"]
        print(
            f"{name:12} wk4 n3 med {w4['n3_median']:5.1f} flags med {w4['included_flags_median']:4.1f} "
            f"none-pass {w4['p_none_pass']:.2f} | n3>=30 wk {s['first_week_n3_median_30']} "
            f"flags>=20 wk {s['first_week_flags_median_20']} | wk26 pass {w26['p_pass']} none {w26['p_none_pass']:.2f} "
            f"| prec3 {pw['precision'][3]:.3f} known {pw['known_share3']:.3f} cens {pw['censored_share3']:.2f} "
            f"first {pw['first_exposure_share3']:.2f} | fa {pw['fa_rate']:.3f} true {pw['true_fa_rate']:.3f} "
            f"rev {pw['review_between_share']:.2f}",
            flush=True,
        )
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "summary.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
