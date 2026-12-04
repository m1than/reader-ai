# Spike mcp-judge — which lever buys MCP sufficiency (prepared 2026-12-01)

**Status: run by the owner 2026-12-01, $0.600188, outcome `pick` = V3 (Results below).**

**Why.** V.spike.judge-gate blocked for the owner on MCP (docs/progress.yaml): the reference order (judge on the top
20 of the preselection before the selection) gave 20 of 90 sufficient against 11 for the judge after the selection
(p 0.035, fact-check net −7 of 30). It could not ship as measured: its input reached about 24,000 characters, over
the lane's 3,000-token cap, and its latency was not measured. Never judge gave 9 of 90, and always-judge gave 12 of
90 at a find p95 of 8.3 s. The tutor's budget (21,000) gave 38 of 90 with the same grader, and the paid Sonnet
evaluation (V.kl-eval-run) gave an MCP sufficiency share of 0.144. The owner decided on 2026-12-01 to dig further.

**Question.** On MCP's channel record, which lever buys the most sufficiency per second of find p95 and per dollar,
within ADR-0039 B10's find p95 < 2.5 s? If no lever stays under 2.5 s, how far over does it go?

## Thinking is not off today (finding folded in before the run)

`thinking_off` (SRV-AGENT FR-AGENT-13 (a): `MAX_THINKING_TOKENS=0`) does not disable thinking for
`claude-haiku-5-5` in the bundled CLI 2.1.330. The code path, read from the strings of
`claude_agent_sdk/_bundled/claude`:

- **The request builder.** With `MAX_THINKING_TOKENS=0` the CLI's thinking config is `disabled` (the SDK's
  `types.py`: "on newer models, 0 = disabled"). It sends
  `thinking: {type: "disabled"}` only when `firstParty && supported && !rejectsDisabled`; otherwise it sends no
  `thinking` field, and the model's default applies.
- **The capability check.** `fdt(model)` (`rejectsDisabled`) returns false only for a fixed list that ends at
  `claude-sonnet-5` and `claude-haiku-4-5`. For any other model it reads the capability
  `rejects_disabled_thinking`, and failing that it returns true on first-party. So for 5.5 models the field is
  omitted.
- **The SDK option does not help.** The SDK's `thinking={"type": "disabled"}` (`--thinking disabled`) reaches the
  same branch, and `CLAUDE_CODE_DISABLE_THINKING` also omits the field.
- **The knob that does reach the branch.** The CLI's capability override `CLAUDE_CODE_MODEL_CAPABILITIES`
  (`<model pattern>=<cap>,-<cap>;…`, function `Rra`). The value `claude-haiku-5-5*=-rejects_disabled_thinking`
  makes `fdt` return false, so the CLI sends `{type: "disabled"}`.
- **Unknown.** Whether the API accepts `disabled` for Haiku 5.5. The CLI's default says it may not. Its own error
  text ("…available with thinking turned off on this model…") shows that some models answer 400.
- **Fallback.** `CLAUDE_CODE_EFFORT_LEVEL=low` lowers thinking without turning it off.

In judge-gate's rows (as investigated), 76 of 87 direct `judge.find` calls thought. Thinking was about 83% of the
output, and 29 of 87 calls went over the 512-token output cap, which triggers the CLI's max_output_tokens recovery:
2 to 4 sequential upstream 2xx in one turn. That is also the likely cause of `multiple_2xx`. So the measured judge
latency (always-judge p95 8.3 s) is probably inflated. This spike measures the judge both ways.

The same cause probably explains judge-gate's grade failures: 127 of 411 grades failed with `sdk_error` and 3 with
`output_invalid`. A plausible mechanism, not verified here because the rows are not in this repository, is that the
CLI's recovery re-requests with a larger `max_tokens`, and agent-proxy refuses that with `output_cap`
(`server/src/reader/agent/proxy.py`, the `max_tokens > entry.max_output_tokens` check). The grader's output cap of 300
leaves the least room for thinking. This spike therefore gives the grader the knob when V-1 finds one, raises the
grader's cap to 1,024 when thinking is not off, retries failed grades, and treats a grade that still fails as missing.

## Arms (driver.py, in run order; 90 questions of `spec/fixtures/eval/pilot-eval-v1.yaml`)

| id | budget | judge | what it measures |
|---|---|---|---|
| V0 | 2,000 | never | the baseline, re-measured with the prefixes overlay active. The run stops (exit 3, before any model call) unless at least half of V0's L1 cards carry a context (`prefixes` row) |
| CALk10 | 2,000 | direct, today's setting, 5 calls | lane calibration (lane overhead = median(V1k10 lane wait − direct wall) on the same 5 inputs) and the thinking reference for `effort_low` |
| V-1 (`P<knob>`) | 2,000 | direct, ≤ 5 calls | the thinking knob probe on real V1k10 inputs, before any grade, so the grader can use the knob. `capability` (3 calls) passes as `off` when all 3 calls return a row, answer ok, output ≤ 512, and report thinking tokens equal to 0 (an unreported count fails). Otherwise `effort_low` (2 calls) passes when both answer ok with output ≤ 512. It is labelled `reduced` when its mean thinking is measured below CALk10's, else `unverified`. Otherwise no knob |
| V2b4000 | 4,000 | never | a larger MCP budget, no judge |
| X2000, X4000 | 2,000 / 4,000 | degraded at once | what a judged query returns when its judge misses the timeout (no call) |
| V1k10, V1k20 | 2,000 | before the selection, top K = 10 / 20, today's thinking_off | the reference order made to fit the lane: per-card snippets within the 3,000-token cap, on the deployed `worker-judge` lane |
| V1offk10, V1offk20 | 2,000 | as V1, with the knob that passed, direct | the judge with thinking really off (`off`), lowered (`reduced`) or of unmeasured change (`unverified`). Run only when a knob passes |
| V3k*K*b4000 | 4,000 | the better V1 arm's outputs, replayed | the combination. K and the judge come from the better arm: the higher sufficient share among its graded judged sets (a tie goes to 10): V1off when a knob passed, else V1. No call: the outputs are replayed from the driver's memo, with their measured latency |

- **Channel.** Like judge-gate and the evaluation (ADR-0039 agent item 23, B9 "Channel"), every find runs on the internal owner
  channel at the arm's budget.
  - The real `mcp` channel serves no L1 card of a personal-use pack (FR-SEARCH-30), and the Bashir pilot is
    personal-use, so "MCP" here means the MCP budget on the owner channel.
  - Both records have `card_context: true` (policy.json; FR-SEARCH-35). An L1 card therefore carries its context
    prefix, which is never cut and counts in the card's cost next to its text (at most `card_budgets.L1` 600 tokens).
    A 2,000-token response now holds fewer cards than in judge-gate, which ran on 2026-11-30, before overlay
    b6090156ce63 was activated (2026-12-01 10:36Z). V0 replaces judge-gate's 9 of 90 as the baseline. Each row
    records the response's `card_tokens` and cards.
  - The owner channel's `budget_max` (21,000) admits 4,000, so no policy number changes for the run.
- **Judge before the selection.** These are judge-gate's reference settings: `always_judge`, `preselect_factor` 1e6
  (the preselection is the capped expanded set, at most `expand_cap` 50) and `judge.timeout_s` 8.0. The slice is the
  top K by score, still under the shipped longest-prefix rule within `judge.input_cap_tokens` 3,000. That is the
  same cap the lane checks (SRV-AGENT `bounds.judge_find_input_tokens_max`).
  - **Snippet.** Each card gets s = ⌊(6,000 − frame characters) / K⌋ − 8 characters: about 560 at K = 10 and 270 at
    K = 20. The context head takes at most half of s and the head of the L1 text takes the rest, both cut at
    whitespace.
  - **Step 7** is unchanged: the kept cards come first under the budget, then the rest of the preselection by
    score.
- **Paths.**
  - **The lane (V1).** The shipped `Waiter`, which is the production path: a `judge_requests` row, the queue,
    `worker-judge` with one CLI per call, agent-proxy and NOTIFY.
  - **Direct (CAL, V-1, V1off).** The shipped `AgentProvider` in the driver process, given the knob through its `cli`
    seam (the shipped `sdk_cli` with extra environment). The knob cannot reach the lane without a shipped change.
    A direct call's latency is therefore counted as its wall time plus the calibrated lane overhead.
- **Timeouts.** These are combined offline, as in judge-gate, for T ∈ {1.5, 2.0, 2.2, 2.5, 3.0, 4.0, 8.0} s.
  - A judged question returns the judged cards when the output was applied within T, and the X set otherwise.
  - Find time at T = t_find − (what the find waited) + min(judge latency [+ overhead if direct], T). A direct arm's
    latency is approximate (`latency_basis` in each outcome).
  - Rows the lane answered from a recorded output (`judge_source: recorded`) have no live latency. They are left out
    of p95 and counted (`recorded_rows_excluded`).
- **Also measured.**
  - `worker-judge` peak memory (cgroup `memory.peak` after a restart, and `docker stats` every second).
  - Judge USD per query: each judged phase's ledger spend divided by 90. V3 is charged its source arm's cost.
  - Per judged arm: the distribution of slice sizes (`slice_cards`), judge sources and codes.
  - On direct calls: whether thinking was reported, thinking tokens, output tokens, the count of calls over 512
    output tokens, and wall p95.
- **Grading.** Each distinct card set per question is graded once by judge-gate's Haiku grader prompt
  (retrieval-ablation's, unchanged). Calibration and probe sets are not graded. Three things differ from judge-gate:
  - **The grader sees the context prefix.** judge-gate's grader saw a card's title and text only. This run's
    `render_cards` adds the context prefix, which the card pays for in its budget and which the judge reads.
  - **The grader's settings depend on V-1.** With an `off` or `reduced` knob, the grader uses the knob (direct
    `AgentProvider` calls through the `cli` argument). Its output cap is 300 when thinking is `off`, 1,024
    otherwise. Every grade in the run uses the same grader, because V-1 runs before any grade.
  - **Failed grades are retried.** A failed grade (any code other than ok) is retried once, at most 60 in all. A grade
    that never comes back ok is missing, never insufficient. judge-gate counted 130 failed grades of 411 as
    insufficient (see its Caveat).

  The comparisons are paired on one grader. Absolute shares are comparable with neither judge-gate nor the Sonnet
  evaluation's 0.144.
- **Privacy.** `rows.jsonl` holds ids, enums, counts, seconds and USD only.

## Pre-registered decision rule (analyze.py `decide`, fixed before the run)

0. **Validity.** There is no decision (`no_decision`) when the run stopped at its cap, or when V0 misses more than 10%
   of its grades. An outcome that misses more than 10% of its grades is not a candidate. The graded count is reported
   for every outcome.
1. **Gain.** A candidate outcome (arm × T) gains when it beats V0 on sufficiency with an exact two-sided McNemar test
   at p < 0.05 (more gains than losses), and loses no question type by more than a net 2 against V0. Both tests count
   only the questions graded ok in both.
2. **Pick.** Among the gaining outcomes with find p95 < 2.5 s, the pick is the one with the most sufficient answers.
   Ties go, in order, to the lower judge USD per query, the smaller budget, the smaller K and the shorter T.
3. **Over the limit.** If no gaining outcome is under 2.5 s, the report gives the best gaining outcome, its p95 and
   how far that p95 is over 2.5 s (`best_over_limit`). If nothing gains, the outcome is `no_gain`.
4. **Efficiency, reported for every outcome, not used to pick:** extra sufficient answers over V0 per second of
   added p95, and per dollar of judge spend per 1,000 queries, together with mean response tokens. V2's cost is in
   tokens that the MCP client reads, not in judge dollars.
5. **Comparisons.** There are about 36 comparisons against V0 (V2, and five judged arms × seven timeouts) at α 0.05
   each, with no correction. A pick that rests on
   p in [0.01, 0.05) is reported as such, and the spec change confirms it with a re-run before it ships.

Expectation, stated now and not part of the rule: with today's setting, the lane judge at this cap kept find p95
under 2.5 s only at T ≤ 2.0 s in judge-gate. The thinking knob is the variable most likely to move V1 under the
limit.

## What each outcome changes (none of it ships from this spike)

- **lever V2 (larger budget, no judge).** No code changes. `policy.json` `channels.mcp` `budget_default` and
  `budget_max` become 4,000 (SRV-SEARCH FR-SEARCH-34 and `proposed_bounds.channel_budgets`). This contradicts the
  accepted ADR-0039: owner decision 17 and B9 set "at most 2,000 tokens per answer" (find and open share that
  budget). So it needs a new ADR with `status: proposed`, and the owner decides.
- **lever V1 or V1off (judge before the selection).** Shipped-code changes, spec first, with deep-reviewer approval
  (complex areas: verification stages, pricing):
  - SRV-SEARCH FR-SEARCH-28 (1): the slice becomes the top K of the preselection, as snippets within
    `judge.input_cap_tokens`.
  - FR-SEARCH-24: the size of that channel's preselection.
  - FR-SEARCH-34: `gate`, K and the snippet rule per channel. Today `gate` is a single global field, so MCP alone
    cannot be judged.
  - The order contradicts ADR-0039 owner decision 18 (the verifying call runs only on what the selection already
    chose), so it needs a proposed ADR for the owner.
  - The ship conditions of judge-gate still hold: the owner's daily judge budget (set at $3.00) and the
    `multiple_2xx` settlement follow-up.
  - An OPS-DEPLOY change sets `worker-judge` `mem_limit` from the measured peak.
- **The thinking knob, whatever lever wins, if V-1 passes.** SRV-AGENT FR-AGENT-13 (a) must change. `thinking_off`
  must make the CLI send `thinking: {type: "disabled"}`: today it adds `MAX_THINKING_TOKENS=0`, which the bundled CLI
  ignores for 5.5 models. The likely form is to add `CLAUDE_CODE_MODEL_CAPABILITIES=<model>*=-rejects_disabled_thinking`
  for the call's model (or `CLAUDE_CODE_EFFORT_LEVEL=low` if only that knob passed). The change needs a test that a
  `thinking_off` call's CLI environment carries the knob, and a live check that the result shows 0 thinking tokens.
  - This touches every `thinking_off` caller (judges, prefixes, tutor), so their costs move too. The `multiple_2xx`
    reserve settlements probably shrink with it.
  - If no knob passes, Haiku 5.5 cannot have thinking turned off through this CLI. FR-AGENT-13 (a) then states only
    what it does: thinking is reduced at best.
- **lever V3.** The V1 / V1off changes and the V2 ADR together.
- **over_limit.** The task blocks for the owner with the p95 overrun.
- **no_gain.** MCP stays `never_judge` at 2,000, judge-gate's owner block closes with "keep never_judge", and MCP's
  sufficiency on this pilot is recorded as limited by the response budget, not by the judge.

## Spend and its cap

As judge-gate: every model call is a `judge.find` ledger row on the owner's `mcp` line, carrying
`daily_budget_usd` = today's mcp-line spend + (cap − this run's spend), so SRV-AGENT's ledger refuses any call past
the cap. The driver stops at the cap too. run.sh refuses a cap above $2.50 (the coordinator's allotment), above the
live budget left (docs/progress.yaml: 40 − 34.332096 = $5.67), or below the estimate. It also refuses to start
within 30 minutes of 00:00 UTC, because the daily ledger scope that carries the cap turns over then. The run is
funded from `live_runs_usd`.

**Estimate** (`python3 spikes/mcp-judge/estimate.py`): upper **$2.48** and expected **$1.03**.

| Calls (max) | n | USD per call (upper) | basis |
|---|---|---|---|
| judge.find, lane, today (V1k10, V1k20) | 180 | 0.002 | expected $0.0017: judge-gate's tutor-lane mean, whose input reached the 3,000-token cap as V1's does. Its MCP lane phase was $0.00044 per call on smaller slices. Both figures are relayed from results/20261130T113510Z, which is not in this repository |
| judge.find, direct (CAL 5, V-1 ≤ 5, V1off 180) | ≤ 190 | 0.002 | worst case $0.00099 (3,000 + 281 + 410 input tokens at the 1-hour write rate $0.20/M, 512 output at $0.50/M); expected $0.00067 with the knob |
| grades, 9 graded arms × 90 | ≤ 810 | 0.002 | worst case $0.00153 at 4,000 (8,000 characters at 0.5 tokens per character + 700 + 410, 1,024 output) |
| grade retries | ≤ 60 | 0.002 | as grades |

- **Why the upper bound uses the floor.** Every call is priced at the $0.002 reserve floor, because judge-gate's calls
  settled at max(SDK cost, reserve) under `multiple_2xx`.
- **Sources.** Rates: `server/src/reader/agent/pricing.yaml`. Sizes and overheads: `spikes/judge-gate/estimate.py`.
- **Cross-check.** judge-gate estimated $2.17 and spent $0.907851.
- **Wall time.** About 370 judge calls and up to 870 grades at concurrency 4: 15 to 25 minutes.
- **Dropped to fit the cap.** V2 at 6,000 would add 90 grades: upper $2.66, over the $2.50 allotment. It needs a cap
  of $2.70 (the owner's decision; $5.67 is left).

## How to run (owner)

```bash
bash spikes/mcp-judge/run.sh --dry-run    # prints the caps, the budget left and the estimate; starts nothing
bash spikes/mcp-judge/run.sh              # cap $2.50
```

The run needs the following:
- the running stack (`reader up`), with `tasks.judge.find: { model: haiku }` in reader.yaml;
- the pilot imported, with its prefixes overlay active;
- no compile running at the same time.

The run restarts `worker-judge` once. The last lines it prints are the decision (`outcome`, `lever`, `pick`, `why`),
the prefix share, the knob result, the grader's settings, the lane overhead, the per-arm call report (slices,
sources, thinking), the grade codes and retries, and the `budget.ledger` row.

**Code.** `driver.py` runs after judge-gate's driver (loaded as a library, `JG_AS_LIBRARY=1`) in one process inside
the `worker` container. It builds its policies in memory. Inside that process only, it patches `cards.judged_text`
and `find.judge_slice`, gated by a context variable. It rebinds judge-gate's `render_cards` and `GRADE_MAX_OUTPUT`
for this program, and passes the knob through `AgentProvider`'s `cli` argument. judge-gate's own runs and every
shipped file are unchanged. `analyze.py` and `estimate.py` reuse judge-gate's statistics and rates. Shipped code never
imports spikes.

## Results

Owner run 2026-12-01 (`results/20261201T113543Z/`, gitignored; ids, enums, counts, seconds and USD only). Spend
$0.600188 of the $2.50 cap, not stopped at the cap; 515 of 517 grade attempts ok (2 output_invalid, both retried
ok): no outcome misses a grade. Prefixes active: 98.5% of 272 L1 cards carry a context. worker-judge peak 716.4 MiB.

**Knob.** `CLAUDE_CODE_MODEL_CAPABILITIES=claude-haiku-5-5*=-rejects_disabled_thinking` turns thinking off: 3 of 3
probe calls ok, thinking reported 0, output median 53 tokens, wall p95 1.19 s. Today's setting (CALk10): thinking on
4 of 4, output median 492, one sdk_error, wall p95 7.8 s. So the grader ran with the knob (max output 300).

| outcome (best timeout) | sufficient of 90 | vs V0 (gains / losses) | find p95 | judge $/query |
|---|---|---|---|---|
| V0: no judge, 2,000 | 29 | — | 0.71 s | 0 |
| V2: no judge, 4,000 | 42 | 14 / 1 | 0.75 s | 0 |
| V1k10: lane, today's thinking, T 2.5 | 31 | 2 / 0 (not significant) | 3.11 s | 0.00136 |
| V1k10: lane, today's thinking, T 8.0 | 42 | 13 / 0 | 8.40 s | 0.00136 |
| V1offk10: knob, T 2.0 | 45 | 16 / 0 | 2.29 s (approx.) | 0.00059 |
| V1offk20: knob, T 2.0 | 38 | 11 / 2 | 2.38 s (approx.) | 0.00066 |
| **V3: V1offk10 at 4,000, T 1.5** | **59** | **30 / 0, p 1.9e-9** | **2.34 s (approx.)** | 0.00059 |
| V3 at T 2.0 | 62 | 33 / 0 | 2.58 s (approx.) | 0.00059 |

- **Decision (pre-registered rule): `pick` V3k10b4000 at T 1.5 s**, 59 of 90 against V0's 29. No type loses (net
  exact +10, fact-check +8, thematic +12). Judged-path completion 0.78; mean card tokens 3,687.
- **Latency is approximate** for V1off and V3: the direct-call wall time plus the lane overhead, calibrated at
  0.14 s on 5 pairs. The lane cannot use the knob without a code change. A lane run must confirm p95 before any
  gate ships.
- **With thinking on, a judge cannot meet 2.5 s.** The judge's gain only appears at an 8 s timeout. Thinking off
  gives the same gain at about 2 s and cuts the judge's cost per query by 57%.
- **The budget alone (V2) is free and fast**: +13 at 0.75 s.
- The earlier judge-gate numbers (9 of 90 for V0) were depressed by failed grades. With the knob, V0 measures 29.

What ships needs, in order:
1. V.thinking-off (SRV-AGENT FR-AGENT-13 a: `thinking_off` sets the capability knob). No ADR conflict.
2. A proposed ADR for the owner: an MCP card budget of 4,000 against ADR-0039 B9 / owner decision 17's 2,000
   tokens per answer, and judge before the selection on the top 10 against decision 18.
3. Then the spec changes named above (FR-SEARCH-24/-28/-34, the per-channel gate) and a lane confirmation run.

## Arm E: cards without context, graded (prepared 2026-12-01; owner run 2026-12-01)

**Status: run; not preferred (results at the end of this section).** Everything above "Arm E grader results" was
written before the run.

**Why.** spikes/prefix-find arm E found that prefixed vectors with cards that carry no context reach a gold-page
recall of 59 of 90 at 2,000 tokens. With the context on the cards, recall is 56 (5 gains / 2 losses, p 0.45).
Recall is not sufficiency. Turning `card_context` off for MCP also reverses an owner decision (decision 2:
FR-SEARCH-35 `card_context` true for mcp and owner). So this section measures sufficiency with one grader in one run.

**Arms** (`MODE=e`; all on the owner channel, 90 questions):

| id | budget | cards | judge |
|---|---|---|---|
| V0 | 2,000 | with context (shipped `card_context` true) | none |
| E0 | 2,000 | without context (in-memory `channels.owner.card_context` false, as prefix-find's arm E) | none |
| V1offk10 (`--arms e0,e3`) | 2,000 | with context | judge first, top 10, snippets, knob on (the levers run's V1offk10 mechanics) |
| E3k10 (`--arms e0,e3`) | 2,000 | without context | as V1offk10. **The judge also sees no context**: its snippets are the L1 text only |
| E4k10b4000 (`--arms e0,e3,e4`) | 4,000 | without context | E3's outputs replayed at 4,000 (no call). Reported, gates nothing |

- **The knob** (`CLAUDE_CODE_MODEL_CAPABILITIES=claude-haiku-5-5*=-rejects_disabled_thinking`, proven in the
  levers run) is on for the judge and the grader, whose output cap is 300. There is no probe and no calibration.
  Judge latency is reported as the direct wall time only, and gates nothing.
- **What the grader sees.** It sees a card's context only when that arm's cards carry it (`render_cards`).
- **Grade keys.** A graded set is (question, card ids, the arm's `card_context`), in driver.py `grade_key` and in
  analyze.py alike, and every grade row carries `ctx`. So an E arm that returns the same card ids as its
  with-context base is graded again without context, and never inherits the base's verdict.
- **Validity checks.**
  - The run stops (`e_check` rows) unless at least half of the L1 cards of each with-context arm carry a context
    (V0, V1offk10), and unless no card of an E arm (E0, E3k10, E4) carries one.
  - The knob is hardcoded with no probe, so any grade or direct judge call that reports thinking > 0 makes every
    pair `no_decision` (`thinking_rows`).
- **Retries.** Failed grades are retried, at most 20.

**Pre-registered rule** (analyze.py `e_decide`; judged arms compared as returned, i.e. at T 8.0):
1. **E0 is preferred over V0** when it is not significantly worse in sufficiency and no type loses a net 2 or more.
   "Significantly worse" means losses > gains at exact two-sided McNemar p < 0.05, on the questions graded ok in
   both arms.
2. **E3k10 is preferred over V1offk10** under the same rule.
3. **Validity.** `no_decision` for a pair when the run stopped at its cap, or when either arm misses more than 10% of
   its grades.
4. **E4 against V1offk10** is reported only.
5. **Reading.** This is a non-inferiority reading at low power: "preferred" means no significant loss on 90 paired
   questions, not equivalence. The report gives gains, losses, pairs and the type nets for each pair. In mode e the
   levers rule's line is not printed (summary.json keeps its fields).

**What each verdict changes.** Neither verdict ships anything by itself.
- If E0 (and E3) are preferred, a spec change sets FR-SEARCH-35 `card_context` false for mcp (and owner), with the
  owner's decision, because it reverses owner decision 2. The prefixes stay in the index.
- If E0 is not preferred, the context stays on the cards, and the recall gain does not carry over to sufficiency.

**Estimate** (`python3 spikes/mcp-judge/estimate.py --mode e --arms …`). The upper bound prices every call at the
$0.002 reserve floor. The expected cost uses the levers run's measured mean of about $0.00068 per call, with the
knob on.

| arms | calls (max) | upper | expected |
|---|---|---|---|
| `e0` | 180 grades + 20 retries | $0.40 | $0.14 |
| `e0,e3` | + 180 judge + 180 grades | $1.12 | $0.38 |
| `e0,e3,e4` | + 90 grades | $1.30 | $0.44 |

The coordinator's limit for this run is $1.00. `e0` fits it. The pair the question needs, `e0,e3`, does not fit
under the floor bound: it needs `--allot 1.15`. The owner sets that. run.sh refuses, before it touches the stack,
any allotment above $2.50 or above the live budget left ($5.07).

```bash
bash spikes/mcp-judge/run.sh --mode e --dry-run                               # caps and estimate only
bash spikes/mcp-judge/run.sh --mode e                                         # E0 vs V0, cap $1.00
bash spikes/mcp-judge/run.sh --mode e --arms e0,e3 --allot 1.15               # + E3 vs V1offk10, cap $1.15
```

### Arm E grader results

**Owner run 2026-12-01** (`--mode e --arms e0,e3 --allot 1.15`; run fa3a80fa, results/e-20261201T174538Z, not
committed): spent **$0.184746** of the $1.15 cap. 351 grades, all ok, 0 retries, 0 failed. Thinking rows 0. The
validity checks passed: 98.5% of the L1 cards carry a context in the with-context arms, and no card in the E arms
does.

| pair | base sufficient | E sufficient | gains | losses | McNemar p | net by type (exact / fact-check / thematic) | verdict |
|---|---|---|---|---|---|---|---|
| E0 vs V0 (no judge) | 30 | 24 | 1 | 7 | 0.070 | −2 / −4 / 0 | not preferred |
| E3k10 vs V1offk10 (judge first, top 10) | 41 | 38 | 7 | 10 | 0.63 | −1 / −2 / 0 | not preferred |

Both pairs fail the type guard: E0 loses a net 4 on fact-check and 2 on exact, and E3k10 a net 2 on fact-check.
Neither loss is significant at 0.05. **Cards without context are not preferred**, so the context stays on the cards
(FR-SEARCH-35 `card_context` true for mcp and owner; owner decision 2 is not reopened).

What this changes in the reading of the free screens:
- prefix-find arm E's recall gain (59 against 56 gold pages) does not carry over to sufficiency. Graded, the same
  cards without context are judged sufficient less often.
- Gold-page recall is therefore not a proxy for this choice. Any free screen that varies `card_context`, such as
  retrieval-search, whose finalists all set owner `card_context` false, needs a graded confirmation before it
  supports a change.

Re-measured bases against the levers run (same grader, a fresh run): V0 30 (was 29) and V1offk10 41 (was 45). The
spread between runs is about 1 to 4 questions, which is the noise to read the levers run's picks against. Judge
calls: wall p95 1.27 s, output median 53 tokens, 0 calls over 512.
