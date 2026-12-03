"""Spike learner-rules: the pre-registered simulation (README.md). Computes the criteria D, M, G and S, writes
results/summary.json and prints a summary.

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
KNOWN_BAR = 0.90  # chosen (criterion M): a streak length is "right" if >= 90% of its decisions are made while known
AGREE = 0.5  # chosen (M, S): probability bound
CLASSIFIABLE = 0.5  # chosen (G): share of included flags the false-alarm measure can classify
ROBUST = 10  # chosen: of the 12 sensitivity configurations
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
    # Reported separately, not in the robustness count: the only case the ADR's false-alarm measure can classify.
    ("decline=0.5", dataclasses.replace(BASE, p_decline=0.5)),
    ("decline=1", dataclasses.replace(BASE, p_decline=1.0)),
]
SEPARATE = {"decline=0.5", "decline=1"}


def q(xs: list[float], p: float) -> float:
    s = sorted(xs)
    return s[min(len(s) - 1, max(0, round(p * (len(s) - 1))))]


def window(ds: dict[int, Any], fs: Any, truth: dict[int, bool], end: int) -> dict[str, Any]:
    mw = {k: mastery_window(ds[k], end) for k in STREAKS}
    passing = [k for k in STREAKS if mw[k].n >= N_MASTERY and wilson_lower(mw[k].hits, mw[k].n) >= LB]
    inw = {k: [d for d in ds[k] if d.day < end] for k in STREAKS}
    d3u = [d for d in inw[3] if d.nxt is not None and d.nxt.day < end]
    gv = gap_window(fs, end)
    inc = [v for v in gv if not v.excluded]
    cls = [v for v in inc if not v.short and not v.review_between]
    return {
        "n": {k: mw[k].n for k in STREAKS}, "hits": {k: mw[k].hits for k in STREAKS},
        "decisions": {k: len(inw[k]) for k in STREAKS},
        "known": {k: sum(1 for d in inw[k] if truth[d.seq]) for k in STREAKS},
        "censored3": mw[3].censored, "first3": mw[3].first_n,
        "from_gap3": sum(1 for d in d3u if d.src == "gap"), "from_gap_hits3": sum(1 for d in d3u if d.src == "gap"
                                                                                and d.nxt is not None and d.nxt.correct),
        "in_review3": sum(1 for d in inw[3] if d.served_as == "review"),
        "passing": passing, "selected": passing[0] if passing else None,
        "flags": len(gv), "included": len(inc), "short": sum(v.short for v in inc),
        "review_between": sum(v.review_between for v in inc), "fa": sum(v.false_alarm for v in inc),
        "classifiable": len(cls),
        "cls_true_fa": sum(1 for v in cls if truth[v.flag.seq]),
        "cls_true_fa_hit": sum(1 for v in cls if truth[v.flag.seq] and v.false_alarm),
        "cls_true_ok_hit": sum(1 for v in cls if not truth[v.flag.seq] and not v.false_alarm),
        "true_fa": sum(1 for v in inc if truth[v.flag.seq]),
        "attempts_flags": sum(1 for v in gv if v.flag.why == "attempts"),
    }


def one_run(p: Params, seed: int) -> dict[str, Any]:
    events, truth, last = simulate(p, seed)
    ds = {k: decisions(events, k) for k in STREAKS}
    fs = flags(events)
    rechecks = [e for e in events if e.get("served_as") == "recheck"]
    study_days = len({e["day"] for e in events if e["kind"] == "session_start"})
    per_day: dict[int, int] = {}
    for e in rechecks:
        per_day[e["day"]] = per_day.get(e["day"], 0) + 1
    return {
        "weeks": [window(ds, fs, truth, 7 * w) for w in range(1, WEEKS + 1)],
        "end": window(ds, fs, truth, last + 1), "last_day": last,
        "recheck_per_day": len(rechecks) / max(1, study_days),
        "cap_full_share": sum(1 for v in per_day.values() if v >= p.recheck_cap) / max(1, study_days),
    }


def pooled(ws: list[dict[str, Any]]) -> dict[str, Any]:
    def tot(key: str) -> int:
        return sum(int(w[key]) for w in ws)

    def totk(key: str, k: int) -> int:
        return sum(int(w[key][k]) for w in ws)

    n3 = totk("n", 3)
    inc, cls = max(1, tot("included")), tot("classifiable")
    fa_true = tot("cls_true_fa")
    return {
        "precision": {k: totk("hits", k) / max(1, totk("n", k)) for k in STREAKS},
        "known_share": {k: totk("known", k) / max(1, totk("decisions", k)) for k in STREAKS},
        "n3_total": n3, "censored_share3": tot("censored3") / max(1, tot("censored3") + n3),
        "first_exposure_share3": tot("first3") / max(1, n3),
        "from_gap_share3": tot("from_gap3") / max(1, n3),
        "from_gap_precision3": tot("from_gap_hits3") / tot("from_gap3") if tot("from_gap3") else None,
        "decided_in_review_share3": tot("in_review3") / max(1, totk("decisions", 3)),
        "flags": tot("flags"), "excluded_share": 1 - tot("included") / max(1, tot("flags")),
        "short_share": tot("short") / inc, "review_between_share": tot("review_between") / inc,
        "classifiable_share": cls / inc, "fa_rate": tot("fa") / inc, "true_fa_rate": tot("true_fa") / inc,
        "sensitivity": tot("cls_true_fa_hit") / fa_true if fa_true else None,
        "specificity": tot("cls_true_ok_hit") / (cls - fa_true) if cls - fa_true else None,
        "attempts_flag_share": tot("attempts_flags") / max(1, tot("flags")),
    }


def dist(ws: list[dict[str, Any]]) -> dict[str, Any]:
    n3 = [float(w["n"][3]) for w in ws]
    inc = [float(w["included"]) for w in ws]
    return {
        "n3_median": statistics.median(n3), "n3_p10": q(n3, 0.1), "n3_p90": q(n3, 0.9),
        "included_flags_median": statistics.median(inc), "included_flags_p90": q(inc, 0.9),
        "p_pass": {k: sum(1 for w in ws if k in w["passing"]) / len(ws) for k in STREAKS},
        "p_some_pass": sum(1 for w in ws if w["passing"]) / len(ws),
        "p_n30_any": sum(1 for w in ws if max(w["n"].values()) >= N_MASTERY) / len(ws),
        "p_flags20": sum(1 for w in ws if w["included"] >= N_FLAGS) / len(ws),
        "p_gap_move": sum(1 for w in ws if w["included"] >= N_FLAGS and w["fa"] > w["included"] / 2) / len(ws),
        "selected": {str(k): sum(1 for w in ws if w["selected"] == k) / len(ws) for k in (*STREAKS, None)},
    }


def summarise(name: str, p: Params, runs: list[dict[str, Any]]) -> dict[str, Any]:
    end_week = (runs[0]["last_day"] // 7) + 1
    per_week = [dict(week=w, **dist([r["weeks"][w - 1] for r in runs])) for w in range(1, WEEKS + 1)]
    end = [r["end"] for r in runs]
    pe, de = pooled(end), dist(end)

    def first_week(key: str, bound: float) -> int | None:
        return next((int(x["week"]) for x in per_week[:end_week] if float(x[key]) >= bound), None)

    k_true = next((k for k in STREAKS if pe["known_share"][k] >= KNOWN_BAR), None)
    agree = de["selected"][str(k_true)]
    w4 = per_week[3]
    verdicts = {
        "D": w4["n3_median"] >= N_MASTERY and w4["included_flags_median"] >= N_FLAGS,
        "M": agree >= AGREE,
        "G": pe["classifiable_share"] >= CLASSIFIABLE,
        "S": de["p_some_pass"] >= AGREE,
    }
    return {
        "config": name, "params": describe(p), "runs": len(runs), "course_last_day": runs[0]["last_day"],
        "course_end_week": end_week, "verdicts": verdicts,
        "k_true": k_true, "p_rule_selects_k_true": agree,
        "recheck_per_study_day": statistics.mean(r["recheck_per_day"] for r in runs),
        "recheck_cap_full_share": statistics.mean(r["cap_full_share"] for r in runs),
        "first_week_n3_median_30": first_week("n3_median", N_MASTERY),
        "first_week_flags_median_20": first_week("included_flags_median", N_FLAGS),
        "week4": w4, "week8": per_week[7], "course_end": de,
        "pooled_week4": pooled([r["weeks"][3] for r in runs]), "pooled_course_end": pe,
        "per_week": per_week,
    }


def main() -> None:
    n_runs = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    out = []
    for name, p in CONFIGS:
        s = summarise(name, p, [one_run(p, seed) for seed in range(n_runs)])
        out.append(s)
        w4, ce, pe = s["week4"], s["course_end"], s["pooled_course_end"]
        print(
            f"{name:12} end wk {s['course_end_week']:2} | wk4 n3 med {w4['n3_median']:4.0f} flags med "
            f"{w4['included_flags_median']:3.0f} | first wk n3>=30 {s['first_week_n3_median_30']} flags>=20 "
            f"{s['first_week_flags_median_20']} | end: n3 med {ce['n3_median']:4.0f} flags med "
            f"{ce['included_flags_median']:3.0f} some-pass {ce['p_some_pass']:.2f} sel {ce['selected']} "
            f"k_true {s['k_true']} agree {s['p_rule_selects_k_true']:.2f} | prec {pe['precision']} "
            f"known {pe['known_share']} | cens {pe['censored_share3']:.2f} | cls {pe['classifiable_share']:.2f} "
            f"rev {pe['review_between_share']:.2f} fa {pe['fa_rate']:.3f} true {pe['true_fa_rate']:.3f} "
            f"sens {pe['sensitivity']} spec {pe['specificity']} | {s['verdicts']}",
            flush=True,
        )
    sens = [s for s in out if s["config"] != "baseline" and s["config"] not in SEPARATE]
    base = out[0]["verdicts"]
    criteria: dict[str, Any] = {}
    for c in ("D", "M", "G", "S"):
        same = sum(1 for s in sens if s["verdicts"][c] == base[c])
        criteria[c] = {
            "baseline": base[c], "same_in_sensitivity": f"{same}/{len(sens)}", "robust": same >= ROBUST,
            "differs": [s["config"] for s in sens if s["verdicts"][c] != base[c]],
            "separate": {s["config"]: s["verdicts"][c] for s in out if s["config"] in SEPARATE},
        }
    s05 = next(s for s in out if s["config"] == "slip=0.05")
    criteria["S"]["pre_registered_config_slip_0.05"] = s05["verdicts"]["S"]
    print(json.dumps(criteria, indent=1))
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "summary.json").write_text(
        json.dumps({"criteria": criteria, "configs": out}, indent=1) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
