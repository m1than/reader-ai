"""The principle-pair re-test's decision rules (README "Decision rule"), applied to the runs' summary.json files.

    python3 -E evaluate.py <results-dir>     writes <results-dir>/verdict-<tag>.json and prints the runs' outcomes

The harness evaluator (spikes/prerequisites-cost/evaluate.py: components, extrapolation, LOOPS) is loaded by path as
H, and the driver (spikes/_lib/driver.py: voids) as D: both files are named evaluate or driver, so a sys.path insert
would let `import evaluate` resolve to this file. Never H.run_verdict (OUT_CAP 32,000, C10). A void run is not judged.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
PREREG = json.loads((HERE / "prereg.json").read_text(encoding="utf-8"))
CAP_USD = 8.00  # budget.compile_cap_usd; the run cap (README Decision rule 1)


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = _load("prereq_cost_evaluate", REPO / "spikes/prerequisites-cost/evaluate.py")
D = _load("lib_driver", REPO / "spikes/_lib/driver.py")


def strip_measure(s: dict[str, Any]) -> dict[str, Any]:
    """F's input: the summary's calls without the measure-only revise (B1, A9: never a loop, never F) and without the
    non-ok final_measure rows (ADR-0047 B7). Rules 2 and 3 never see this: they read the unfiltered calls (A10)."""
    keep = [c for c in s["calls"]
            if not (c["stage"] == "revise" and c.get("measure_only"))
            and not (c.get("final_measure") and c.get("outcome") != "ok")]
    return {**s, "calls": keep}


def _formula(comp: dict[str, Any], p_max: float | None) -> float | None:
    if comp["first_pass"] is None or comp["loop"] is None or p_max is None or comp["prerequisites"] is None:
        return None
    return round(comp["first_pass"] + H.LOOPS * comp["loop"] + p_max, 4)


def batch_p_max(summaries: list[dict[str, Any]]) -> float | None:
    """P: the larger valid prerequisites cost of this tag's measured runs (README Metrics)."""
    costs: list[float] = []
    for s in summaries:
        if s.get("status") != "measured" or s.get("prereg") != PREREG["tag"]:
            continue
        cost = H.components(strip_measure(s))["prerequisites"]
        if cost is not None:
            costs.append(cost)
    return max(costs) if costs else None


def run_checks(s: dict[str, Any], p_max: float | None) -> dict[str, bool | None]:
    """Each line of the decision rule: True (holds), False (fails) or None (not measured: undecided)."""
    cap = s["notebook_cap"]
    fin = s.get("final") or {}
    formula = _formula(H.components(strip_measure(s)), p_max)
    notebook = [c for c in s["calls"] if c["stage"] in H.NOTEBOOK]  # unfiltered: measure-only calls included (A10)
    truncation_free = all(not c["truncated"] and c.get("outcome") != "truncated" and H.output_bound(c) < cap
                          for c in notebook)  # a usage_missing call is judged on its cost bound (H.output_bound)
    revise = [H.extrapolation(c) for c in s["calls"] if c["stage"] == "revise" and c.get("outcome") == "ok"]
    fits: bool | None
    if not revise:
        fits = None  # no valid revise call (a failed measure-only revise): undecided (B1)
    elif any(x is None or not x["measurable"] or x["extrapolated_10"] > cap for x in revise):
        # an unmeasurable call is not measurable, so it fails (prerequisites-cost README rule 3, capped form)
        fits = False
    else:
        fits = True
    return {
        "stop_completes": s["stop"] not in H.FAILED_STOPS,
        "formula_le_8": None if formula is None else formula <= CAP_USD,
        "no_notebook_truncation": truncation_free,
        "extrapolation_fits": fits,
        # Rule 4: at least one planned concept and no A1 rule failure (never a void); the arm invariant on F
        "a1_rules_on_M": None if not fin else fin.get("a1_concepts_planned", 0) >= 1
        and fin.get("a1_rule_failures") == 0,
        "arm_invariant_on_F": None if not fin else fin.get("arm_invariant") is True,
    }


def _verdict_of(checks: dict[str, bool | None]) -> str:
    vals = list(checks.values())
    return "fail" if False in vals else "undecided" if None in vals else "pass"


def run_outcome(s: dict[str, Any], all_summaries: list[dict[str, Any]]) -> str:
    """pass when every line holds on the run; fail when a line fails; undecided otherwise (README)."""
    return _verdict_of(run_checks(s, batch_p_max(all_summaries)))


def task_outcome(outcomes: list[str]) -> str:
    """pass only when both runs pass; a fail when a run fails; undecided otherwise (README)."""
    if "fail" in outcomes:
        return "fail"
    return "pass" if len(outcomes) == PREREG["runs"] and set(outcomes) == {"pass"} else "undecided"


def F(s: dict[str, Any], batch: list[dict[str, Any]] | None = None) -> float | None:
    """The log line's F_r (driver.log_line): first + 3 x loop + P, P over this tag's measured runs in results/."""
    return _formula(H.components(strip_measure(s)), batch_p_max(load_all() if batch is None else batch))


def load_all(results: Path | None = None) -> list[dict[str, Any]]:
    root = HERE / "results" if results is None else results
    out = []
    for p in sorted(root.glob("*/summary.json")):
        s = json.loads(p.read_text(encoding="utf-8"))
        s.setdefault("run_id", p.parent.name)
        out.append(s)
    return out


def report(s: dict[str, Any], p_max: float | None) -> dict[str, Any]:
    """The reported values (not judged): teaches, A1 tokens and item tokens per concept, loops, thinking tokens and
    the run's cost; the literal 10 (a + i) next to the capped form."""
    comp = H.components(strip_measure(s))
    fin = s.get("final") or {}
    ext = [x for c in s["calls"] if c["stage"] in H.NOTEBOOK and c.get("outcome") == "ok" and not c.get("usage_missing")
           if (x := H.extrapolation(c)) is not None]  # reported lists: counts only, a bound row is left out
    return {"formula_usd": _formula(comp, p_max), "first_pass_usd": comp["first_pass"], "loop_usd": comp["loop"],
            "loop_measured": comp["loop_measured"], "prerequisites_usd": comp["prerequisites"], "p_max_usd": p_max,
            "teaches": (fin.get("parts") or {}).get("teaches"), "a1_concepts_planned": fin.get("a1_concepts_planned"),
            "a1_tokens_per_concept": [x["a1_tokens_per_concept"] for x in ext if x["measurable"]],
            "item_tokens_per_concept": [x["item_tokens_per_concept"] for x in ext if x["measurable"]],
            "extrapolated_10_literal": [x["extrapolated_10_uncapped_a1"] for x in ext if x["measurable"]],
            "loops": s.get("loops"), "thinking_tokens_max": max(
                (c["thinking_tokens"] for c in s["calls"] if isinstance(c.get("thinking_tokens"), int)), default=None),
            "notebook_output_max": max((c["output_tokens"] for c in s["calls"]
                                        if c["stage"] in H.NOTEBOOK and not c.get("usage_missing")), default=None), "total_cost_usd": s.get("total_cost_usd")}


def main(results: Path) -> None:
    summaries = load_all(results)
    prereg = D.load_prereg(HERE / "prereg.json")
    p_max = batch_p_max(summaries)
    runs: list[dict[str, Any]] = []
    for s in sorted(summaries, key=lambda x: str(x["run_id"])):
        causes = D.voids(s, prereg)
        if causes:
            runs.append({"run_id": s["run_id"], "outcome": "void", "voids": causes, "stop": s.get("stop")})
            continue
        checks = run_checks(s, p_max)
        runs.append({"run_id": s["run_id"], "outcome": _verdict_of(checks), "checks": checks,
                     "report": report(s, p_max)})
    task = task_outcome([r["outcome"] for r in runs if r["outcome"] != "void"])
    verdict = {"prereg": PREREG["tag"], "task": prereg["task"], "task_outcome": task, "p_max_usd": p_max,
               "runs": runs}
    (results / f"verdict-{PREREG['tag']}.json").write_text(json.dumps(verdict, indent=1), encoding="utf-8")
    print(json.dumps({"task": task, "runs": [{"run_id": r["run_id"], "outcome": r["outcome"]} for r in runs]}))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
