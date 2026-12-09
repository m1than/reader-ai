"""Dry run of the mission-cost spike's decision rules on synthetic summaries ($0; no network, no Keychain, no mission file).

    bash spikes/mission-cost/run.sh --dry-run      (python3 -E dryrun.py)

Covers evaluate.py's rules (pass, fail per rule, undecided on the owner's G2 flags), the control void (driver.voids),
the requires and same_harness_as blocks (driver.decide), the mission preparation refusals (driver.prep, driver._mission)
and the privacy checks (no sha256 and no mission text in the spike's files or its verdict). The mission is synthetic and
written to a temporary directory; the owner's ~/reader-live/mission.md is never opened. Exits non-zero on the first
failed expectation.
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
from datetime import date
from pathlib import Path
from typing import Any

import evaluate as E

H, D = E.H, E.D
PREREG = E.PREREG
HERE = E.HERE
BIG = 64000
PP_TASK = "V.spike.principle-pair-retest"
DIAGRAM_TASK = "V.spike.diagram-cost"
HARNESS_OK = "a403cb4249f5d18354fff88185990a540c63dfb3df62db13ecfde983b1ea3ff5"  # diagram-cost's approved_harness_tree
SYN_OUTCOME = "Synthetic outcome: a team wants a clear course on rate limiting for its own service"
SYN_MISSION = {"outcome": SYN_OUTCOME,
               "use_contexts": [{"where": "Weekly team review", "how": "Applies one lesson to a real incident"}]}
PARTS = {"total": 1000, "a1_cells": 100, "items": 200, "teaches": 10, "a1_concepts": 4}
MISSION_COUNTS = {"keys": ["outcome", "use_contexts"], "outcome_chars": len(SYN_OUTCOME), "use_contexts": 1,
                  "bytes": 300, "far_cases": 2, "far_cases_on_mission": 2}
CHECKS = {"ok": 0}


def expect(cond: bool, what: str) -> None:
    if not cond:
        print(f"DRY RUN FAIL: {what}")
        sys.exit(1)
    CHECKS["ok"] += 1


def refused(fn: Any, *needles: str) -> bool:
    try:
        fn()
    except SystemExit as e:
        return any(n in str(e) for n in needles)
    return False


def call(seq: int, stage: str, usd: float, inv: int, *, loop: int = 0, outcome: str = "ok", out: int = 20000,
         truncated: bool = False, parts: dict[str, int] | None = None) -> dict[str, Any]:
    row: dict[str, Any] = {"seq": seq, "stage": stage, "inv": inv, "loop": loop, "total_cost_usd": usd,
                           "outcome": outcome, "output_tokens": out, "thinking_tokens": 0, "truncated": truncated}
    if parts is not None:
        row["parts"] = parts
    return row


def first_pass(*, draft_out: int = 20000, draft_truncated: bool = False, draft_outcome: str = "ok") -> list[dict[str, Any]]:
    """A run that passes its first pass (draft 1.00, fact_check 0.25, review 0.53), prerequisites 0.50: F = 7.26."""
    return [call(1, "draft", 1.00, 1, out=draft_out, truncated=draft_truncated, outcome=draft_outcome),
            call(2, "fact_check", 0.25, 2), call(3, "adversarial_review", 0.53, 3), call(4, "prerequisites", 0.50, 4)]


def with_loop() -> list[dict[str, Any]]:
    """One loop: revise 2.00 + fact_check 1.00 + review 1.00 (loop 4.00): F = 1.78 + 3 x 4.00 + 0.50 = 14.28 > 8."""
    return first_pass() + [call(5, "revise", 2.00, 5, loop=1, parts=PARTS), call(6, "fact_check", 1.00, 6, loop=1),
                           call(7, "adversarial_review", 1.00, 7, loop=1)]


def summary(run_id: str, calls: list[dict[str, Any]], *, stop: str = "passed",
            controls: dict[str, bool] | None = None, mission: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"run_id": run_id, "prereg": PREREG["tag"], "status": "measured", "stop": stop, "loops": 0,
            "unmeasured": [], "source_sha256": PREREG["source_sha256"], "config_tree": "T", "notebook_cap": BIG,
            "total_cost_usd": round(sum(c["total_cost_usd"] for c in calls), 6), "calls": calls,
            "controls": controls if controls is not None else
            {"mission_sent": True, "far_case_on_mission": True, "a1_instruction": True},
            "final": {"a1_concepts_planned": 4, "a1_rule_failures": 0, "arm_invariant": True},
            "mission": dict(MISSION_COUNTS) if mission is None else mission}


def flags(flagged: int, far: int = 2, by: str = "owner") -> dict[str, Any]:
    return {"flagged": flagged, "far_cases": far, "by": by, "date": "2026-12-10"}


def write_flags(results: Path, run_id: str, body: Any) -> None:
    d = results / run_id
    d.mkdir(parents=True, exist_ok=True)
    (d / "g2-flags.json").write_text(json.dumps(body), encoding="utf-8")


def progress(*, pp_result: str = "pass (both runs pass)", harness: str | None = HARNESS_OK) -> dict[str, Any]:
    return {"tasks": [{"id": PREREG["task"], "approved_tree": "T"},
                      {"id": PP_TASK, "result": pp_result},
                      {"id": DIAGRAM_TASK, "approved_harness_tree": harness}],
            "budget": {"live_runs_usd": 100.0, "spent_usd": 0.0, "ledger": [],
                       "compile_cap_usd": {"usd": 8.0}, "mission_cost_by_agent": "cap $8 from live_runs_usd"}}


def decide_with(pr: dict[str, Any], res: Path, harness: str | None) -> str:
    return D.decide([], {}, pr, PREREG, res, "T", 0.0, 0.0, date(2026, 12, 10),
                    head_harness_tree=harness, changed=lambda c: [])


def case_prereg() -> None:
    p = D.load_prereg(HERE / "prereg.json")
    expect(p["task"] == "V.spike.mission-cost" and p["tag"] == "mission-cost-2026-12-09", "prereg: task and tag")
    expect(p["cfg"] == {"a1": True, "notebook_cap": 64000, "measure_revise": False},
           "prereg: cfg is a1 on, notebook_cap 64000, measure_revise false (B2)")
    expect(p["runs"] == 1 and p["run_cap_usd"] == 8.0 and p["lifetime_cap_usd"] == 8.0 and p["voids_allowed"] == 1,
           "prereg: one run, cap 8, lifetime 8, one void")
    expect(p["controls"] == ["mission_sent", "far_case_on_mission", "a1_instruction"] and p["mission_required"] is True,
           "prereg: the three controls and mission_required")
    expect(p["requires"] == {"task": PP_TASK, "result_prefix": "pass"}, "prereg: requires the pp pass")
    expect(p["same_harness_as"] == DIAGRAM_TASK, "prereg: same_harness_as is diagram-cost (coordinator decision)")
    pp = D.load_prereg(HERE.parent / "principle-pair-retest" / "prereg.json")
    expect(p["inputs"] == pp["inputs"] and p["source_sha256"] == pp["source_sha256"] and p["source_pages"] == 25,
           "prereg: inputs, source sha256 and pages identical to principle-pair-retest's")


def case_rules(tmp: Path) -> None:
    res = tmp / "rules"
    ok = summary("R1", first_pass())
    comp = H.components(ok)
    expect(comp["loop"] == 1.66 and comp["loop_measured"] is False and round(comp["first_pass"], 4) == 1.78,
           "rules: no loop, the 1.66 floor and first pass 1.78")
    expect(E.F(ok, [ok]) == 7.26 and E.run_checks(ok, 0.5, flags(1))["formula_le_8"] is True,
           "rules: F = 1.78 + 3 x 1.66 + 0.50 = 7.26 <= 8")
    write_flags(res, "R1", flags(1))
    expect(E.run_outcome(ok, [ok], res) == "pass", "rules: all lines hold with 1 of 2 far cases flagged: pass")
    write_flags(res, "R1", flags(2))
    expect(E.run_outcome(ok, [ok], res) == "fail", "rules: 2 far cases flagged of 2 is a fail (line 3 is <= 1)")
    expect(E.run_checks(ok, 0.5, flags(2))["owner_flags_le_1"] is False, "rules: owner_flags_le_1 False at 2")

    lp = summary("R4", with_loop())
    expect(E.run_checks(lp, 0.5, flags(0))["formula_le_8"] is False and E.run_outcome(lp, [lp], res) == "fail",
           "rules: a loop that takes F over $8 fails line 1")

    tr = summary("R5", first_pass(draft_out=BIG, draft_truncated=True, draft_outcome="truncated"))
    expect(E.run_checks(tr, 0.5, flags(0))["no_notebook_truncation"] is False and E.run_outcome(tr, [tr], res) == "fail",
           "rules: a draft cut at notebook_cap fails line 2")

    cap = summary("R6", first_pass(), stop="cap")
    expect(E.run_checks(cap, 0.5, flags(0))["stop_completes"] is False and E.run_outcome(cap, [cap], res) == "fail",
           "rules: stop cap fails line 1")

    write_flags(res, "R7", flags(0))
    expect(E.run_outcome(summary("R7", first_pass()), [summary("R7", first_pass())], res) == "pass",
           "rules: flags 0 is a pass")


def case_undecided(tmp: Path) -> None:
    res = tmp / "undecided"
    s = summary("U1", first_pass())
    expect(E.run_outcome(s, [s], res) == "undecided", "undecided: no flags file (the owner has not answered)")
    expect(E.run_checks(s, 0.5, None)["owner_flags_le_1"] is None, "undecided: owner_flags_le_1 None without a file")
    bad = [flags(1, by="agent"), flags(1, far=3), {"flagged": True, "far_cases": 2, "by": "owner", "date": "x"},
           {"flagged": -1, "far_cases": 2, "by": "owner", "date": "x"}, {"flagged": 1, "far_cases": 2, "by": "owner"},
           ["not", "an", "object"]]
    for i, body in enumerate(bad):
        write_flags(res, "U1", body)
        expect(E.run_outcome(s, [s], res) == "undecided", f"undecided: a flags file that is not the owner's answer ({i})")
    write_flags(res, "U1", flags(1))
    expect(E.task_outcome(["pass"]) == "pass" and E.task_outcome([]) == "undecided"
           and E.task_outcome(["pass", "fail"]) == "fail", "undecided: task outcome over one run")


def case_controls() -> None:
    v = summary("C1", first_pass(), controls={"mission_sent": True, "far_case_on_mission": False, "a1_instruction": True})
    expect(D.voids(v, PREREG) == ["control:far_case_on_mission"], "controls: a far case off the mission voids the run")
    m = summary("C2", first_pass(), controls={"mission_sent": True, "far_case_on_mission": True})
    expect(D.voids(m, PREREG) == ["control:a1_instruction"], "controls: a missing a1_instruction voids the run")
    expect(D.voids(summary("C3", first_pass()), PREREG) == [], "controls: all three hold, not void")


def case_main(tmp: Path) -> None:
    res = tmp / "main"
    good = summary("R1", first_pass())
    void = summary("R2", first_pass(), controls={"mission_sent": True, "far_case_on_mission": False,
                                                 "a1_instruction": True})
    for s in (good, void):
        (res / str(s["run_id"])).mkdir(parents=True, exist_ok=True)
        (res / str(s["run_id"]) / "summary.json").write_text(json.dumps(s), encoding="utf-8")
    write_flags(res, "R1", flags(1))
    E.main(res)
    verdict = json.loads((res / f"verdict-{PREREG['tag']}.json").read_text(encoding="utf-8"))
    expect(verdict["task_outcome"] == "pass" and [r["outcome"] for r in verdict["runs"]] == ["pass", "void"],
           "main: the flagged-once run passes and the control-void run is listed as void")
    expect(SYN_OUTCOME not in json.dumps(verdict), "main: the verdict holds no mission text")
    rep = E.report(good, 0.5)
    expect(rep["mission"] == MISSION_COUNTS and round(rep["first_pass_usd"], 4) == 1.78,
           "report: mission counts and first pass")
    expect(SYN_OUTCOME not in json.dumps(rep), "report: no mission text")


def case_decide() -> None:
    with tempfile.TemporaryDirectory(prefix="mission-cost-dec-") as t:
        res = Path(t) / "results"
        expect(decide_with(progress(), res, HARNESS_OK) == "run", "decide: pp passed and the harness is diagram-cost's")
        expect(decide_with(progress(pp_result="fail (run 1)"), res, HARNESS_OK).startswith(
            f"blocked:{PP_TASK} has not passed"), "decide: a pp fail blocks (requires)")
        expect(decide_with(progress(pp_result=""), res, HARNESS_OK).startswith(f"blocked:{PP_TASK} has not passed"),
               "decide: no pp result blocks (requires)")
        expect(decide_with(progress(), res, "a9dd5a4152602fe9ffa24282193cf7dd8fbd702c093062c1c54446a52c3001d0")
               .startswith("blocked:harness tree"), "decide: pp's old harness tree a9dd5a41 blocks (same_harness_as)")
        expect(decide_with(progress(), res, None).startswith("blocked:harness tree"),
               "decide: a missing head harness tree blocks")


def case_prep(tmp: Path) -> None:
    priv = tmp / "private"
    out = tmp / "config.json"
    expect(refused(lambda: D.prep(PREREG, out, "RUN1", "c1", "T", None, None), "mission"),
           "prep: no --mission refuses (mission_required)")
    mf = tmp / "mission.md"
    mf.write_text("# Synthetic mission\n\n```json\n" + json.dumps(SYN_MISSION, ensure_ascii=False) + "\n```\n",
                  encoding="utf-8")
    got = D.prep(PREREG, out, "RUN1", "c1", "T", mf, priv)
    expect(set(got) <= {"config_tree", "mission_keys", "outcome_chars", "use_contexts", "mission_bytes"},
           "prep: prints only counts and the tree")
    expect(SYN_OUTCOME not in json.dumps(got), "prep: printed output holds no mission text")
    expect(json.loads(out.read_text(encoding="utf-8"))["mission"] == SYN_MISSION, "prep: config.json holds the mission")
    digest = hashlib.sha256(mf.read_bytes()).hexdigest()
    expect((priv / "mission.sha256").read_text(encoding="utf-8").strip() == digest,
           "prep: the sha256 goes to the private dir only")

    def bad(obj: Any, name: str) -> Path:
        p = tmp / name
        p.write_text("```json\n" + json.dumps(obj) + "\n```\n", encoding="utf-8")
        return p

    stmt = {**SYN_MISSION, "statement": "x"}
    expect(refused(lambda: D.prep(PREREG, out, "RUN1", "c1", "T", bad(stmt, "stmt.md"), priv), "not allowed"),
           "prep: a mission with a statement key is refused (B3)")
    empty = {"outcome": "", "use_contexts": []}
    expect(refused(lambda: D.prep(PREREG, out, "RUN1", "c1", "T", bad(empty, "empty.md"), priv), "outcome"),
           "prep: an empty outcome is refused")
    long_how = {"outcome": "x", "use_contexts": [{"where": "w", "how": "h" * 201}]}
    expect(refused(lambda: D.prep(PREREG, out, "RUN1", "c1", "T", bad(long_how, "how.md"), priv), "how"),
           "prep: a how over 200 characters is refused")
    first = tmp / "two.md"
    first.write_text("```json\n" + json.dumps(SYN_MISSION) + "\n```\n\n```json\n{ not json\n```\n", encoding="utf-8")
    expect(D._mission(first) == SYN_MISSION, "prep: the first json block is the mission")


def case_privacy(tmp: Path) -> None:
    mf = tmp / "mission.md"
    digest = hashlib.sha256(mf.read_bytes()).hexdigest()
    for path in HERE.rglob("*"):
        if not path.is_file() or "__pycache__" in path.parts or path.name == "dryrun.py":  # this file holds the literal
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        expect(digest not in text and SYN_OUTCOME not in text, f"privacy: {path.name} holds no mission sha256 or text")
    run_sh = (HERE / "run.sh").read_text(encoding="utf-8")
    expect("trap 'rm -rf \"$WORK\"' EXIT" in run_sh, "privacy: run.sh removes its work directory on exit")
    expect("cat \"$MISSION_FILE\"" not in run_sh and "-e MISSION" not in run_sh,
           "privacy: run.sh never prints the mission or passes it in the environment")


def main() -> None:
    case_prereg()
    with tempfile.TemporaryDirectory(prefix="mission-cost-dry-") as t:
        tmp = Path(t)
        mf = tmp / "mission.md"  # the synthetic mission for the privacy checks (the owner's file is never read)
        mf.write_text("```json\n" + json.dumps(SYN_MISSION, ensure_ascii=False) + "\n```\n", encoding="utf-8")
        case_rules(tmp)
        case_undecided(tmp)
        case_controls()
        case_main(tmp)
        case_decide()
        case_prep(tmp)
        case_privacy(tmp)
    print(json.dumps({"dry_run": "PASS", "checks": CHECKS["ok"], "network": False, "keychain": False,
                      "spend_usd": 0}))


if __name__ == "__main__":
    main()
