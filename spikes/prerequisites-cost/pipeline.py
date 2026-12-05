"""One L02 compile of the joint spike prerequisites-cost + principle-pair-cost (README.md), with the per-run cap.

    python pipeline.py <config.json>          (in the container; the real model through the Agent SDK)
    dryrun.py calls `compile_lesson` with a fake model (no network, no Keychain)

Stage order mirrors SRV-PIPELINE FR-PIPELINE-5 as revised by ADR-0039 plus the two changes measured here:
skills_plan (code) -> draft -> [rules (code) -> fact_check -> adversarial_review], the first failing check loops to
revise (at most 3 loops, each admitted by the loop rule below) -> prerequisites (once, on the final notebook) ->
findings (code: arms). No lab_verification (no labs). Writes numbers to <numbers>/ (calls.jsonl, steps.jsonl,
summary.json; no book text) and stage outputs to <text>/ (gitignored, outside the repository's tracked files).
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
# (model, max_output_tokens, floor_reserve_usd): stages.yaml at 83bb8095 for the shipped stages; prerequisites is
# chosen here: the draft task class (Opus, the dearer model, so its measured cost bounds a Sonnet choice from above)
# and the report-stage cap of 16,000.
STAGES: dict[str, tuple[str, int, float | None]] = {
    "draft": (OPUS, 32000, 0.61), "fact_check": (SONNET, 16000, 0.25), "adversarial_review": (OPUS, 16000, 0.53),
    "revise": (OPUS, 32000, 0.88), "prerequisites": (OPUS, 16000, None),
}
NOTEBOOK_STAGES = ("draft", "revise")
MAX_LOOPS = 3            # stages.yaml max_loops
MAX_ATTEMPTS = 3         # bounds.stage_max_attempts (output_invalid and transient provider errors)
CHARS_PER_TOKEN = 2.0    # reserve estimate; measured 2.51 on L02's source (compile-cost RESULT.md), 25% margin
CLI_OVERHEAD_TOKENS = 7000  # the CLI's own prompt: 6,803 measured with the preset (compile-cost); here a file replaces it
RECOVERY = 3             # bounds.cli_output_recovery_max: the CLI re-requests at most 3 times past the output cap
REPORT_CHARS = 32000     # a planned revise's report: at most 16,000 tokens at 2 characters a token


class Stop(Exception):
    """Ends the run early with a stop code (README "Stops")."""

    def __init__(self, code: str, stage: str) -> None:
        super().__init__(code)
        self.code, self.stage = code, stage


Provider = Callable[[str, str, str, int, float], Awaitable[dict[str, Any]]]


class Run:
    def __init__(self, cfg: dict[str, Any], provider: Provider, numbers: Path, text: Path) -> None:
        self.cfg, self.provider, self.numbers, self.text = cfg, provider, numbers, text
        self.cap = float(cfg["cap_usd"])
        self.prices = cfg["pricing"]
        self.spent = 0.0
        self.seq = 0
        self.loop = 0
        pages = R.read_pages(Path(cfg["source_dir"]))
        self.source, self.aliases = R.render_source(pages)
        self.source_sha256 = R.sha256_text(self.source)
        self.policy = R.a1_policy(cfg["catalogue"])
        self.plan = R.skills_plan(self.policy)
        self.instructions = {"draft": prompts.draft(self.plan), "revise": prompts.revise(self.plan),
                             "fact_check": prompts.FACT_CHECK, "adversarial_review": prompts.REVIEW,
                             "prerequisites": prompts.PREREQUISITES}
        self.calls: list[dict[str, Any]] = []

    # -- money ------------------------------------------------------------------------------------------------
    def reserve(self, stage: str, prompt_chars: int) -> tuple[float, float]:
        """(R, R_rec): R bounds one response at the output cap with every input token at the 1-hour cache-write rate
        (the dearest input rate); R_rec bounds one recovery request, which also re-sends up to 3 capped outputs."""
        model, cap, _ = STAGES[stage]
        p = self.prices[model]
        tokens = math.ceil(prompt_chars / CHARS_PER_TOKEN) + CLI_OVERHEAD_TOKENS
        r = (tokens * p["cache_write_1h"] + cap * p["output"]) / 1e6
        return r, r + RECOVERY * cap * p["cache_write_1h"] / 1e6

    def planned(self, stages: list[str], nb_chars: int) -> float:
        fixed = len(self.source) + len(R.PREAMBLE)
        total = 0.0
        for s in stages:
            extra = REPORT_CHARS if s == "revise" else nb_chars // 10 if s == "fact_check" else 0
            total += self.reserve(s, fixed + len(self.instructions[s]) + nb_chars + extra)[0]
        return total

    # -- one model stage ----------------------------------------------------------------------------------------
    async def stage(self, stage: str, user: dict[str, Any], after: list[str], nb_chars: int,
                    check: Callable[[Any], Any]) -> tuple[Any, Any, dict[str, Any]]:
        """Runs a model stage with the per-run cap: refuses when what is left, after the reserves of the stages still
        planned (`after`), is below this stage's R; passes max_budget_usd so that a call cannot spend past that limit
        (one request at most R_rec beyond max_budget_usd). Returns (parsed output, checked value, call row)."""
        model, cap, _ = STAGES[stage]
        system = f"{self.source}\n\n{R.PREAMBLE}\n\n{self.instructions[stage]}"
        body = json.dumps(user, ensure_ascii=False)
        for attempt in range(1, MAX_ATTEMPTS + 1):
            limit = self.cap - self.spent - self.planned(after, nb_chars)
            r, r_rec = self.reserve(stage, len(system) + len(body))
            if limit < r:
                raise Stop("refused", stage)
            budget = max(0.01, round(limit - r_rec, 4))
            res = await self.provider(model, system, body, cap, budget)
            self.seq += 1
            cost = float(res.get("cost") or 0.0)
            self.spent += cost
            usage = res.get("usage") or {}
            out = int(usage.get("output_tokens") or 0)
            truncated = out >= cap or res.get("stop_reason") == "max_tokens"
            text = res.get("text") or ""
            (self.text / f"{self.seq:02d}-{stage}.json").write_text(text, encoding="utf-8")
            row = {"seq": self.seq, "stage": stage, "loop": self.loop, "attempt": attempt, "model": model,
                   "max_output_tokens": cap, "reserve_usd": round(r, 4), "max_budget_usd": budget,
                   "total_cost_usd": res.get("cost"), "usage": usage, "output_tokens": out,
                   "thinking_tokens": res.get("thinking_tokens"), "stop_reason": res.get("stop_reason"),
                   "subtype": res.get("subtype"), "is_error": res.get("is_error"), "num_turns": res.get("num_turns"),
                   "assistant_messages": res.get("assistant_messages"), "wall_s": res.get("wall_s"),
                   "output_chars": len(text), "truncated": truncated, "spent_run": round(self.spent, 6)}
            self.calls.append(row)
            parsed: Any = None
            checked: Any = None
            outcome = "ok"
            if truncated:
                outcome = "truncated"
            elif res.get("is_error") and res.get("subtype") != "error_max_budget_usd":
                outcome = "transient"
            else:
                try:
                    parsed = R.parse_json(text)
                    checked = check(parsed)
                except R.Invalid as e:
                    outcome = f"output_invalid: {str(e).split(':')[0]}"
                if res.get("is_error") and outcome != "ok":
                    outcome = "budget_stop"
            row["outcome"] = outcome
            with (self.numbers / "calls.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row) + "\n")
            print(json.dumps({k: row[k] for k in ("seq", "stage", "loop", "attempt", "total_cost_usd",
                                                  "output_tokens", "outcome", "spent_run")}), flush=True)
            if outcome == "ok":
                return parsed, checked, row
            if outcome in ("truncated", "budget_stop"):
                raise Stop(outcome, stage)
        raise Stop("void_provider" if outcome == "transient" else "stage_failed", stage)

    # -- code steps ---------------------------------------------------------------------------------------------
    def step(self, name: str, row: dict[str, Any]) -> None:
        with (self.numbers / "steps.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"step": name, "loop": self.loop, **row}) + "\n")

    def build(self, raw: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        nb, strips, _arms_dropped = R.build_notebook(raw, self.aliases)  # M': model-written arms dropped
        return nb, strips

    @staticmethod
    def compact(nb: dict[str, Any]) -> dict[str, Any]:
        return {"teaches": nb.get("teaches"), "cells": nb["cells"]}

    def sizes(self, nb: dict[str, Any], row: dict[str, Any]) -> None:
        row["parts"] = R.part_chars(nb)  # kept in summary.json's `calls` (the jsonl row is already written)

    # -- the compile --------------------------------------------------------------------------------------------
    async def compile(self) -> dict[str, Any]:
        t0 = time.monotonic()
        self.step("skills_plan", {"plan": self.plan})
        nb: dict[str, Any] | None = None
        strips: list[dict[str, Any]] = []
        stop, stop_stage, last_checks = None, None, []
        prereq: dict[str, Any] | None = None
        try:
            _, (nb, strips), row = await self.stage("draft", {"lesson": self.cfg["lesson"]},
                                                     ["fact_check", "adversarial_review", "prerequisites"],
                                                     STAGES["draft"][1] * 2, self.build)
            self.sizes(nb, row)
            while True:
                nb_chars = len(json.dumps(self.compact(nb), ensure_ascii=False))
                failed: tuple[str, Any] | None = None
                fails = R.run_rules(nb, strips, self.policy)
                self.step("rules", {"failures": len(fails), "rows": fails})
                last_checks = ["rules"]
                if fails:
                    failed = ("rule_report", {"failures": fails})
                else:
                    keys = R.claim_keys(nb)
                    raw, fr, _ = await self.stage(
                        "fact_check", {"notebook": self.compact(nb), "claims": keys},
                        ["adversarial_review", "prerequisites"], nb_chars,
                        lambda x: R.check_fact_report(x, keys, self.aliases))
                    self.step("fact_check", fr)
                    last_checks.append("fact_check")
                    if fr["fails"]:
                        failed = ("fact_report", raw)
                    else:
                        raw, rv, _ = await self.stage("adversarial_review", {"notebook": self.compact(nb)},
                                                      ["prerequisites"], nb_chars, R.check_review)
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
                need = self.planned(["revise", "fact_check", "adversarial_review", "prerequisites"], nb_chars)
                self.step("loop_rule", {"left": round(self.cap - self.spent, 4), "planned_usd": round(need, 4),
                                        "admitted": self.cap - self.spent >= need})
                if self.cap - self.spent < need:
                    stop = "loop_cap"
                    break
                self.loop += 1
                _, (nb, strips), row = await self.stage(
                    "revise", {"notebook": self.compact(nb), "failed_check": failed[0], failed[0]: failed[1]},
                    ["fact_check", "adversarial_review", "prerequisites"], nb_chars, self.build)
                self.sizes(nb, row)
        except Stop as s:
            stop, stop_stage = ("budget_refused" if s.code == "refused" and s.stage != "draft" else s.code), s.stage
        # prerequisites: once, on the final model-written notebook, unless the run already failed or is void
        if nb is not None and stop in ("passed", "loop_limit", "loop_cap", "budget_refused"):
            nb_chars = len(json.dumps(self.compact(nb), ensure_ascii=False))
            teaches = nb["teaches"] if isinstance(nb.get("teaches"), list) else []
            try:
                _, prereq, _ = await self.stage(
                    "prerequisites", {"notebook": self.compact(nb), "teaches": teaches}, [], nb_chars,
                    lambda x: R.check_prerequisites(x, teaches, self.aliases))
                self.step("prerequisites", prereq)
            except Stop as s:
                stop, stop_stage = ("cap" if s.code == "refused" else s.code), s.stage
        final: dict[str, Any] = {}
        if nb is not None:
            fails = R.run_rules(nb, strips, self.policy)
            f, removed = R.strip_arms(nb, self.policy)
            final = {"rules_failures": len(fails),
                     "a1_rule_failures": sum(1 for x in fails if x["rule"] in A1_RULES),
                     "rule_names": sorted({x["rule"] for x in fails}),
                     "a1_concepts_planned": len(R.a1_concepts(nb.get("teaches"))),
                     "removed_pair_cells": len(removed), "arms": f["arms"], "arm_invariant": R.arm_invariant(f),
                     "parts": R.part_chars(nb)}
            self.step("findings", {k: final[k] for k in ("removed_pair_cells", "arm_invariant")})
            (self.text / "final-M.json").write_text(json.dumps(self.compact(nb), ensure_ascii=False, indent=1),
                                                    encoding="utf-8")
            (self.text / "F.json").write_text(json.dumps(f, ensure_ascii=False, indent=1), encoding="utf-8")
        measured = stop in MEASURED_STOPS
        summary = {"lesson": self.cfg["lesson"]["id"], "run_id": self.cfg["run_id"], "commit": self.cfg["commit"],
                   "source_sha256": self.source_sha256, "source_chars": len(self.source), "spans": len(self.aliases),
                   "cap_usd": self.cap, "sdk": self.cfg.get("sdk"), "status": "measured" if measured else "void",
                   "stop": stop, "stop_stage": stop_stage, "loops": self.loop, "last_checks": last_checks,
                   "total_cost_usd": round(self.spent, 6), "wall_s": round(time.monotonic() - t0, 1),
                   "prerequisites": prereq, "final": final, "calls": self.calls}
        (self.numbers / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
        return summary


A1_RULES = {"skill_incomplete", "skill_unplanned", "facet_unplanned", "case_too_long", "principle_uncited",
            "facet_items_missing", "options_unbalanced"}
# Measured stops (README "Stops"): the rule is applied. Every other stop (void_provider, an exception) is void.
MEASURED_STOPS = {"passed", "loop_limit", "loop_cap", "budget_refused", "truncated", "budget_stop", "cap",
                  "stage_failed"}


async def compile_lesson(cfg: dict[str, Any], provider: Provider, numbers: Path, text: Path) -> dict[str, Any]:
    numbers.mkdir(parents=True, exist_ok=True)
    text.mkdir(parents=True, exist_ok=True)
    run = Run(cfg, provider, numbers, text)
    if cfg.get("source_sha256") and run.source_sha256 != cfg["source_sha256"]:
        summary = {"run_id": cfg["run_id"], "status": "void", "stop": "source_mismatch", "total_cost_usd": 0.0,
                   "calls": []}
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
    except Exception as e:  # noqa: BLE001 - a CLI or transport failure is a transient attempt (void if it persists)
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
    config = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    import claude_agent_sdk
    bundled = Path(claude_agent_sdk.__file__).parent / "_bundled" / "claude.version"
    config["sdk"] = {"claude_agent_sdk": getattr(claude_agent_sdk, "__version__", None),
                     "cli": bundled.read_text().strip() if bundled.exists() else None,
                     "image": os.environ.get("SPIKE_IMAGE")}
    s = asyncio.run(compile_lesson(config, sdk_provider, Path("/out/numbers"), Path("/out/text")))
    print(json.dumps({k: s.get(k) for k in ("status", "stop", "loops", "total_cost_usd")}), flush=True)
