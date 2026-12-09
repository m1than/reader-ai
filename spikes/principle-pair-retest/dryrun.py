"""Dry run of the principle-pair re-test's decision rules on synthetic summaries ($0; no network, no Keychain).

    bash spikes/principle-pair-retest/run.sh --dry-run      (python3 -E dryrun.py)

Covers evaluate.py's rules (pass, fail per rule, undecided), the measure-only revise excluded from F, a non-ok
final_measure row excluded from F, the A1 control as a void (driver.voids), the run's decision (driver.decide) and the
task outcome over both runs. Exits non-zero on the first failed expectation.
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
# 30,000 output tokens extrapolate to 30,000 (fits) or to 75,000 (over 64,000) with these parts (evaluate.H.extrapolation)
PARTS_FITS = {"total": 1000, "a1_cells": 100, "items": 200, "teaches": 10, "a1_concepts": 4}
PARTS_OVER = {"total": 1000, "a1_cells": 0, "items": 1000, "teaches": 4, "a1_concepts": 4}
PARTS_NO_A1 = {"total": 1000, "a1_cells": 100, "items": 200, "teaches": 10, "a1_concepts": 0}  # not measurable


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


def summary(run_id: str, calls: list[dict[str, Any]], *, stop: str = "passed", unmeasured: list[str] | None = None,
            final: dict[str, Any] | None = None, controls: dict[str, bool] | None = None) -> dict[str, Any]:
    return {"run_id": run_id, "prereg": PREREG["tag"], "status": "measured", "stop": stop, "loops": 0,
            "unmeasured": unmeasured or [], "source_sha256": PREREG["source_sha256"], "config_tree": "T",
            "notebook_cap": BIG, "total_cost_usd": round(sum(c["total_cost_usd"] for c in calls), 6), "calls": calls,
            "controls": controls if controls is not None else {"measure_revise": True, "a1_instruction": True},
            "final": final if final is not None else {"a1_concepts_planned": 4, "a1_rule_failures": 0,
                                                      "arm_invariant": True}}


def zero_loop_calls(*, revise_out: int = 20000, revise_parts: dict[str, int] | None = PARTS_FITS,
                    revise_outcome: str = "ok", revise_truncated: bool = False) -> list[dict[str, Any]]:
    """A run that passes its first pass (draft 1.00, fact_check 0.25, review 0.53), prerequisites 0.50, and one
    measure-only revise (0.88) after it."""
    return [call(1, "draft", 1.00, 1), call(2, "fact_check", 0.25, 2), call(3, "adversarial_review", 0.53, 3),
            call(4, "prerequisites", 0.50, 4),
            call(5, "revise", 0.88, 5, measure_only=True, out=revise_out, truncated=revise_truncated,
                 outcome=revise_outcome, parts=revise_parts)]


def decide(summaries: list[dict[str, Any]]) -> str:
    verdicts = {str(s["run_id"]): E.run_outcome(s, summaries) for s in summaries if not D.voids(s, PREREG)}
    progress = {"tasks": [{"id": PREREG["task"], "approved_tree": "T"}], "budget": {}}
    return D.decide(summaries, verdicts, progress, PREREG, E.HERE / "results-not-written", "T", 0.0, 0.0,
                    date(2026, 12, 9))


def main() -> None:
    prereg = D.load_prereg(E.HERE / "prereg.json")
    expect(prereg["task"] == "V.spike.principle-pair-retest" and "a1_instruction" in prereg["controls"],
           "prereg.json loads with its task and the a1_instruction control")

    # 1. a 0-loop run: the formula uses the loop floor 1.66; rule 3 is judged on the measure-only revise
    s1 = summary("R1", zero_loop_calls())
    comp = H.components(E.strip_measure(s1))
    expect(comp["loop"] == 1.66 and comp["loop_measured"] is False and round(comp["first_pass"], 4) == 1.78,
           "case 1: the measure-only revise is not a loop; the loop is the 1.66 floor")
    expect(H.components(s1)["loop_measured"] is True,
           "case 1: unfiltered, the measure-only revise would count as a loop (A10)")
    expect(E.F(s1, [s1]) == 7.26 and E.run_checks(s1, 0.5)["formula_le_8"] is True,
           "case 1: F = 1.78 + 3 x 1.66 + 0.50 = 7.26 <= 8")
    expect(E.run_checks(s1, 0.5)["extrapolation_fits"] is True and E.run_outcome(s1, [s1]) == "pass",
           "case 1: a run that passes every line is a pass")
    s1o = summary("R1o", zero_loop_calls(revise_out=30000, revise_parts=PARTS_OVER))
    expect(E.run_checks(s1o, 0.5)["extrapolation_fits"] is False and E.run_outcome(s1o, [s1o]) == "fail",
           "case 1: rule 3 is judged on the measure-only revise (over 64,000 fails)")

    # 2. the measure-only revise is truncated at 64,000: rule 2 fails
    s2 = summary("R2", zero_loop_calls(revise_out=BIG, revise_truncated=True, revise_outcome="truncated"),
                 unmeasured=["revise:truncated"])
    expect(E.run_checks(s2, 0.5)["no_notebook_truncation"] is False and E.run_outcome(s2, [s2]) == "fail",
           "case 2: a truncated measure-only revise fails rule 2")

    # 3. (case 1's over-64,000 run is the fail; the fits run passes). Under the cap is not a truncation.
    expect(E.run_checks(s1, 0.5)["no_notebook_truncation"] is True,
           "case 3: 30,000 output tokens is not a truncation")
    # 3b. a valid measure-only revise with no A1 cell is not measurable, so it fails line 3 (not undecided; review B1)
    s3b = summary("R3b", zero_loop_calls(revise_out=30000, revise_parts=PARTS_NO_A1))
    expect(E.run_checks(s3b, 0.5)["extrapolation_fits"] is False and E.run_outcome(s3b, [s3b]) == "fail",
           "case 3b: an unmeasurable valid revise (a1_concepts 0) fails rule 3")

    # 4. rule 4: planned concepts 3 is measured (not void); 0 planned fails rule 4; a control False voids
    s4a = summary("R4a", zero_loop_calls(),
                  final={"a1_concepts_planned": 3, "a1_rule_failures": 0, "arm_invariant": True})
    expect(E.run_checks(s4a, 0.5)["a1_rules_on_M"] is True and D.voids(s4a, PREREG) == [],
           "case 4: 3 planned concepts is measured and rule 4 holds")
    s4b = summary("R4b", zero_loop_calls(),
                  final={"a1_concepts_planned": 0, "a1_rule_failures": 0, "arm_invariant": True})
    expect(E.run_checks(s4b, 0.5)["a1_rules_on_M"] is False and E.run_outcome(s4b, [s4b]) == "fail"
           and D.voids(s4b, PREREG) == [], "case 4: 0 planned concepts fails rule 4 and is not a void")
    s4c = summary("R4c", zero_loop_calls(), controls={"measure_revise": True, "a1_instruction": False})
    expect(D.voids(s4c, PREREG) == ["control:a1_instruction"], "case 4: a1_instruction False voids the run")

    # 4b. the measure-only revise failed (stage_failed): rules 1, 2 and 4 as computed, rule 3 undecided
    calls4d = zero_loop_calls()[:4] + [call(5 + k, "revise", 0.88, 5, measure_only=True,
                                            outcome="output_invalid: ValueError") for k in range(3)]
    s4d = summary("R4d", calls4d, unmeasured=["revise:stage_failed"])
    c4d = E.run_checks(s4d, 0.5)
    expect(c4d["extrapolation_fits"] is None and c4d["stop_completes"] is True and c4d["formula_le_8"] is True
           and c4d["no_notebook_truncation"] is True and c4d["a1_rules_on_M"] is True
           and E.run_outcome(s4d, [s4d]) == "undecided", "case 4b: revise:stage_failed leaves rule 3 undecided")

    # 4e. a non-ok final_measure row is excluded from F (the unfiltered row would set fact_check_max to 5.00)
    s4e = summary("R4e", zero_loop_calls() + [call(6, "fact_check", 5.0, 6, measure_only=True, final_measure=True,
                                                   outcome="output_invalid: ValueError")])
    plain = summary("R4e", zero_loop_calls())
    expect(H.components(E.strip_measure(s4e)) == H.components(E.strip_measure(plain))
           and E.F(s4e, [s4e]) == E.F(plain, [plain]), "case 4e: the non-ok final_measure row is not in F")
    expect(H.components(s4e)["fact_check_max"] == 5.0, "case 4e: unfiltered, the row would count")

    # 5. run 1 fails: the task fails, and decide stops the runs (stop_after_fail)
    expect(E.run_outcome(s1o, [s1o]) == "fail" and decide([s1o]).startswith("done:run R1o fails"),
           "case 5: run 1 fails gives task fail, and decide is done")

    # 6. both pass: task pass; one pass and one undecided: task undecided
    s6a, s6b = summary("R6a", zero_loop_calls()), summary("R6b", zero_loop_calls())
    s6c = summary("R6c", zero_loop_calls()[:4] + [call(5, "revise", 0.88, 5, measure_only=True,
                                                       outcome="output_invalid: ValueError")],
                  unmeasured=["revise:stage_failed"])
    expect(E.task_outcome(["pass", "pass"]) == "pass" and decide([s6a, s6b]) == "done:2 measured runs",
           "case 6: both pass gives task pass")
    expect(E.task_outcome(["pass", "undecided"]) == "undecided" and E.run_outcome(s6c, [s6a, s6c]) == "undecided",
           "case 6: one pass and one undecided gives undecided")
    expect(E.task_outcome(["pass", "fail"]) == "fail" and E.task_outcome(["pass"]) == "undecided",
           "case 6: a fail gives fail; one run alone is undecided")

    # 7. main writes the verdict for a results directory (in a temp dir), with the void run listed as void
    with tempfile.TemporaryDirectory(prefix="pp-retest-dry-") as t:
        res = Path(t) / "results"
        for s in (s6a, s6b, summary("R7v", zero_loop_calls(), controls={"measure_revise": True})):
            (res / str(s["run_id"])).mkdir(parents=True)
            (res / str(s["run_id"]) / "summary.json").write_text(json.dumps(s), encoding="utf-8")
        E.main(res)
        verdict = json.loads((res / f"verdict-{PREREG['tag']}.json").read_text(encoding="utf-8"))
        expect(verdict["task_outcome"] == "pass" and [r["outcome"] for r in verdict["runs"]] == ["pass", "pass", "void"],
               "case 7: main gives task pass with the control-void run listed as void")

    # 8. a budget stop with all-zero usage (usage_missing, prerequisites-cost pipeline.py): the cost bound is judged,
    # a count of 0 is never made, and the reported lists leave the row out
    def zero_usage(row: dict[str, Any], bound: int) -> dict[str, Any]:
        return {**row, "usage_missing": True, "output_tokens": None, "thinking_tokens": None, "output_tokens_max": bound}

    rev8 = zero_loop_calls()
    rev8[4] = zero_usage(rev8[4], 30000)  # PARTS_FITS: the 30,000 bound extrapolates to 30,000 (fits)
    s8a = summary("R8a", rev8)
    expect(E.run_checks(s8a, 0.5)["extrapolation_fits"] is True and E.run_checks(s8a, 0.5)["no_notebook_truncation"]
           is True, "case 8: a zero-usage revise is judged on its bound (30,000 fits, not truncated)")
    rep8a = E.report(s8a, 0.5)
    expect(rep8a["a1_tokens_per_concept"] == [] and rep8a["notebook_output_max"] == 20000,
           "case 8: the zero-usage revise is left out of the reported lists; the draft's 20,000 is the max")
    rev8b = zero_loop_calls()
    rev8b[4] = {**zero_usage(rev8b[4], 30000), "parts": PARTS_OVER}  # the bound extrapolates to 75,000: over 64,000
    s8b = summary("R8b", rev8b)
    expect(E.run_checks(s8b, 0.5)["extrapolation_fits"] is None and E.run_outcome(s8b, [s8b]) == "undecided",
           "case 8b: a bound over the cap is undecided for rule 3, never a fail (the count is not known)")
    draft8 = zero_loop_calls()
    draft8[0] = {**zero_usage(draft8[0], BIG), "truncated": True}  # the pipeline cut it: rule 2 fails
    expect(E.run_checks(summary("R8c", draft8), 0.5)["no_notebook_truncation"] is False,
           "case 8c: a zero-usage notebook call the pipeline cut (truncated) fails rule 2")
    draft8u = zero_loop_calls()
    draft8u[0] = {**zero_usage(draft8u[0], BIG), "truncation_unknown": True}
    expect(E.run_checks(summary("R8d", draft8u), 0.5)["no_notebook_truncation"] is None,
           "case 8d: an unknown truncation of a zero-usage call is undecided for rule 2")

    print(json.dumps({"dry_run": "PASS", "checks": CHECKS["ok"], "network": False, "keychain": False,
                      "spend_usd": 0}))


if __name__ == "__main__":
    main()
