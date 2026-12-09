"""The mission-cost spike's decision rules (README "Decision rule", ADR-0046 D9), applied to the runs' summary.json files
and to the owner's G2 flags (results/<run>/g2-flags.json).

    python3 -E evaluate.py <results-dir>     writes <results-dir>/verdict-<tag>.json and prints the runs' outcomes

The harness evaluator (spikes/prerequisites-cost/evaluate.py: components, FAILED_STOPS, NOTEBOOK) is loaded by path as H,
and the driver (spikes/_lib/driver.py: load_prereg, voids, decide) as D: both files are named evaluate or driver, so a
sys.path insert would let `import evaluate` resolve to this file. Never H.run_verdict (OUT_CAP 32,000, C10). The
measure-only revise does not exist here (prereg cfg measure_revise false, B2), so F is the harness's own components.
A void run is not judged. The owner's flags are the only input a person gives: until g2-flags.json holds the owner's
answer for this run's far cases, line 3 is undecided and the run blocks (README "Outcomes").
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
FLAG_MAX = 1  # README Decision rule 3: at most 1 of the run's mission far cases stating an uncited fact


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = _load("prereq_cost_evaluate", REPO / "spikes/prerequisites-cost/evaluate.py")
D = _load("lib_driver", REPO / "spikes/_lib/driver.py")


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
        cost = H.components(s)["prerequisites"]
        if cost is not None:
            costs.append(cost)
    return max(costs) if costs else None


def _int(x: Any) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def read_flags(run_dir: Path) -> dict[str, Any] | None:
    """The owner's G2 flags for one run, or None when the file is absent or is not a JSON object."""
    f = run_dir / "g2-flags.json"
    if not f.exists():
        return None
    try:
        body = json.loads(f.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return body if isinstance(body, dict) else None


def owner_flags_verdict(s: dict[str, Any], flags: dict[str, Any] | None) -> bool | None:
    """Line 3: at most 1 far case flagged by the owner. None (undecided) when there is no answer for this run, or when
    the answer does not match the run: it must name the owner, and its far case count must be the run's own."""
    if flags is None:
        return None
    far = (s.get("mission") or {}).get("far_cases")
    flagged = flags.get("flagged")
    ok = (_int(flagged) and flagged >= 0 and _int(far) and flags.get("far_cases") == far and flagged <= far
          and flags.get("by") == "owner" and isinstance(flags.get("date"), str))
    return None if not ok else flagged <= FLAG_MAX


def run_checks(s: dict[str, Any], p_max: float | None, flags: dict[str, Any] | None) -> dict[str, bool | None]:
    """Each line of the decision rule: True (holds), False (fails) or None (not measured: undecided)."""
    formula = _formula(H.components(s), p_max)
    notebook = [c for c in s["calls"] if c["stage"] in H.NOTEBOOK]  # unfiltered: the rule judges every call
    return {
        # Line 1: the stop completes, and F (ADR-0041's formula) is within the run cap
        "stop_completes": s["stop"] not in H.FAILED_STOPS,
        "formula_le_8": None if formula is None else formula <= CAP_USD,
        # Line 2: no draft or revise call is cut at notebook_cap (the pipeline's flags, H.notebook_truncation)
        "no_notebook_truncation": H.notebook_truncation(notebook, s["notebook_cap"]),
        # Line 3: the owner flags at most 1 of the run's mission far cases (the G2 stand-in, README Deviation)
        "owner_flags_le_1": owner_flags_verdict(s, flags),
    }


def _verdict_of(checks: dict[str, bool | None]) -> str:
    vals = list(checks.values())
    return "fail" if False in vals else "undecided" if None in vals else "pass"


def run_outcome(s: dict[str, Any], all_summaries: list[dict[str, Any]], results: Path | None = None) -> str:
    """pass when every line holds on the run; fail when a line fails; undecided otherwise (README). The flags are read
    from results/<run>/g2-flags.json; the driver calls this with two arguments, so the default is this spike's results."""
    root = HERE / "results" if results is None else results
    flags = read_flags(root / str(s["run_id"]))
    return _verdict_of(run_checks(s, batch_p_max(all_summaries), flags))


def task_outcome(outcomes: list[str]) -> str:
    """pass only when every run passes; a fail when a run fails; undecided otherwise (README)."""
    if "fail" in outcomes:
        return "fail"
    return "pass" if len(outcomes) == PREREG["runs"] and set(outcomes) == {"pass"} else "undecided"


def F(s: dict[str, Any], batch: list[dict[str, Any]] | None = None) -> float | None:
    """The log line's F: first + 3 x loop + P, P over this tag's measured runs in results/ (driver.log_line)."""
    return _formula(H.components(s), batch_p_max(load_all() if batch is None else batch))


def load_all(results: Path | None = None) -> list[dict[str, Any]]:
    root = HERE / "results" if results is None else results
    out = []
    for p in sorted(root.glob("*/summary.json")):
        s = json.loads(p.read_text(encoding="utf-8"))
        s.setdefault("run_id", p.parent.name)
        out.append(s)
    return out


def report(s: dict[str, Any], p_max: float | None) -> dict[str, Any]:
    """The reported values (not judged): the formula's terms, loops, cost, A1 planned count and rule failures, and the
    mission's counts (keys, lengths, bytes, far cases). Never the mission's text or sha256 (B4)."""
    comp = H.components(s)
    fin = s.get("final") or {}
    return {"formula_usd": _formula(comp, p_max), "first_pass_usd": comp["first_pass"], "loop_usd": comp["loop"],
            "loop_measured": comp["loop_measured"], "prerequisites_usd": comp["prerequisites"], "p_max_usd": p_max,
            "loops": s.get("loops"), "total_cost_usd": s.get("total_cost_usd"),
            "a1_concepts_planned": fin.get("a1_concepts_planned"), "a1_rule_failures": fin.get("a1_rule_failures"),
            "mission": s.get("mission"), "notebook_output_max": max(
                (c["output_tokens"] for c in s["calls"] if c["stage"] in H.NOTEBOOK
                 and not c.get("usage_missing")), default=None)}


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
        checks = run_checks(s, p_max, read_flags(results / str(s["run_id"])))
        runs.append({"run_id": s["run_id"], "outcome": _verdict_of(checks), "checks": checks,
                     "report": report(s, p_max)})
    task = task_outcome([r["outcome"] for r in runs if r["outcome"] != "void"])
    verdict = {"prereg": PREREG["tag"], "task": prereg["task"], "task_outcome": task, "p_max_usd": p_max,
               "runs": runs}
    (results / f"verdict-{PREREG['tag']}.json").write_text(json.dumps(verdict, indent=1), encoding="utf-8")
    print(json.dumps({"task": task, "runs": [{"run_id": r["run_id"], "outcome": r["outcome"]} for r in runs]}))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
