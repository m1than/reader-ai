---
id: ADR-0040
title: MCP card budget of 4,000 tokens per answer and the judge on the top 10 before the selection, measured on the owner-channel stand-in and staged to stage 7 (amends ADR-0039)
status: accepted            # the owner, 2026-12-04 (confirm-all)
date: 2026-12-01
verified_by: "proposed: stage 2's lane confirmation run (its RESULT.md applying the rule in Decision, stage 2 (c)); the stage-7 SRV-MCP evaluation on shareable L1 material on the real mcp channel (Decision, stage 3); NFR-SEARCH-6 at threshold 4,000; trace-check green"
revisit_when: "proposed: the stage-7 real-MCP measurement does not show 4,000 significantly better than 2,000 (exact McNemar p < 0.05); on the owner channel, judge_ran false on more than 20% of judged queries for a week, or find p95 at or above 2.5 s, or 0 thinking tokens no longer holds on judge.find after a CLI bump"
supersedes: []
amends: [ADR-0039]
---

## Context

ADR-0039 (accepted) fixes two things that the stage-V measurements contest:

- **The token budget.** Owner decision 7 (2026-11-25): "at most 2,000 tokens per answer". Owner decision 17 (2026-11-25): "`find` and `open` share a 2,000-token budget per answer". B8's `find` row ("initial maximum 2,000"), B8's per-channel budget sentence, B9's targets table and agent item 15 repeat it. `policy.json` today: `channels.mcp` 2,000 / 2,000; `channels.owner` `budget_default` 2,000, `budget_max` 21,000.
- **The judge's place.** Owner decision 18 (2026-11-26): a verifying model call "runs only at the final step, on what the steps without a model have already selected". Decision 21: `judge.find` runs "last, on the selected cards". B6 judges the step-5 selection under 1.5 × the budget; B10's `judge-gate` row places every judged variant after the selection.

**Scope of every number below.** All runs used the internal owner channel at the MCP budget (ADR-0039 agent item 23 and B9 "Channel"), so they measure L1 span cards with context prefixes for an entitled caller. The real `mcp` channel serves no L1 card of `personal-use` material (ADR-0039 B8; SRV-SEARCH FR-SEARCH-30). The Bashir pilot is `personal-use` and every `mcp.*` route has layers `[L1]` (`policy.json`), so on the pilot real MCP returns L2 and L4 cards only, for which the context-prefix cost and the L1 snippet judge do not exist. There is no `mcp` caller before stage 7: no SRV-MCP spec exists, and `/api/find` always runs on the owner channel. The gains are therefore measured on a stand-in and unmeasured for real MCP.

What was measured (90 questions of `spec/fixtures/eval/pilot-eval-v1.yaml`):

- **judge-gate** (`spikes/judge-gate/RESULT.md`, Results, 2026-11-30): never judge 9 of 90 at 2,000; always judge 12 of 90 at find p95 8.28 s; the judge before the selection (top 20) 20 vs 11 after it (p 0.035), over the lane's 3,000-token input cap. The task blocked for the owner (`docs/progress.yaml` V.spike.judge-gate). **Caveat:** 130 of 411 grades failed and were counted as insufficient, so these numbers are depressed (same file, Caveat).
- **prefix-find** (`spikes/prefix-find/RESULT.md`, Results, $0): with the prefixes overlay, gold-page recall at 2,000 rose from 45 to 56 of 90 (14 / 3, p 0.0127) although fewer cards fit (3.02 vs 4.41). Of the 34 questions still without a gold page, 28 have one in the 21,000-token response; 19 are within 4,000 card tokens.
- **mcp-judge** (`spikes/mcp-judge/RESULT.md`, Results, $0.600188, pre-registered rule, 515 of 517 grades ok, no outcome misses a grade):

| outcome | sufficient of 90 | vs V0 (gains / losses) | find p95 | judge $/query |
| --- | --- | --- | --- | --- |
| V0: no judge, 2,000 | 29 | — | 0.71 s | 0 |
| V2: no judge, 4,000 | 42 | 14 / 1, p 0.00098 (computed here) | 0.75 s | 0 |
| V1k10: lane, thinking on, T 8.0 | 42 | 13 / 0 | 8.40 s | 0.00136 |
| V1offk10: judge first, thinking off, 2,000, T 2.0 | 45 | 16 / 0 | 2.29 s (approx.) | 0.00059 |
| V3: V1offk10 at 4,000, T 1.5 | **59** | **30 / 0, p 1.9e-9** | **2.34 s (approx.)** | 0.00059 |

  The rule's pick is V3; no question type loses against V0 (exact +10, fact-check +8, thematic +12); judged-path completion 0.78; mean card tokens 3,687. V3's latency is direct-call wall time plus a lane overhead calibrated at 0.14 s on 5 pairs, because the thinking knob does not reach the lane without a shipped change. `worker-judge` peaked at 716.4 MiB at concurrency 4 during the lane arms, which ran with thinking on (judge-gate: 717.5 MiB cgroup).
- **V3 against V2** is not tested in the spike; the counts bound it. In that run V3 contains all of V0's 29 (30 / 0), and V2 lost one of them, so at most V2's 14 gains are outside V3: the worst case is 31 / 14 for V3, exact two-sided p 0.016 (computed here). The per-type rule against V2 cannot be derived from the published counts.
- **Why 4,000.** It is the only larger budget measured. 6,000 was dropped to fit the $2.50 cap (+$0.18; `spikes/mcp-judge/RESULT.md`, Spend).
- **Thinking.** `thinking_off` does not turn thinking off for Haiku 5.5 in CLI 2.1.330; `CLAUDE_CODE_MODEL_CAPABILITIES=claude-haiku-5-5*=-rejects_disabled_thinking` does (3 of 3 probe calls, thinking 0, output median 53, wall p95 1.19 s; today's setting: output median 492, wall p95 7.8 s). V.thinking-off makes this the shipped behaviour (SRV-AGENT FR-AGENT-13 (a)) and changes FR-AGENT-9's settle rule; it needs no ADR.

## Options

| Option | Gives on the stand-in (of 90, vs V0 29) | Costs (numbers) |
| --- | --- | --- |
| A. Keep 2,000, never judge | 29 | — |
| B. Budget 4,000, never judge (V2) | 42 (14 / 1) | p95 0.75 s; $0 judge; up to 2,000 more tokens per answer for the client |
| C. Judge first on the top 10 at 2,000 (V1offk10) | 45 (16 / 0) | p95 2.29 s approx.; $0.00059 per query; amends decision 18 |
| D. B and C together (V3) | 59 (30 / 0, p 1.9e-9) | p95 2.34 s approx.; $0.00059 per query; completion 0.78; amends decisions 7, 17, 18, 21 |
| E. Keep the prefixed vectors, serve cards without their context at 2,000 | 24 against a re-measured V0 of 30 (1 / 7, p 0.070; exact −2, fact-check −4) | Gold-page recall rises (59 vs 56, prefix-find arm E, $0), but graded sufficiency falls; with the judge first (E3k10), 38 vs 41 (7 / 10, fact-check −2) |

## Decision

Option D, in three stages. Nothing a client reads changes before stage 7.

**Stage 1: budget, record only.**
- `mcp` channel: `budget_default` = `budget_max` = 4,000; the per-answer target is 4,000 (B9, NFR-SEARCH-6), shared by `find` and `open` as decision 17 shares 2,000. Both the per-response maximum (B8 `find` row) and the per-answer target are amended. At V3's mean of 3,687 card tokens, a full `find` leaves about 300 tokens for `open`; the shared per-answer total was not measured.
- `owner` channel: unchanged (2,000 / 21,000, `never_judge`). The evaluation's `mcp` profile reads `channels.mcp.budget_default` (SRV-OBS FR-OBS-44), so it measures at 4,000 on the owner channel.
- Gate everywhere: `never_judge`.

**Stage 2: judge first on the owner channel only**, the stand-in where every number was measured. `mcp`, `tutor` and `pipeline` stay `never_judge` (so SRV-SEARCH kl_open_points 5 (c), the tutor's waiter, does not apply: the gate becomes per channel and the tutor's does not change).
- The owner channel record, exactly as measured (`spikes/mcp-judge/RESULT.md`, "Judge before the selection"): gate `always_judge`; step 5 keeps the top 50 of the expanded set by score (the preselection is the capped expanded set, `expand_cap` 50; no 1.5 × selection); step 6 judges the top 10 of it by score as per-card snippets of s = ⌊(6,000 − frame characters) / 10⌋ − 8 characters (about 560), context head at most half, within `judge.input_cap_tokens` 3,000; step 7 selects first over the kept cards under the response budget, then over the rest of the capped expanded set under the residual budget; dropped cards are excluded. `judge.timeout_s` on this channel is the T that the stage-2 rule picks from {1.5, 2.0} s. The confirmation runs use 2.0 s.
- **The arms.** The judged arm calls the shipped owner record with `budget` 4,000 (its `budget_max` 21,000 admits it) on the deployed `worker-judge` lane. The degraded arm, a no-call arm like the spike's expand phase, records the response a judged query gets when its judge misses the timeout. It is harness-only, never a policy.
- **Fixed before the first run: two confirmation runs**, at least 6 hours apart, one in the morning and one in the evening (Gulf time). The response at T is assembled per question:
  - the judged set when the waiter's recorded wait for that query (queue hop, call and NOTIFY, as the spike's `t_wait_s`) is at most T;
  - the degraded set otherwise.

  So T 1.5 s is evaluated from the same runs without another call. Degradation (a), sufficiency, the type guard and find p95 (b) are all evaluated on the responses at the chosen T, and each distinct (question, card set) is graded once per run. The rule picks the smaller T at which (a) and (b) hold **in each** run. Preferring the smaller T is a latency choice: in the levers run, the larger T was better on sufficiency (62 against 59 of 90), and the owner sees both values in the report. Judge calls cost about $0.05 per 90 questions, and one run's grades about $0.20.
- **No re-roll.** If a confirmation fails without a configuration change, the task blocks for the owner. The run is not repeated until it passes. A changed configuration is a new pre-registration and two new runs.
- Stage 2 ships only when all of these hold, in each of the two runs:
  - (a) **Degradation.** `judge_ran` false on at most 20% of judged queries at the chosen T (ADR-0039 `revisit_when`). One draw does not settle this. At 1.5 s, the levers run gave 22% and the arm E run, six hours later, 2–4% (see Measurement limits, Run-to-run spread).
  - (b) **Gain.** Each run re-measures V0 (2,000, never) and V2 (4,000, never) on the same 90 questions with the same grader ($0 judge arms), then the judged arm. Each distinct (question, card set) is graded once per run, so identical sets cannot be discordant. The judged arm must gain significantly over V0 and over V2 (exact McNemar, two-sided p < 0.05), lose no question type by more than a net 2 against either, and keep find p95 < 2.5 s at the chosen T.
  - (c) **Reported**: judged-path completion and `worker-judge` peak memory (cgroup `memory.peak`) with thinking off; OPS-DEPLOY sets `mem_limit` from that run, not from the thinking-on 716 MiB.
  - (d) **Prerequisites**: V.thinking-off done, including its FR-AGENT-9 settle change; V.judge-gate-budget done (`budgets.owner_judge_daily_usd`, SRV-CONFIG FR-CONFIG-28; $3.00, owner 2026-11-30); a live check shows 0 thinking tokens on `judge.find`, re-run on every bump of the bundled CLI.
  - The margin is thin and moves between runs. V3's 2.34 s (levers run) is 0.16 s under the target and rests on an overhead calibrated on 5 pairs. Judge wall p95 was 1.63 s in the levers run and 1.25 s in the arm E run.

**Stage 3: real MCP, at stage 7.** Before 4,000 or the judge-first order becomes the real `mcp` default, the SRV-MCP evaluation re-measures them on real MCP over shareable L1 material (stage 7's openly licensed sources), with the stage-2 rule: 4,000 never judge against 2,000, then judge first at 4,000 against 4,000 never judge. A budget that does not gain returns `channels.mcp` to 2,000; a judge that does not gain keeps `mcp` at `never_judge`. Real MCP's daily judge cap is SRV-MCP's (ADR-0039 agent item 22).

## Rejected options — why (numbers)

- **A** loses 30 questions to D (30 / 0, p 1.9e-9) and 13 net to B (14 / 1) on the stand-in.
- **B alone** is stage 1, not the end state: D adds 17 net over B (worst case 31 / 14, p 0.016) for $0.00059 per query.
- **C alone** gives 45 against D's 59 at the same judge cost; the extra budget costs about 0.04 s p95 (V0 0.71 s, V2 0.75 s). C re-measured at 41 in the arm E run, below B's 42, so the order of B and C is within the noise. The Decision does not rest on it.
- **E** is rejected by the pre-registered type guard. The free prefix-find arm E separated the index from the served context: recall was 59 with cards without context and 56 with it (5 / 2, p 0.45). The graded run (`spikes/mcp-judge/RESULT.md` on V/wave3 d7688482, Arm E grader results; $0.184746, 351 grades ok, 0 thinking rows) gave E0 24 vs V0 30 (1 / 7, p 0.070, not significant). Its type nets were exact −2 and fact-check −4, so the guard fails. E3k10 scored 38 vs V1offk10 41 (7 / 10, p 0.63, fact-check −2). So `card_context` stays true on `mcp` and `owner`: the owner's decision 2 of 2026-11-30, recorded in SRV-SEARCH FR-SEARCH-35 / `kl_prefixes_revision`, stands. The context costs about 350 tokens per 2,000-token response (prefix-find).
- **The judge with today's thinking** gains nothing within 2.5 s (V1k10 at T 2.5: 31, 2 / 0, p95 3.11 s); its gain needs T 8.0 (p95 8.40 s).
- **Top 20 with the knob** (V1offk20): 38 (11 / 2) at 2.38 s approx., below top 10's 45.
- **V3 at T 2.0**: 62, but p95 2.58 s approx. in the levers run, over the 2.5 s target. In the arm E run, V1offk10's find p95 at T 2.0 was 2.02 s, with no overhead added. That is one draw each, so stage 2's rule chooses T from {1.5, 2.0} on its two runs instead of fixing it here.

## Consequences

- **Before stage 7, no client sees a change.** Stage 1 changes the `mcp` record and the evaluation profile; stage 2 changes the owner channel, which only the owner calls (FR-SEARCH-8). What real MCP gains on L2 and L4 cards of `personal-use` material is unmeasured.
- **Tokens for MCP clients (stage 7 onward, if stage 3 passes).** V3's mean is 3,687 card tokens per response against at most 2,000. At `pricing.yaml` input rates that is about $0.37 per 1,000 finds for a Haiku 5.5 caller ($0.10/M) and $14.75 for an Opus 5.5 caller ($4.00/M), against at most $0.20 and $8.00 at 2,000.
- **Latency.** Stage 1 adds about 0.04 s p95. Stage 2 brings owner-channel find p95 to about 2.34 s, 0.16 s under the target; ADR-0039's `revisit_when` "find p95 reaches 2.5 s" is that close.
- **Daily judge spend.** At $0.00059 per judged query, the owner's $3.00 a day buys about 5,080 queries (3.00 / 0.00059). If a call settles at the $0.002 reserve floor under `multiple_2xx` (SRV-AGENT FR-AGENT-9), it buys 1,500; V.thinking-off's settle change addresses that.
- **Bounds.** With the judge first, the judged cards are no longer a subset of a greedy selection: a top-10 card the selection would not pick can be kept. B5's guarantees hold per greedy pass of step 7 over its own input; there is still no end-to-end bound.
- **Judge input.** On the owner channel the judge reads about 560-character snippets of 10 cards instead of the full span text of the selected slice (ADR-0039 B8 judge-input row); the text bound stays the 3,000-token cap.

## Amends

| ADR | Section | Was | Becomes | Why |
| --- | --- | --- | --- | --- |
| ADR-0039 | Owner decisions 7 and 17; agent item 15 | At most 2,000 tokens per answer, `find` and `open` shared; MCP starts at 2,000 | On `mcp`, 4,000 per answer, shared the same way (stage 1), kept at stage 7 only if stage 3 gains; other channels unchanged | V2 42 vs V0 29 (14 / 1) at 0.75 s, $0, on the stand-in |
| ADR-0039 | B8 `find` row; B8 per-channel budget sentence | "initial maximum 2,000"; "the MCP maximum starts at 2,000 tokens (owner decision 17)" | The `mcp` maximum is 4,000 (stage 1) | As above |
| ADR-0039 | B9 targets table | ≤ 2,000 tokens per answer | ≤ 4,000 tokens per answer on the `mcp` profile | As above |
| ADR-0039 | B10 `judge-gate` row | "MCP at 2,000 tokens"; every judged variant after the selection | The MCP budget and the owner-channel judge order follow this ADR's stages | mcp-judge's pre-registered rule picked V3 |
| ADR-0039 | B6, the `judged` paragraph | "On MCP at the initial values, 1.5 × 2,000 equals the 3,000-token cap, so there is no remainder" | At 4,000, 1.5 × 4,000 = 6,000 exceeds the cap, so a judged `mcp` response can carry an unjudged remainder | Arithmetic at the new budget |
| ADR-0039 | Owner decisions 18 and 21; B6 intro, steps 5–7 and "Why the judge comes last"; agent items 18 and 24 | The judge runs last, on the step-5 selection under 1.5 × the budget, input ≤ min(1.5 × budget, 3,000) | On the owner channel (stage 2), and on `mcp` only after stage 3: the judge reads the top 10 of the capped expanded set as snippets within 3,000 tokens; step 7 selects over the kept cards, then over the rest of the capped expanded set. Tutor, pipeline (the checks after drafting) and pair linking unchanged | V3 59 vs V0 29 (30 / 0, p 1.9e-9); the judge after the selection gains nothing within 2.5 s (judge-gate) |
| ADR-0039 | B7 `judge.find` slot row; B8 judge-input row | Over the top slice of the cards already selected; full span text, ≤ min(1.5 × budget, cap) | On a judge-first channel, over the top 10 of the preselection, about 560-character snippets, ≤ the 3,000-token cap | As above |
| ADR-0039 | B9 span tree of one `find` | The selection under 1.5 × the budget, then the judge wait, then the final selection | On a judge-first channel: the preselection, then the judge wait, then the final selection | As above |
| ADR-0039 | B5, objective of the card-selection rows | The judge's drops are a filter between two greedy selections, the step-5 selection and step 7 | On a judge-first channel there is no step-5 selection: the drops filter the capped expanded set before step 7's two passes | As above |

ADR-0039's `revisit_when` is not changed: stage 2 must meet its 20% value. Whatever the table does not name stays in force (A2).

## Rework (A8)

| Stage | Files | ~Lines (estimate) | Approved ids that change with their tests (H2) |
| --- | --- | --- | --- |
| 1 | `server/src/reader/search/policy/policy.json` `channels.mcp`; SRV-SEARCH `proposed_bounds.channel_budgets`, `kl_tutor_find` ("the mcp channel stays at 2,000") | 2–10 | SRV-SEARCH FR-SEARCH-34, NFR-SEARCH-6 (threshold 2,000 → 4,000); SRV-OBS FR-OBS-44 (the `mcp` profile's 2,000) |
| 2 | `policy.json` and `policy.schema.json`: gate, judge order, K, snippet rule and `judge.timeout_s` per channel (today `gate` and `judge` are global); the preselection size per channel; the slice as top-K snippets | 100–250 | SRV-SEARCH FR-SEARCH-24, -28, -34; INV-SEARCH-11 and VEC-SEARCH-9 (the slice "min(1.5 × budget, the cap)"); SRV-OBS's `find` span tree (`find.preselect`, `find.judge_wait`, `find.select`) |
| 2 | `deploy/compose.yaml` `worker-judge` `mem_limit` from the larger thinking-off peak of the two confirmation runs | 2 | OPS-DEPLOY FR-DEPLOY-16 |
| 3 | SRV-MCP's evaluation and its `mcp` policy values (stage 7) | in that spec | none yet (SRV-MCP has no spec) |

Changed with this ADR: this file; one pointer line in ADR-0039 (A3); one sentence in the SRV-SEARCH roadmap row (A4); `docs/progress.yaml`: the owner task `V.adr-mcp-retrieval`, follow-up tasks gated on it, and V.spike.judge-gate's block pointing to it (A4). One wording fix in `spikes/mcp-judge/RESULT.md` (agent item 23, not decision 23).

## Measurement limits

- **Stand-in.** Owner channel, L1 cards with prefixes, entitled caller; not real MCP (see Context, Scope).
- **Grader.** Haiku with judge-gate's grader prompt. The comparisons are paired on one grader, and absolute shares are comparable neither with judge-gate nor with the Sonnet evaluation's 0.144 (`spikes/mcp-judge/RESULT.md`).
- **One book, 90 questions**, 30 per type, Russian.
- **One `find`, no `open`.** The shared per-answer budget was not measured.
- **Approximate latency** for V1off and V3: direct-call wall time plus a 0.14 s overhead calibrated on 5 pairs.
- **About 36 comparisons** against V0 at α 0.05 each without correction (mcp-judge rule 5). V3's p 1.9e-9 and V2's 14 / 1 (p 0.00098) both stay under 0.05 after a Bonferroni factor of 36.
- **Earlier numbers.** judge-gate's figures (9 and 12 of 90) were depressed by 130 failed grades counted as insufficient; mcp-judge re-measured V0 at 29.
- **Run-to-run spread.** The levers run (20261201T113543Z) and the arm E run (e-20261201T174538Z), six hours apart, were compared from their rows (deep-reviewer recomputation, read-only):
  - **Grader.** V0 returned identical card sets for all 90 questions in both runs, and 5 of 90 grades flipped (3 up, 2 down), giving V0 29 → 30. Over the 137 card sets graded in both runs, 12 flipped (5 up, 7 down). This test-retest figure is the noise floor of a count. It is symmetric, so it does not explain V2's 14 / 1. A second no-judge arm at 4,000 in the same run (X4000) gives 43 with 15 / 1 against V0 (p 0.0005).
  - **Arms.** V1offk10 measured 45 (16 / 0 against V0) in the levers run and 41 (14 / 3, p 0.0127) in the arm E run. Zero losses did not replicate.
  - **Judge latency.** For V1offk10's 90 direct calls, judge wall time was median 1.244 s and p95 1.634 s in the levers run, against 0.978 s and 1.253 s in the arm E run. Completion at T 1.5 s was 0.78 and 0.978. In the levers run, 57 of 90 calls fell between 1.2 and 1.6 s, so the 1.5 s timeout cut through the middle of the distribution; in the arm E run, 7 did.
  - So stage 2 runs a fixed two runs at different times, re-measures its bases inside each, and chooses T from a stated set (Decision, stage 2).
- **Recall is not sufficiency.** For `card_context`, the free gold-page recall leaned one way (59 vs 56, p 0.45) and the graded sufficiency the other (24 vs 30, p 0.070). Neither difference is significant, and the type guard decided. The stage-2 and stage-3 rules gate on graded sufficiency only.

## Open questions

1. Accept stages 1–3 as written, or stage 1 only?
2. If the two runs meet everything but (a) at both T (the levers run had 22% degraded at 1.5 s, the arm E run 2–4%), should the owner raise ADR-0039's 20% `revisit_when` value, or accept a longer timeout only if p95 still holds?
