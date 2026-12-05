"""The pre-registered decision rules (README "Decision rules"), applied to the runs' summary.json files.

    python3 -E evaluate.py <results-dir>     writes <results-dir>/verdict.json and prints it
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
FLOORS = {"fact_check": 0.25, "adversarial_review": 0.53}
COMPLETE = {"passed", "loop_limit", "loop_cap", "budget_refused"}   # the compile ended and prerequisites ran
NOTEBOOK = ("draft", "revise")


def stage_costs(s: dict[str, Any]) -> dict[str, list[float]]:
    """Cost per stage invocation (its attempts summed), by stage name."""
    acc: dict[tuple[str, int], float] = {}
    for c in s["calls"]:
        key = (c["stage"], c["loop"])
        acc[key] = acc.get(key, 0.0) + float(c["total_cost_usd"] or 0.0)
    out: dict[str, list[float]] = {}
    for (stage, _), usd in acc.items():
        out.setdefault(stage, []).append(usd)
    return out


def components(s: dict[str, Any]) -> dict[str, Any]:
    st = stage_costs(s)
    fc = max(st["fact_check"]) if "fact_check" in st else FLOORS["fact_check"]
    rv = max(st["adversarial_review"]) if "adversarial_review" in st else FLOORS["adversarial_review"]
    draft = st["draft"][0] if "draft" in st else None
    first = None if draft is None else draft + fc + rv
    loop = max(st["revise"]) + fc + rv if "revise" in st else LOOP_FLOOR
    return {"draft": draft, "fact_check_max": fc, "review_max": rv, "revise_max": max(st.get("revise", [0.0])),
            "first_pass": first, "loop": loop, "loop_measured": "revise" in st,
            "fact_check_floor_used": "fact_check" not in st, "review_floor_used": "adversarial_review" not in st,
            "prerequisites": st["prerequisites"][0] if "prerequisites" in st else None}


def extrapolation(call: dict[str, Any]) -> dict[str, Any] | None:
    """ADR-0044 Decision 8's 10-concept extrapolation for one notebook-stage call, in the capped form of the owner's
    answer (at most 4 A1 concepts): out - A - I + 4 a + 10 i, where A and I are the call's A1-cell and check-item
    tokens (characters times the call's text tokens per character) and a = A / A1 concepts, i = I / taught concepts."""
    p = call.get("parts")
    if not p or not call.get("output_chars"):
        return None
    out = int(call["output_tokens"])
    thinking = call.get("thinking_tokens")
    text_tokens = out - int(thinking) if isinstance(thinking, int) else out
    r = text_tokens / call["output_chars"]
    big_a, big_i = r * p["a1_cells"], r * p["items"]
    if p["a1_concepts"] == 0 or p["teaches"] == 0:
        return {"seq": call["seq"], "measurable": False}
    a, i = big_a / p["a1_concepts"], big_i / p["teaches"]
    return {"seq": call["seq"], "stage": call["stage"], "measurable": True, "output_tokens": out,
            "thinking_known": isinstance(thinking, int), "tokens_per_char": round(r, 4),
            "a1_tokens_per_concept": round(a), "item_tokens_per_concept": round(i),
            "extrapolated_10": round(out - big_a - big_i + min(A1_CAP, TEACHES_MAX) * a + TEACHES_MAX * i),
            "extrapolated_10_uncapped_a1": round(out - big_a - big_i + TEACHES_MAX * (a + i))}


def run_verdict(s: dict[str, Any], p_max: float | None) -> dict[str, Any]:
    comp = components(s)
    complete = s["stop"] in COMPLETE and comp["prerequisites"] is not None
    formula = None
    if complete and comp["first_pass"] is not None and p_max is not None:
        formula = round(comp["first_pass"] + LOOPS * comp["loop"] + p_max, 4)
    nb_calls = [c for c in s["calls"] if c["stage"] in NOTEBOOK]
    truncated = [c["seq"] for c in nb_calls if c["truncated"]]
    extra = [x for c in nb_calls if c.get("outcome") == "ok" and (x := extrapolation(c)) is not None]
    fin = s.get("final") or {}
    rules = {
        "formula_le_8": formula is not None and formula <= CAP_USD,
        "no_notebook_truncation": complete and not truncated,
        "extrapolation_fits": complete and bool(extra) and all(x["measurable"] and x["extrapolated_10"] <= OUT_CAP
                                                               for x in extra),
        "a1_rules_on_M": complete and fin.get("a1_concepts_planned", 0) > 0 and fin.get("a1_rule_failures") == 0,
        "arm_invariant_on_F": complete and fin.get("arm_invariant") is True,
    }
    return {"run_id": s["run_id"], "stop": s["stop"], "stop_stage": s.get("stop_stage"), "loops": s.get("loops"),
            "complete": complete, "components": comp, "formula_usd": formula, "rules": rules,
            "prerequisites_cost": "pass" if complete and rules["formula_le_8"] else "fail",
            "principle_pair_cost": "pass" if all(rules.values()) else "fail",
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
        if any(r[task] == "fail" for r in runs):
            out[task] = "fail"
        elif len(runs) == 2:
            out[task] = "pass"
        else:
            out[task] = "undecided"
    out["spend_usd"] = round(sum(float(s.get("total_cost_usd") or 0) for s in summaries), 6)
    return out


def load(results: Path) -> list[dict[str, Any]]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(results.glob("*/summary.json"))]


if __name__ == "__main__":
    root = Path(sys.argv[1])
    verdict = evaluate(load(root))
    (root / "verdict.json").write_text(json.dumps(verdict, indent=1), encoding="utf-8")
    print(json.dumps({k: verdict[k] for k in ("measured_runs", "void_runs", "prerequisites_cost",
                                              "principle_pair_cost", "spend_usd")}))
