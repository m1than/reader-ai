"""Dry run of the diagram-cost spike's decision rules on synthetic summaries ($0; no network, no Keychain).

    bash spikes/diagram-cost/run.sh --dry-run      (python3 -E dryrun.py)

Covers evaluate.py's rules (pass, fail per rule, undecided), the measure-only revise excluded from F, a non-ok
final_measure row excluded from F while an ok one serves as a loop's fallback, the 80% edge rule with its stripped
edges, the control as a void (driver.voids), the run's decision (driver.decide), the task outcome over both runs, the
gate note while A1 is off, and the tokens per diagram. Exits non-zero on the first failed expectation.
"""

from __future__ import annotations

import json
import sys
import tempfile
from datetime import date
from pathlib import Path
from typing import Any

import evaluate as E

H, D = E.H, E.D
PREREG = E.PREREG
BIG = 64000
CHECKS = {"ok": 0}
# 1,000 characters of notebook text: 200 of them are diagrams, 100 are A1 cells, 200 are check items
PARTS = {"total": 1000, "a1_cells": 100, "items": 200, "teaches": 10, "a1_concepts": 0, "diagrams": 200}


def expect(cond: bool, what: str) -> None:
    if not cond:
        print(f"DRY RUN FAIL: {what}")
        sys.exit(1)
    CHECKS["ok"] += 1


def call(seq: int, stage: str, usd: float, inv: int, *, loop: int = 0, outcome: str = "ok", out: int = 20000,
         measure_only: bool = False, final_measure: bool = False, truncated: bool = False,
         parts: dict[str, int] | None = None) -> dict[str, Any]:
    row: dict[str, Any] = {"seq": seq, "stage": stage, "inv": inv, "loop": loop, "total_cost_usd": usd,
                           "outcome": outcome, "output_tokens": out, "thinking_tokens": 0, "truncated": truncated,
                           "measure_only": measure_only}
    if final_measure:
        row["final_measure"] = True
    if parts is not None:
        row["parts"] = parts
    return row


def diagrams(*, final_count: int | None = 2, before: int | None = 5, supported: int | None = 4,
             report_on_final: bool = True, first_try: int = 0) -> dict[str, Any]:
    """summary["diagrams"] as the harness writes it (pipeline.py diagram_block)."""
    return {"requested": 3, "first_try_rule_failures": first_try, "final_count": final_count,
            "edges_before_strip": before, "edge_claims": before, "edge_supported_last": supported,
            "edge_verdicts_last": None if supported is None else {"supported": supported, "unsupported": 0,
                                                                  "contradicted": 0},
            "last_report_on_final": report_on_final}


def summary(run_id: str, calls: list[dict[str, Any]], *, stop: str = "passed",
            diag: dict[str, Any] | None = None, controls: dict[str, bool] | None = None,
            a1: bool = False) -> dict[str, Any]:
    return {"run_id": run_id, "prereg": PREREG["tag"], "status": "measured", "stop": stop, "loops": 0,
            "unmeasured": [], "source_sha256": PREREG["source_sha256"], "config_tree": "T", "a1": a1,
            "notebook_cap": BIG, "total_cost_usd": round(sum(c["total_cost_usd"] for c in calls), 6), "calls": calls,
            "controls": controls if controls is not None else {"diagram_request": True},
            "diagrams": diag if diag is not None else diagrams(),
            "final": {"parts": PARTS, "arm_invariant": True}}


def zero_loop_calls(*, draft_usd: float = 1.00, out: int = 20000, truncated: bool = False,
                    outcome: str = "ok") -> list[dict[str, Any]]:
    """A run that passes its first pass (draft, fact_check 0.25, review 0.53: first 1.78) with prerequisites 0.50 and
    no revise: F = 1.78 + 3 x 1.66 (the loop floor) + 0.50 = 7.26."""
    return [call(1, "draft", draft_usd, 1, out=out, truncated=truncated, outcome=outcome, parts=PARTS),
            call(2, "fact_check", 0.25, 2), call(3, "adversarial_review", 0.53, 3),
            call(4, "prerequisites", 0.50, 4)]


def decide(summaries: list[dict[str, Any]]) -> str:
    verdicts = {str(s["run_id"]): E.run_outcome(s, summaries) for s in summaries if not D.voids(s, PREREG)}
    progress = {"tasks": [{"id": PREREG["task"], "approved_tree": "T"}], "budget": {}}
    return D.decide(summaries, verdicts, progress, PREREG, E.HERE / "results-not-written", "T", 0.0, 0.0,
                    date(2026, 12, 9))


def main() -> None:
    prereg = D.load_prereg(E.HERE / "prereg.json")
    expect(prereg["task"] == "V.spike.diagram-cost" and prereg["controls"] == ["diagram_request"]
           and prereg["cfg"] == {"a1": False, "notebook_cap": 64000, "diagrams": 3, "measure_revise": False},
           "prereg.json loads with its task, the diagram_request control and the re-measure cfg with diagrams 3")

    # 1. a pass: F 7.26 <= 8, no truncation, 2 diagrams, 4 of 5 edges supported (0.80)
    s1 = summary("R1", zero_loop_calls())
    expect(E.F(s1, [s1]) == 7.26 and E.run_checks(s1, 0.5)["formula_le_8"] is True,
           "case 1: F = 1.78 + 3 x 1.66 + 0.50 = 7.26 <= 8")
    expect(E.run_checks(s1, 0.5)["edges_supported_80"] is True and E.run_outcome(s1, [s1]) == "pass",
           "case 1: 4 of 5 edges (0.80) and 2 diagrams pass")

    # 2. the measure-only revise is not a loop and not F; an unfiltered read would count it (A10)
    rev_m = call(5, "revise", 0.88, 5, measure_only=True, out=30000, parts=PARTS)
    s2 = summary("R2", zero_loop_calls() + [rev_m])
    expect(H.components(E.strip_measure(s2))["loop_measured"] is False and E.F(s2, [s2]) == 7.26,
           "case 2: the measure-only revise is dropped from F and from loops")
    expect(H.components(s2)["loop_measured"] is True, "case 2: unfiltered, the revise would count as a loop")
    expect(E.run_checks(s2, 0.5)["no_notebook_truncation"] is True, "case 2: 30,000 tokens is not a truncation")

    # 3. a non-ok final_measure row is dropped from F; an ok one is the fallback cost of a loop (B7, ADR-0047)
    bad_final = call(6, "fact_check", 5.0, 6, measure_only=True, final_measure=True,
                     outcome="output_invalid: ValueError")
    s3 = summary("R3", zero_loop_calls() + [bad_final])
    expect(E.F(s3, [s3]) == 7.26 and H.components(E.strip_measure(s3))["fact_check_max"] == 0.25,
           "case 3: a non-ok final_measure row is not in F")
    expect(H.components(s3)["fact_check_max"] == 5.0, "case 3: unfiltered, that row would be the fact_check max")
    loop_calls = [call(1, "draft", 1.00, 1, parts=PARTS), call(2, "fact_check", 0.25, 2),
                  call(3, "adversarial_review", 0.53, 3), call(4, "prerequisites", 0.50, 4),
                  call(5, "revise", 0.88, 5, loop=1), call(6, "adversarial_review", 0.53, 6, loop=1)]
    ok_final = call(7, "fact_check", 0.40, 7, measure_only=True, final_measure=True)
    s3b = summary("R3b", loop_calls + [ok_final])
    expect(round(H.components(E.strip_measure(s3b))["loop"], 4) == 1.81 and E.F(s3b, [s3b]) == 7.71,
           "case 3b: the ok measurement-only fact_check serves as the loop's fallback: loop 0.88 + 0.40 + 0.53 = 1.81, "
           "F = 1.78 + 3 x 1.81 + 0.50 = 7.71")

    # 4. rule 2: a draft at 64,000 output tokens (or truncated) fails
    s4 = summary("R4", zero_loop_calls(out=BIG, truncated=True, outcome="truncated"))
    expect(E.run_checks(s4, 0.5)["no_notebook_truncation"] is False and E.run_outcome(s4, [s4]) == "fail",
           "case 4: a truncated draft at 64,000 fails rule 2")

    # 5. rule 1: F above 8 fails; a failed stop fails
    s5 = summary("R5", zero_loop_calls(draft_usd=3.0))
    expect(E.run_checks(s5, 0.5)["formula_le_8"] is False and E.run_outcome(s5, [s5]) == "fail",
           "case 5: F 9.26 > 8 fails rule 1")
    s5b = summary("R5b", zero_loop_calls(), stop="stage_failed")
    expect(E.run_checks(s5b, 0.5)["stop_completes"] is False and E.run_outcome(s5b, [s5b]) == "fail",
           "case 5b: stop stage_failed fails rule 1")

    # 6. rule 3, the diagram line: 0 edges fails; 4 of 5 passes; 3 of 4 fails; 4 of 4 + 1 stripped passes;
    #    3 of 3 + 1 stripped fails; no diagram fails (final_count 0)
    s6a = summary("R6a", zero_loop_calls(), diag=diagrams(before=0, supported=0))
    expect(E.run_checks(s6a, 0.5)["edges_supported_80"] is False and E.run_outcome(s6a, [s6a]) == "fail",
           "case 6a: 0 edges fails, it is not undecided")
    s6b = summary("R6b", zero_loop_calls(), diag=diagrams(before=5, supported=4))
    s6c = summary("R6c", zero_loop_calls(), diag=diagrams(before=4, supported=3))
    expect(E.run_checks(s6b, 0.5)["edges_supported_80"] is True and E.run_checks(s6c, 0.5)["edges_supported_80"]
           is False, "case 6b: 4 of 5 (0.80) passes and 3 of 4 (0.75) fails")
    s6d = summary("R6d", zero_loop_calls(), diag=diagrams(before=5, supported=4))  # 4 kept + 1 stripped
    s6e = summary("R6e", zero_loop_calls(), diag=diagrams(before=4, supported=3))  # 3 kept + 1 stripped
    expect(E.run_checks(s6d, 0.5)["edges_supported_80"] is True and E.run_checks(s6e, 0.5)["edges_supported_80"]
           is False, "case 6c: a stripped edge counts as not supported (4 of 5 passes, 3 of 4 fails)")
    s6f = summary("R6f", zero_loop_calls(), diag=diagrams(final_count=0))
    expect(E.run_checks(s6f, 0.5)["diagram_on_g2"] is False and E.run_outcome(s6f, [s6f]) == "fail",
           "case 6d: final_count 0 fails rule 3")

    # 7. B7: no fact report on the final M' leaves the edge line unmeasured, so the run is undecided
    s7 = summary("R7", zero_loop_calls(), diag=diagrams(report_on_final=False))
    expect(E.run_checks(s7, 0.5)["edges_supported_80"] is None and E.run_outcome(s7, [s7]) == "undecided",
           "case 7: last_report_on_final False is unmeasured: undecided (B7)")

    # 8. the control: a missing diagram_request voids the run; a run with it measured is not void
    s8 = summary("R8", zero_loop_calls(), controls={"diagram_request": False})
    expect(D.voids(s8, PREREG) == ["control:diagram_request"], "case 8: a missing diagram_request control voids the run")
    expect(D.voids(s1, PREREG) == [], "case 8: a run with its control holding is not void")

    # 9. decision and task: run 1 fails ends the task (stop_after_fail); two passes is pass; one pass and one
    #    undecided is undecided; a fail beats undecided
    expect(decide([s5]).startswith("done:run R5 fails"), "case 9: run 1 fails ends the task")
    expect(decide([s1, s2]) == "done:2 measured runs", "case 9: two measured runs end the task")
    expect(E.task_outcome(["pass", "pass"]) == "pass" and E.task_outcome(["pass", "undecided"]) == "undecided"
           and E.task_outcome(["undecided", "fail"]) == "fail" and E.task_outcome(["pass"]) == "undecided",
           "case 9: task pass needs both runs; a fail wins; one run is undecided")

    # 10. the gate note: the Pass line is the gate only while A1 is off
    s10 = summary("R10", zero_loop_calls(), a1=True)
    expect(E.gate([s1, s2]) == "pass" and E.gate([s10]).startswith("not a gate"),
           "case 10: the pass is the gate while A1 is off; with A1 on it is not a gate")

    # 11. the reports: tokens per diagram = the diagrams' share of the draft's text tokens / diagram count
    rep = E.report(s1, 0.5)
    expect(rep["tokens_per_diagram"] == 2000.0 and rep["first_try_rule_failures"] == 0 and rep["loops"] == 0
           and rep["formula_usd"] == 7.26, "case 11: 20,000 tokens x 200/1,000 = 4,000 over 2 diagrams = 2,000 each")

    # 12. main writes the verdict for a results directory (temp dir), with the control-void run listed as void
    with tempfile.TemporaryDirectory(prefix="diagram-cost-dry-") as t:
        res = Path(t) / "results"
        for s in (s1, s6b, summary("R12v", zero_loop_calls(), controls={"diagram_request": False})):
            (res / str(s["run_id"])).mkdir(parents=True)
            (res / str(s["run_id"]) / "summary.json").write_text(json.dumps(s), encoding="utf-8")
        E.main(res)
        verdict = json.loads((res / f"verdict-{PREREG['tag']}.json").read_text(encoding="utf-8"))
        expect(verdict["task_outcome"] == "pass" and verdict["gate"] == "pass"
               and {r["run_id"]: r["outcome"] for r in verdict["runs"]} == {"R1": "pass", "R6b": "pass",
                                                                           "R12v": "void"},
               "case 12: main gives task pass, the gate note, and the control-void run listed as void")

    # 13. a budget stop with all-zero usage (usage_missing, prerequisites-cost pipeline.py): rule 2 judges the cost
    # bound, and tokens per diagram leaves the row out (a bound is not a count)
    def zero_usage(row: dict[str, Any], bound: int) -> dict[str, Any]:
        return {**row, "usage_missing": True, "output_tokens": None, "thinking_tokens": None, "output_tokens_max": bound}

    draft13 = zero_loop_calls()
    draft13[0] = {**zero_usage(draft13[0], BIG), "truncated": True}  # the pipeline cut it: rule 2 fails
    expect(E.run_checks(summary("R13a", draft13), 0.5)["no_notebook_truncation"] is False,
           "case 13: a zero-usage notebook call the pipeline cut fails rule 2")
    draft13u = zero_loop_calls()
    draft13u[0] = {**zero_usage(draft13u[0], BIG), "truncation_unknown": True}
    expect(E.run_checks(summary("R13u", draft13u), 0.5)["no_notebook_truncation"] is None,
           "case 13a: an unknown truncation is undecided for rule 2, not a fail")
    rev13 = zero_usage(call(5, "revise", 0.88, 5, loop=1, parts=PARTS), 30000)
    s13 = summary("R13b", zero_loop_calls() + [rev13])
    expect(E.run_checks(s13, 0.5)["no_notebook_truncation"] is True,
           "case 13b: a zero-usage revise with a 30,000 bound is not a truncation")
    expect(E.report(s13, 0.5)["tokens_per_diagram"] == 2000.0,
           "case 13c: tokens per diagram leaves the zero-usage revise out: 2,000 as without it")

    print(json.dumps({"dry_run": "PASS", "checks": CHECKS["ok"], "network": False, "keychain": False,
                      "spend_usd": 0}))


if __name__ == "__main__":
    main()
