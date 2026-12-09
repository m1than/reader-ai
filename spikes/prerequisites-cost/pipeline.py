"""One L02 compile of the joint spike prerequisites-cost + principle-pair-cost (README.md), with the per-run cap.

    python pipeline.py <config.json>          (in the container; the real model through the Agent SDK)
    dryrun.py calls `compile_lesson` with a fake model (no network, no Keychain)

Stage order mirrors SRV-PIPELINE FR-PIPELINE-5 as revised by ADR-0039 plus the two changes measured here:
skills_plan (code) -> draft -> [rules (code) -> fact_check -> adversarial_review], the first failing check loops to
revise (at most 3 loops, each admitted by the loop rule) -> measurement-only fact_check / adversarial_review when the
run never measured one -> prerequisites (once, on the last valid notebook) -> findings (code: arms). No
lab_verification (no labs). Writes numbers to <numbers>/ (calls.jsonl, steps.jsonl, summary.json; no book text) and
stage outputs to <text>/ (gitignored).
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import sys
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import prompts
import rules as R

OPUS, SONNET = "claude-opus-5-5", "claude-sonnet-5-5"
# (model, max_output_tokens): stages.yaml at 83bb8095 for the shipped stages; prerequisites is chosen here: the draft
# task class (Opus, the dearer model, so its measured cost bounds a Sonnet choice from above) and the report cap.
STAGES: dict[str, tuple[str, int]] = {
    "draft": (OPUS, 32000), "fact_check": (SONNET, 16000), "adversarial_review": (OPUS, 16000),
    "revise": (OPUS, 32000), "prerequisites": (OPUS, 16000),
}
MAX_LOOPS = 3            # stages.yaml max_loops
MAX_ATTEMPTS = 3         # bounds.stage_max_attempts; here for output_invalid only (a provider error voids the run)
CHARS_PER_TOKEN = 2.0    # reserve estimate; measured 2.51 on L02's source (compile-cost RESULT.md), 25% margin
CLI_OVERHEAD_TOKENS = 7000  # the CLI's own prompt: 6,803 measured with the preset (compile-cost); margin over 1,000
RECOVERY = 3             # bounds.cli_output_recovery_max: the CLI re-requests at most 3 times past the output cap
REPORT_CHARS = 32000     # a planned revise's report: at most 16,000 tokens at 2 characters a token
# Chosen: a timeout voids the run. 2026-12-05: 1,200 s, 6x the slowest measured stage (190 s, compile-cost revise).
# Re-measure 2026-12-06: 2,400 s. A 64,000-token call plus one recovery request is up to 128,000 output tokens, about
# 1,020 s at the measured ~125 tokens/s (26,733 in 213 s; ~44,000 in 350 s), so 2,400 s is a 2.3x margin.
CALL_TIMEOUT_S = 2400
CHECK_ERRORS = (R.Invalid, TypeError, ValueError, KeyError, AttributeError, IndexError)


class Stop(Exception):
    """Ends the compile loop early with a stop code (README "Stops")."""

    def __init__(self, code: str, stage: str) -> None:
        super().__init__(code)
        self.code, self.stage = code, stage


Provider = Callable[[str, str, str, int, float], Awaitable[dict[str, Any]]]


def budget_zero_truncation(stop_reason: str | None, out_max: int, cap: int, budget: float,
                           price_out: float) -> tuple[bool, bool]:
    """(truncated, truncation_unknown) of a usage_missing call: a budget stop with all-zero usage, whose output count is
    bounded only by its cost (out_max, in tokens, at most the cost over the output price). Below cap x output price
    ($/M) the budget admits one request: its stop_reason decides, and a missing stop_reason falls back to the bound.
    At or above it, a recovery may hide behind the budget stop: the call is cut only on max_tokens, and otherwise
    the truncation is unknown."""
    if budget < cap * price_out / 1e6:
        return stop_reason == "max_tokens" or (stop_reason is None and out_max >= cap), False
    return stop_reason == "max_tokens", stop_reason != "max_tokens"


class Run:
    def __init__(self, cfg: dict[str, Any], provider: Provider, numbers: Path, text: Path) -> None:
        self.cfg, self.provider, self.numbers, self.text = cfg, provider, numbers, text
        self.cap = float(cfg["cap_usd"])
        self.prices = cfg["pricing"]
        self.spent = 0.0
        self.seq = 0
        self.inv = 0
        self.loop = 0
        pages = R.read_pages(Path(cfg["source_dir"]))
        self.source, self.aliases = R.render_source(pages)
        self.source_sha256 = R.sha256_text(self.source)
        # A per-run first line keeps each run cold against the other run's 1-hour cache (README "Deviations"); within
        # a run every stage still shares the prefix, as in the shipped pipeline.
        self.head = f"Compile run {cfg['run_id']}.\n\n"
        # Re-measure 2026-12-06 (README): `a1` false drops A1 (no plan, 0 planned concepts, no A1 prompt text), and
        # `notebook_cap` sets max_output_tokens of draft and revise. Absent keys keep the 2026-12-05 configuration.
        self.a1 = bool(cfg.get("a1", True))
        nb_cap = int(cfg.get("notebook_cap", STAGES["draft"][1]))
        self.stages = {**STAGES, "draft": (STAGES["draft"][0], nb_cap), "revise": (STAGES["revise"][0], nb_cap)}
        self.policy = R.a1_policy(cfg["catalogue"])
        if not self.a1:
            self.policy["max_concepts"] = 0
        self.plan = R.skills_plan(self.policy) if self.a1 else None
        # ADR-0047 D2: `diagrams` is the number of diagrams the drafter writes; absent or 0 changes nothing below.
        self.diagrams = int(cfg.get("diagrams", 0))
        # ADR-0046 D5 (unit 04): `mission` is the owner's mission object, sent to the draft and revise stages only; its
        # text and sha256 never reach the numbers (only the counts in summary["mission"]). Absent: nothing changes.
        mission_json = json.dumps(cfg["mission"], ensure_ascii=False) if "mission" in cfg else ""
        self.mission_part: dict[str, Any] = {"mission": cfg["mission"]} if "mission" in cfg else {}
        self.mission_chars = len(mission_json)
        self.mission_bytes = len(mission_json.encode("utf-8"))
        self.instructions = {"draft": prompts.draft(self.plan, self.diagrams, mission=bool(self.mission_part)),
                             "revise": prompts.revise(self.plan, self.diagrams, mission=bool(self.mission_part)),
                             "fact_check": prompts.fact_check(self.diagrams),
                             "adversarial_review": prompts.review(self.plan, self.diagrams),
                             "prerequisites": prompts.PREREQUISITES}
        self.calls: list[dict[str, Any]] = []
        self.first_try: int | None = None  # the diagram rule failures on the draft's M'
        self.fact_reports: list[tuple[str, dict[str, int]]] = []  # (nb_sha, edge verdict counts), in call order
        # Unit 04b (ADR-0044 D8 rule 3): `measure_revise` asks for one measurement-only revise after prerequisites.
        self.measure_revise = cfg.get("measure_revise") is True
        self.measure_attempted = False
        self.reviews: list[tuple[str, Any]] = []  # (nb_sha, parsed report) of each valid review, in call order

    # -- money ------------------------------------------------------------------------------------------------
    def reserve(self, stage: str, prompt_chars: int) -> tuple[float, float]:
        """(R, R_rec): R bounds one response at the output cap with every input token at the 1-hour cache-write rate
        (the dearest input rate); R_rec bounds one recovery request, which also re-sends up to 3 capped outputs."""
        model, cap = self.stages[stage]
        p = self.prices[model]
        tokens = math.ceil(prompt_chars / CHARS_PER_TOKEN) + CLI_OVERHEAD_TOKENS
        r = (tokens * p["cache_write_1h"] + cap * p["output"]) / 1e6
        return r, r + RECOVERY * cap * p["cache_write_1h"] / 1e6

    def planned(self, stages: list[str], nb_chars: int) -> float:
        fixed = len(self.head) + len(self.source) + len(R.PREAMBLE)
        total = 0.0
        for s in stages:
            extra = REPORT_CHARS if s == "revise" else nb_chars // 10 if s == "fact_check" else 0
            extra += self.mission_chars if s in ("draft", "revise") else 0  # unit 04: every draft and revise input
            total += self.reserve(s, fixed + len(self.instructions[s]) + nb_chars + extra)[0]
        return total

    def log(self, row: dict[str, Any]) -> None:
        with (self.numbers / "calls.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")

    # -- one model stage ----------------------------------------------------------------------------------------
    async def stage(self, stage: str, user: dict[str, Any], after: list[str], nb_chars: int,
                    check: Callable[[Any], Any], measure_only: bool = False,
                    tag: dict[str, Any] | None = None, final_measure: bool = False) -> tuple[Any, Any, dict[str, Any]]:
        """A model stage under the per-run cap. limit = cap - spent - the R of the stages still planned (`after`); the
        call is refused when limit < R; it runs with max_budget_usd = max(0.01, min(limit - R_rec, R)), so the CLI,
        which checks that value on every message, stops after the request that crosses it (that request costs at
        most R_rec): the call's cost stays within `bound` = min(limit, max_budget_usd + R_rec) <= limit. An intent
        row with that bound precedes the call, and a call that returns no cost (an exception, a timeout) is booked
        at its bound for the caps only: it is a provider failure, so the run is void at once and no assumed cost
        reaches a formula term. Only output_invalid is retried (MAX_ATTEMPTS)."""
        model, cap = self.stages[stage]
        system = f"{self.head}{self.source}\n\n{R.PREAMBLE}\n\n{self.instructions[stage]}"
        body = json.dumps(user, ensure_ascii=False)
        self.inv += 1
        for attempt in range(1, MAX_ATTEMPTS + 1):
            limit = self.cap - self.spent - self.planned(after, nb_chars)
            r, r_rec = self.reserve(stage, len(system) + len(body))
            if limit < r:
                raise Stop("refused", stage)
            budget = max(0.01, round(min(limit - r_rec, r), 4))
            bound = round(min(limit, budget + r_rec), 6)
            self.seq += 1
            self.log({"seq": self.seq, "intent": True, "stage": stage, "bound_usd": bound})
            try:
                res = await asyncio.wait_for(self.provider(model, system, body, cap, budget), CALL_TIMEOUT_S)
            except TimeoutError:
                res = {"text": "", "cost": None, "is_error": True, "subtype": "timeout"}
            usage = res.get("usage") or {}
            # No reported cost, or no output-token count to judge the cap by: a provider failure (void).
            assumed = res.get("cost") is None or not isinstance(usage.get("output_tokens"), int)
            cost = bound if res.get("cost") is None else float(res["cost"])
            self.spent += cost
            out = int(usage.get("output_tokens") or 0)
            # A budget stop (error_max_budget_usd) can return a complete answer with all-zero usage and a real cost
            # (principle-pair-retest seq 6). Then the output count is unknown, and the cost bounds it: every output
            # token is paid at the output price and the input costs are added on top, so out_max is an upper bound.
            usage_missing = res.get("subtype") == "error_max_budget_usd" and float(res.get("cost") or 0) > 0 and not any(
                usage.get(k) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
                                       "output_tokens"))
            out_max = math.floor(cost * 1e6 / self.prices[model]["output"]) if usage_missing else out
            # A recovery shows as summed output >= the cap (the result's usage sums every request, FR-AGENT-9), so a
            # budget-stopped recovery is caught by out >= cap as before.
            truncated, unknown = out >= cap or res.get("stop_reason") == "max_tokens", False
            if usage_missing:  # the count is unknown: the cost and the budget decide (budget_zero_truncation)
                truncated, unknown = budget_zero_truncation(res.get("stop_reason"), out_max, cap, budget,
                                                            self.prices[model]["output"])
            text = res.get("text") or ""
            (self.text / f"{self.seq:02d}-{stage}.json").write_text(text, encoding="utf-8")
            row = {"seq": self.seq, "stage": stage, "inv": self.inv, "loop": self.loop, "attempt": attempt,
                   "model": model, "max_output_tokens": cap, "reserve_usd": round(r, 4), "max_budget_usd": budget,
                   "bound_usd": bound, "total_cost_usd": round(cost, 6), "cost_assumed": assumed, "usage": usage,
                   "output_tokens": None if usage_missing else out,
                   "thinking_tokens": None if usage_missing else res.get("thinking_tokens"),
                   "stop_reason": res.get("stop_reason"), "subtype": res.get("subtype"),
                   "is_error": res.get("is_error"), "num_turns": res.get("num_turns"),
                   "assistant_messages": res.get("assistant_messages"), "wall_s": res.get("wall_s"),
                   "output_chars": len(text), "truncated": truncated, "spent_run": round(self.spent, 6)}
            if usage_missing:  # written only on these rows: every other row keeps the baseline's keys
                row |= {"usage_missing": True, "output_tokens_max": out_max, "truncation_unknown": unknown}
            if self.mission_part and stage in ("draft", "revise"):  # unit 04: the control's evidence, per call
                row["mission_sent"] = "mission" in user
            self.calls.append(row)
            parsed: Any = None
            checked: Any = None
            if assumed or (res.get("is_error") and res.get("subtype") != "error_max_budget_usd" and not truncated):
                outcome = "transient"  # a provider failure: the run is void at once (ADR-0044 Decision 8)
            elif truncated:
                outcome = "truncated"
            else:
                try:
                    parsed = R.parse_json(text)
                    checked = check(parsed)
                    outcome = "ok"
                except CHECK_ERRORS as e:
                    outcome = f"output_invalid: {type(e).__name__}"
            row["outcome"] = outcome
            row["measure_only"] = measure_only
            if final_measure:  # ADR-0047 B7: unit 05's evaluate drops a non-ok one before it counts F
                row["final_measure"] = True
            if outcome == "ok" and tag:  # a valid report's record (ADR-0047 D2; `tag` is None with the key absent)
                row.update(tag)
            self.log(row)
            print(json.dumps({k: row[k] for k in ("seq", "stage", "loop", "attempt", "total_cost_usd",
                                                  "output_tokens", "outcome", "spent_run")}), flush=True)
            if outcome == "ok":
                return parsed, checked, row
            if outcome == "truncated":
                raise Stop("truncated", stage)
            if outcome == "transient":
                raise Stop("void_provider", stage)
        raise Stop("stage_failed", stage)  # MAX_ATTEMPTS invalid outputs

    # -- code steps ---------------------------------------------------------------------------------------------
    def step(self, name: str, row: dict[str, Any]) -> None:
        with (self.numbers / "steps.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"step": name, "loop": self.loop, **row}) + "\n")

    def build(self, raw: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        nb, strips, _arms_dropped = R.build_notebook(raw, self.aliases, self.diagrams > 0)  # M': arms dropped
        return nb, strips

    def rules(self, nb: dict[str, Any], strips: list[dict[str, Any]]) -> list[dict[str, Any]]:
        try:
            return R.run_rules(nb, strips, self.policy, self.diagrams > 0)
        except CHECK_ERRORS as e:  # a value the rules did not foresee is a rule failure, never a crash
            return [{"rule": "rule_check_error", "cell": None, "item": type(e).__name__, "concept": None}]

    @staticmethod
    def compact(nb: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {"teaches": nb.get("teaches"), "cells": nb["cells"]}
        if "diagrams" in nb:  # the model steps see the diagrams (ADR-0047 D2); absent with the key absent
            out["diagrams"] = nb["diagrams"]
        return out

    # -- diagrams (ADR-0047 D2; every method below is inert with the cfg key absent) -----------------------------
    def nb_sha(self, nb: dict[str, Any]) -> str:
        return R.sha256_text(json.dumps(self.compact(nb), sort_keys=True))

    def fact_tag(self, nb: dict[str, Any]) -> dict[str, Any] | None:
        """The record a valid fact report carries: the notebook it judged (B7)."""
        return {"nb_sha": self.nb_sha(nb)} if self.diagrams else None

    def judged(self, nb: dict[str, Any], raw: Any) -> None:
        """Keeps a valid fact report's edge verdicts, keyed by the notebook it judged."""
        if self.diagrams:
            self.fact_reports.append((self.nb_sha(nb), R.edge_verdicts(raw, self.aliases)))

    def far_counts(self, nb: dict[str, Any] | None) -> tuple[int, int]:
        """(far cases, far cases on the mission) of the final M' (ADR-0046 A11): an A1 far case is on the mission when
        its far_label is "context" and it carries the harness-only marker. No notebook: (0, 0)."""
        if nb is None:
            return 0, 0
        far = [it for c in nb["cells"] if c["kind"] == "check" and isinstance(c.get("items"), list)
               for it in c["items"] if isinstance(it, dict) and it.get("facet") == "far_case"]
        on = [it for it in far if it.get("far_label") == "context" and it.get("mission") is True]
        return len(far), len(on)

    def controls(self, stop: str | None, unmeasured: list[str], far: tuple[int, int] = (0, 0)) -> dict[str, bool]:
        """Every enabled key's control, the one place that writes summary["controls"]; a key adds its entry here.
        `diagram_request` holds when the draft prompt asks for the cfg's diagram count. `measure_revise` holds when the
        harness made its measure-only revise call attempt (a refusal included), or the run needed none: the stop is
        not a measured one, a loop's revise ran, or the revise had no review or no notebook to start from (recorded in
        `unmeasured`). A run that stays measured therefore never fails this control for a money or provider outcome.
        `mission_sent` holds when the mission has bytes and every draft and revise input held it; `far_case_on_mission`
        holds when `far` (far_counts of the final M') has at least one far case and all of them are on the mission.
        `a1_instruction` (unit 06, B5) exists only when cfg `a1` is true: it holds when A1 is on with 4 concepts and the
        A1 block is in the draft prompt. It reads the harness alone, never the drafted teaches (rule 4 judges those)."""
        out: dict[str, bool] = {}
        if self.diagrams:
            out["diagram_request"] = f"Write exactly {self.diagrams} diagrams." in self.instructions["draft"]
        if self.measure_revise:  # unit 04b: see the docstring's measure_revise entry
            ran = any(c["stage"] == "revise" and not c.get("measure_only") for c in self.calls)
            not_applicable = any(u in unmeasured for u in ("revise:no_review", "revise:no_notebook"))
            out["measure_revise"] = stop not in MEASURE_AFTER or ran or self.measure_attempted or not_applicable
        if self.cfg.get("a1") is True:  # unit 06 (B5): the A1 control, on the harness alone (see the docstring)
            block = self.plan is not None and prompts.a1(self.plan, bool(self.mission_part)) in self.instructions["draft"]
            out["a1_instruction"] = self.a1 and self.policy.get("max_concepts", R.A1_MAX_CONCEPTS) == 4 and block
        if self.mission_part:  # unit 04 (ADR-0046 D5, A11): see the docstring
            total, on = far
            sent = [c.get("mission_sent") is True for c in self.calls if c["stage"] in ("draft", "revise")]
            out["mission_sent"] = self.mission_bytes > 0 and bool(sent) and all(sent)  # at least one draft call
            out["far_case_on_mission"] = total >= 1 and on == total
        return out

    def diagram_block(self, nb: dict[str, Any] | None) -> dict[str, Any]:
        """summary["diagrams"]: what the diagram rules and the rule-3 measurement need (ADR-0047 D2, B7)."""
        if nb is None:
            return {"requested": self.diagrams, "first_try_rule_failures": self.first_try, "final_count": None,
                    "edges_before_strip": None, "edge_claims": None, "edge_supported_last": None,
                    "edge_verdicts_last": None, "last_report_on_final": False}
        sha = self.nb_sha(nb)
        last = [v for s, v in self.fact_reports if s == sha]
        verdicts = last[-1] if last else None
        return {"requested": self.diagrams, "first_try_rule_failures": self.first_try,
                "final_count": len(nb.get("diagrams", [])), "edges_before_strip": nb.get("_edges_before_strip"),
                "edge_claims": sum(1 for k in R.claim_keys(nb) if k["cell"].startswith("diagram:")),
                "edge_supported_last": verdicts["supported"] if verdicts else None, "edge_verdicts_last": verdicts,
                "last_report_on_final": verdicts is not None}

    def nb_chars(self, nb: dict[str, Any]) -> int:
        return len(json.dumps(self.compact(nb), ensure_ascii=False))

    async def measure_revise_call(self, nb: dict[str, Any], n: int, unmeasured: list[str]) -> None:
        """Unit 04b (cfg `measure_revise`): one measurement-only revise on the final M', after prerequisites. Its output
        is validated and written as measure-revise.json; it is never the final M', never in F, never fact-checked. Every
        Stop it raises goes to `unmeasured` and never changes the run's stop (B1, A9)."""
        if any(c["stage"] == "revise" and (c.get("outcome") == "ok" or c.get("truncated")) for c in self.calls):
            return  # a loop's revise ran: rule 3 has its measured revise
        judged = [v for sha, v in self.reviews if sha == self.nb_sha(nb)]
        if not judged:  # no valid review on the final M': nothing to revise against (the review is the input)
            unmeasured.append("revise:no_review")
            return
        user = {"notebook": self.compact(nb), **self.mission_part, "failed_check": "adversarial_review",
                "adversarial_review": judged[-1]}
        self.measure_attempted = True
        try:
            raw, (nb_m, _), row = await self.stage("revise", user, [], n, self.build, measure_only=True)
        except Stop as s:
            unmeasured.append(f"revise:{s.code}")
            return
        row["parts"] = R.part_chars(nb_m)
        (self.text / "measure-revise.json").write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8")

    # -- the compile --------------------------------------------------------------------------------------------
    async def compile(self) -> dict[str, Any]:
        t0 = time.monotonic()
        self.step("skills_plan", {"plan": self.plan, "a1": self.a1})
        nb: dict[str, Any] | None = None
        strips: list[dict[str, Any]] = []
        stop, stop_stage, last_checks = None, None, []
        prereq: dict[str, Any] | None = None
        unmeasured: list[str] = []
        try:
            _, (nb, strips), row = await self.stage("draft", {"lesson": self.cfg["lesson"], **self.mission_part},
                                                     ["fact_check", "adversarial_review", "prerequisites"],
                                                     self.stages["draft"][1] * 2, self.build)
            row["parts"] = R.part_chars(nb)
            if self.diagrams:  # the draft's M' before any revision: summary["diagrams"]["first_try_rule_failures"]
                self.first_try = sum(1 for x in self.rules(nb, strips) if x["rule"] in R.DIAGRAM_RULES)
            while True:
                n = self.nb_chars(nb)
                failed: tuple[str, Any] | None = None
                fails = self.rules(nb, strips)
                self.step("rules", {"failures": len(fails), "rows": fails})
                last_checks = ["rules"]
                if fails:
                    failed = ("rule_report", {"failures": fails})
                else:
                    keys = R.claim_keys(nb)
                    raw, fr, _ = await self.stage(
                        "fact_check", {"notebook": self.compact(nb), "claims": keys},
                        ["adversarial_review", "prerequisites"], n,
                        lambda x: R.check_fact_report(x, keys, self.aliases), tag=self.fact_tag(nb))
                    self.judged(nb, raw)
                    self.step("fact_check", fr)
                    last_checks.append("fact_check")
                    if fr["fails"]:
                        failed = ("fact_report", raw)
                    else:
                        raw, rv, _ = await self.stage("adversarial_review", {"notebook": self.compact(nb)},
                                                      ["prerequisites"], n, R.check_review)
                        self.reviews.append((self.nb_sha(nb), raw))
                        self.step("adversarial_review", rv)
                        last_checks.append("adversarial_review")
                        if rv["fails"]:
                            failed = ("review", raw)
                if failed is None:
                    stop = "passed"
                    break
                if self.loop == MAX_LOOPS:
                    stop = "loop_limit"
                    break
                # Loop rule (FR-PIPELINE-23's shape): a loop starts only if the reserves of its calls plus the
                # prerequisites run fit in what is left of the cap; else the run stops `loop_cap` (measured).
                need = self.planned(["revise", "fact_check", "adversarial_review", "prerequisites"], n)
                self.step("loop_rule", {"left": round(self.cap - self.spent, 4), "planned_usd": round(need, 4),
                                        "admitted": self.cap - self.spent >= need})
                if self.cap - self.spent < need:
                    stop = "loop_cap"
                    break
                self.loop += 1
                try:
                    _, (nb, strips), row = await self.stage(
                        "revise", {"notebook": self.compact(nb), **self.mission_part, "failed_check": failed[0],
                                   failed[0]: failed[1]},
                        ["fact_check", "adversarial_review", "prerequisites"], n, self.build)
                except Stop as s:
                    if s.code == "refused":
                        self.loop -= 1
                    raise
                row["parts"] = R.part_chars(nb)
        except Stop as s:
            stop, stop_stage = ("budget_refused" if s.code == "refused" and s.stage != "draft" else s.code), s.stage
        # Measurement: the formula needs a measured fact_check and review and one prerequisites run, however the run
        # stopped (ADR-0044 Decision 8), on the last valid notebook. Not after a void or a failed stage.
        if nb is not None and stop in MEASURE_AFTER:
            n = self.nb_chars(nb)
            ran = {c["stage"] for c in self.calls if c.get("outcome") == "ok"}
            cut = {c["stage"] for c in self.calls if c.get("truncated")}
            todo = [s for s in ("fact_check", "adversarial_review") if s not in ran]
            for name in todo:
                if name in cut:  # it reached its output cap and never gave a valid output: re-running repeats that
                    unmeasured.append(f"{name}:truncated")
                    continue
                user: dict[str, Any] = {"notebook": self.compact(nb)}
                keys = R.claim_keys(nb)
                if name == "fact_check":
                    user["claims"] = keys
                rest = [x for x in todo if x != name and x not in ran and x not in cut] + ["prerequisites"]
                chk = (lambda x: R.check_fact_report(x, keys, self.aliases)) if name == "fact_check" \
                    else R.check_review
                try:
                    raw_m, rep, _ = await self.stage(name, user, rest, n, chk, measure_only=True,
                                                     tag=self.fact_tag(nb) if name == "fact_check" else None)
                    if name == "fact_check":
                        self.judged(nb, raw_m)
                    ran.add(name)
                    if name == "adversarial_review":
                        self.reviews.append((self.nb_sha(nb), raw_m))
                    self.step(f"{name}_measurement_only", rep)
                except Stop as s:
                    unmeasured.append(f"{name}:{s.code}")
                    if s.code in ("void_provider", "stage_failed"):
                        stop, stop_stage = s.code, s.stage
                        break
            keys_final = R.claim_keys(nb)
            if self.diagrams and stop in MEASURE_AFTER and any(k["cell"].startswith("diagram:") for k in keys_final):
                # ADR-0047 B7: rule 3 judges the final M' and needs an edge claim on it. A fact report on an earlier
                # revision does not count, so a measurement-only fact_check runs on the final M' before prerequisites.
                # A stop it raises is recorded in `unmeasured`; only a provider void also stops the run (its cost is
                # assumed). A stage_failed or truncated call leaves the stop unchanged, so the compile is judged as
                # without the key; its rows carry final_measure, and evaluate drops non-ok ones before F.
                if not any(sha == self.nb_sha(nb) for sha, _ in self.fact_reports):
                    try:
                        raw_f, rep, _ = await self.stage(
                            "fact_check", {"notebook": self.compact(nb), "claims": keys_final}, ["prerequisites"], n,
                            lambda x: R.check_fact_report(x, keys_final, self.aliases), measure_only=True,
                            tag=self.fact_tag(nb), final_measure=True)
                        self.judged(nb, raw_f)
                        self.step("fact_check_final_measurement_only", rep)
                    except Stop as s:
                        unmeasured.append(f"fact_check_final:{s.code}")
                        if s.code == "void_provider":
                            stop, stop_stage = s.code, s.stage
            if stop in MEASURE_AFTER:
                teaches = [c for c in nb["teaches"] if isinstance(c, str)] if isinstance(nb.get("teaches"), list) \
                    else []
                try:
                    _, prereq, _ = await self.stage(
                        "prerequisites", {"notebook": self.compact(nb), "teaches": teaches}, [], n,
                        lambda x: R.check_prerequisites(x, teaches, self.aliases))
                    self.step("prerequisites", prereq)
                except Stop as s:
                    if s.code in ("void_provider", "stage_failed"):
                        stop, stop_stage = s.code, s.stage
                    elif s.code == "refused":
                        stop, stop_stage = "cap", s.stage
                    else:
                        unmeasured.append(f"prerequisites:{s.code}")
            if self.measure_revise and stop in MEASURE_AFTER:  # unit 04b: the last call of the run
                await self.measure_revise_call(nb, n, unmeasured)
        if self.measure_revise and nb is None and stop in MEASURE_AFTER:  # unit 04b: no notebook, nothing to revise
            unmeasured.append("revise:no_notebook")
        final: dict[str, Any] = {}
        if nb is not None:
            fails = self.rules(nb, strips)
            f, removed = R.strip_arms(nb, self.policy)
            final = {"rules_failures": len(fails),
                     "a1_rule_failures": sum(1 for x in fails if x["rule"] in A1_RULES or
                                             x["rule"] == "rule_check_error"),
                     "rule_names": sorted({x["rule"] for x in fails}),
                     "a1_concepts_planned": len(R.a1_concepts(
                         nb.get("teaches"), self.policy.get("max_concepts", R.A1_MAX_CONCEPTS))),
                     "removed_pair_cells": len(removed), "arms": f["arms"], "arm_invariant": R.arm_invariant(f),
                     "parts": R.part_chars(nb)}
            self.step("findings", {k: final[k] for k in ("removed_pair_cells", "arm_invariant")})
            (self.text / "final-M.json").write_text(json.dumps(self.compact(nb), ensure_ascii=False, indent=1),
                                                    encoding="utf-8")
            (self.text / "F.json").write_text(json.dumps(f, ensure_ascii=False, indent=1), encoding="utf-8")
        summary = {"lesson": self.cfg["lesson"]["id"], "run_id": self.cfg["run_id"], "commit": self.cfg["commit"],
                   "prereg": self.cfg.get("prereg"), "a1": self.a1,
                   "notebook_cap": self.stages["draft"][1],
                   "inputs": self.cfg.get("inputs"), "source_sha256": self.source_sha256,
                   "source_chars": len(self.source), "spans": len(self.aliases), "cap_usd": self.cap,
                   "sdk": self.cfg.get("sdk"), "status": "measured" if stop in MEASURED_STOPS else "void",
                   "stop": stop, "stop_stage": stop_stage, "loops": self.loop, "last_checks": last_checks,
                   "unmeasured": unmeasured, "total_cost_usd": round(self.spent, 6),
                   "wall_s": round(time.monotonic() - t0, 1), "prerequisites": prereq, "final": final,
                   "calls": self.calls}
        if "config_tree" in self.cfg:  # A13: carried only when the driver sends it
            summary["config_tree"] = self.cfg["config_tree"]
        if self.diagrams:
            summary["diagrams"] = self.diagram_block(nb)
        far = self.far_counts(nb)
        if self.mission_part:  # unit 04: counts only, never the mission's text or sha256 (B4)
            m = self.cfg["mission"]
            summary["mission"] = {"keys": sorted(m), "outcome_chars": len(m["outcome"]),
                                  "use_contexts": len(m["use_contexts"]), "bytes": self.mission_bytes,
                                  "far_cases": far[0], "far_cases_on_mission": far[1]}
        ctl = self.controls(stop, unmeasured, far)
        if ctl:
            summary["controls"] = ctl
        (self.numbers / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
        return summary


A1_RULES = {"skill_incomplete", "skill_unplanned", "facet_unplanned", "case_too_long", "principle_uncited",
            "facet_items_missing", "options_unbalanced"}
# After these stops the run still measures what the formula needs (README "Stops").
MEASURE_AFTER = {"passed", "loop_limit", "loop_cap", "budget_refused", "truncated"}
# Measured stops: the rules are applied. Every other stop (void_provider, refused draft, a crash) is void.
MEASURED_STOPS = MEASURE_AFTER | {"cap", "stage_failed"}


async def compile_lesson(cfg: dict[str, Any], provider: Provider, numbers: Path, text: Path) -> dict[str, Any]:
    numbers.mkdir(parents=True, exist_ok=True)
    text.mkdir(parents=True, exist_ok=True)
    run = Run(cfg, provider, numbers, text)
    if cfg.get("source_sha256") and run.source_sha256 != cfg["source_sha256"]:
        summary = {"run_id": cfg["run_id"], "commit": cfg["commit"], "prereg": cfg.get("prereg"),
                   "status": "void", "stop": "source_mismatch",
                   "total_cost_usd": 0.0, "calls": []}
        if "config_tree" in cfg:  # A13
            summary["config_tree"] = cfg["config_tree"]
        (numbers / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
        return summary
    return await run.compile()


# ---------------------------------------------------------------------------------------------- the real model

async def sdk_provider(model: str, system: str, user: str, max_output: int, max_budget: float) -> dict[str, Any]:
    """One tool-less CLI call as the shipped provider makes it (FR-AGENT-6, -13): tools=[], max_turns=1,
    setting_sources=[], the system prompt from a file, CLAUDE_CODE_MAX_OUTPUT_TOKENS; thinking at the default (the
    pipeline's stages do not set thinking_off)."""
    from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, ResultMessage, TextBlock, query

    path = Path("/tmp") / f"system-{time.monotonic_ns()}.md"
    path.write_text(system, encoding="utf-8")
    env = {"CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(max_output), "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
           "DISABLE_TELEMETRY": "1"}
    options = ClaudeAgentOptions(tools=[], allowed_tools=[], setting_sources=[], max_turns=1, model=model,
                                 max_budget_usd=max_budget, system_prompt={"type": "file", "path": str(path)},
                                 env=env, cwd="/home/worker")
    t0 = time.monotonic()
    texts: list[str] = []
    result: Any = None
    assistant = 0
    try:
        async for msg in query(prompt=user, options=options):
            if isinstance(msg, AssistantMessage):
                assistant += 1
                texts.append("".join(b.text for b in msg.content if isinstance(b, TextBlock)))
            elif isinstance(msg, ResultMessage):
                result = msg
    except Exception as e:  # noqa: BLE001 - a CLI or transport failure: no result, so the run is void
        print(json.dumps({"provider_exception": type(e).__name__}), flush=True)
    finally:
        path.unlink(missing_ok=True)
    usage = getattr(result, "usage", None) or {}
    details = usage.get("output_tokens_details") if isinstance(usage, dict) else None
    text = result.result if result is not None and isinstance(getattr(result, "result", None), str) \
        and result.result else "".join(texts)
    return {"text": text, "usage": usage, "cost": getattr(result, "total_cost_usd", None),
            "stop_reason": getattr(result, "stop_reason", None), "subtype": getattr(result, "subtype", None),
            "is_error": True if result is None else getattr(result, "is_error", None),
            "num_turns": getattr(result, "num_turns", None), "assistant_messages": assistant,
            "thinking_tokens": details.get("thinking_tokens") if isinstance(details, dict) else None,
            "wall_s": round(time.monotonic() - t0, 1)}


if __name__ == "__main__":
    import claude_agent_sdk
    config = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    bundled = Path(claude_agent_sdk.__file__).parent / "_bundled" / "claude.version"
    config["sdk"] = {"claude_agent_sdk": getattr(claude_agent_sdk, "__version__", None),
                     "cli": bundled.read_text().strip() if bundled.exists() else None,
                     "image": os.environ.get("SPIKE_IMAGE")}
    s = asyncio.run(compile_lesson(config, sdk_provider, Path("/out/numbers"), Path("/out/text")))
    print(json.dumps({k: s.get(k) for k in ("status", "stop", "loops", "total_cost_usd")}), flush=True)
