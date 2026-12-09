"""The pre-registered decision rules (README "Decision rules"), applied to the runs' summary.json files.

    python3 -E evaluate.py <results-dir>     writes <results-dir>/verdict-<PREREG>.json and prints it

Only the runs tagged with PREREG are judged (the 2026-12-05 runs, untagged, were judged in results/verdict.json).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

CAP_USD = 8.00                 # budget.compile_cap_usd; ADR-0041 Consequences, ADR-0044 Decision 8
OUT_CAP = 32000                # stages.yaml max_output_tokens of draft and revise
A1_CAP = 4                     # owner, confirm round 3 item 8
TEACHES_MAX = 10               # ADR-0041 Decision 1
LOOPS = 3                      # ADR-0041's formula: three loops
LOOP_FLOOR = 1.66              # ADR-0039's floor sum (revise 0.88 + fact_check 0.25 + review 0.53), when no loop ran
FAILED_STOPS = {"stage_failed", "cap"}   # the compile cannot finish within the cap: fails both rules
NOTEBOOK = ("draft", "revise")
# The pre-registration the runs belong to (README). The 2026-12-05 runs carry no tag (None). The re-measure of
# 2026-12-06 is judged on its own runs only: ADR-0041's rule without A1, notebook stages at 64,000 output tokens.
PREREG = "remeasure-2026-12-06"


def invocations(s: dict[str, Any]) -> list[dict[str, Any]]:
    """A stage invocation: cost = the sum of its attempts (output_invalid retries are paid, as shipped); ok = an
    attempt returned a valid output; loop = the pass it belongs to (0 = the first pass); measure_only (step 5)."""
    acc: dict[int, dict[str, Any]] = {}
    for c in s["calls"]:
        inv = acc.setdefault(c["inv"], {"stage": c["stage"], "loop": c["loop"], "usd": 0.0, "ok": False,
                                        "measure_only": bool(c.get("measure_only"))})
        inv["usd"] += float(c["total_cost_usd"] or 0.0)
        inv["ok"] = inv["ok"] or c.get("outcome") == "ok"
    return list(acc.values())


def components(s: dict[str, Any]) -> dict[str, Any]:
    """The formula's terms (README "Decision rules"). first = the first pass's own draft, fact_check and review;
    loop = the largest observed loop (revise + that loop's fact_check + review). A check a pass did not run is taken
    at the run's largest measured invocation of that stage (the fallback). A term is None when the run has no valid
    output of a stage it needs; no floor stands in, except ADR-0039's $1.66 when no loop ran."""
    invs = invocations(s)

    def of(stage: str, loop: int | None = None) -> list[dict[str, Any]]:
        return [i for i in invs if i["stage"] == stage and (loop is None or (i["loop"] == loop
                                                                             and not i["measure_only"]))]

    def fallback(stage: str) -> float | None:
        return max(i["usd"] for i in of(stage)) if any(i["ok"] for i in of(stage)) else None

    def in_pass(stage: str, loop: int) -> float | None:
        own = of(stage, loop)   # the pass's own invocation, when it produced a valid output
        return own[0]["usd"] if own and own[0]["ok"] else fallback(stage)

    drafts = of("draft")
    draft = drafts[0]["usd"] if drafts and drafts[0]["ok"] else None
    fc0, rv0 = in_pass("fact_check", 0), in_pass("adversarial_review", 0)
    first = None if None in (draft, fc0, rv0) else draft + fc0 + rv0  # type: ignore[operator]
    loops: list[float | None] = []
    for rev in of("revise"):   # a truncated revise counts: its cost was paid
        fc, rv = in_pass("fact_check", rev["loop"]), in_pass("adversarial_review", rev["loop"])
        loops.append(None if None in (fc, rv) else rev["usd"] + fc + rv)  # type: ignore[operator]
    loop = LOOP_FLOOR if not loops else None if None in loops else max(loops)  # type: ignore[type-var]
    fcm, rvm = fallback("fact_check"), fallback("adversarial_review")
    revm = max((i["usd"] for i in of("revise")), default=None)
    composed = None if None in (fcm, rvm, revm) else revm + fcm + rvm  # type: ignore[operator]
    pre = of("prerequisites")
    return {"draft": draft, "first_fact_check": fc0, "first_review": rv0, "first_pass": first, "loops": loops,
            "loop": loop, "loop_measured": bool(loops), "loop_composed_max_reported": composed,
            "fact_check_max": fcm, "review_max": rvm, "revise_max": revm,
            "prerequisites": pre[0]["usd"] if pre and pre[0]["ok"] else None}


def output_bound(call: dict[str, Any]) -> int:
    """The call's output tokens; on a usage_missing row (a budget stop with all-zero usage, pipeline.py) its upper bound
    from the cost, output_tokens_max. Never 0 for a row whose usage is missing."""
    return int(call["output_tokens_max"]) if call.get("usage_missing") else int(call["output_tokens"])


def notebook_truncation(calls: list[dict[str, Any]], cap: int) -> bool | None:
    """Rule 2 over notebook calls: False when a call was cut (its flag, its outcome, or a measured count at the cap);
    None when no call was cut but a usage_missing call's truncation is unknown (pipeline.budget_zero_truncation);
    True otherwise. A usage_missing call is judged by its flag alone: its cost bound is not a count."""
    cut = any(c["truncated"] or c.get("outcome") == "truncated"
              or (not c.get("usage_missing") and int(c["output_tokens"]) >= cap) for c in calls)
    if cut:
        return False
    return None if any(c.get("truncation_unknown") for c in calls) else True


def fits_verdict(rows: list[dict[str, Any] | None], cap: int) -> bool | None:
    """Rule 3 over the notebook revise's extrapolations: False when a measured one does not fit, is unmeasurable or is
    missing; None when only usage_missing ones fail to fit or are unmeasurable (their bound is not a count); True when
    every one fits; None when there are none."""
    if not rows:
        return None
    if any(x is None or (not x["usage_missing"] and not (x["measurable"] and x["extrapolated_10"] <= cap))
           for x in rows):
        return False
    return None if any(not x["measurable"] or x["extrapolated_10"] > cap for x in rows) else True


def extrapolation(call: dict[str, Any]) -> dict[str, Any] | None:
    """ADR-0044 Decision 8's 10-concept extrapolation for one notebook-stage call, in the capped form of the owner's
    answer (at most 4 A1 concepts): out - A - I + 4 a + 10 i. A and I are the call's A1-cell and check-item tokens:
    their share of the notebook's compact JSON characters times the call's text tokens (output tokens minus thinking
    tokens where reported); a = A / A1 concepts, i = I / taught concepts. A usage_missing call uses its bound."""
    p = call.get("parts")
    if not p or not p.get("total"):
        return None
    out = output_bound(call)
    thinking = call.get("thinking_tokens")
    text_tokens = out - int(thinking) if isinstance(thinking, int) else out
    big_a, big_i = text_tokens * p["a1_cells"] / p["total"], text_tokens * p["items"] / p["total"]
    if p["a1_concepts"] == 0 or p["teaches"] == 0:
        return {"seq": call["seq"], "stage": call["stage"], "measurable": False,
                "usage_missing": bool(call.get("usage_missing"))}
    a, i = big_a / p["a1_concepts"], big_i / p["teaches"]
    return {"seq": call["seq"], "stage": call["stage"], "measurable": True, "output_tokens": out,
            "usage_missing": bool(call.get("usage_missing")),
            "thinking_known": isinstance(thinking, int), "teaches": p["teaches"], "a1_concepts": p["a1_concepts"],
            "a1_tokens_per_concept": round(a), "item_tokens_per_concept": round(i),
            "extrapolated_10": round(out - big_a - big_i + min(A1_CAP, TEACHES_MAX) * a + TEACHES_MAX * i),
            "extrapolated_10_uncapped_a1": round(out - big_a - big_i + TEACHES_MAX * (a + i))}


def run_verdict(s: dict[str, Any], p_max: float | None) -> dict[str, Any]:
    comp = components(s)
    formula = None
    if comp["first_pass"] is not None and comp["loop"] is not None and p_max is not None \
            and comp["prerequisites"] is not None:
        formula = round(comp["first_pass"] + LOOPS * comp["loop"] + p_max, 4)
    nb_calls = [c for c in s["calls"] if c["stage"] in NOTEBOOK]
    truncated = [c["seq"] for c in nb_calls if c["truncated"] or c.get("outcome") == "truncated"]
    truncation = notebook_truncation(nb_calls, s.get("notebook_cap", OUT_CAP))
    extra_all = [x for c in nb_calls if c.get("outcome") == "ok" and (x := extrapolation(c)) is not None]
    judged = [x for x in extra_all if x["stage"] == "revise"]   # ADR-0044: "the measured revise output"; a bound judges
    extra = [x for x in extra_all if not x["usage_missing"]]    # reported: a count only, never a bound
    fin = s.get("final") or {}
    failed_stop = s["stop"] in FAILED_STOPS
    checks = {
        "stop_completes": not failed_stop,
        "formula_le_8": None if formula is None else formula <= CAP_USD,
        "no_notebook_truncation": truncation,
        "extrapolation_fits": fits_verdict(judged, OUT_CAP),
        "a1_rules_on_M": fin.get("a1_concepts_planned", 0) > 0 and fin.get("a1_rule_failures") == 0,
        "arm_invariant_on_F": fin.get("arm_invariant") is True,
    }
    if s.get("a1", True) is False:   # the re-measure: only ADR-0041's checks (and truncation, reported) apply
        checks = {k: checks[k] for k in ("stop_completes", "formula_le_8", "no_notebook_truncation")}

    def outcome(keys: list[str]) -> str:
        vals = [checks[k] for k in keys]
        return "fail" if False in vals else "undecided" if None in vals else "pass"

    a1 = s.get("a1", True) is not False
    return {"run_id": s["run_id"], "stop": s["stop"], "stop_stage": s.get("stop_stage"), "loops": s.get("loops"),
            "unmeasured": s.get("unmeasured"), "components": comp, "formula_usd": formula, "checks": checks,
            "prerequisites_cost": outcome(["stop_completes", "formula_le_8"]),
            # Without A1 the run measures ADR-0041 only: principle-pair-cost is not measured (README, re-measure).
            "principle_pair_cost": outcome(list(checks)) if a1 else "not_measured",
            # Reported, not judged: did the notebook stages fit their output cap (the headroom lever)?
            "headroom": {"notebook_cap": s.get("notebook_cap", OUT_CAP),
                         "notebook_output_max": max((int(c["output_tokens"]) for c in nb_calls
                                                     if not c.get("usage_missing")), default=None),
                         "notebook_thinking_max": max((c["thinking_tokens"] for c in nb_calls
                                                       if isinstance(c.get("thinking_tokens"), int)), default=None),
                         "truncated_calls": truncated},
            "teaches": (fin.get("parts") or {}).get("teaches"), "a1_concepts": fin.get("a1_concepts_planned"),
            "extrapolation": extra, "total_cost_usd": s["total_cost_usd"], "truncated_calls": truncated}


def evaluate(summaries: list[dict[str, Any]]) -> dict[str, Any]:
    measured = [s for s in summaries if s.get("status") == "measured"]
    pcosts = [c for s in measured if (c := components(s)["prerequisites"]) is not None]
    p_max = max(pcosts) if pcosts else None   # ADR-0041: the stage's floor is the larger measured cost
    runs = [run_verdict(s, p_max) for s in measured]
    out: dict[str, Any] = {"measured_runs": len(runs), "void_runs": len(summaries) - len(measured),
                           "prerequisites_floor_usd": p_max, "runs": runs}
    for task in ("prerequisites_cost", "principle_pair_cost"):
        got = [r[task] for r in runs]
        out[task] = "not_measured" if got and set(got) == {"not_measured"} else \
            "fail" if "fail" in got else "pass" if len(got) == 2 and set(got) == {"pass"} else "undecided"
    out["spend_usd"] = round(sum(float(s.get("total_cost_usd") or 0) for s in summaries), 6)
    return out


def load(results: Path, prereg: str | None = PREREG) -> list[dict[str, Any]]:
    """The summaries of one pre-registration's runs (`prereg` tag; the 2026-12-05 runs have none)."""
    every = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(results.glob("*/summary.json"))]
    return [s for s in every if s.get("prereg") == prereg]


if __name__ == "__main__":
    root = Path(sys.argv[1])
    verdict = evaluate(load(root)) | {"prereg": PREREG}
    (root / f"verdict-{PREREG}.json").write_text(json.dumps(verdict, indent=1), encoding="utf-8")
    print(json.dumps({k: verdict[k] for k in ("measured_runs", "void_runs", "prerequisites_cost",
                                              "principle_pair_cost", "spend_usd")}))
