---
id: ADR-0040
title: MCP card budget of 4,000 tokens per answer and, on MCP only, the judge on the top 10 before the selection (amends ADR-0039)
status: proposed            # the owner decides (H3)
date: 2026-12-01
verified_by: ""             # proposed: the stage-2 lane confirmation run below, then SRV-SEARCH's evaluation on the MCP budget
revisit_when: ""            # proposed: see Open questions
supersedes: []
amends: [ADR-0039]
---

## Context

ADR-0039 (accepted) fixes two things that the stage-V measurements now contest on the MCP channel:

- **The token target.** Owner decision 17 (2026-11-25): "`find` and `open` share a 2,000-token budget per answer". B9's targets table repeats "≤ 2,000 tokens per answer"; agent item 15 sets the MCP channel's initial budget to 2,000. `policy.json` today: `channels.mcp` `budget_default` and `budget_max` 2000.
- **The judge's place.** Owner decision 18 (2026-11-26): a verifying model call "runs only at the final step, on what the steps without a model have already selected". B6 step 6 judges the step-5 selection; B10's `judge-gate` rule places every judged variant after the selection.

What was measured (90 questions of `spec/fixtures/eval/pilot-eval-v1.yaml`, owner channel at the MCP budget, ADR-0039 decision 23):

- **judge-gate** (`spikes/judge-gate/RESULT.md`, Results, 2026-11-30): never judge 9 of 90 on MCP; always judge 12 of 90 at find p95 8.28 s; the judge before the selection (top 20) 20 vs 11 after it (p 0.035), over the lane's 3,000-token input cap. The task blocked for the owner (`docs/progress.yaml` V.spike.judge-gate); the owner chose to dig further on 2026-12-01. **Caveat:** 130 of 411 grades failed and were counted as insufficient, so these numbers are depressed (same file, Caveat).
- **prefix-find** (`spikes/prefix-find/RESULT.md`, Results, 2026-12-01, $0): with context prefixes, MCP gold-page recall at 2,000 rose from 45 to 56 of 90 (14 / 3, p 0.0127) although fewer cards fit (3.02 vs 4.41). Of the 34 questions still without a gold page, 28 have one in the 21,000-token response, the median card tokens to the first gold card is 2,200, and 19 are within 4,000. Its lever rule picks the budget.
- **mcp-judge** (`spikes/mcp-judge/RESULT.md`, Results, 2026-12-01, $0.600188, pre-registered rule, 515 of 517 grades ok, no outcome misses a grade):

| outcome | sufficient of 90 | vs V0 (gains / losses) | find p95 | judge $/query |
| --- | --- | --- | --- | --- |
| V0: no judge, 2,000 | 29 | — | 0.71 s | 0 |
| V2: no judge, 4,000 | 42 | 14 / 1, p 0.00098 (computed here) | 0.75 s | 0 |
| V1k10: lane, thinking on, T 8.0 | 42 | 13 / 0 | 8.40 s | 0.00136 |
| V1offk10: judge first, thinking off, 2,000, T 2.0 | 45 | 16 / 0 | 2.29 s (approx.) | 0.00059 |
| V3: V1offk10 at 4,000, T 1.5 | **59** | **30 / 0, p 1.9e-9** | **2.34 s (approx.)** | 0.00059 |

  The rule's pick is V3; no question type loses (exact +10, fact-check +8, thematic +12); judged-path completion 0.78; mean card tokens 3,687; `worker-judge` peak 716.4 MiB at concurrency 4 (judge-gate: 717.5 MiB cgroup). V3's latency is the direct-call wall time plus a lane overhead calibrated at 0.14 s on 5 pairs, because the thinking knob cannot reach the lane without a shipped change.
- **Thinking.** `thinking_off` does not turn thinking off for Haiku 5.5 in CLI 2.1.330; the capability override `CLAUDE_CODE_MODEL_CAPABILITIES=claude-haiku-5-5*=-rejects_disabled_thinking` does (3 of 3 probe calls, thinking 0, output median 53, wall p95 1.19 s; today's setting: output median 492, wall p95 7.8 s) (`spikes/mcp-judge/RESULT.md`, Knob; `docs/progress.yaml` V.thinking-off). V.thinking-off makes this the shipped behaviour of SRV-AGENT FR-AGENT-13 (a); it needs no ADR.

## Options

| Option | Gives (of 90, vs V0 29) | Costs (numbers) |
| --- | --- | --- |
| A. Keep 2,000, never judge | 29 | — |
| B. Budget 4,000, never judge (V2) | 42 (14 / 1) | p95 0.75 s; $0 judge; up to 2,000 more tokens per answer for the client |
| C. Judge first on the top 10 at 2,000 (V1offk10) | 45 (16 / 0) | p95 2.29 s approx.; $0.00059 per query; amends decision 18 |
| D. B and C together (V3) | 59 (30 / 0, p 1.9e-9) | p95 2.34 s approx.; $0.00059 per query; completion 0.78; amends decisions 17 and 18 |
| E. Serve MCP cards without context prefixes, so more fit in 2,000 | not measured on sufficiency | prefix-find measured the reverse direction: prefixes raised gold-page recall at 2,000 from 45 to 56 (p 0.0127) |

## Decision

Option D, staged:

1. **Stage 1 (budget).** The MCP channel's card budget becomes 4,000 tokens per answer, shared by `find` and `open` as decision 17 shares 2,000; `brain_map` still counts once per session. The gate stays `never_judge`. Measured: V2, 42 of 90 at 0.75 s, $0.
2. **Stage 2 (judge first, MCP only).** On the MCP channel, `judge.find` reads the top 10 of the preselection by score, before the step-5 selection, as per-card snippets within `judge.input_cap_tokens` (3,000), with thinking really off, judge timeout 1.5 s; step 7 then selects the kept cards first under the response budget (as B6 step 7). The tutor and pipeline channels keep the judge after the selection. Stage 2 ships only when all of these hold:
   - V.thinking-off is done (the knob reaches the `worker-judge` lane);
   - a lane confirmation run of V3 on the deployed lane shows find p95 < 2.5 s and is not significantly worse than V3's 59 of 90 (B10 statistics);
   - the owner's daily judge budget applies to the calling line: on the owner channel `budgets.owner_judge_daily_usd` (SRV-CONFIG FR-CONFIG-28; $3.00, owner 2026-11-30); on real MCP, SRV-MCP's per-token daily cap (ADR-0039 agent item 22, stage 7).

## Rejected options — why (numbers)

- **A** loses 30 questions to D (30 / 0, p 1.9e-9) and 13 net to B (14 / 1) (`spikes/mcp-judge/RESULT.md`).
- **B alone** is stage 1, not the end state: D adds 17 more sufficient answers (42 → 59) for $0.00059 per query.
- **C alone** gives 45 against D's 59 at the same judge cost; the extra budget is free in latency (V0 0.71 s, V2 0.75 s).
- **E** is a hypothesis without a spike. The only measurement points the other way: prefixes raise MCP recall at 2,000 although cards fit 3.02 instead of 4.41 (`spikes/prefix-find/RESULT.md`).
- **The judge with today's thinking** gains nothing within 2.5 s (V1k10 at T 2.5: 31, 2 / 0, p95 3.11 s); its gain needs T 8.0 (p95 8.40 s).
- **Top 20 with the knob** (V1offk20): 38 of 90 (11 / 2) at 2.38 s approx., below top 10's 45.
- **V3 at T 2.0**: 62 of 90, but p95 2.58 s approx., over B10's 2.5 s.

## Consequences

- **MCP clients read more tokens.** V3's mean is 3,687 card tokens per response against at most 2,000 (`spikes/mcp-judge/RESULT.md`). At `pricing.yaml` input rates that is about $0.37 per 1,000 finds for a Haiku 5.5 caller ($0.10/M) and $14.75 for an Opus 5.5 caller ($4.00/M), against at most $0.20 and $8.00 at 2,000.
- **Latency.** Stage 1 adds about 0.04 s p95 (0.71 → 0.75 s). Stage 2 brings find p95 to about 2.34 s, 0.16 s under the 2.5 s target and under ADR-0039's `revisit_when` "find p95 reaches 2.5 s" only by that margin; the number is approximate until the lane run.
- **Daily judge spend.** At $0.00059 per judged query, $3.00 a day buys about 5,080 queries (3.00 / 0.00059). If the ledger still settles a call at the $0.002 reserve floor under `multiple_2xx` (SRV-AGENT FR-AGENT-9), it buys 1,500; V.thinking-off's settle change is meant to remove that overstatement.
- **Degradation rate.** Judged-path completion 0.78 at T 1.5 s means 22% of judged queries degrade, above ADR-0039's `revisit_when` value of 20% for a week (an initial value). The lane run measures it; see Open questions.
- **Memory.** `worker-judge` peaks at 716.4–717.5 MiB at concurrency 4 against today's initial `mem_limit` 2g (`deploy/compose.yaml`); OPS-DEPLOY sets the limit from that peak.
- **B6's bound statement changes on MCP.** The judge's input is no longer every card the response can contain: a top-10 card the selection would not pick can be kept, and a kept card can be outside the step-5 selection. B5's per-pass greedy bounds still hold over each pass's input.

## Amends

| ADR | Section | Was | Becomes | Why |
| --- | --- | --- | --- | --- |
| ADR-0039 | Owner decision 17; B9 targets table; agent item 15 | `find` and `open` share 2,000 tokens per answer; MCP starts at 2,000 | On MCP, 4,000 tokens per answer, shared the same way; other channels unchanged | V2 42 vs V0 29 of 90 (14 / 1) at 0.75 s, $0 |
| ADR-0039 | Owner decision 18; B6 steps 5–6, "Why the judge comes last"; agent item 18 | The judge runs last, on the step-5 selection, input ≤ min(1.5 × budget, 3,000) | On MCP only (stage 2): the judge reads the top 10 of the preselection as snippets within the 3,000-token cap, before the selection; tutor, pipeline and pair linking unchanged | V3 59 vs V0 29 (30 / 0, p 1.9e-9); judge after the selection gains nothing within 2.5 s (judge-gate) |
| ADR-0039 | B10 `judge-gate` row | Every judged variant places the judge after the selection | The MCP gate is set by this ADR's stage-2 conditions | The pre-registered mcp-judge rule picked V3 |

Whatever the table does not name stays in force (A2).

## Rework (A8)

| Area | Files | ~Lines (estimate) | Approved ids that change with their tests (H2) |
| --- | --- | --- | --- |
| Stage 1: MCP budget | `server/src/reader/search/policy/policy.json` `channels.mcp` `budget_default`, `budget_max` 4000; SRV-SEARCH `proposed_bounds.channel_budgets` | 2–10 | FR-SEARCH-34 |
| Stage 2: per-channel gate and judge-first slice | the gate, K and snippet rule per channel in policy (today `gate` is one global field); the preselection size per channel; the slice as the top K snippets | 100–250 | FR-SEARCH-24, -28, -34 |
| Stage 2: lane memory | `deploy/compose.yaml` `worker-judge` `mem_limit` from the measured 716.4–717.5 MiB peak | 2 | FR-DEPLOY-16 |

Changed with this ADR: this file; one pointer line in ADR-0039 (A3); one sentence in the SRV-SEARCH roadmap row (A4); the owner task `V.adr-mcp-retrieval` in `docs/progress.yaml`. V.thinking-off (SRV-AGENT FR-AGENT-13 (a), FR-AGENT-9) is a prerequisite with no ADR conflict and is not rework of this ADR.

## Measurement limits

- **Grader.** Sufficiency is graded by Haiku with judge-gate's grader prompt; the comparisons are paired on one grader, and absolute shares are comparable neither with judge-gate nor with the Sonnet evaluation's 0.144 (`spikes/mcp-judge/RESULT.md`).
- **One book, 90 questions.** All numbers come from the Bashir pilot (Russian), 30 questions per type. They are the owner channel at the MCP budget: the real MCP channel serves no L1 card of `personal-use` material (FR-SEARCH-30), so on Bashir real MCP clients would see L2 and L4 cards only (ADR-0039 B9, Channel).
- **One `find`, no `open`.** The spikes measured one `find` response at the budget; the shared `find` + `open` budget per answer was not measured.
- **Approximate latency.** V1off and V3 latency is direct-call wall time plus a 0.14 s overhead calibrated on 5 pairs; stage 2 waits for the lane run.
- **About 36 comparisons** against V0 at α 0.05 each without correction (mcp-judge rule 5); V3's p 1.9e-9 and V2's 14 / 1 (exact two-sided p 0.00098, computed here) both stay under 0.05 after a Bonferroni factor of 36.
- **Earlier numbers.** judge-gate's MCP figures (9 and 12 of 90) were depressed by 130 failed grades counted as insufficient; mcp-judge re-measured V0 at 29.

## Open questions

1. Accept stage 1 now and stage 2 on its conditions, or stage 1 only?
2. At T 1.5 s, 22% of judged queries degrade against the 20% `revisit_when` value. If the lane run confirms it: keep T 1.5 s and raise that initial value, or another choice?
3. Should the MCP budget be 4,000 for every source, or only once stage 7's openly licensed sources are evaluated on real MCP?
