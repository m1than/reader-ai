# Spike mcp-judge — which lever buys MCP sufficiency (prepared 2026-12-01)

**Status: harness prepared, not run. Model calls: 0. USD: 0.** The owner runs it (below). Nothing in this file is a
measurement of the variants until the Results section is filled.

**Why.** V.spike.judge-gate blocked for the owner on MCP (docs/progress.yaml): the reference order (judge on the top 20
of the preselection before the selection) gave 20 of 90 sufficient against 11 for the judge after the selection
(p 0.035, fact-check net −7 of 30). It could not ship as measured: its input reached about 24,000 characters, over
the lane's 3,000-token cap, and its latency was not measured. Never judge gave 9 of 90 and always-judge 12 of 90
(find p95 8.3 s). The tutor's budget (21,000) gave 38 of 90 with the same grader, and the paid Sonnet evaluation
(V.kl-eval-run) gave an MCP sufficiency share of 0.144. The owner decided on 2026-12-01 to dig further.

**Question.** On MCP's channel record, which lever buys the most sufficiency per second of find p95 and per dollar,
within ADR-0039 B10's find p95 < 2.5 s? If no lever stays under 2.5 s, how far over does it go?

## Variants (driver.py `VARIANTS`, 90 questions of `spec/fixtures/eval/pilot-eval-v1.yaml`)

| id | budget | judge | what it tests |
|---|---|---|---|
| V0 | 2,000 | never | the baseline, re-measured now that the prefixes overlay is active |
| V1k10, V1k20 | 2,000 | before the selection, top K = 10 / 20 | the reference order, made to fit the lane: each card cut to a snippet so the whole input fits the 3,000-token cap, run on the deployed `worker-judge` lane |
| V2b4000, V2b6000 | 4,000 / 6,000 | never | a larger MCP budget, no judge |
| V3k10b4000, V3k20b4000 | 4,000 | V1 at 4,000 | the combination; the judge inputs equal V1's, so the lane's recorded outputs are replayed at $0 |
| X2000, X4000 | 2,000 / 4,000 | degraded at once | what a judged query returns when its judge misses the timeout (no call) |

- **Channel.** Like judge-gate and the evaluation (ADR-0039 decision 23), every find runs on the internal owner
  channel at the variant's budget. The real `mcp` channel serves no L1 card of a personal-use pack (FR-SEARCH-30), and
  the Bashir pilot is personal-use, so "MCP" here means the MCP budget on the owner channel. Both records have
  `card_context: true` (policy.json; FR-SEARCH-35). An L1 card therefore carries its context prefix, which is never
  cut and counts in the card's cost next to its text (at most `card_budgets.L1` 600 tokens). At a fixed budget, cards
  now cost more than in judge-gate, which ran on 2026-11-30 before overlay b6090156ce63 was activated
  (2026-12-01 10:36Z, V.kl-prefixes). So the 2,000-token response holds fewer cards, and V0 replaces judge-gate's
  9 of 90 as the baseline. The driver records each response's card count and tokens (`card_tokens`). The owner
  channel's `budget_max` (21,000) admits 4,000 and 6,000, so no policy number changes for the run.
- **Judge before the selection (V1).** These are judge-gate's reference settings: `always_judge`, `preselect_factor`
  1e6 (the preselection is the capped expanded set, at most `expand_cap` 50), and `judge.timeout_s` 8.0, the schema
  maximum, so the judge's own latency is seen. The slice is the top K of the preselection by score, still under the
  shipped longest-prefix rule within `judge.input_cap_tokens` 3,000. That is the same cap the lane checks
  (SRV-AGENT `bounds.judge_find_input_tokens_max`).
  - **Snippet.** Each card gets s = ⌊(6,000 − the frame's characters) / K⌋ − 8 characters, so the input estimates
    to at most 3,000 tokens at 2.0 characters per token. That is about 560 characters at K = 10 and 270 at K = 20.
    The context head takes at most half of s and the head of the L1 text takes the rest, both cut at whitespace
    (`cards.cut_chars`).
  - **Path.** The call goes through the shipped `Waiter`, so it is a production call: a `judge_requests` row, the
    queue, `worker-judge` with one CLI per call, agent-proxy and NOTIFY. Step 7 is unchanged: the cards the judge
    kept come first under the budget, then the rest of the preselection by score.
  - **Latency.** The run measures the lane's wait (`t_judge_s`), the lane's memory peak (cgroup `memory.peak` after a
    restart, and `docker stats` every second) and the judge cost per query (the phase's ledger spend divided by 90).
- **Timeouts.** These are combined offline, as in judge-gate. For T ∈ {1.5, 2.0, 2.2, 2.5, 3.0, 4.0, 8.0} s, a
  judged question returns the judged cards when the output was applied within T, and the X set otherwise. Find time
  at T = (judged find − judge wait) + min(live wait, T). A V3 row takes its live wait from the V1 row of the same
  question, because its own wait is a replay.
- **Grading.** Each distinct card set per question is graded once, across all variants, by judge-gate's Haiku grader
  (the retrieval-ablation prompt, unchanged). The comparisons are paired on the same grader. Absolute shares are not
  comparable with the Sonnet evaluation's 0.144.
- **Privacy.** `rows.jsonl` holds ids, enums, counts, seconds and USD only.

## Pre-registered decision rule (analyze.py `decide`, fixed before the run)

1. **Gain.** An outcome (variant × T) gains when it beats V0 on sufficiency with an exact two-sided McNemar test at
   p < 0.05 (more gains than losses), and loses no question type by more than a net 2 of 30 against V0.
2. **Pick.** Among the gaining outcomes with find p95 < 2.5 s, the pick is the one with the most sufficient answers.
   Ties go, in order, to the lower judge USD per query, the smaller budget, the smaller K and the shorter T.
3. **Over the limit.** If no gaining outcome is under 2.5 s, the report gives the best gaining outcome, its p95 and
   how far that p95 is over 2.5 s (`best_over_limit`). If nothing gains, the outcome is `no_gain`.
4. **Efficiency, reported for every outcome, not used to pick:** extra sufficient answers over V0 per second of
   added p95, and per dollar of judge spend per 1,000 queries, together with mean response tokens. V2's cost is in
   tokens that the MCP client reads, not in judge dollars.
5. **Comparisons.** There are about 30 comparisons against V0 at α 0.05 each, with no correction. A pick that rests on
   p in [0.01, 0.05) is reported as such, and the spec change confirms it with a re-run before it ships.

Expectation, stated now and not part of the rule: judge-gate measured the judge at this same 3,000-token cap. Its
find p95 stayed under 2.5 s only at T ≤ 2.0 s. V1 is therefore likely to meet the limit only when the X set fills in
for late judge outputs.

## What each outcome changes (none of it ships from this spike)

- **lever V2 (larger budget, no judge).** No code changes. `policy.json` `channels.mcp` `budget_default` and
  `budget_max` become the picked budget (SRV-SEARCH FR-SEARCH-34 and `proposed_bounds.channel_budgets`). This
  contradicts the accepted ADR-0039: owner decision 17 and B9 set "at most 2,000 tokens per answer" (find and open
  share that budget). So it needs a new ADR with `status: proposed`, and the owner decides. B9's token target and
  SRV-MCP's per-answer accounting move with it.
- **lever V1 (judge before the selection, snippets).** Shipped-code changes, spec first, with deep-reviewer approval
  (complex areas: the verification stages, pricing):
  - SRV-SEARCH FR-SEARCH-28 (1): the slice becomes the top K of the preselection, rendered as snippets within
    `judge.input_cap_tokens`, instead of the longest full-card prefix under min(factor × B, cap).
  - FR-SEARCH-24: the preselection's size for that channel.
  - FR-SEARCH-34: `gate`, K and the snippet rule per channel. Today `gate` is a single global field, so MCP alone
    cannot be judged.
  - The order itself contradicts ADR-0039 owner decision 18 (the verifying call runs only on what the selection has
    already chosen), so it needs a new proposed ADR for the owner.
  - The ship conditions of judge-gate still hold: the owner's daily judge budget (set at $3.00) and the
    `multiple_2xx` settlement follow-up (investigator) before any judged gate ships.
  - An OPS-DEPLOY change sets `worker-judge` `mem_limit` from the measured peak.
- **lever V3.** Both of the above.
- **over_limit.** The task blocks for the owner with the p95 overrun. The owner decides whether MCP may exceed B10's
  2.5 s, or whether the judge needs a faster path (that would be a new spike).
- **no_gain.** MCP stays `never_judge` at 2,000, judge-gate's owner block closes with "keep never_judge", and MCP's
  sufficiency on this pilot is recorded as limited by the response budget and the corpus, not by the judge.

## Spend and its cap

As judge-gate: every model call is a `judge.find` ledger row on the owner's `mcp` line, carrying
`daily_budget_usd` = today's mcp-line spend + (cap − this run's spend), so SRV-AGENT's ledger refuses any call past
the cap. The driver stops at the cap too. run.sh refuses a cap above $2.50 (the coordinator's allotment), above the
live budget left (docs/progress.yaml: 40 − 34.332096 = $5.67), or below the estimate. The run is funded from
`live_runs_usd`.

**Estimate** (`python3 spikes/mcp-judge/estimate.py`): upper **$2.34** and expected **$0.76**.

| Calls (max) | n | USD per call (upper) | basis |
|---|---|---|---|
| live judge.find (V1k10, V1k20) | 180 | 0.002 | worst case $0.00099: input 3,000 tokens + 281 prompt + 410 CLI at the 1-hour cache-write rate $0.20/M, 512 output at $0.50/M; below the reserve floor |
| V3 judge.find, live only if V1 left no recorded output | ≤ 180 | 0.002 | as above (expected $0: replays) |
| grades, 9 card-set groups × 90 | ≤ 810 | 0.002 | worst case $0.00157 at 6,000 (12,000 characters at 0.5 tokens per character + 700 frame + 410 CLI, 300 output); below the floor |

- **Why the upper bound uses the floor.** Every judge-gate call settled at max(SDK cost, reserve) under WARNING
  `multiple_2xx` (SRV-AGENT FR-AGENT-9). The reserve is at least the floor of $0.002 that the driver passes, so the
  upper bound prices every call at the floor.
- **Expected.** The expected figure uses 0.40 tokens per character and the measured mean outputs (111 and 59
  tokens). Per call, that is a judge call of about $0.00067 and a grade of $0.0006–0.0013. The rates come from
  `server/src/reader/agent/pricing.yaml`. Sizes and overheads are `spikes/judge-gate/estimate.py`'s, with their
  sources there.
- **Cross-check.** judge-gate estimated an upper bound of $2.17 and spent $0.907851 (settled at the reserve).
- **Wall time.** About 180 live judge calls and up to 810 grades at concurrency 4, at roughly 2 s each: 10 to 15
  minutes.

## How to run (owner)

```bash
bash spikes/mcp-judge/run.sh --dry-run    # prints the caps, the budget left and the estimate; starts nothing
bash spikes/mcp-judge/run.sh              # cap $2.50
```

The run needs the following:
- the running stack (`reader up`), with `tasks.judge.find: { model: haiku }` and `budgets.owner_judge_daily_usd` in
  reader.yaml (the driver passes its own daily budget, so the run does not depend on the amount);
- the pilot imported, with its prefixes overlay active;
- no compile running at the same time.

The run restarts `worker-judge` once. The last lines it prints are the decision (`outcome`, `lever`, `pick`) and the
`budget.ledger` row.

**Code.** `driver.py` runs after judge-gate's driver (loaded as a library, `JG_AS_LIBRARY=1`) in one process inside
the `worker` container. It builds its policies in memory and patches `cards.judged_text` and `find.judge_slice`
inside that process only, gated by a context variable, so no shipped file changes. `analyze.py` and `estimate.py`
reuse judge-gate's statistics and rates. Shipped code never imports spikes.

## Results

Not run.
