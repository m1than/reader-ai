"""The diagram-cost spike's decision rules (README "Decision rules", ADR-0047 D2), applied to the runs' summary.json files.

    python3 -E evaluate.py <results-dir>     writes <results-dir>/verdict-<tag>.json and prints the runs' outcomes

The harness evaluator (spikes/prerequisites-cost/evaluate.py: components, LOOPS, FAILED_STOPS, NOTEBOOK) is loaded by
path as H, and the driver (spikes/_lib/driver.py: load_prereg, voids, decide) as D. Never H.run_verdict (OUT_CAP
32,000, C10). The measure-only revise is dropped from F (A9, B1); a non-ok final_measure row is dropped from F (B7).
Rules 1 and 2 read the unfiltered calls (A10); the rule-3 edge line reads the harness's own last-report flag.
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
EDGE_SHARE = (4, 5)  # ADR-0047 visual note 7.2: at least 80% of the final M' edges are supported (4/5)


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
    """F's input: no measure-only revise (never a loop, never F; A9, B1) and no non-ok final_measure row (B7). An ok
    measurement-only fact_check on the final M' stays: it is the fallback cost of a loop that lacks its own check."""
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


def _diagram_on_g2(dg: dict[str, Any]) -> bool | None:
    """Rule 3, first half: the final M' holds at least one diagram. None when the run has no final notebook."""
    n = dg.get("final_count")
    return None if n is None else n >= 1


def _edges_supported(dg: dict[str, Any]) -> bool | None:
    """Rule 3, second half: at least 80% of the final M' edges, counted before the uncited-edge strip, are `supported`
    in a fact report on the final M'. A stripped edge is not supported; 0 edges is a fail. None (unmeasured, B7) when
    the harness found no fact report on the final M'."""
    if dg.get("last_report_on_final") is not True:
        return None
    before, supported = dg.get("edges_before_strip"), dg.get("edge_supported_last")
    if not isinstance(before, int) or not isinstance(supported, int):
        return None
    if before == 0:
        return False
    num, den = EDGE_SHARE
    return den * supported >= num * before


def run_checks(s: dict[str, Any], p_max: float | None) -> dict[str, bool | None]:
    """Each line of the decision rule: True (holds), False (fails) or None (not measured: undecided)."""
    cap = s["notebook_cap"]
    formula = _formula(H.components(strip_measure(s)), p_max)
    notebook = [c for c in s["calls"] if c["stage"] in H.NOTEBOOK]  # unfiltered (A10)
    truncation_free = all(not c["truncated"] and c.get("outcome") != "truncated" and H.output_bound(c) < cap
                          for c in notebook)  # a usage_missing call is judged on its cost bound (H.output_bound)
    dg = s.get("diagrams") or {}
    return {
        "stop_completes": s["stop"] not in H.FAILED_STOPS,
        "formula_le_8": None if formula is None else formula <= CAP_USD,
        "no_notebook_truncation": truncation_free,
        "diagram_on_g2": _diagram_on_g2(dg),
        "edges_supported_80": _edges_supported(dg),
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


def gate(summaries: list[dict[str, Any]]) -> str:
    """The Pass line is the gate only while A1 is not enabled (README "Decision rule", ADR-0047 D2)."""
    measured = [s for s in summaries if not D.voids(s, PREREG)]
    if any(s.get("a1") is not False for s in measured):
        return "not a gate: A1 was enabled, a joint run is required first"
    outcomes = [run_outcome(s, measured) for s in measured]
    return task_outcome(outcomes)


def F(s: dict[str, Any], batch: list[dict[str, Any]] | None = None) -> float | None:
    """The log line's F_r: first + 3 x loop + P, P over this tag's measured runs."""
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
    """The reported values (not judged): tokens per diagram, the diagram rules' first-try failures on the draft, loops,
    F and the run's cost."""
    comp = H.components(strip_measure(s))
    dg = s.get("diagrams") or {}
    count = dg.get("final_count")
    share = 0.0
    for c in s["calls"]:
        p = c.get("parts")
        # a usage_missing call is left out: its bound is not a count, so it adds no tokens to the share
        if c["stage"] in H.NOTEBOOK and c.get("outcome") == "ok" and p and p.get("total") and not c.get("usage_missing"):
            thinking = c.get("thinking_tokens")
            text = int(c["output_tokens"]) - (int(thinking) if isinstance(thinking, int) else 0)
            share += text * p.get("diagrams", 0) / p["total"]
    return {"formula_usd": _formula(comp, p_max), "first_pass_usd": comp["first_pass"], "loop_usd": comp["loop"],
            "loop_measured": comp["loop_measured"], "prerequisites_usd": comp["prerequisites"], "p_max_usd": p_max,
            "tokens_per_diagram": round(share / count, 1) if count else None,
            "first_try_rule_failures": dg.get("first_try_rule_failures"), "loops": s.get("loops"),
            "diagrams_final": count, "edges_before_strip": dg.get("edges_before_strip"),
            "edge_supported_last": dg.get("edge_supported_last"), "total_cost_usd": s.get("total_cost_usd")}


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
    measured = [s for s in summaries if not D.voids(s, prereg)]
    task = task_outcome([r["outcome"] for r in runs if r["outcome"] != "void"])
    verdict = {"prereg": PREREG["tag"], "task": prereg["task"], "task_outcome": task, "gate": gate(measured),
               "p_max_usd": p_max, "runs": runs}
    (results / f"verdict-{PREREG['tag']}.json").write_text(json.dumps(verdict, indent=1), encoding="utf-8")
    print(json.dumps({"task": task, "gate": verdict["gate"],
                      "runs": [{"run_id": r["run_id"], "outcome": r["outcome"]} for r in runs]}))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
