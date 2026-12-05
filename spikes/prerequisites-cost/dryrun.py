"""Dry run: the whole flow with a fake model on a synthetic source (no network, no Keychain, no book text, $0).

    bash spikes/prerequisites-cost/run.sh --dry-run      (python3 -E dryrun.py)

It drives compile_lesson end to end through scenarios that reach every stop, checks every rule on mutated notebooks,
the report validators, the arms, the evaluator's decision rules and the driver's budget and next-run decisions. Exits
non-zero on the first failed expectation; prints counts.
"""

from __future__ import annotations

import asyncio
import copy
import json
import math
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import driver
import evaluate
import pipeline
import prompts
import rules as R

CHECKS = {"ok": 0}
PRICES = {"claude-opus-5-5": {"input": 4.0, "output": 20.0, "cache_write_1h": 8.0, "cache_read": 0.2},
          "claude-sonnet-5-5": {"input": 2.0, "output": 10.0, "cache_write_1h": 4.0, "cache_read": 0.1}}


def expect(cond: bool, what: str) -> None:
    if not cond:
        print(f"DRY RUN FAIL: {what}")
        sys.exit(1)
    CHECKS["ok"] += 1


# ---------------------------------------------------------------- synthetic material and notebook

def synthetic_source(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for page in (1, 2, 3):
        paras = [f"# Synthetic heading {page}"] + [f"Synthetic paragraph {page}.{k}: placeholder text, no book."
                                                   for k in range(1, 4)]
        (directory / f"p{page:04d}.md").write_text("\n\n".join(paras), encoding="utf-8")


CONCEPTS = ["con:alpha", "con:bravo", "con:charlie", "con:delta", "con:echo"]


def choice(correct: int = 0) -> dict[str, Any]:
    return {"type": "choice", "options": ["option one", "option two", "option six"], "correct": correct}


def notebook() -> dict[str, Any]:
    cells: list[dict[str, Any]] = [
        {"id": "pre", "kind": "diagnostic", "source": "", "routes": {"a": ["e-alpha"]},
         "questions": [{"id": "q1", "text": "Q?", "concepts": ["con:alpha"], "answer": choice()},
                       {"id": "q2", "text": "Q?", "concepts": ["con:echo"], "answer": {"type": "exact",
                                                                                     "values": ["x"]}}]},
        {"id": "route", "kind": "route", "source": "", "source_refs": [{"span": "s1"}]}]
    items: list[dict[str, Any]] = []
    for n, con in enumerate(CONCEPTS):
        slug = con[4:]
        cells.append({"id": f"e-{slug}", "kind": "explain", "source": "text",
                      "claims": [{"id": "c1", "text": "claim", "citations": [{"span": f"s{n + 2}"}]}]})
        if n < 4:
            cells.append({"id": f"pp-{slug}", "kind": "principle_pair", "source": "", "concepts": [con],
                          "skill": "A1", "cases": [{"id": "a", "text": "short case one", "surface": "kitchen"},
                                                   {"id": "b", "text": "short case two", "surface": "harbour"}],
                          "prompt": "What do both share?",
                          "compare": {"id": "cmp", "text": "Shared?", "answer": {"type": "self", "key": "k"}},
                          "principle_item": f"p-{slug}"})
            items += [{"id": f"p-{slug}", "text": "?", "concepts": [con], "answer": choice(1), "skill": "A1",
                       "facet": "principle", "principle": {"text": "principle", "citations": [{"span": "s2"}]}},
                      {"id": f"f-{slug}", "text": "?", "concepts": [con], "answer": choice(2), "skill": "A1",
                       "facet": "far_case", "far_label": "domain"}]
        else:
            items += [{"id": f"i1-{slug}", "text": "?", "concepts": [con], "answer": choice()},
                      {"id": f"i2-{slug}", "text": "?", "concepts": [con],
                       "answer": {"type": "number", "value": 2, "tolerance": 0}}]
    cells += [{"id": "check", "kind": "check", "source": "", "items": items},
              {"id": "card", "kind": "recall", "source": "", "front": "f", "back": "b", "concepts": ["con:alpha"]},
              {"id": "notes", "kind": "notes", "source": ""}]
    return {"teaches": list(CONCEPTS), "cells": cells}


# ---------------------------------------------------------------- the fake model

class Fake:
    """Answers by stage (recognised from the system prompt's instructions); `script[stage]` is a list of behaviours
    consumed per call (the last repeats): ok | bad_nb | unsupported | blocking | truncated | transient | invalid |
    budget_flag | arms."""

    def __init__(self, script: dict[str, list[str]]) -> None:
        self.script = script
        self.n: dict[str, int] = {}
        self.calls: list[tuple[str, float]] = []
        self.extra = 0.0

    @staticmethod
    def stage_of(system: str) -> str:
        for name, text in (("prerequisites", prompts.PREREQUISITES), ("fact_check", prompts.FACT_CHECK),
                           ("adversarial_review", prompts.REVIEW)):
            if system.endswith(text):
                return name
        return "revise" if "You are revising" in system else "draft"

    async def __call__(self, model: str, system: str, user: str, cap: int, budget: float) -> dict[str, Any]:
        stage = self.stage_of(system)
        i = self.n.get(stage, 0)
        self.n[stage] = i + 1
        plan = self.script.get(stage, ["ok"])
        how = plan[min(i, len(plan) - 1)]
        self.calls.append((stage, budget))
        payload = json.loads(user)
        out: Any
        is_error, subtype, stop = False, "success", "end_turn"
        if stage in ("draft", "revise"):
            out = notebook()
            if how == "bad_nb":
                out["cells"][-3]["items"] = [it for it in out["cells"][-3]["items"] if it["id"] != "i2-echo"]
            if how == "arms":
                out["arms"] = {"con:alpha": "pair"}
        elif stage == "fact_check":
            keys = payload["claims"]
            out = {"verdicts": [{"cell": k["cell"], "claim": k["claim"], "verdict": "supported", "spans": ["s2"],
                                 "credibility": 2, "note": "n"} for k in keys]}
            if how == "unsupported":
                out["verdicts"][0].update(verdict="unsupported", spans=[], credibility=4)
        elif stage == "adversarial_review":
            out = {"findings": [{"cell": "e-alpha", "claim": None, "blocking": how == "blocking", "text": "t"}]}
        else:
            t = payload["teaches"]
            out = {"edges": [{"from": t[0], "to": "con:basics", "source": {"span": "s1"}, "reason": "r"},
                             {"from": t[1], "to": t[0], "source": None, "reason": "r"},
                             {"from": t[0], "to": t[1], "source": None, "reason": "cycle"},
                             {"from": t[2], "to": t[2], "source": None, "reason": "self"},
                             {"from": "con:not-taught", "to": t[0], "source": None, "reason": "invalid"}]}
        text = json.dumps(out, ensure_ascii=False)
        out_tokens = math.ceil(len(text) / 2.5)
        if how == "truncated":
            text, out_tokens, stop = text[: len(text) // 2], cap, "max_tokens"
        if how == "transient":
            text, is_error, subtype = "", True, "error_during_execution"
        if how == "invalid":
            text = "not json"
        if how in ("budget_flag", "budget_flag_bad"):
            is_error, subtype = True, "error_max_budget_usd"
        if how == "budget_flag_bad":
            text = text[: len(text) // 2]
        p = PRICES[model]
        in_tokens = math.ceil((len(system) + len(user)) / 2.5)
        cost = (in_tokens * p["cache_write_1h"] + out_tokens * p["output"]) / 1e6
        if how == "dear":
            cost += self.extra
        return {"text": text, "usage": {"input_tokens": 3, "cache_creation_input_tokens": in_tokens,
                                        "output_tokens": out_tokens}, "cost": round(cost, 6), "stop_reason": stop,
                "subtype": subtype, "is_error": is_error, "num_turns": 1, "assistant_messages": 1,
                "thinking_tokens": 0, "wall_s": 0.0}


def config(src: Path, run_id: str, cap: float = 8.0, sha: str | None = None) -> dict[str, Any]:
    import yaml
    catalogue = yaml.safe_load((driver.REPO / "spec/fixtures/SRV-SKILLS/skills.yaml").read_text(encoding="utf-8"))
    return {"run_id": run_id, "commit": "dry-run", "cap_usd": cap, "source_dir": str(src), "source_sha256": sha,
            "lesson": {"id": "SYN", "title": "Synthetic", "sections": ["one"]}, "catalogue": catalogue,
            "pricing": PRICES}


def run(tmp: Path, src: Path, run_id: str, script: dict[str, list[str]], cap: float = 8.0,
        sha: str | None = None, extra: float = 0.0) -> tuple[dict[str, Any], Fake]:
    fake = Fake(script)
    fake.extra = extra
    s = asyncio.run(pipeline.compile_lesson(config(src, run_id, cap, sha), fake, tmp / "results" / run_id,
                                            tmp / "text" / run_id))
    return s, fake


# ---------------------------------------------------------------- the checks

def scenarios(tmp: Path, src: Path) -> list[dict[str, Any]]:
    # 1. three loops (rules, then fact_check, then review fail once each), then passes
    s1, f1 = run(tmp, src, "r1-loops", {"draft": ["bad_nb"], "fact_check": ["unsupported", "ok"],
                                        "adversarial_review": ["blocking", "ok"]})
    expect(s1["status"] == "measured" and s1["stop"] == "passed" and s1["loops"] == 3, "r1 three loops then passed")
    expect([c["stage"] for c in s1["calls"]] == ["draft", "revise", "fact_check", "revise", "fact_check",
                                                  "adversarial_review", "revise", "fact_check",
                                                  "adversarial_review", "prerequisites"], "r1 stage order")
    pr = s1["prerequisites"]
    expect(pr["edges"] == 2 and pr["dropped"] == {"invalid": 1, "self": 1, "duplicate": 0, "cycle": 1,
                                                  "over_cap": 0} and pr["sourced"] == 1, "prerequisites edge check")
    fin = s1["final"]
    expect(fin["a1_rule_failures"] == 0 and fin["a1_concepts_planned"] == 4 and fin["arm_invariant"], "r1 final")
    expect(fin["removed_pair_cells"] == sum(1 for c in CONCEPTS[:4] if R.arm(c, "ps-2026-12-a") == "control"),
           "control pair cells removed")
    lines = (tmp / "results/r1-loops/calls.jsonl").read_text().splitlines()
    expect(len(lines) == len(s1["calls"]), "calls.jsonl has every call")
    expect(all(0.01 <= b for _, b in f1.calls), "max_budget_usd passed to every call")
    # 2. clean first pass, model-written arms dropped
    s2, _ = run(tmp, src, "r2-clean", {"draft": ["arms"]})
    expect(s2["stop"] == "passed" and s2["loops"] == 0, "r2 clean pass")
    # 3. truncated revise: a measured fail, prerequisites not run
    s3, _ = run(tmp, src, "r3-trunc", {"draft": ["bad_nb"], "revise": ["truncated"]})
    expect(s3["status"] == "measured" and s3["stop"] == "truncated" and s3["stop_stage"] == "revise"
           and s3["prerequisites"] is None, "r3 truncation stops the run")
    # 4. persistent provider error: void after 3 attempts
    s4, _ = run(tmp, src, "r4-void", {"fact_check": ["transient"]})
    expect(s4["status"] == "void" and s4["stop"] == "void_provider"
           and sum(1 for c in s4["calls"] if c["stage"] == "fact_check") == 3, "r4 void after 3 attempts")
    # 5. invalid output three times: stage_failed (measured fail)
    s5, _ = run(tmp, src, "r5-invalid", {"adversarial_review": ["invalid"]})
    expect(s5["status"] == "measured" and s5["stop"] == "stage_failed", "r5 stage_failed")
    # 6. invalid once then valid: retried, run passes
    s6, _ = run(tmp, src, "r6-retry", {"fact_check": ["invalid", "ok"]})
    expect(s6["stop"] == "passed" and [c["attempt"] for c in s6["calls"] if c["stage"] == "fact_check"] == [1, 2],
           "r6 retry after output_invalid")
    # 7. review always blocking: loop_limit after 3 loops, prerequisites still measured
    s7, _ = run(tmp, src, "r7-limit", {"adversarial_review": ["blocking"]})
    expect(s7["stop"] == "loop_limit" and s7["loops"] == 3 and s7["prerequisites"] is not None, "r7 loop_limit")
    # 8. tight cap: the loop rule refuses a loop (loop_cap), prerequisites reserved and run
    probe = pipeline.Run(config(src, "probe"), Fake({}), tmp / "probe", tmp / "probe-text")
    nb_chars = len(json.dumps(notebook(), ensure_ascii=False))
    first = sum(c["total_cost_usd"] for c in s7["calls"][:3])
    loop_need = probe.planned(["revise", "fact_check", "adversarial_review", "prerequisites"], nb_chars)
    draft_prompt = len(probe.source) + len(R.PREAMBLE) + len(probe.instructions["draft"]) + 200
    draft_need = probe.reserve("draft", draft_prompt)[0] + probe.planned(
        ["fact_check", "adversarial_review", "prerequisites"], pipeline.STAGES["draft"][1] * 2)
    cap = draft_need + 0.01                        # the draft is admitted ...
    extra = cap - loop_need - first + 0.05         # ... and a dearer draft leaves too little for a loop
    expect(extra > 0, "r8 set-up")
    s8, _ = run(tmp, src, "r8-loopcap", {"draft": ["dear"], "adversarial_review": ["blocking"]}, cap=cap,
                extra=extra)
    expect(s8["stop"] == "loop_cap" and s8["loops"] == 0 and s8["prerequisites"] is not None
           and s8["total_cost_usd"] <= cap, "r8 loop rule refuses, prerequisites run, spend under cap")
    # 9. a cap below the draft's reserve: refused before any spend (void)
    s9, _ = run(tmp, src, "r9-refused", {}, cap=0.05)
    expect(s9["status"] == "void" and s9["total_cost_usd"] == 0 and not s9["calls"], "r9 refused before spend")
    # 10. a budget-flagged but complete response is accepted
    s10, _ = run(tmp, src, "r10-flag", {"fact_check": ["budget_flag"]})
    expect(s10["stop"] == "passed", "r10 complete output under error_max_budget_usd accepted")
    # 11. a budget stop with an incomplete output is a measured cap fail
    s11, _ = run(tmp, src, "r11-budgetstop", {"adversarial_review": ["budget_flag_bad"]})
    expect(s11["status"] == "measured" and s11["stop"] == "budget_stop" and s11["prerequisites"] is None,
           "r11 a budget stop with an incomplete output fails the run")
    # 12. wrong source hash: void before any call
    s12, _ = run(tmp, src, "r12-sha", {}, sha="0" * 64)
    expect(s12["status"] == "void" and s12["stop"] == "source_mismatch" and not s12["calls"], "r12 source hash")
    return [s1, s2, s3, s7, s8]


def rule_cases(policy: dict[str, Any]) -> int:
    base = notebook()
    expect(R.run_rules(base, [], policy) == [], "the synthetic notebook passes every rule")

    def mut(fn: Callable[[dict[str, Any]], None], rule: str) -> None:
        nb = copy.deepcopy(base)
        fn(nb)
        got = {x["rule"] for x in R.run_rules(nb, [], policy)}
        expect(rule in got, f"rule {rule} fires (got {sorted(got)})")

    cell = lambda nb, cid: next(c for c in nb["cells"] if c["id"] == cid)  # noqa: E731
    item = lambda nb, iid: next(i for i in cell(nb, "check")["items"] if i["id"] == iid)  # noqa: E731
    cases: list[tuple[Callable[[dict[str, Any]], None], str]] = [
        (lambda nb: cell(nb, "e-alpha").update(claims=[]), "explain_without_claims"),
        (lambda nb: cell(nb, "e-alpha")["claims"][0].update(citations=[]), "claim_uncited"),
        (lambda nb: nb["cells"].insert(0, {"id": "err", "kind": "erratum", "source": "", "citations": []}),
         "cell_uncited"),
        (lambda nb: nb["cells"].insert(0, {"id": "lab", "kind": "lab", "source": "1"}), "lab_present"),
        (lambda nb: nb.update(teaches=[]), "teaches_invalid"),
        (lambda nb: nb.update(teaches=[f"con:c{k}" for k in range(11)]), "teaches_invalid"),
        (lambda nb: nb.update(teaches=["Con:Bad"]), "teaches_invalid"),
        (lambda nb: cell(nb, "pre")["questions"][0].pop("answer"), "pretest_ungraded"),
        (lambda nb: cell(nb, "pre")["questions"][0].update(concepts=["con:zulu"]), "pretest_concept_untaught"),
        (lambda nb: nb["cells"].append(copy.deepcopy(cell(nb, "check")) | {"id": "check2"}), "check_cell_count"),
        (lambda nb: cell(nb, "check").update(items=cell(nb, "check")["items"] * 3), "check_items_count"),
        (lambda nb: item(nb, "i1-echo").update(concepts=["con:echo", "con:alpha"]), "item_invalid"),
        (lambda nb: item(nb, "i1-echo")["answer"].update(correct=5), "answer_invalid"),
        (lambda nb: item(nb, "i1-echo").update(answer={"type": "self", "key": "k"}), "concept_items_missing"),
        (lambda nb: item(nb, "i1-echo").update(concepts=["con:zulu"]), "check_concept_untaught"),
        (lambda nb: cell(nb, "card").update(concepts=[]), "recall_concepts_invalid"),
        (lambda nb: nb["cells"].remove(cell(nb, "pp-alpha")), "skill_incomplete"),
        (lambda nb: cell(nb, "pp-alpha")["cases"].pop(), "skill_incomplete"),
        (lambda nb: cell(nb, "pp-alpha").update(principle_item="f-alpha"), "skill_incomplete"),
        (lambda nb: cell(nb, "pp-alpha")["cases"][0].update(text="w " * 121), "case_too_long"),
        (lambda nb: item(nb, "p-alpha")["principle"].update(citations=[]), "principle_uncited"),
        (lambda nb: item(nb, "f-alpha").pop("facet"), "facet_items_missing"),
        (lambda nb: item(nb, "f-alpha").update(far_label="other"), "facet_items_missing"),
        (lambda nb: item(nb, "p-alpha")["answer"].update(options=["a", "much longer option"]), "options_unbalanced"),
        (lambda nb: nb["cells"].append(copy.deepcopy(cell(nb, "pp-alpha")) | {"id": "pp-x", "concepts":
                                                                            ["con:echo"]}), "skill_unplanned"),
        (lambda nb: item(nb, "i1-echo").update(facet="principle"), "facet_unplanned"),
        (lambda nb: cell(nb, "check")["items"].append(copy.deepcopy(item(nb, "p-alpha")) | {"id": "p2"}),
         "facet_unplanned"),
    ]
    for fn, rule in cases:
        mut(fn, rule)
    # the A1 cap: with 6 taught concepts the 5th and 6th get no A1 plan
    expect(R.a1_concepts(CONCEPTS + ["con:foxtrot"]) == CONCEPTS[:4], "A1 plan is the first 4 taught concepts")
    # citation stripping (FR-PIPELINE-7) and model-written arms dropped
    raw = copy.deepcopy(base) | {"arms": {"con:alpha": "control"}}
    raw["cells"][2]["claims"][0]["citations"] = [{"span": "s999"}]
    nb, strips, dropped = R.build_notebook(raw, {f"s{k}": 1 for k in range(1, 13)})
    expect(dropped and "arms" not in nb and strips and not nb["cells"][2]["claims"][0]["citations"], "strip + arms")
    expect({"citation_stripped", "claim_uncited"} <= {x["rule"] for x in R.run_rules(nb, strips, policy)},
           "citation_stripped fires")
    return len(cases)


def report_cases() -> None:
    nb = notebook()
    keys = R.claim_keys(nb)
    expect(len(keys) == 5 + 4, "claim keys: 5 explain claims + 4 principle claims")
    aliases = {f"s{k}": 1 for k in range(1, 13)}
    good = {"verdicts": [{"cell": k["cell"], "claim": k["claim"], "verdict": "supported", "spans": ["s2"],
                          "credibility": 2, "note": ""} for k in keys]}
    expect(not R.check_fact_report(good, keys, aliases)["fails"], "a full fact report passes")
    for bad in ({"verdicts": good["verdicts"][1:]}, {"verdicts": good["verdicts"] + good["verdicts"][:1]},
                {"summary": "all fine"}):
        try:
            R.check_fact_report(bad, keys, aliases)
            expect(False, "an incomplete fact report is output_invalid")
        except R.Invalid:
            expect(True, "")
    forced = copy.deepcopy(good)
    forced["verdicts"][0]["spans"] = ["s999"]
    fr = R.check_fact_report(forced, keys, aliases)
    expect(fr["fails"] and fr["forced"] == 1, "supported with an unknown span is forced unsupported")
    try:
        R.check_review({"findings": [{"blocking": "yes", "text": ""}]})
        expect(False, "review item with a non-bool blocking is invalid")
    except R.Invalid:
        expect(True, "")
    f, removed = R.strip_arms(nb, {"salt": "ps-2026-12-a", "arm_skills": ["A1"]})
    expect(R.arm_invariant(f) and R.strip_arms(f, {"salt": "ps-2026-12-a", "arm_skills": ["A1"]})[1] == [],
           "strip_arms invariant and idempotence")
    broken = copy.deepcopy(f)
    ctrl = [c for c in CONCEPTS[:4] if f["arms"][c] == "control"]
    if ctrl:
        broken["cells"].append({"id": "x", "kind": "principle_pair", "concepts": [ctrl[0]]})
        expect(not R.arm_invariant(broken), "a control pair cell on F breaks the invariant")
    expect(R.arm("con:alpha", "s") == R.arm("con:alpha", "s"), "arm is deterministic")


def evaluator_cases(runs: list[dict[str, Any]]) -> None:
    s1, s2, s3, s7, s8 = runs
    v = evaluate.evaluate([s1, s2])
    expect(v["prerequisites_cost"] == "pass" and v["principle_pair_cost"] == "pass", "two good runs pass")
    r2 = next(r for r in v["runs"] if r["run_id"] == "r2-clean")
    expect(not r2["components"]["loop_measured"] and r2["components"]["loop"] == evaluate.LOOP_FLOOR,
           "no loop: ADR-0039's $1.66 floor")
    p_max = max(r["components"]["prerequisites"] for r in v["runs"])
    expect(v["prerequisites_floor_usd"] == p_max, "prerequisites at the larger measured cost")
    r1 = next(r for r in v["runs"] if r["run_id"] == "r1-loops")
    c = r1["components"]
    expect(abs(r1["formula_usd"] - (c["first_pass"] + 3 * c["loop"] + p_max)) < 1e-3, "formula arithmetic")
    expect(evaluate.evaluate([s1])["prerequisites_cost"] == "undecided", "one run decides nothing on a pass")
    v3 = evaluate.evaluate([s1, s3])
    expect(v3["prerequisites_cost"] == "fail" and v3["principle_pair_cost"] == "fail", "a truncated run fails both")
    expect(evaluate.evaluate([s7, s8])["principle_pair_cost"] == "pass", "loop_limit and loop_cap are measured")
    dear = copy.deepcopy(s2)
    dear["calls"][0]["total_cost_usd"] = 3.0
    vd = evaluate.evaluate([s1, dear])
    expect(vd["prerequisites_cost"] == "fail" and not vd["runs"][1]["rules"]["formula_le_8"], "formula > $8 fails")
    big = copy.deepcopy(s2)
    big["calls"][0]["output_tokens"] = 31000
    vb = evaluate.evaluate([s1, big])
    expect(vb["principle_pair_cost"] == "fail" and vb["prerequisites_cost"] == "pass"
           and not vb["runs"][1]["rules"]["extrapolation_fits"], "extrapolation over 32,000 fails A1 only")
    bad = copy.deepcopy(s2)
    bad["final"]["arm_invariant"] = False
    expect(evaluate.evaluate([s1, bad])["principle_pair_cost"] == "fail", "arm invariant fails A1")
    a1bad = copy.deepcopy(s2)
    a1bad["final"]["a1_rule_failures"] = 1
    expect(evaluate.evaluate([s1, a1bad])["principle_pair_cost"] == "fail", "A1 rule failure on M' fails A1")
    x = evaluate.extrapolation(s2["calls"][0])
    expect(x is not None and x["measurable"] and x["a1_tokens_per_concept"] > 0, "A1 tokens per concept measured")


def driver_cases(runs: list[dict[str, Any]]) -> None:
    s1, s2, s3, _, _ = runs
    prog = {"budget": {"live_runs_usd": 66, "spent_usd": 42.68}}
    expect(driver.decide([], prog, 0.0, 0.0) == "run", "budget covers two runs: run")
    low = {"budget": {"live_runs_usd": 66, "spent_usd": 55.0}}
    expect(driver.decide([], low, 0.0, 0.0).startswith("blocked:live_runs_usd"), "below $16 left: refused")
    expect(driver.decide([s1], prog, 9.0, 4.0).startswith("blocked:"), "lifetime cap blocks a run")
    expect(driver.decide([s3], prog, 3.0, 3.0).startswith("done:run 1 fails both"), "run 1 failing both ends")
    expect(driver.decide([s1, s2], prog, 6.0, 6.0).startswith("done:two"), "two measured runs: done")
    void = {"run_id": "v", "status": "void", "stop": "void_provider", "total_cost_usd": 1.0, "calls": []}
    expect(driver.decide([void, void], prog, 2.0, 2.0).startswith("blocked:2 void"), "a second void blocks")
    expect(driver.decide([void, s1], prog, 5.0, 5.0) == "run", "one void is re-run")


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="prereq-cost-dry-") as t:
        tmp = Path(t)
        src = tmp / "source"
        synthetic_source(src)
        runs = scenarios(tmp, src)
        n_rules = rule_cases(R.a1_policy(config(src, "x")["catalogue"]))
        report_cases()
        evaluator_cases(runs)
        driver_cases(runs)
        n_runs = len(list((tmp / "results").iterdir()))
        n_calls = sum(len(json.loads(p.read_text())["calls"]) for p in (tmp / "results").glob("*/summary.json"))
    print(json.dumps({"dry_run": "PASS", "checks": CHECKS["ok"], "fake_runs": n_runs, "fake_model_calls": n_calls,
                      "rule_mutations": n_rules, "network": False, "keychain": False, "spend_usd": 0}))


if __name__ == "__main__":
    main()
