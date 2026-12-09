"""Dry run: the whole flow with a fake model on a synthetic source (no network, no Keychain, no book text, $0).

    bash spikes/prerequisites-cost/run.sh --dry-run      (python3 -E dryrun.py)

It drives compile_lesson end to end through scenarios that reach every stop, checks every rule on mutated notebooks,
fuzzes the validators with wrongly typed values, checks the report validators, the arms, the evaluator's decision
rules and the driver's budget, spend, close and next-run decisions. Exits non-zero on the first failed expectation;
prints counts.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import importlib.util
import json
import math
import random
import sys
import tempfile
import traceback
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
SALT = {"salt": "ps-2026-12-a", "arm_skills": ["A1"]}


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


def notebook(a1: bool = True) -> dict[str, Any]:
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
        if n < 4 and a1:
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
    consumed per call (the last repeats): ok | bad_nb | arms | unsupported | blocking | truncated | transient |
    invalid | budget_flag | budget_flag_bad | budget_recovery | budget_zero_usage | zero_usage_success | dear | hang.
    `extra` is added to the cost of dear, dear_edit and budget_zero_usage."""

    def __init__(self, script: dict[str, list[str]], extra: float = 0.0, thinking: int | None = 0,
                 a1: bool = True, dia: bool = False) -> None:
        self.script, self.extra, self.thinking, self.a1, self.dia = script, extra, thinking, a1, dia
        self.n: dict[str, int] = {}
        self.calls: list[tuple[str, float, str]] = []
        self.caps: list[tuple[str, int, str]] = []   # (stage, max_output_tokens, system prompt) per call
        self.payloads: list[tuple[str, dict[str, Any]]] = []  # (stage, user JSON) per call

    @staticmethod
    def stage_of(system: str) -> str:
        # `in`, not endswith: the diagram instructions (cfg `diagrams`) are appended after a stage's text
        for name, text in (("prerequisites", prompts.PREREQUISITES), ("fact_check", prompts.FACT_CHECK),
                           ("adversarial_review", prompts.REVIEW), ("adversarial_review", prompts.REVIEW_NO_A1)):
            if text in system:
                return name
        return "revise" if "You are revising" in system else "draft"

    async def __call__(self, model: str, system: str, user: str, cap: int, budget: float) -> dict[str, Any]:
        stage = self.stage_of(system)
        i = self.n.get(stage, 0)
        self.n[stage] = i + 1
        plan = self.script.get(stage, ["ok"])
        how = plan[min(i, len(plan) - 1)]
        self.calls.append((stage, budget, system.split("\n", 1)[0]))
        self.caps.append((stage, cap, system))
        if how == "hang":
            await asyncio.sleep(5)
        payload = json.loads(user)
        self.payloads.append((stage, payload))
        out: Any
        is_error, subtype, stop, messages = False, "success", "end_turn", 1
        if stage in ("draft", "revise"):
            out = diagram_notebook() if self.dia else notebook(self.a1)
            if how in ("edit", "dear_edit"):  # a revision that differs from the last one (a new notebook hash)
                out["cells"][0]["source"] = f"revised {self.n[stage]}"
            if how == "bare_bad":  # no diagram, no edge claim, and the rule failure of bad_nb
                out["diagrams"] = []
                for c in out["cells"]:
                    c.pop("diagram", None)
                out["cells"][-3]["items"] = [it for it in out["cells"][-3]["items"]
                                             if it["id"] != "i2-echo" and it.get("answer", {}).get("type") != "graph"]
            if how == "pair":   # an A1 cell in a run without A1: the rules flag it (skill_unplanned)
                out = notebook(self.a1)
                out["cells"].insert(3, copy.deepcopy(next(c for c in notebook()["cells"]
                                                          if c["kind"] == "principle_pair")))
            if how == "bad_nb":
                out["cells"][-3]["items"] = [it for it in out["cells"][-3]["items"] if it["id"] != "i2-echo"]
            if how == "arms":
                out["arms"] = {"con:alpha": "pair"}
            if how in ("mission", "mission_bare"):  # the drafter obeys A11: far cases on the mission surface, marked
                for c in out["cells"]:
                    if c["kind"] == "check":
                        far = [it for it in c["items"] if it.get("facet") == "far_case"]
                        for k, it in enumerate(far):
                            it["far_label"] = "context"
                            if not (how == "mission_bare" and k == 0):
                                it["mission"] = True
        elif stage == "fact_check":
            keys = payload["claims"]
            out = {"verdicts": [{"cell": k["cell"], "claim": k["claim"], "verdict": "supported", "spans": ["s2"],
                                 "credibility": 2, "note": "n"} for k in keys]}
            if how == "unsupported":
                out["verdicts"][0].update(verdict="unsupported", spans=[], credibility=4)
            if how == "edge_unsupported":  # the first diagram edge is judged unsupported
                for v in out["verdicts"]:
                    if v["cell"].startswith("diagram:"):
                        v.update(verdict="unsupported", spans=[], credibility=4)
                        break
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
        if how in ("budget_flag", "budget_flag_bad", "budget_recovery", "budget_zero_usage"):
            is_error, subtype = True, "error_max_budget_usd"
        if how == "budget_zero_usage":  # the CLI's budget stop as measured: a complete answer, two messages, zero usage
            messages = 2
        if how in ("budget_flag_bad", "budget_recovery"):
            text = text[: len(text) // 2]
        if how == "budget_flag_bad":
            messages = 2   # a thinking block and a text block: one response, two assistant messages
        if how == "budget_recovery":
            messages, out_tokens = 3, cap + 500   # the result's usage sums the recovery requests
        if how == "noresult":
            return {"text": "", "usage": {}, "cost": None, "stop_reason": None, "subtype": None, "is_error": True,
                    "num_turns": None, "assistant_messages": 0, "thinking_tokens": None, "wall_s": 0.0}
        p = PRICES[model]
        in_tokens = math.ceil((len(system) + len(user)) / 2.5)
        cost = (in_tokens * p["cache_write_1h"] + out_tokens * p["output"]) / 1e6
        if how in ("dear", "dear_edit", "budget_zero_usage"):
            cost += self.extra
        usage = ({"input_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
                  "output_tokens": 0, "inference_geo": ""} if how in ("budget_zero_usage", "zero_usage_success") else
                 {"input_tokens": 3, "cache_creation_input_tokens": in_tokens, "output_tokens": out_tokens})
        return {"text": text, "usage": usage, "cost": round(cost, 6), "stop_reason": stop,
                "subtype": subtype, "is_error": is_error, "num_turns": 1, "assistant_messages": messages,
                "thinking_tokens": self.thinking, "wall_s": 0.0}


def config(src: Path, run_id: str, cap: float = 8.0, sha: str | None = None,
           remeasure: bool = False, diagrams: int = 0, measure: bool = False,
           mission: dict[str, Any] | None = None) -> dict[str, Any]:
    """The 2026-12-05 configuration, or with `remeasure` the keys driver.prep adds for the re-measure, or with
    `diagrams` the cfg key of ADR-0047 D2 (absent when 0), or with `measure` the cfg key `measure_revise` (ADR-0044
    D8 rule 3; absent when False)."""
    import yaml
    catalogue = yaml.safe_load((driver.REPO / "spec/fixtures/SRV-SKILLS/skills.yaml").read_text(encoding="utf-8"))
    cfg = {"run_id": run_id, "commit": "dry-run", "cap_usd": cap, "source_dir": str(src), "source_sha256": sha,
           "lesson": {"id": "SYN", "title": "Synthetic", "sections": ["one"]}, "catalogue": catalogue,
           "pricing": PRICES}
    if remeasure:
        cfg |= {"prereg": driver.PREREG, "a1": driver.A1, "notebook_cap": driver.NOTEBOOK_CAP}
    if diagrams:
        cfg["diagrams"] = diagrams
    if measure:
        cfg["measure_revise"] = True
    if mission is not None:
        cfg["mission"] = mission
    return cfg


def run(tmp: Path, src: Path, run_id: str, script: dict[str, list[str]], cap: float = 8.0,
        sha: str | None = None, extra: float = 0.0, thinking: int | None = 0,
        remeasure: bool = False, diagrams: int = 0, measure: bool = False,
        mission: dict[str, Any] | None = None) -> tuple[dict[str, Any], Fake]:
    fake = Fake(script, extra, thinking, a1=not remeasure, dia=diagrams > 0)
    s = asyncio.run(pipeline.compile_lesson(config(src, run_id, cap, sha, remeasure, diagrams, measure, mission), fake,
                                            tmp / "results" / run_id, tmp / "text" / run_id))
    return s, fake


def stages(s: dict[str, Any]) -> list[str]:
    return [c["stage"] for c in s["calls"]]


# ---------------------------------------------------------------- the checks

def scenarios(tmp: Path, src: Path) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    # three loops (rules, then fact_check, then review fail once each), then passes
    s, f = run(tmp, src, "r01-loops", {"draft": ["bad_nb"], "fact_check": ["unsupported", "ok"],
                                       "adversarial_review": ["blocking", "ok"]})
    expect(s["status"] == "measured" and s["stop"] == "passed" and s["loops"] == 3, "r01 three loops then passed")
    expect(stages(s) == ["draft", "revise", "fact_check", "revise", "fact_check", "adversarial_review", "revise",
                         "fact_check", "adversarial_review", "prerequisites"], "r01 stage order (FR-PIPELINE-5)")
    pr = s["prerequisites"]
    expect(pr["edges"] == 2 and pr["dropped"] == {"invalid": 1, "self": 1, "duplicate": 0, "cycle": 1,
                                                  "over_cap": 0} and pr["sourced"] == 1, "prerequisites edge check")
    fin = s["final"]
    expect(fin["a1_rule_failures"] == 0 and fin["a1_concepts_planned"] == 4 and fin["arm_invariant"], "r01 final")
    expect(fin["removed_pair_cells"] == sum(1 for c in CONCEPTS[:4] if R.arm(c, SALT["salt"]) == "control"),
           "control pair cells removed")
    rows = [json.loads(x) for x in (tmp / "results/r01-loops/calls.jsonl").read_text().splitlines()]
    expect(sum(1 for r in rows if r.get("intent")) == len(s["calls"]) == sum(1 for r in rows if not r.get("intent")),
           "an intent row precedes every call")
    expect(abs(driver.spent_in(tmp / "results/r01-loops") - s["total_cost_usd"]) < 1e-6, "spent_in = summary")
    expect(all(0.01 <= b for _, b, _ in f.calls), "max_budget_usd passed to every call")
    expect({h for _, _, h in f.calls} == {"Compile run r01-loops."}, "per-run first line (cold cache across runs)")
    out["loops"] = s
    # clean first pass, model-written arms dropped, thinking not reported
    s, _ = run(tmp, src, "r02-clean", {"draft": ["arms"]}, thinking=None)
    expect(s["stop"] == "passed" and s["loops"] == 0, "r02 clean pass")
    out["clean"] = s
    # truncated revise: measured; fact_check, review and prerequisites still measured on the last valid notebook
    s, _ = run(tmp, src, "r03-trunc", {"draft": ["bad_nb"], "revise": ["truncated"]})
    expect(s["status"] == "measured" and s["stop"] == "truncated" and s["stop_stage"] == "revise"
           and stages(s) == ["draft", "revise", "fact_check", "adversarial_review", "prerequisites"],
           "r03 truncation: measurement-only checks and prerequisites")
    out["trunc"] = s
    # a provider error, even one followed by a good answer: void at once, never retried into the formula
    s, _ = run(tmp, src, "r04-void", {"fact_check": ["transient", "ok"]})
    expect(s["status"] == "void" and s["stop"] == "void_provider"
           and sum(1 for c in s["calls"] if c["stage"] == "fact_check") == 1 and s["prerequisites"] is None,
           "r04 a provider error voids the run at once")
    # a call with no result: booked at its bound for the caps, and the run is void
    s, _ = run(tmp, src, "r04b-noresult", {"adversarial_review": ["noresult"]})
    nr = [c for c in s["calls"] if c["stage"] == "adversarial_review"]
    expect(s["status"] == "void" and len(nr) == 1 and nr[0]["cost_assumed"]
           and nr[0]["total_cost_usd"] == nr[0]["bound_usd"]
           and abs(driver.spent_in(tmp / "results/r04b-noresult") - s["total_cost_usd"]) < 1e-6,
           "r04b a result-less call: booked at its bound, run void")
    expect(evaluate.evaluate([s])["measured_runs"] == 0, "an assumed cost never reaches the formula")
    # invalid output three times: stage_failed (measured fail)
    s, _ = run(tmp, src, "r05-invalid", {"adversarial_review": ["invalid"]})
    expect(s["status"] == "measured" and s["stop"] == "stage_failed", "r05 stage_failed")
    out["failed"] = s
    # invalid once then valid: retried, the run passes
    s, _ = run(tmp, src, "r06-retry", {"fact_check": ["invalid", "ok"]})
    expect(s["stop"] == "passed" and [c["attempt"] for c in s["calls"] if c["stage"] == "fact_check"] == [1, 2],
           "r06 retry after output_invalid")
    # review always blocking: loop_limit after 3 loops, prerequisites still measured
    s, _ = run(tmp, src, "r07-limit", {"adversarial_review": ["blocking"]})
    expect(s["stop"] == "loop_limit" and s["loops"] == 3 and s["prerequisites"] is not None, "r07 loop_limit")
    out["limit"] = s
    # tight cap: the loop rule refuses a loop (loop_cap), prerequisites reserved and run
    probe = pipeline.Run(config(src, "probe"), Fake({}), tmp / "probe", tmp / "probe-text")
    n = len(json.dumps(notebook(), ensure_ascii=False))
    first = sum(c["total_cost_usd"] for c in out["limit"]["calls"][:3])
    loop_need = probe.planned(["revise", "fact_check", "adversarial_review", "prerequisites"], n)
    draft_prompt = len(probe.head) + len(probe.source) + len(R.PREAMBLE) + len(probe.instructions["draft"]) + 200
    draft_need = probe.reserve("draft", draft_prompt)[0] + probe.planned(
        ["fact_check", "adversarial_review", "prerequisites"], pipeline.STAGES["draft"][1] * 2)
    cap = draft_need + 0.01
    extra = cap - loop_need - first + 0.05
    expect(extra > 0, "r08 set-up")
    s, _ = run(tmp, src, "r08-loopcap", {"draft": ["dear"], "adversarial_review": ["blocking"]}, cap=cap,
               extra=extra)
    expect(s["stop"] == "loop_cap" and s["loops"] == 0 and s["prerequisites"] is not None
           and s["total_cost_usd"] <= cap, "r08 loop rule refuses, prerequisites run, spend under cap")
    out["loopcap"] = s
    # the review refused inside a pass (budget_refused): the measurement-only review is refused too -> unmeasured
    r_rev = probe.planned(["adversarial_review"], n)
    r_pre = probe.planned(["prerequisites"], n)
    spent_draft = out["clean"]["calls"][0]["total_cost_usd"]
    fc_cost = out["clean"]["calls"][1]["total_cost_usd"]
    extra = cap - spent_draft - fc_cost - r_pre - r_rev / 2
    s, _ = run(tmp, src, "r09-refused", {"fact_check": ["dear"]}, cap=cap, extra=extra)
    expect(s["stop"] == "budget_refused" and s["stop_stage"] == "adversarial_review" and s["prerequisites"]
           and s["unmeasured"] == ["adversarial_review:refused"] and s["total_cost_usd"] <= cap,
           "r09 budget_refused: review unmeasured, prerequisites run")
    out["refused"] = s
    # a call that overran its estimate leaves too little for prerequisites: `cap` (measured fail)
    extra = cap - spent_draft - fc_cost - r_pre / 2
    s, _ = run(tmp, src, "r10-cap", {"adversarial_review": ["dear"]}, cap=cap, extra=extra)
    expect(s["stop"] == "cap" and s["stop_stage"] == "prerequisites", "r10 prerequisites refused: cap")
    out["cap"] = s
    # a cap below the draft's reserve: refused before any spend (void)
    s, _ = run(tmp, src, "r11-refused-draft", {}, cap=0.05)
    expect(s["status"] == "void" and s["total_cost_usd"] == 0 and not s["calls"], "r11 refused before spend")
    # a complete output under error_max_budget_usd is accepted
    s, _ = run(tmp, src, "r12-flag", {"fact_check": ["budget_flag"]})
    expect(s["stop"] == "passed", "r12 complete output under error_max_budget_usd accepted")
    # a budget-flagged invalid single response is output_invalid (retried), not a stop
    s, _ = run(tmp, src, "r13-flagbad", {"adversarial_review": ["budget_flag_bad", "ok"]})
    expect(s["stop"] == "passed" and [c["outcome"].split(":")[0] for c in s["calls"]
                                      if c["stage"] == "adversarial_review"] == ["output_invalid", "ok"],
           "r13 budget-flagged invalid output retried")
    # the budget stopping a recovery (summed output past the cap, incomplete output): truncated
    s, _ = run(tmp, src, "r14-recovery", {"draft": ["ok"], "fact_check": ["budget_recovery"]})
    expect(s["stop"] == "truncated" and s["stop_stage"] == "fact_check"
           and s["unmeasured"] == ["fact_check:truncated"]
           and stages(s) == ["draft", "fact_check", "adversarial_review", "prerequisites"],
           "r14 budget-stopped recovery = truncated; the cut check is not re-run")
    # the same on a revise: the row is flagged truncated, so principle-pair-cost fails
    s, _ = run(tmp, src, "r17-revrecovery", {"draft": ["bad_nb"], "revise": ["budget_recovery"]})
    rv = [c for c in s["calls"] if c["stage"] == "revise"]
    expect(s["stop"] == "truncated" and rv and rv[0]["truncated"], "r17 budget-stopped revise flagged truncated")
    out["revrecovery"] = s
    # three invalid prerequisites outputs: stage_failed, fails both
    s, _ = run(tmp, src, "r18-preinvalid", {"prerequisites": ["invalid"]})
    expect(s["status"] == "measured" and s["stop"] == "stage_failed" and s["stop_stage"] == "prerequisites",
           "r18 stage_failed in prerequisites")
    out["prefailed"] = s
    # an output_invalid retry in pass 0: the first pass pays both attempts; loops use their own checks
    out["retry"] = json.loads((tmp / "results/r06-retry/summary.json").read_text())
    # a hung call: timeout, booked at its bound, void at once
    saved = pipeline.CALL_TIMEOUT_S
    pipeline.CALL_TIMEOUT_S = 0.05
    try:
        s, _ = run(tmp, src, "r15-hang", {"prerequisites": ["hang"]})
    finally:
        pipeline.CALL_TIMEOUT_S = saved
    hung = [c for c in s["calls"] if c["stage"] == "prerequisites"]
    expect(s["stop"] == "void_provider" and len(hung) == 1 and all(c["cost_assumed"] and c["total_cost_usd"] ==
                                                                   c["bound_usd"] for c in hung),
           "r15 a timeout is booked at its bound, run void")
    # wrong source hash: void before any call
    s, _ = run(tmp, src, "r16-sha", {}, sha="0" * 64)
    expect(s["status"] == "void" and s["stop"] == "source_mismatch" and not s["calls"], "r16 source hash")
    return out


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
        (lambda nb: cell(nb, "e-alpha")["claims"][0].update(id=["c1"]), "claim_invalid"),
        (lambda nb: nb["cells"].insert(0, {"id": "err", "kind": "erratum", "source": "", "citations": []}),
         "cell_uncited"),
        (lambda nb: nb["cells"].insert(0, {"id": "lab", "kind": "lab", "source": "1"}), "lab_present"),
        (lambda nb: nb.update(teaches=[]), "teaches_invalid"),
        (lambda nb: nb.update(teaches=[f"con:c{k}" for k in range(11)]), "teaches_invalid"),
        (lambda nb: nb.update(teaches=["Con:Bad"]), "teaches_invalid"),
        (lambda nb: nb.update(teaches=[{"id": "con:alpha"}]), "teaches_invalid"),
        (lambda nb: cell(nb, "pre")["questions"][0].pop("answer"), "pretest_ungraded"),
        (lambda nb: cell(nb, "pre")["questions"][0].update(concepts=["con:zulu"]), "pretest_concept_untaught"),
        (lambda nb: nb["cells"].append(copy.deepcopy(cell(nb, "check")) | {"id": "check2"}), "check_cell_count"),
        (lambda nb: cell(nb, "check").update(items=cell(nb, "check")["items"] * 3), "check_items_count"),
        (lambda nb: item(nb, "i1-echo").update(concepts=["con:echo", "con:alpha"]), "item_invalid"),
        (lambda nb: item(nb, "i1-echo")["answer"].update(correct=5), "answer_invalid"),
        (lambda nb: item(nb, "i1-echo").update(answer={"type": "self", "key": "k"}), "concept_items_missing"),
        (lambda nb: item(nb, "i1-echo").update(concepts=["con:zulu"]), "check_concept_untaught"),
        (lambda nb: cell(nb, "card").update(concepts=[]), "recall_concepts_invalid"),
        (lambda nb: cell(nb, "card").update(concepts=[{"x": 1}]), "recall_concepts_invalid"),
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
    expect(R.a1_concepts(CONCEPTS + ["con:foxtrot"]) == CONCEPTS[:4], "A1 plan is the first 4 taught concepts")
    odd_items = copy.deepcopy(base)
    next(c for c in odd_items["cells"] if c["id"] == "check")["items"] = 5
    expect(R.part_chars(odd_items)["n_items"] == 0
           and "concept_items_missing" in {x["rule"] for x in R.run_rules(odd_items, [], policy)},
           "a non-list items value is a rule failure, never a crash")
    raw = copy.deepcopy(base) | {"arms": {"con:alpha": "control"}}
    raw["cells"][2]["claims"][0]["citations"] = [{"span": "s999"}, {"span": ["s1", "s2"]}]
    nb, strips, dropped = R.build_notebook(raw, {f"s{k}": 1 for k in range(1, 13)})
    expect(dropped and "arms" not in nb and len(strips) == 2 and not nb["cells"][2]["claims"][0]["citations"],
           "citations of unknown or malformed aliases stripped; model-written arms dropped")
    expect({"citation_stripped", "claim_uncited"} <= {x["rule"] for x in R.run_rules(nb, strips, policy)},
           "citation_stripped fires")
    return len(cases)


def fuzz(policy: dict[str, Any], rounds: int = 400) -> int:
    """Wrongly typed values anywhere in a notebook or a report: the validators raise Invalid or report a rule
    failure, never another exception (a crash after a paid call would void the run)."""
    rng = random.Random(20261205)
    odd: list[Any] = [None, 7, 1.5, True, "x", [], ["s1", "s2"], {}, {"id": "con:alpha"}, [{"a": 1}]]
    aliases = {f"s{k}": 1 for k in range(1, 13)}

    def paths(x: Any, at: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
        found = [at] if at else []
        if isinstance(x, dict):
            for k, v in x.items():
                found += paths(v, at + (k,))
        elif isinstance(x, list):
            for k, v in enumerate(x):
                found += paths(v, at + (k,))
        return found

    def poke(x: Any) -> Any:
        y = copy.deepcopy(x)
        target = rng.choice(paths(y))
        holder = y
        for k in target[:-1]:
            holder = holder[k]
        holder[target[-1]] = rng.choice(odd)
        return y

    nb = notebook()
    keys = R.claim_keys(nb)
    report = {"verdicts": [{"cell": k["cell"], "claim": k["claim"], "verdict": "supported", "spans": ["s2"],
                            "credibility": 2, "note": ""} for k in keys]}
    edges = {"edges": [{"from": "con:alpha", "to": "con:basics", "source": {"span": "s1"}, "reason": "r"}]}
    for _ in range(rounds):
        for fn in (lambda: R.run_rules(*R.build_notebook(poke(nb), aliases)[:2], policy),
                   lambda: R.check_fact_report(poke(report), keys, aliases),
                   lambda: R.check_review(poke({"findings": [{"cell": "c", "blocking": True, "text": "t"}]})),
                   lambda: R.check_prerequisites(poke(edges), CONCEPTS, aliases),
                   lambda: R.arm_invariant(R.strip_arms(R.build_notebook(poke(nb), aliases)[0], SALT)[0]),
                   lambda: R.part_chars(R.build_notebook(poke(nb), aliases)[0]),
                   lambda: R.claim_keys(R.build_notebook(poke(nb), aliases)[0])):
            try:
                fn()
            except R.Invalid:
                pass
            except Exception as e:  # noqa: BLE001
                where = traceback.extract_tb(e.__traceback__)[-1]
                expect(False, f"fuzz: {type(e).__name__}: {e} at {Path(where.filename).name}:{where.lineno}")
        CHECKS["ok"] += 1
    return rounds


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
    f, _ = R.strip_arms(nb, SALT)
    expect(R.arm_invariant(f) and R.strip_arms(f, SALT)[1] == [], "strip_arms invariant and idempotence")
    broken = copy.deepcopy(f)
    ctrl = [c for c in CONCEPTS[:4] if f["arms"][c] == "control"]
    if ctrl:
        broken["cells"].append({"id": "x", "kind": "principle_pair", "concepts": [ctrl[0]]})
        expect(not R.arm_invariant(broken), "a control pair cell on F breaks the invariant")


def evaluator_cases(s: dict[str, dict[str, Any]]) -> None:
    v = evaluate.evaluate([s["loops"], s["limit"]])
    expect(v["prerequisites_cost"] == "pass" and v["principle_pair_cost"] == "pass", "two good runs pass both")
    r1 = next(r for r in v["runs"] if r["run_id"] == "r01-loops")
    c = r1["components"]
    p_max = max(r["components"]["prerequisites"] for r in v["runs"])
    expect(v["prerequisites_floor_usd"] == p_max, "prerequisites at the larger measured cost")
    expect(abs(r1["formula_usd"] - (c["first_pass"] + 3 * c["loop"] + p_max)) < 1e-3, "formula arithmetic")
    vc = evaluate.evaluate([s["loops"], s["clean"]])
    rc = next(r for r in vc["runs"] if r["run_id"] == "r02-clean")
    expect(not rc["components"]["loop_measured"] and rc["components"]["loop"] == evaluate.LOOP_FLOOR,
           "no loop: ADR-0039's $1.66 floor")
    expect(vc["prerequisites_cost"] == "pass" and vc["principle_pair_cost"] == "undecided"
           and rc["checks"]["extrapolation_fits"] is None, "no revise: the extrapolation is undecided")
    expect(rc["extrapolation"] and not rc["extrapolation"][0]["thinking_known"], "thinking unknown: all output")
    expect(evaluate.evaluate([s["loops"]])["prerequisites_cost"] == "undecided", "one run decides no pass")
    vt = evaluate.evaluate([s["loops"], s["trunc"]])
    rt = next(r for r in vt["runs"] if r["run_id"] == "r03-trunc")
    expect(vt["principle_pair_cost"] == "fail" and rt["prerequisites_cost"] == "pass" and rt["formula_usd"],
           "truncation fails A1 only; the formula is still measured")
    expect(rt["components"]["revise_max"] > 0, "the truncated revise's cost is the loop's revise")
    for key in ("failed", "cap", "prefailed"):
        vf = evaluate.evaluate([s["loops"], s[key]])
        expect(vf["prerequisites_cost"] == "fail" and vf["principle_pair_cost"] == "fail", f"{key} fails both")
    vrr = evaluate.evaluate([s["loops"], s["revrecovery"]])
    expect(vrr["principle_pair_cost"] == "fail" and vrr["runs"][1]["checks"]["no_notebook_truncation"] is False,
           "a budget-stopped revise fails principle-pair-cost")
    # first pass from its own calls; an output_invalid retry is paid once, in its own pass only
    cr = evaluate.components(s["retry"])
    fc_attempts = sum(c["total_cost_usd"] for c in s["retry"]["calls"] if c["stage"] == "fact_check")
    expect(abs(cr["first_fact_check"] - fc_attempts) < 1e-9, "pass 0's fact_check = both attempts")
    cl = evaluate.components(s["loops"])
    calls = s["loops"]["calls"]

    def cost(stage: str, loop: int) -> float | None:
        got = [c["total_cost_usd"] for c in calls if c["stage"] == stage and c["loop"] == loop]
        return sum(got) if got else None
    manual = []
    for k in (1, 2, 3):
        fc = cost("fact_check", k) or cl["fact_check_max"]
        rv = cost("adversarial_review", k) or cl["review_max"]
        manual.append(cost("revise", k) + fc + rv)
    expect(abs(cl["loop"] - max(manual)) < 1e-9 and cl["loop_composed_max_reported"] >= cl["loop"] - 1e-9,
           "loop = the largest observed loop; the composed maximum is reported beside it")
    vr = evaluate.evaluate([s["loops"], s["refused"]])
    expect(vr["prerequisites_cost"] == "undecided", "an unmeasured review leaves the formula undecided")
    expect(evaluate.evaluate([s["limit"], s["loopcap"]])["prerequisites_cost"] == "pass", "loop_cap is measured")
    dear = copy.deepcopy(s["limit"])
    dear["calls"][0]["total_cost_usd"] = 7.9
    vd = evaluate.evaluate([s["loops"], dear])
    expect(vd["prerequisites_cost"] == "fail" and vd["runs"][1]["checks"]["formula_le_8"] is False,
           "formula > $8 fails")
    big = copy.deepcopy(s["limit"])
    for call in big["calls"]:
        if call["stage"] == "revise":
            call["output_tokens"] = 31000
    vb = evaluate.evaluate([s["loops"], big])
    expect(vb["principle_pair_cost"] == "fail" and vb["prerequisites_cost"] == "pass"
           and vb["runs"][1]["checks"]["extrapolation_fits"] is False, "extrapolation over 32,000 fails A1 only")
    x = evaluate.extrapolation(next(c for c in s["loops"]["calls"] if c["stage"] == "revise"))
    p = next(c for c in s["loops"]["calls"] if c["stage"] == "revise")["parts"]
    want = p["teaches"] and x and abs(x["a1_tokens_per_concept"] - x["output_tokens"] * p["a1_cells"] / p["total"]
                                      / p["a1_concepts"]) <= 1
    expect(bool(want), "A1 tokens per concept on the compact-JSON share basis")
    for key, field, value in (("loops", "arm_invariant", False), ("loops", "a1_rule_failures", 1)):
        bad = copy.deepcopy(s[key])
        bad["run_id"] = "bad"
        bad["final"][field] = value
        expect(evaluate.evaluate([s["limit"], bad])["principle_pair_cost"] == "fail", f"{field} fails A1")


def driver_cases(tmp: Path, s: dict[str, dict[str, Any]]) -> None:
    prog = {"budget": {"live_runs_usd": 66, "spent_usd": 42.68}}
    expect(driver.decide([], prog, 0.0, "c1") == "run", "budget covers two runs: run")
    low = {"budget": {"live_runs_usd": 66, "spent_usd": 55.0}}
    expect(driver.decide([], low, 0.0, "c1").startswith("blocked:live_runs_usd"), "below $16 left: refused")
    expect(driver.decide([s["loops"]], prog, 9.0, "c1").startswith("blocked:"), "lifetime cap blocks a run")
    expect(driver.decide([s["failed"]], prog, 3.0, "c1").startswith("done:run 1 fails every"), "run 1 fails both")
    expect(driver.decide([s["trunc"]], prog, 3.0, "c1") == "run", "a truncated run 1 still needs run 2")
    expect(driver.decide([s["loops"], s["limit"]], prog, 6.0, "c1").startswith("done:two"), "two measured: done")
    void = {"run_id": "v", "commit": "c1", "status": "void", "stop": "void_provider", "total_cost_usd": 1.0,
            "calls": []}
    expect(driver.decide([void, void], prog, 2.0, "c1").startswith("blocked:2 void"), "a second void blocks")
    expect(driver.decide([void, s["loops"]], prog, 5.0, "c1") == "run", "a provider void is re-run")
    # a killed container: the in-flight call's bound is booked, the stub is a harness void at its commit
    killed = tmp / "results" / "r99-killed"
    killed.mkdir(parents=True)
    rows = [{"seq": 1, "intent": True, "stage": "draft", "bound_usd": 1.5},
            {"seq": 1, "stage": "draft", "total_cost_usd": 0.7},
            {"seq": 2, "intent": True, "stage": "fact_check", "bound_usd": 0.9}]
    (killed / "calls.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    expect(abs(driver.spent_in(killed) - 1.6) < 1e-9, "a killed call is booked at its bound")
    driver.close(killed, "c1")
    stub = json.loads((killed / "summary.json").read_text())
    expect(stub["status"] == "void" and stub["stop"] == "no_summary" and stub["total_cost_usd"] == 1.6, "close")
    expect(driver.decide([stub], prog, 1.6, "c1").startswith("blocked:harness void"), "harness void blocks")
    expect(driver.decide([stub], prog, 1.6, "c2") == "run", "after a fixing commit the void is re-run")
    zero = stub | {"total_cost_usd": 0.0}
    expect(driver.decide([zero, zero], prog, 0.0, "c1") == "run", "a container that never spent is not a void")
    cfg = tmp / "config.json"
    driver.prep(cfg, "r-prep", "c1")
    got = json.loads(cfg.read_text())
    expect(set(got["inputs"]) == set(driver.INPUTS) and got["source_sha256"] == driver.SOURCE_SHA256
           and set(got["pricing"]) == {"claude-opus-5-5", "claude-sonnet-5-5"}, "prep writes the config")


def remeasure_cases(tmp: Path, src: Path) -> None:
    """Re-measure 2026-12-06 (README): no A1, draft and revise at 64,000 output tokens, runs tagged and judged apart
    from the 2026-12-05 runs, which still count against the lifetime cap."""
    # the configuration reaches the model: caps per stage, no A1 text, the review without A1's questions
    s, f = run(tmp, src, "m01-clean", {"draft": ["ok"]}, remeasure=True)
    caps = {st: c for st, c, _ in f.caps}
    expect(s["status"] == "measured" and s["stop"] == "passed" and s["prereg"] == driver.PREREG
           and s["a1"] is False and s["notebook_cap"] == 64000, "m01 a clean no-A1 run, tagged")
    expect(caps == {"draft": 64000, "fact_check": 16000, "adversarial_review": 16000, "prerequisites": 16000},
           "m01 draft at 64,000; the other stages keep their caps")
    expect(all("principle_pair" not in sysp and "far-case" not in sysp and "Skill plan" not in sysp
               for _, _, sysp in f.caps), "m01 no A1 text in any prompt")
    expect(s["final"]["a1_concepts_planned"] == 0 and s["final"]["rules_failures"] == 0
           and s["final"]["removed_pair_cells"] == 0, "m01 final: 0 planned A1 concepts, 0 rule failures")
    # an A1 cell drafted anyway fails the rules (skill_unplanned), and the revise runs at 64,000
    s2, f2 = run(tmp, src, "m02-pair", {"draft": ["pair"]}, remeasure=True)
    rules1 = [json.loads(x) for x in (tmp / "results/m02-pair/steps.jsonl").read_text().splitlines()
              if json.loads(x)["step"] == "rules"][0]
    expect({r["rule"] for r in rules1["rows"]} == {"skill_unplanned"} and s2["loops"] == 1 and s2["stop"] == "passed"
           and {c for st, c, _ in f2.caps if st == "revise"} == {64000}, "m02 an A1 cell is unplanned; revise at 64k")
    # a draft that still reaches 64,000: truncated, no notebook, so F is not measured (undecided)
    s3, _ = run(tmp, src, "m03-trunc", {"draft": ["truncated"]}, remeasure=True)
    expect(s3["stop"] == "truncated" and stages(s3) == ["draft"]
           and s3["calls"][0]["output_tokens"] == 64000 and s3["calls"][0]["truncated"], "m03 a draft cut at 64,000")
    s4, _ = run(tmp, src, "m04-limit", {"adversarial_review": ["blocking"]}, remeasure=True)
    v = evaluate.evaluate([s, s4])
    expect(v["prerequisites_cost"] == "pass" and v["principle_pair_cost"] == "not_measured"
           and all(r["headroom"]["notebook_cap"] == 64000 and r["headroom"]["truncated_calls"] == []
                   for r in v["runs"]), "two no-A1 runs: prerequisites-cost judged, principle-pair not measured")
    vt = evaluate.evaluate([s, s3])
    expect(vt["prerequisites_cost"] == "undecided" and vt["runs"][1]["headroom"]["truncated_calls"],
           "a draft cut at 64,000: undecided, reported in headroom")
    dear = copy.deepcopy(s4)
    dear["calls"][0]["total_cost_usd"] = 7.9
    vd = evaluate.evaluate([s, dear])
    expect(vd["prerequisites_cost"] == "fail" and vd["principle_pair_cost"] == "not_measured", "F > $8 fails")
    expect(driver.decide([dear], {"budget": {"live_runs_usd": 90, "spent_usd": 46.06}}, 3.26 + 1.0, "c1")
           .startswith("done:run 1 fails every measured rule"), "a run 1 that fails stops the re-measure")
    # the 2026-12-05 runs are not this pre-registration's runs, but their spend counts
    root = tmp / "mixed"
    for name, summ in (("20261205T201700Z", out_old := copy.deepcopy(s) | {"prereg": None, "run_id": "old"}),
                       ("m01", s)):
        (root / name).mkdir(parents=True)
        (root / name / "summary.json").write_text(json.dumps(summ), encoding="utf-8")
        rows = [{"seq": 1, "stage": "draft", "total_cost_usd": 3.259979 if name.startswith("2026") else 1.0}]
        (root / name / "calls.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    expect(out_old["prereg"] is None and [x["run_id"] for x in evaluate.load(root)] == ["m01-clean"],
           "evaluate.load keeps only the re-measure's runs")
    partial = tmp / "partial" / "20261205T201700Z"
    partial.mkdir(parents=True)
    (partial / "summary.json").write_text(json.dumps(out_old), encoding="utf-8")
    (partial / "calls.jsonl").write_text(json.dumps({"seq": 1, "stage": "draft", "total_cost_usd": 1.366091})
                                         + "\n", encoding="utf-8")
    expect(driver.prior_counted(root) and not driver.prior_counted(tmp / "nowhere")
           and not driver.prior_counted(tmp / "partial"),
           "the 2026-12-05 runs ($3.259979) must be in results/ before a re-measure run")
    expect(set(v["runs"][0]["checks"]) == {"stop_completes", "formula_le_8", "no_notebook_truncation"},
           "a no-A1 verdict carries only ADR-0041's checks")
    life = driver.lifetime_spent(root)
    expect(abs(life - 4.259979) < 1e-9, "lifetime spend counts the 2026-12-05 runs too")
    prog = {"budget": {"live_runs_usd": 90, "spent_usd": 46.058852}}
    expect(driver.decide(evaluate.load(root), prog, life, "c1") == "run", "run 2 admitted at $4.26 lifetime")
    expect(driver.decide([s], prog, 3.259979 + 4.75, "c1").startswith("blocked:lifetime"),
           "run 1 above $4.74: run 2 refused by the $16 lifetime cap ($12.74 for the re-measure)")
    expect(driver.decide([], prog, 3.259979, "c1") == "run", "run 1 admitted: $12.74 left")
    short = {"budget": {"live_runs_usd": 90, "spent_usd": 80.0}}
    expect(driver.decide([], short, 3.259979, "c1").startswith("blocked:live_runs_usd"),
           "live_runs_usd short of $12.74: refused")
    cfg = tmp / "config-m.json"
    driver.prep(cfg, "m-prep", "c1")
    got = json.loads(cfg.read_text())
    expect(got["prereg"] == driver.PREREG and got["a1"] is False and got["notebook_cap"] == 64000,
           "prep writes the re-measure configuration")


# ---------------------------------------------------------------- diagrams (ADR-0047 D2, D3; cfg key `diagrams`)

DIAGRAMS_ON = 3


def diagram_notebook() -> dict[str, Any]:
    """notebook() with three diagrams: dia:one is shown by e-alpha, dia:two by e-bravo, and dia:three is named by the
    graph item g-charlie (shown by no cell)."""
    nb = notebook()
    cells = {c["id"]: c for c in nb["cells"]}
    cells["e-alpha"]["diagram"] = "dia:one"
    cells["e-bravo"]["diagram"] = "dia:two"
    cells["check"]["items"].append({"id": "g-charlie", "text": "?", "concepts": ["con:charlie"],
                                   "answer": {"type": "graph", "diagram": "dia:three", "rel": "causes"}})

    def node(i: str) -> dict[str, str]:
        return {"id": i, "label": i.upper()}

    def edge(i: str, a: str, b: str, rel: str, span: str) -> dict[str, Any]:
        return {"id": i, "from": a, "to": b, "rel": rel, "cite": {"span": span}}

    nb["diagrams"] = [
        {"id": "dia:one", "title": "One", "nodes": [node("a"), node("b"), node("c")],
         "edges": [edge("e1", "a", "b", "causes", "s2"), edge("e2", "b", "c", "part_of", "s3")]},
        {"id": "dia:two", "title": "Two", "nodes": [node("p"), node("q"), node("r")],
         "edges": [edge("e1", "p", "q", "produces", "s4"), edge("e2", "q", "r", "flows_to", "s5")]},
        {"id": "dia:three", "title": "Three", "nodes": [node("m"), node("n"), node("o")],
         "edges": [edge("e1", "m", "n", "causes", "s6"), edge("e2", "n", "o", "causes", "s6")]},
    ]
    return nb


def dia_mutations() -> list[tuple[Callable[[dict[str, Any]], None], str]]:
    """One mutation per diagram rule name; each must give exactly that rule (diagram_rules) on diagram_notebook()."""
    cell = lambda nb, cid: next(c for c in nb["cells"] if c["id"] == cid)  # noqa: E731
    dia = lambda nb, did: next(d for d in nb["diagrams"] if d["id"] == did)  # noqa: E731
    graph = lambda nb: next(i for i in cell(nb, "check")["items"] if i["id"] == "g-charlie")  # noqa: E731

    def node(i: str) -> dict[str, str]:
        return {"id": i, "label": i.upper()}

    def contrast(i: str, a: str, b: str) -> dict[str, Any]:
        return {"id": i, "from": a, "to": b, "rel": "contrasts", "cite": {"span": "s4"}}

    return [
        (lambda nb: dia(nb, "dia:one").update(title=5), "diagram_schema"),
        (lambda nb: nb["diagrams"].append(copy.deepcopy(dia(nb, "dia:one")) | {"id": "dia:four"}), "diagram_count"),
        (lambda nb: (cell(nb, "e-alpha").pop("diagram"), dia(nb, "dia:two").update(id="dia:one"),
                     cell(nb, "e-bravo").update(diagram="dia:one")), "diagram_id_dup"),
        (lambda nb: dia(nb, "dia:one")["nodes"].extend(node(f"z{k}") for k in range(1, 12)), "node_count"),
        (lambda nb: dia(nb, "dia:one").update(edges=[]), "edge_count"),
        (lambda nb: dia(nb, "dia:one")["edges"][0].update(rel="sits_on"), "edge_rel"),
        (lambda nb: dia(nb, "dia:one")["edges"][0].update(to="a"), "edge_self_loop"),
        (lambda nb: dia(nb, "dia:one")["edges"].append(dict(dia(nb, "dia:one")["edges"][0], id="e9")), "edge_dup"),
        (lambda nb: dia(nb, "dia:two")["edges"].extend([contrast("e3", "p", "q"), contrast("e4", "q", "p")]),
         "contrasts_dup"),
        (lambda nb: dia(nb, "dia:one")["edges"][0].pop("cite"), "edge_uncited"),
        (lambda nb: cell(nb, "e-bravo").update(diagram="dia:nope"), "cell_diagram_unknown"),
        (lambda nb: cell(nb, "e-bravo").update(diagram="dia:one"), "diagram_shown_twice"),
        (lambda nb: (cell(nb, "e-bravo").pop("diagram"), cell(nb, "check").update(diagram="dia:two")),
         "diagram_on_lab_or_check"),
        (lambda nb: graph(nb)["answer"].update(diagram="dia:nope"), "graph_diagram_unknown"),
        (lambda nb: graph(nb)["answer"].update(diagram="dia:one"), "graph_shows_cell_diagram"),
        (lambda nb: graph(nb)["answer"].update(rel="contrasts"), "graph_rel_contrasts"),
        (lambda nb: graph(nb)["answer"].update(rel="produces"), "graph_rel_no_edge"),
        (lambda nb: graph(nb).update(concepts=["con:zulu"]), "graph_concept_not_taught"),
        (lambda nb: cell(nb, "check")["items"].append(copy.deepcopy(graph(nb)) | {"id": "g-charlie-2"}),
         "graph_per_concept"),
        (lambda nb: cell(nb, "check")["items"].extend(
            copy.deepcopy(graph(nb)) | {"id": i, "concepts": [c]}
            for i, c in (("g-alpha", "con:alpha"), ("g-bravo", "con:bravo"))), "graph_per_lesson"),
        # ADR-0047 D2: label limits and charset, diagram-level concept and blank are schema
        (lambda nb: dia(nb, "dia:one")["nodes"][0].update(label="x" * 61), "diagram_schema"),
        (lambda nb: dia(nb, "dia:one")["edges"][0].update(label="y" * 41), "diagram_schema"),
        (lambda nb: dia(nb, "dia:one")["nodes"][0].update(label="a`b"), "diagram_schema"),
        (lambda nb: dia(nb, "dia:one")["edges"][0].update(label="a%%b"), "diagram_schema"),
        (lambda nb: dia(nb, "dia:one")["nodes"][0].update(label="a​b"), "diagram_schema"),
        (lambda nb: dia(nb, "dia:one")["edges"][0].update(label="a\nb"), "diagram_schema"),
        (lambda nb: dia(nb, "dia:one").update(concept="con:zulu"), "diagram_schema"),
        (lambda nb: dia(nb, "dia:one").update(blank=["zz"]), "diagram_schema"),
    ]


def poke_random(rng: random.Random, x: Any, odd: list[Any]) -> Any:
    """A copy of x with one random value replaced by a wrongly typed one."""
    def paths(v: Any, at: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
        found = [at] if at else []
        if isinstance(v, dict):
            for k, w in v.items():
                found += paths(w, at + (k,))
        elif isinstance(v, list):
            for k, w in enumerate(v):
                found += paths(w, at + (k,))
        return found

    y = copy.deepcopy(x)
    target = rng.choice(paths(y))
    holder = y
    for k in target[:-1]:
        holder = holder[k]
    holder[target[-1]] = rng.choice(odd)
    return y


def fuzz_diagrams(policy: dict[str, Any], rounds: int = 200) -> int:
    """Wrongly typed values in the model's `diagrams`: build_notebook, the rules, claim_keys and part_chars raise
    Invalid or return failures, never another exception."""
    rng = random.Random(20261209)
    odd: list[Any] = [None, 7, 1.5, True, "x", [], ["s1", "s2"], {}, {"id": "dia:one"}, [{"a": 1}], "dia:one",
                      {"span": "s2"}, ["dia:one"]]
    aliases = {f"s{k}": 1 for k in range(1, 13)}
    base = diagram_notebook()

    def built(x: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        return R.build_notebook(x, aliases, diagrams=True)[:2]

    for _ in range(rounds):
        for fn in (lambda: R.run_rules(*built(poke_random(rng, base, odd)), policy, diagrams=True),
                   lambda: R.claim_keys(built(poke_random(rng, base, odd))[0]),
                   lambda: R.part_chars(built(poke_random(rng, base, odd))[0]),
                   lambda: R.diagram_rules(built(poke_random(rng, base, odd))[0])):
            try:
                fn()
            except R.Invalid:
                pass
            except Exception as e:  # noqa: BLE001
                where = traceback.extract_tb(e.__traceback__)[-1]
                expect(False, f"fuzz diagrams: {type(e).__name__}: {e} at {Path(where.filename).name}:{where.lineno}")
        CHECKS["ok"] += 1
    return rounds


def diagram_cases(tmp: Path, src: Path, runs: dict[str, dict[str, Any]]) -> None:
    policy = R.a1_policy(config(src, "x")["catalogue"])
    aliases = {f"s{k}": 1 for k in range(1, 13)}
    # 1. the key absent: no diagram, control or config tree field in any summary of the baseline scenarios
    for name, s in runs.items():
        expect("diagrams" not in s and "controls" not in s and "config_tree" not in s,
               f"{name}: no diagram keys with the cfg key absent")
    base = diagram_notebook()
    # 2. a valid notebook with 3 diagrams and a graph item passes; every edge is a claim key; graph needs the flag
    expect(R.run_rules(base, [], policy, diagrams=True) == [], "the diagram notebook passes every rule")
    expect("answer_invalid" in {x["rule"] for x in R.run_rules(base, [], policy)},
           "a graph answer is refused without diagrams")
    edge_keys = {(k["cell"], k["claim"]) for k in R.claim_keys(base) if k["cell"].startswith("diagram:")}
    expect(edge_keys == {(f"diagram:{d}", e) for d in ("dia:one", "dia:two", "dia:three") for e in ("e1", "e2")},
           "claim keys cover every edge")
    # 3. one mutation per rule name gives exactly that rule
    for fn, rule in dia_mutations():
        nb = copy.deepcopy(base)
        fn(nb)
        got = {x["rule"] for x in R.diagram_rules(nb)}
        expect(got == {rule}, f"diagram rule {rule} alone (got {sorted(got)})")
        expect(rule in {x["rule"] for x in R.run_rules(nb, [], policy, diagrams=True)}, f"{rule} reaches run_rules")
    # 4. an unknown edge alias is stripped: edge_uncited; the count before stripping includes it, the claims do not
    raw = copy.deepcopy(base)
    raw["diagrams"][0]["edges"][0]["cite"] = {"span": "s999"}
    nb, strips = R.build_notebook(raw, aliases, diagrams=True)[:2]
    expect({"cell": "diagram:dia:one", "where": "edge:e1"} in strips, "an unknown edge alias is stripped")
    expect("edge_uncited" in {x["rule"] for x in R.diagram_rules(nb)}, "the stripped edge gives edge_uncited")
    expect(nb["_edges_before_strip"] == 6 and sum(1 for k in R.claim_keys(nb) if k["cell"].startswith("diagram:")) == 5,
           "edges before strip counts it; edge claims do not")
    # 4b. the limits themselves pass; a node cite with an unknown alias is stripped as a claim cite is
    edge_ok = copy.deepcopy(base)
    dia_one = next(d for d in edge_ok["diagrams"] if d["id"] == "dia:one")
    dia_one["nodes"][0]["label"], dia_one["edges"][0]["label"] = "x" * 60, "y" * 40
    dia_one.update(concept="con:alpha", blank=["a", "e1"])
    expect(R.diagram_rules(edge_ok) == [], "labels of 60 and 40 characters, a concept and blank pass")
    raw = copy.deepcopy(base)
    raw["diagrams"][0]["nodes"][0]["cite"] = {"span": "s999"}
    nb, strips = R.build_notebook(raw, aliases, diagrams=True)[:2]
    expect({"cell": "diagram:dia:one", "where": "node:a"} in strips and "cite" not in nb["diagrams"][0]["nodes"][0],
           "an unknown node alias is stripped")
    expect("citation_stripped" in {x["rule"] for x in R.run_rules(nb, strips, policy, diagrams=True)},
           "a stripped node cite gives citation_stripped")
    # 5. a fake run with diagrams on (A6): fact_check, review, revise and prerequisites see them; F.json holds them
    s, f = run(tmp, src, "d05-fake", {"adversarial_review": ["blocking", "ok"]}, diagrams=DIAGRAMS_ON)
    expect(s["stop"] == "passed" and s["loops"] == 1, "d05 a loop runs with the diagrams on")
    for stage, payload in f.payloads:
        if stage in ("fact_check", "adversarial_review", "prerequisites", "revise"):
            expect(len(payload["notebook"].get("diagrams", [])) == 3, f"d05 {stage} sees the diagrams")
    final_f = json.loads((tmp / "text" / "d05-fake" / "F.json").read_text(encoding="utf-8"))
    expect(len(final_f.get("diagrams", [])) == 3 and s["diagrams"]["final_count"] == 3, "d05 F holds 3 diagrams")
    # 6. an edge judged unsupported starts a loop; all supported: the last report on the final M' supports every edge
    s6, _ = run(tmp, src, "d06-edge", {"fact_check": ["edge_unsupported", "ok"]}, diagrams=DIAGRAMS_ON)
    d6 = s6["diagrams"]
    expect(s6["loops"] == 1 and d6["edge_claims"] == 6 and d6["edge_supported_last"] == d6["edge_claims"],
           "d06 an unsupported edge loops; the last report supports every edge")
    expect(d6["edge_verdicts_last"] == {"supported": 6, "unsupported": 0, "contradicted": 0}
           and d6["last_report_on_final"] is True, "d06 verdict counts on the final M'")
    shas = [c["nb_sha"] for c in s6["calls"] if c["stage"] == "fact_check"]
    final_sha = R.sha256_text(json.dumps(pipeline.Run.compact(R.build_notebook(base, aliases, diagrams=True)[0]),
                                         sort_keys=True))
    expect(len(shas) == 2 and shas == [final_sha, final_sha],
           "each valid fact report records the notebook it judged (the fake revise returns the same notebook)")
    # 7. B7: loop 2's fact_check is refused; a measurement-only fact_check then judges the final M'; if that is
    # refused too, last_report_on_final is False and the stop is unchanged. The reserves come from a probe run.
    script7 = {"draft": ["ok"], "fact_check": ["ok"], "adversarial_review": ["blocking", "blocking", "ok"]}
    s0, _ = run(tmp, src, "d07-rehearsal", {**script7, "revise": ["ok", "edit"]}, cap=1000.0, diagrams=DIAGRAMS_ON)
    probe = pipeline.Run(config(src, "d07-probe", diagrams=DIAGRAMS_ON), Fake({}, dia=True), tmp / "probe7",
                         tmp / "probe7-text")
    n = probe.nb_chars(R.build_notebook(base, aliases, diagrams=True)[0])
    need2 = probe.planned(["revise", "fact_check", "adversarial_review", "prerequisites"], n)
    r_pre, r_fc = probe.planned(["prerequisites"], n), probe.planned(["fact_check"], n)
    expect(stages(s0)[6] == "revise", "d07 the rehearsal's second revise is call 7")
    spent_before, second_revise = sum(c["total_cost_usd"] for c in s0["calls"][:6]), s0["calls"][6]["total_cost_usd"]
    # the draft is planned against twice its output cap (compile), so the cap covers that too; `slack` is the cap
    # above the spend before the second revise, which is what the window below is set against
    slack = max(need2 + 0.01, probe.planned(["draft", "fact_check", "adversarial_review", "prerequisites"],
                                            pipeline.STAGES["draft"][1] * 2))
    cap7 = spent_before + slack
    for name, left, measured in (("d07-measured", r_pre + r_fc + 0.05, True), ("d07-refused", r_pre + 0.5 * r_fc, False)):
        s7, _ = run(tmp, src, name, {**script7, "revise": ["ok", "dear_edit"]}, cap=cap7,
                    extra=slack - second_revise - left, diagrams=DIAGRAMS_ON)
        expect(s7["stop"] == "budget_refused" and s7["stop_stage"] == "fact_check" and s7["loops"] == 2,
               f"{name}: loop 2's fact_check is refused")
        expect(s7["diagrams"]["last_report_on_final"] is measured, f"{name}: the measurement on the final M'")
        if measured:
            expect(stages(s7)[-2:] == ["fact_check", "prerequisites"] and s7["calls"][-2]["measure_only"]
                   and s7["unmeasured"] == [], f"{name}: the measurement-only fact_check runs before prerequisites")
        else:
            expect(s7["unmeasured"] == ["fact_check_final:refused"] and s7["prerequisites"] is not None,
                   f"{name}: a refused measurement is unmeasured; prerequisites still run")
    # 8. controls: the diagram request, only with the key on
    # with a1, diagrams, measure_revise and mission all on (unit 04): every control holds, and the measure-only revise
    # carries the mission too
    s8, f8 = run(tmp, src, "d08-controls", {"draft": ["mission"]}, diagrams=DIAGRAMS_ON, measure=True, mission=MISSION)
    expect(s8["controls"] == {"diagram_request": True, "measure_revise": True, "mission_sent": True,
                              "far_case_on_mission": True}, "controls hold with a1, diagrams, measure_revise, mission on")
    expect([p for st, p in f8.payloads if st == "revise"][-1].get("mission") == MISSION,
           "d08 the measure-only revise input holds the mission")
    # 9. wrongly typed diagrams values
    fuzz_diagrams(policy)
    # 10. config_tree (A13) is carried by summary.json, the normal and the source_mismatch writers, only when in cfg
    cfg = config(src, "a13-tree") | {"config_tree": "0" * 64}
    asyncio.run(pipeline.compile_lesson(cfg, Fake({}), tmp / "a13" / "results", tmp / "a13" / "text"))
    expect(json.loads((tmp / "a13" / "results" / "summary.json").read_text())["config_tree"] == "0" * 64,
           "A13 config_tree in summary.json")
    mismatch = cfg | {"source_sha256": "0" * 64, "run_id": "a13-mismatch"}
    asyncio.run(pipeline.compile_lesson(mismatch, Fake({}), tmp / "a13m" / "results", tmp / "a13m" / "text"))
    expect(json.loads((tmp / "a13m" / "results" / "summary.json").read_text())["stop"] == "source_mismatch"
           and json.loads((tmp / "a13m" / "results" / "summary.json").read_text())["config_tree"] == "0" * 64,
           "A13 config_tree on the source_mismatch early return")


# ---------------------------------------------------------------- measure_revise (ADR-0044 D8 rule 3; unit 04b)

def measure_revise_cases(tmp: Path, src: Path) -> None:
    """cfg `measure_revise`: one measurement-only revise after prerequisites, the last call. It never changes the
    run's stop, never reaches F or the final M', and its Stops go to `unmeasured` (B1, A9, A10)."""
    base = {"draft": ["ok"], "fact_check": ["ok"], "adversarial_review": ["ok"]}
    # a compared pair shares its run id (the first prompt line carries it, so costs differ across ids) and its script
    # 1. the key absent: no measure-only call and no control entry
    off, _ = run(tmp / "off", src, "mr", base)
    expect(not any(c.get("measure_only") for c in off["calls"]) and "controls" not in off,
           "mr01 the key absent: no measure-only revise, no control")
    # 2. the key on, 0 loops: exactly one extra revise, measure-only, after prerequisites, the last call
    on, f_on = run(tmp / "on", src, "mr", base, measure=True)
    expect(stages(on) == ["draft", "fact_check", "adversarial_review", "prerequisites", "revise"]
           and on["calls"][-1]["measure_only"] and on["stop"] == "passed" and on["loops"] == 0,
           "mr02 one measure-only revise after prerequisites, the last call")
    expect(on["controls"] == {"measure_revise": True}, "mr02 controls.measure_revise is True")
    prereq_cost = [c["total_cost_usd"] for c in on["calls"] if c["stage"] == "prerequisites"]
    expect(prereq_cost == [c["total_cost_usd"] for c in off["calls"] if c["stage"] == "prerequisites"],
           "mr02 the prerequisites cost is unchanged")
    rev_user = [p for st, p in f_on.payloads if st == "revise"][-1]
    expect(set(rev_user) == {"notebook", "failed_check", "adversarial_review"}
           and rev_user["failed_check"] == "adversarial_review"
           and rev_user["adversarial_review"] == {"findings": [{"cell": "e-alpha", "claim": None, "blocking": False,
                                                              "text": "t"}]},
           "mr02 the input is the final M' and the last valid review report")
    text, text_off = tmp / "on" / "text" / "mr", tmp / "off" / "text" / "mr"
    expect(json.loads((text / "final-M.json").read_text()) == rev_user["notebook"]
           and (text / "measure-revise.json").exists() and on["calls"][-1]["parts"],
           "mr02 the output is measure-revise.json; final M' and F are the no-key run's")
    expect((text / "final-M.json").read_text() == (text_off / "final-M.json").read_text()
           and (text / "F.json").read_text() == (text_off / "F.json").read_text(),
           "mr02 final-M.json and F.json are byte-identical to the no-key run")
    # 3. the key on, 1 loop: a loop's revise ran, so no measure-only call
    loop, _ = run(tmp / "loop", src, "mr", {**base, "adversarial_review": ["blocking", "ok"]}, measure=True)
    expect(loop["loops"] == 1 and not any(c.get("measure_only") for c in loop["calls"])
           and stages(loop)[-1] == "prerequisites" and loop["controls"] == {"measure_revise": True},
           "mr03 a loop ran: no measure-only revise")
    # 4. every Stop of the measure-only revise goes to `unmeasured`; stop, status and prerequisites are the no-key run's
    for code, how in (("void_provider", "transient"), ("truncated", "truncated"), ("stage_failed", "invalid")):
        s_on, _ = run(tmp / "on4" / code, src, "mr", {**base, "revise": [how]}, measure=True)
        s_off, _ = run(tmp / "off4" / code, src, "mr", {**base, "revise": [how]})
        expect((s_on["stop"], s_on["status"], s_on["unmeasured"]) == ("passed", "measured", [f"revise:{code}"]),
               f"mr04 {code}: unmeasured revise:{code}, the stop unchanged")
        expect([c["total_cost_usd"] for c in s_on["calls"] if c["stage"] == "prerequisites"]
               == [c["total_cost_usd"] for c in s_off["calls"] if c["stage"] == "prerequisites"],
               f"mr04 {code}: the prerequisites cost is unchanged")
        if code == "truncated":
            expect(s_on["calls"][-1]["measure_only"] and s_on["calls"][-1]["truncated"] is True,
                   "mr04 a truncated measure-only revise has truncated True on its row")
    # 4b. refused: after prerequisites less is left than the revise's reserve; the control still holds (attempted)
    probe, _ = run(tmp / "r-probe", src, "mr", {**base, "prerequisites": ["dear"]})
    extra = round(8.0 - probe["total_cost_usd"] - 0.1, 6)
    r_off, _ = run(tmp / "r-off", src, "mr", {**base, "prerequisites": ["dear"]}, extra=extra)
    r_on, _ = run(tmp / "r-on", src, "mr", {**base, "prerequisites": ["dear"]}, extra=extra, measure=True)
    expect((r_on["stop"], r_on["unmeasured"]) == ("passed", ["revise:refused"]) and stages(r_on)[-1] == "prerequisites"
           and r_on["controls"] == {"measure_revise": True}, "mr04r refused: unmeasured, the stop unchanged")
    expect(r_on["total_cost_usd"] == r_off["total_cost_usd"], "mr04r a refused call spends nothing")
    # 5. A10: on the 0-loop run, the filtered summary gives the formula's loop floor; the unfiltered one counts a loop
    filt = copy.deepcopy(on)
    filt["calls"] = [c for c in on["calls"] if not (c["stage"] == "revise" and c.get("measure_only"))]
    expect(evaluate.components(filt)["loop"] == 1.66 and not evaluate.components(filt)["loop_measured"]
           and evaluate.components(filt)["first_pass"] == evaluate.components(off)["first_pass"],
           "A10 filtered: loop 1.66, first pass unchanged")
    unf = evaluate.components(on)
    expect(unf["loop_measured"] and unf["loop"] != 1.66, "A10 unfiltered: the measure-only revise counts as a loop")
    # 6. no valid review on the final M': not attempted, `revise:no_review`; the control still holds
    nr, _ = run(tmp / "noreview", src, "mr", {**base, "adversarial_review": ["truncated"]}, measure=True)
    expect(nr["unmeasured"] == ["adversarial_review:truncated", "revise:no_review"] and stages(nr)[-1] == "prerequisites"
           and nr["controls"] == {"measure_revise": True}, "mr06 no valid review: revise:no_review, not attempted")
    # 7. a truncated draft (no notebook): nothing to revise, recorded; the control holds and the run stays measured
    t_on, _ = run(tmp / "t-on", src, "mr", {"draft": ["truncated"]}, measure=True)
    t_off, _ = run(tmp / "t-off", src, "mr", {"draft": ["truncated"]})
    expect(t_on["controls"] == {"measure_revise": True} and t_on["unmeasured"] == ["revise:no_notebook"]
           and stages(t_on) == ["draft"], "mr07 a truncated draft: revise:no_notebook, the control holds")
    expect((t_on["stop"], t_on["status"]) == (t_off["stop"], t_off["status"]) == ("truncated", "measured"),
           "mr07 stop and status equal the run without the key")


def diagram_b7_cases(tmp: Path, src: Path) -> None:
    """ADR-0047 B7 (review of unit 03): the measurement-only fact_check on the final M' is marked `final_measure`, and
    a failed one never changes the compile's verdict: a provider void voids the run; a stage_failed or truncated one
    is `unmeasured` only (the stop and prerequisites stay as without the key; evaluate drops its non-ok rows from F). A final M' with no edge claim is not measured. Without the key, none of it."""
    loop = {"adversarial_review": ["blocking"], "revise": ["ok", "ok", "bad_nb"]}
    off, _ = run(tmp, src, "b7-off", {**loop, "fact_check": ["ok"]})
    expect(off["stop"] == "loop_limit" and off["prerequisites"] is not None
           and not any("final_measure" in c for c in off["calls"])
           and not any(u.startswith("fact_check_final") for u in off["unmeasured"]),
           "b7 without the key: no final measurement, no final_measure row")
    cases = (("noresult", "void_provider", "fact_check", "void", 1),
             ("invalid", "loop_limit", None, "measured", 3),
             ("truncated", "loop_limit", None, "measured", 1))
    for how, stop, stop_stage, status, attempts in cases:
        s, _ = run(tmp, src, f"b7-{how}", {**loop, "fact_check": ["ok", "ok", "ok", how]}, diagrams=DIAGRAMS_ON)
        marked = [c for c in s["calls"] if c.get("final_measure")]
        expect(s["stop"] == stop and s["status"] == status and s["stop_stage"] == stop_stage,
               f"b7 {how}: stop {stop}, status {status}")
        expect(len(marked) == attempts and all(c["stage"] == "fact_check" and c["measure_only"] for c in marked)
               and sum(1 for c in s["calls"] if c["stage"] == "fact_check" and c.get("final_measure")) == attempts,
               f"b7 {how}: each attempt is a final_measure measurement-only fact_check")
        code = {"noresult": "void_provider", "invalid": "stage_failed", "truncated": "truncated"}[how]
        expect(any(u == f"fact_check_final:{code}" for u in s["unmeasured"]),
               f"b7 {how}: unmeasured records the stop")
        expect(s["diagrams"]["last_report_on_final"] is False, f"b7 {how}: rule 3 unmeasured")
        expect(("prerequisites" in stages(s)) == (status == "measured" and stop == "loop_limit"),
               f"b7 {how}: prerequisites runs only when the stop is measured and unchanged")
        if how == "noresult":
            expect(marked[0]["cost_assumed"] and marked[0]["total_cost_usd"] == marked[0]["bound_usd"],
                   "b7 noresult: its cost is booked at its bound, and the run is void")
    # a final M' with no edge claim: no fact_check on it (ADR-0047 A run with no edge claim fails)
    bare, _ = run(tmp, src, "b7-bare", {"draft": ["ok"], "fact_check": ["ok"], "adversarial_review": ["blocking"],
                                       "revise": ["ok", "ok", "bare_bad"]}, diagrams=DIAGRAMS_ON)
    expect(bare["stop"] == "loop_limit" and not any(c.get("final_measure") for c in bare["calls"])
           and not any(u.startswith("fact_check_final") for u in bare["unmeasured"])
           and bare["diagrams"]["edge_claims"] == 0 and bare["diagrams"]["last_report_on_final"] is False,
           "b7 skipped when the final M' has no edge claim")


# ---------------------------------------------------------------- the mission (unit 04; ADR-0046 D5, D9; A11, B3, B4)

# A synthetic mission, for this dry run only: no mission file is ever opened. MARKER is the privacy probe (12 characters
# of the outcome); FAR_SENTENCE is the A11 sentence as the instruction must read.
MISSION = {"outcome": "Zephyr-Quill is the outcome probe: a learner can explain why the cause holds.",
           "use_contexts": [{"where": "a weekly review meeting", "how": "as a worked example"}]}
MARKER = "Zephyr-Quill"
FAR_SENTENCE = ("The far case's surface comes from `mission`: set its `far_label` to \"context\" and add `\"mission\": true` "
                "to that item.")


def far_items(nb: dict[str, Any]) -> list[dict[str, Any]]:
    return [it for c in nb["cells"] if c.get("kind") == "check" for it in c.get("items", [])
            if isinstance(it, dict) and it.get("facet") == "far_case"]


def mission_cases(tmp: Path, src: Path) -> None:
    """cfg `mission` (ADR-0046 D5, A11): the draft and revise user JSON gain the mission, the A1 instruction gains its
    far-case sentence, and the counts and controls read the far cases on the mission surface. The key absent changes
    nothing (the baseline check in main). Only counts reach the numbers: never the mission text or its sha256 (B4)."""
    base = {"draft": ["ok"], "fact_check": ["ok"], "adversarial_review": ["ok"]}
    # 1. the key absent: no mission field in the summary, the controls or a call, and no far-case sentence
    off, f_off = run(tmp / "ms-off", src, "ms", base)
    expect("mission" not in off and "controls" not in off and not any("mission_sent" in c for c in off["calls"])
           and not any(FAR_SENTENCE in s for _, _, s in f_off.caps), "ms01 the key absent: no mission field or sentence")
    # 2. the key on, with a loop: every draft and revise user JSON holds the mission, no other stage's does
    loop, f_loop = run(tmp / "ms-loop", src, "ms",{**base, "fact_check": ["unsupported", "ok"]}, mission=MISSION)
    expect(loop["stop"] == "passed" and stages(loop).count("revise") == 1, "ms02 one loop, then passed")
    expect([st for st, p in f_loop.payloads if "mission" in p] == [st for st, _ in f_loop.payloads
                                                                  if st in ("draft", "revise")]
           and all(p["mission"] == MISSION for _, p in f_loop.payloads if "mission" in p),
           "ms02 every draft and revise input holds the mission; no other stage does")
    expect(all(FAR_SENTENCE in s for st, _, s in f_loop.caps if st in ("draft", "revise"))
           and not any(FAR_SENTENCE in s for st, _, s in f_loop.caps if st not in ("draft", "revise")),
           "ms02 the A1 far-case sentence is in the draft and revise instructions only")
    expect(all(c.get("mission_sent") is True for c in loop["calls"] if c["stage"] in ("draft", "revise"))
           and not any("mission_sent" in c for c in loop["calls"] if c["stage"] not in ("draft", "revise")),
           "ms02 mission_sent is recorded per draft and revise call, and only there")
    expect(loop["controls"] == {"mission_sent": True, "far_case_on_mission": False},
           "ms02 controls: the mission was sent; no far case on it")
    expect(loop["mission"] == {"keys": ["outcome", "use_contexts"], "outcome_chars": len(MISSION["outcome"]),
                               "use_contexts": 1, "bytes": len(json.dumps(MISSION, ensure_ascii=False).encode("utf-8")),
                               "far_cases": 4, "far_cases_on_mission": 0}, "ms02 summary: counts only")
    # the reserves: a draft or revise reserve counts the mission's characters (every later one, non-blocking)
    r_on = pipeline.Run(config(src, "ms-res", mission=MISSION), Fake({}), tmp / "n", tmp / "t")
    r_off = pipeline.Run(config(src, "ms-res"), Fake({}), tmp / "n", tmp / "t")
    n = 1000
    for r in (r_on, r_off):
        fixed = len(r.head) + len(r.source) + len(R.PREAMBLE)
        for st in ("draft", "revise"):
            extra = pipeline.REPORT_CHARS if st == "revise" else 0
            expect(r.planned([st], n) == r.reserve(st, fixed + len(r.instructions[st]) + n + extra + r.mission_chars)[0],
                   f"ms02 planned {st} counts the mission's characters (key {'on' if r is r_on else 'off'})")
    expect(r_on.mission_chars == len(json.dumps(MISSION, ensure_ascii=False)) and r_off.mission_chars == 0,
           "ms02 the mission's characters are the JSON of the mission, and 0 without the key")
    # 3. the drafter obeys A11: every far case is on the mission surface, the counts agree, F holds no marker
    obeys, _ = run(tmp / "ms-obeys", src, "ms", {**base, "draft": ["mission"]}, mission=MISSION)
    text = tmp / "ms-obeys" / "text" / "ms"
    expect(obeys["stop"] == "passed" and obeys["controls"] == {"mission_sent": True, "far_case_on_mission": True},
           "ms03 passed; both controls hold")
    expect(obeys["mission"]["far_cases"] == obeys["mission"]["far_cases_on_mission"] == 4,
           "ms03 far_cases equals far_cases_on_mission, and is 4")
    expect(all(it.get("mission") is True and it.get("far_label") == "context"
               for it in far_items(json.loads((text / "final-M.json").read_text(encoding="utf-8")))),
           "ms03 the final M' keeps the marker on every far case")
    expect(len(far_items(json.loads((text / "F.json").read_text(encoding="utf-8")))) == 4
           and not any("mission" in it for it in far_items(json.loads((text / "F.json").read_text(encoding="utf-8")))),
           "ms03 F keeps its four far cases and holds no mission marker")
    # 4. one far case without the marker: far_case_on_mission is False, and the driver voids on that control
    bare, _ = run(tmp / "ms-bare", src, "ms",{**base, "draft": ["mission_bare"]}, mission=MISSION)
    expect(bare["controls"] == {"mission_sent": True, "far_case_on_mission": False}
           and (bare["mission"]["far_cases"], bare["mission"]["far_cases_on_mission"]) == (4, 3),
           "ms04 one far case unmarked: 3 of 4 on the mission; control False")
    spec = importlib.util.spec_from_file_location("lib_driver", driver.REPO / "spikes" / "_lib" / "driver.py")
    assert spec is not None and spec.loader is not None
    lib = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lib)
    prereg = {"tag": bare["prereg"], "kind": "compile", "source_sha256": bare["source_sha256"],
              "controls": ["mission_sent", "far_case_on_mission"]}
    expect(lib.voids(bare, prereg) == ["control:far_case_on_mission"], "ms04 the driver voids: control:far_case_on_mission")
    expect(lib.voids(obeys, prereg) == [], "ms04 a run whose drafter obeys is not voided")
    # 5. A1 off: the mission is sent, there is no far case, and the far-case control is False
    cfg_a1 = config(src, "ms-a1off", mission=MISSION)
    cfg_a1["a1"] = False
    a1off = asyncio.run(pipeline.compile_lesson(cfg_a1, Fake(base, a1=False), tmp / "ms-a1off" / "results" / "ms-a1off",
                                                tmp / "ms-a1off" / "text" / "ms-a1off"))
    expect(a1off["stop"] == "passed" and a1off["mission"]["far_cases"] == 0
           and a1off["controls"] == {"mission_sent": True, "far_case_on_mission": False},
           "ms05 A1 off: the mission is sent, no far case, the control is False")
    # 6. privacy (B4): no file the run wrote holds the mission's text, a fragment of it, or its sha256
    digest = hashlib.sha256(json.dumps(MISSION, ensure_ascii=False).encode("utf-8")).hexdigest()
    names: set[str] = set()
    for sub, run_id in (("ms-off", "ms"), ("ms-loop", "ms"), ("ms-obeys", "ms"), ("ms-bare", "ms"),
                        ("ms-a1off", "ms-a1off")):
        for p in (tmp / sub / "results" / run_id).rglob("*"):
            if p.is_file():
                names.add(p.name)
                body = p.read_text(encoding="utf-8")
                expect(MARKER not in body and MISSION["use_contexts"][0]["where"] not in body and digest not in body,
                       f"ms06 {p.name} holds no mission text and no sha256 of it")
    expect({"calls.jsonl", "steps.jsonl", "summary.json"} <= names, "ms06 the privacy grep covered calls, steps and summary")


# ---------------------------------------------------------------- the A1 control (unit 06, B5)

def a1_control_cases(tmp: Path, src: Path) -> None:
    """controls.a1_instruction exists only when cfg `a1` is true (the key absent or false keeps the baseline's
    summaries). It depends on the harness alone: cfg a1 on, 4 concepts, the A1 block in the draft prompt. It holds
    whatever the model drafts; the planned count is judged by rule 4 only, never by this control (B5)."""
    base = {"draft": ["ok"], "fact_check": ["ok"], "adversarial_review": ["ok"]}
    for name, draft in (("valid", "ok"), ("bad", "bad_nb"), ("pair", "pair")):
        cfg = config(src, f"a1-{name}")
        cfg["a1"] = True
        s = asyncio.run(pipeline.compile_lesson(cfg, Fake({**base, "draft": [draft]}, a1=True),
                                                tmp / "results" / f"a1-{name}", tmp / "text" / f"a1-{name}"))
        expect(s["controls"]["a1_instruction"] is True,
               f"a1 control: a1 on holds whatever the model drafts ({name})")
    cfg = config(src, "a1-off")
    cfg["a1"] = False
    off = asyncio.run(pipeline.compile_lesson(cfg, Fake(base, a1=False), tmp / "results" / "a1-off",
                                              tmp / "text" / "a1-off"))
    expect("a1_instruction" not in (off.get("controls") or {}),
           "a1 control: cfg a1 off writes no a1_instruction entry")
    absent, _ = run(tmp / "a1-absent", src, "a1-absent", base)
    expect("a1_instruction" not in (absent.get("controls") or {}), "a1 control: the key absent writes none")


# ---------------------------------------------------------------- the harness baseline (review A12)

BASELINE = Path(__file__).with_name("dryrun_baseline.json")


class Recording(Fake):
    """A Fake that fingerprints every provider call before it answers."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.prints: list[str] = []

    async def __call__(self, model: str, system: str, user: str, cap: int, budget: float) -> dict[str, Any]:
        text = json.dumps([model, system, user, cap, budget], sort_keys=True, ensure_ascii=False)
        self.prints.append(hashlib.sha256(text.encode("utf-8")).hexdigest())
        return await super().__call__(model, system, user, cap, budget)


# ---------------------------------------------------------------- a budget stop with all-zero usage

def budget_zero_cases(tmp: Path, src: Path) -> None:
    """A CLI budget stop (error_max_budget_usd) can return a complete answer, all-zero usage and a correct cost
    (principle-pair-retest seq 6). The output count is then bounded by the cost: output_tokens_max = floor(cost / the
    output price), and the row is not truncated unless that bound reaches the cap. Outside scenarios(): the fingerprint
    baseline (dryrun_baseline.json) does not cover these runs, and no baseline key changes."""
    E = evaluate
    out_price = PRICES["claude-opus-5-5"]["output"]
    # r19: a complete zero-usage revise is accepted; the row says the usage is missing and carries the bound
    s, _ = run(tmp, src, "r19-zero-revise", {"draft": ["bad_nb"], "revise": ["budget_zero_usage"]})
    rv = [c for c in s["calls"] if c["stage"] == "revise"]
    expect(s["stop"] == "passed" and len(rv) == 1 and rv[0]["outcome"] == "ok",
           "r19 a complete zero-usage revise is accepted")
    row = rv[0]
    expect(row.get("usage_missing") is True and row["output_tokens"] is None and row["thinking_tokens"] is None,
           "r19 usage_missing: output and thinking tokens are not counted as 0")
    expect(row["output_tokens_max"] == math.floor(row["total_cost_usd"] * 1e6 / out_price)
           and 0 < row["output_tokens_max"] < row["max_output_tokens"] and row["truncated"] is False,
           "r19 output_tokens_max = floor(cost x 1e6 / output price), below the cap: not truncated")
    expect(row["truncation_unknown"] is True and row["max_budget_usd"] >= row["max_output_tokens"] * out_price / 1e6,
           "r19 end_turn under a budget at or above cap x output price: truncation unknown, not cut")
    expect(not any(c.get("usage_missing") for c in s["calls"] if c is not row),
           "r19 only the zero-usage row carries usage_missing")
    v = E.run_verdict(s, 0.5)
    expect(all(x["seq"] != row["seq"] for x in v["extrapolation"]) and v["headroom"]["notebook_output_max"] is not None
           and v["headroom"]["notebook_output_max"] > 0 and v["checks"]["extrapolation_fits"] is True,
           "r19 evaluator: no extrapolation entry for the zero-usage revise; its bound judges rule 3 and is reported")
    # r20: the bound reaches the revise's cap on an end_turn answer, under a budget at or above cap x output price
    # (32,000 at 20 $/M is $0.64): the stop cannot tell a complete answer from a recovery behind it, so the call is
    # not cut, its truncation is unknown, and rule 2 is undecided (not failed)
    s, _ = run(tmp, src, "r20-zero-cap", {"draft": ["bad_nb"], "revise": ["budget_zero_usage"]}, extra=0.7)
    row = next(c for c in s["calls"] if c["stage"] == "revise")
    expect(row["usage_missing"] is True and row["output_tokens_max"] >= row["max_output_tokens"]
           and row["max_budget_usd"] >= row["max_output_tokens"] * out_price / 1e6 and row["truncated"] is False
           and row["truncation_unknown"] is True and s["stop"] == "passed",
           "r20 end_turn, bound at the cap, budget at or above cap x price: not cut, truncation unknown, run passed")
    v = E.run_verdict(s, 0.5)
    expect(v["checks"]["no_notebook_truncation"] is None and row["seq"] not in v["truncated_calls"],
           "r20 evaluator: rule 2 is undecided, and the call is not in the truncated list")
    # (e): rule 3 on a bound over the cap is undecided; on a measured count over the cap it fails; a bound that fits holds
    over = {"stage": "revise", "usage_missing": True, "measurable": True, "extrapolated_10": 40000}
    expect(E.fits_verdict([over], E.OUT_CAP) is None and E.fits_verdict([{**over, "usage_missing": False}], E.OUT_CAP)
           is False and E.fits_verdict([{**over, "extrapolated_10": 1000}], E.OUT_CAP) is True,
           "(e) rule 3: a bound over the cap is undecided, a counted one over the cap fails, a fitting bound holds")
    # r21: a complete success with zero usage and a cost is not a budget stop: the row is unchanged
    s, _ = run(tmp, src, "r21-zero-success", {"draft": ["bad_nb"], "revise": ["zero_usage_success"]})
    row = next(c for c in s["calls"] if c["stage"] == "revise")
    expect(row["outcome"] == "ok" and row["output_tokens"] == 0
           and not any(k in row for k in ("usage_missing", "output_tokens_max", "truncation_unknown")),
           "r21 a success with zero usage is not usage_missing: its row keeps the baseline's keys")
    # (a)-(d): the decision on a usage_missing call (pipeline.budget_zero_truncation): cap x price is the threshold
    # ($0.64 for 32,000 at $20/M; $1.28 for 64,000)
    small, large = 0.01, 1.0
    expect(pipeline.budget_zero_truncation("end_turn", 40000, 32000, small, 20.0) == (False, False),
           "(a) end_turn, bound at the cap, small budget: not truncated, not unknown (rule 2 then holds)")
    expect(pipeline.budget_zero_truncation("max_tokens", 100, 32000, small, 20.0) == (True, False)
           and pipeline.budget_zero_truncation("max_tokens", 100, 32000, large, 20.0) == (True, False),
           "(b) max_tokens: truncated, at any budget")
    expect(pipeline.budget_zero_truncation(None, 40000, 32000, small, 20.0) == (True, False),
           "(c) no stop_reason, bound at the cap, small budget: truncated")
    expect(pipeline.budget_zero_truncation("end_turn", 70000, 64000, 1.28, 20.0) == (False, True)
           and pipeline.budget_zero_truncation("end_turn", 70000, 64000, 1.27, 20.0) == (False, False),
           "(d) end_turn, budget at or above $1.28 (64,000 at $20/M): truncation unknown; below it: not unknown")
    print(json.dumps({"budget_zero_usage": "PASS"}))


def scrub(x: Any) -> Any:
    """A summary without run ids, wall times and paths."""
    if isinstance(x, dict):
        return {k: scrub(v) for k, v in x.items() if k not in ("run_id", "wall_s") and not k.endswith(("path", "dir"))}
    if isinstance(x, list):
        return [scrub(v) for v in x]
    return x


def fingerprints() -> dict[str, list[str]]:
    """Every provider call of every fake scenario that main drives, in call order, keyed by run id; and under
    `<run id>:summary` the sha256 of that run's summary. Runs at $0 in a temp dir. Its own checks are not counted:
    main counts the scenarios it drives."""
    global Fake, run
    got: dict[str, list[str]] = {}
    real_fake, real_run, checks = Fake, run, CHECKS["ok"]

    def traced(tmp: Path, src: Path, run_id: str, script: dict[str, list[str]], *args: Any,
               **kwargs: Any) -> tuple[dict[str, Any], Fake]:
        expect(run_id not in got, f"baseline: run id {run_id} is unique")
        s, f = real_run(tmp, src, run_id, script, *args, **kwargs)
        assert isinstance(f, Recording)
        got[run_id] = f.prints
        digest = hashlib.sha256(json.dumps(scrub(s), sort_keys=True, ensure_ascii=False).encode("utf-8"))
        got[f"{run_id}:summary"] = [digest.hexdigest()]
        return s, f

    Fake, run = Recording, traced
    try:
        with tempfile.TemporaryDirectory(prefix="prereq-cost-base-") as t:
            tmp = Path(t)
            src = tmp / "source"
            synthetic_source(src)
            scenarios(tmp, src)
            remeasure_cases(tmp, src)
    finally:
        Fake, run, CHECKS["ok"] = real_fake, real_run, checks
    return got


def main() -> None:
    if "--write-baseline" in sys.argv:
        BASELINE.write_text(json.dumps(fingerprints(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps({"baseline_written": BASELINE.name}))
        return
    with tempfile.TemporaryDirectory(prefix="prereq-cost-dry-") as t:
        tmp = Path(t)
        src = tmp / "source"
        synthetic_source(src)
        runs = scenarios(tmp, src)
        policy = R.a1_policy(config(src, "x")["catalogue"])
        n_rules = rule_cases(policy)
        n_fuzz = fuzz(policy)
        report_cases()
        evaluator_cases(runs)
        driver_cases(tmp, runs)
        remeasure_cases(tmp, src)
        diagram_cases(tmp, src, runs)
        diagram_b7_cases(tmp, src)
        measure_revise_cases(tmp, src)
        mission_cases(tmp, src)
        a1_control_cases(tmp, src)
        budget_zero_cases(tmp, src)
        summaries =list((tmp / "results").glob("*/summary.json"))
        n_calls = sum(len(json.loads(p.read_text())["calls"]) for p in summaries)
    expect(BASELINE.exists(), "dryrun_baseline.json is missing: run dryrun.py --write-baseline")
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    got = fingerprints()
    expect(set(got) == set(baseline), "baseline: the scenario set matches dryrun_baseline.json")
    for key in sorted(baseline):
        expect(got[key] == baseline[key], f"baseline: {key} changed (provider call or summary)")
    print(json.dumps({"dry_run": "PASS", "checks": CHECKS["ok"], "fake_runs": len(summaries),
                      "fake_model_calls": n_calls, "rule_mutations": n_rules, "fuzz_rounds": n_fuzz,
                      "network": False, "keychain": False, "spend_usd": 0}))


if __name__ == "__main__":
    main()
