# Spike judge-gate — whether and when the online judge runs (prepared and run 2026-11-30)

**Status: harness prepared, not run. Model calls: 0. USD: 0.** The owner runs it (below). This file gets the
measured results after the run; until then nothing here is a measurement of the judge.

**Question (ADR-0039 B10, docs/progress.yaml V.spike.judge-gate):** on the internal owner channel at the two judged
channels' budgets (MCP 2,000 tokens; the tutor's source budget 21,000, the judge input at its 3,000-token cap):
Haiku `judge.find` p95 and judged-path completion on the deployed `worker-judge` lane (one CLI per call), the steps
other than the judge, the lane's peak memory, the gate fire rate, sufficiency, and the cost of one run; the judge
after the selection (B6) for score order only, judge on every query and gated at several margins; the earlier order
(judge on the top 20 before the selection) once at the best margin, as the reference.

## How to run (owner)

```bash
bash spikes/judge-gate/run.sh --dry-run    # prints the cap and the estimate, starts nothing
bash spikes/judge-gate/run.sh              # cap $2.50 (the default and the maximum without a new owner decision)
```

Needs the running stack (`reader up`) with `tasks.judge.find: { model: haiku }` in reader.yaml and the pilot
imported (eval set `spec/fixtures/eval/pilot-eval-v1.yaml`, source sha256 `61e8d4c3…c9e2b2`). The run does not need
`budgets.owner_judge_daily_usd`: the driver passes its own daily budget (below). Do not compile at the same time.
It restarts `worker-judge` once (to reset its cgroup memory peak). Expected wall time: about 180 live judge calls
and up to 720 grader calls at concurrency 4, about 1.8–2.5 s each (spikes/retrieval-ablation: Haiku p50 1.71 s,
p95 2.31 s per call), so roughly 10–20 minutes.

## Method

- **Shipped code, deployed lane.** `driver.py` runs inside the `worker` container (`docker compose exec`, like the
  live checks). It calls `reader.search.find` on the owner channel, scoped to the pilot material
  (`StoreCorpus(material_sha256=…)`), with spike policies built in memory from the shipped `policy.json` (only
  `gate`, `judge.timeout_s` and, for the reference, `preselect_factor` differ; the file is not changed). The judged
  phase uses the shipped `Waiter`, so each live call takes the production path: `judge_requests` row, the judge
  queue, `worker-judge`, one CLI per call, agent-proxy, NOTIFY, the recorded-output re-read.
- **Phases per channel** (budget 2,000 = MCP's; 21,000 = the tutor's): `score` (gate never_judge; records the top-two
  merged-score gap the gate tests), `judged` (always_judge, timeout 8.0 s, the schema maximum, so the judge's own
  latency is seen past the initial 2.2 s), `expand` (always_judge with a judge that degrades at once: what a judged
  query returns when its judge misses the timeout; no call), `reference` (below). Margin and timeout variants are
  combined offline (`analyze.py`): per question, the gate fires when the gap ≥ m; otherwise the judged response if its
  output was applied within T, else the expanded one. Margins: the 25th, 50th and 75th percentiles of the measured
  gaps, plus 0 (always) and ∞ (never); timeouts 1.5–8.0 s. find time at T = (judged find − judge wait) + min(judge
  wait, T). The judged phase runs at concurrency 4, the lane's concurrency, so latency is measured under a full lane.
- **Reference (earlier order).** Once per channel at the best margin (most sufficient answers at 2.2 s; a tie goes to
  the larger margin): the judge reads the top 20 of the preselection by score before the selection, through the
  provider directly (its input, up to ≈ 24,000 characters, exceeds the lane's 3,000-token cap, so it cannot use the
  lane; it measures quality, not latency); the selection then takes the kept cards first and the rest by find's own
  step 7. Approximation: the preselection is find's budgeted greedy with an unbounded budget over the expanded set, so
  "top 20" is of that set (neighbours included) rather than of the raw candidate list.
- **Sufficiency.** Each distinct card set per (question, channel) is graded once by Haiku 5.5 with the
  retrieval-ablation grader prompt (`spikes/retrieval-ablation/paid.py` JUDGE_SYSTEM, unchanged): sufficient,
  facts present, and for fact-check the claim verdict. The grader differs from the ablation's (Sonnet 5.5), so
  absolute shares are not comparable with that spike; every comparison here is paired on the same grader.
  Slice sufficiency (the judge's own `sufficiency`) is reported for the reference calls.
- **Memory.** `docker stats` every second and the cgroup `memory.peak` of `worker-judge` after its restart.
- **Decision rule** (B10): the cheapest variant (fewest judge calls) not significantly worse than the best (exact
  McNemar, p ≥ 0.05), not worse by more than a net 2 of 30 on any type, with find p95 < 2.5 s; it sets the gate,
  the timeout, the judge-input cap and the lane concurrency per channel. If judge-after-selection at the best margin is
  significantly worse than the reference, or worse by a net > 2 of 30 on any type, the task blocks for the owner with
  both measurements (owner decision 18; the factor stays 1.5, so a loss may also come from a factor that is too small).
- **Privacy.** `rows.jsonl` holds ids, enums, counts, seconds and USD only; no question, fact, card or model text.
  The book is personal-use and never committed.

## Spend and its cap

Every model call is a `judge.find` ledger row on the owner's `mcp` line. Each carries `daily_budget_usd` = today's
mcp-line spend + (cap − this run's spend), so SRV-AGENT's ledger refuses (before the call, against the call's
worst-case reserve) any call that would take the run past the cap; the direct calls also share one run id whose run
cap is the cap. The driver stops a phase once the run's spend reaches the cap. run.sh refuses a cap above $2.50 (the
owner's allotment for this spike in the 2026-11-30 wave of $12) and refuses when the estimate exceeds the cap.

**Estimate** (`python3 spikes/judge-gate/estimate.py`; every input from the repository): upper **$2.17** at the
maximum call count, $2.01 at the measured mean outputs.

| Calls (max) | n | USD per call (upper) | Inputs |
|---|---|---|---|
| live judge.find (after selection) | 180 | 0.000874 | 6,000 input characters (the 3,000-token cap at 2.0 characters per token) × 0.40 tokens per character + 281 prompt + 410 CLI overhead tokens, all at the 1-hour cache-write rate $0.20/M, + 512 output tokens at $0.50/M |
| reference (top 20 before the selection) | 180 | 0.002346 | 20 × 1,200 characters (card_budgets.L1) + 400 |
| grade, budget 2,000 | 360 | 0.000692 | 4,000 response characters + 700 frame tokens, 300 output |
| grade, budget 21,000 | 360 | 0.003732 | 42,000 response characters (spikes/tutor-find-m1: 44.8 cards at 21,000) |

Sources: Haiku 5.5 rates `server/src/reader/agent/pricing.yaml`; 0.382–0.398 tokens per character of the Russian
book and 410 CLI overhead tokens per call, `spikes/retrieval-ablation/RESULT.md`; the CLI billing each call's input
as a 1-hour cache write at 2× input (the same RESULT.md, stage 1); output means 111 tokens (prefix calls) and 59
(sufficiency verdicts), same file. Distinct graded sets are at most 4 per question and channel (score, judged,
expanded, reference) and usually fewer. Live-judge inputs that recur (the two budgets can give the same slice) are
replayed from recorded outputs at $0.

## What this spike sets, and the next step

From the measured numbers, a follow-up change (spec first, deep-reviewer approval, in the areas of pricing and the
compile pipeline's verification) sets `policy.json` `gate` (mode and margin), `judge.timeout_s`,
`judge.input_cap_tokens` and the lane concurrency per channel, and a paired OPS-DEPLOY change sets `worker-judge`'s
`mem_limit` from the measured peak. **The shipped gate stays `never_judge` until then** (V.judge-gate-budget did not
change it). Shipping any other gate also needs the owner's `budgets.owner_judge_daily_usd` in reader.yaml (owner,
2026-11-30: $3.00 a day; SRV-CONFIG FR-CONFIG-28): without it the owner channel never calls the judge.

## Results

Owner run 2026-11-30, `results/20261130T113510Z/` (`summary.json`, `rows.jsonl`): `judge.find` on Haiku, 90
questions per channel, reference on the 67 questions the best margin judges, 0 errors. Spend $0.907851 against the
$2.50 cap. This is an upper bound: every `judge.find` call settled at max(SDK cost, reserve) under the ledger's
`multiple_2xx` warning (SRV-AGENT FR-AGENT-9), because each call made more than one upstream 2xx request.

| channel (budget) | always judge, T 8.0 s | never judge (∞) | pick vs always | best margin + 2.2 s | reference (judge before selection) |
|---|---|---|---|---|---|
| MCP (2,000) | 12 of 90, p95 8.28 s | 9 of 90, p95 1.07 s | 1 gain / 4 losses, p 0.375; net exact −2, thematic −1 | 10, p95 2.85 s | 20 vs 11 after selection: 3 gains / 12 losses, **p 0.035**; net fact-check −7 |
| tutor (21,000) | 38 of 90, p95 8.31 s | 36 of 90, p95 0.74 s | 2 gains / 4 losses, p 0.688; net exact +1, fact-check −1, thematic −2 | 37, p95 2.53 s | 38 vs 36: 1 gain / 3 losses, p 0.625 |

- **Decision rule.** In both channels the cheapest variant is `never_judge` (0 judge calls). It is not
  significantly worse than always-judge, no type loses more than a net 2, and find p95 is under 2.5 s. With the
  judge, find p95 stays under 2.5 s only at timeouts up to about 2.0 s, and none of those variants beats never judging
  by more than 1 question. The judge after the selection gains nothing that the rule can detect.
- **Owner block (MCP).** The reference order is significantly better than the judge after the selection on MCP
  (20 vs 11 of 90, p 0.035; fact-check net −7 of 30). By the rule the task blocks for the owner with both
  measurements. The reference cannot ship as measured: its input (up to ≈ 24,000 characters) exceeds the lane's
  3,000-token cap, and its latency was not measured.
- **Judge's own slice sufficiency** (reference calls): mean 0.68 for both MCP and tutor.
- **Memory.** `worker-judge` peak 717.5 MiB (cgroup `memory.peak`), 716.4 MiB (`docker stats`), at concurrency 4.
- **The MCP budget is the bottleneck.** Even with always-judge, MCP gets 12 of 90 sufficient against the tutor's 38 of 90
  on the same grader. The paid evaluation (V.kl-eval-run, the same day, Sonnet grader) agrees: sufficiency share
  0.144 on the MCP profile.

**Caveat (2026-12-01).** Not every grade came back. In `results/20261130T113510Z` (deep-reviewer's count from the
rows), 127 of 411 grades failed with `sdk_error` and 3 with `output_invalid`. Graded sets were:

| channel | score | judged | reference |
|---|---|---|---|
| MCP | 72 of 90 | 75 of 90 | 47 of 67 |
| tutor | 49 of 90 | | |

The driver counted a failed grade as insufficient (`grades.get(key, False)`). Every sufficiency number above, the
pick and the MCP reference block (20 vs 11, p 0.035) are therefore uncertain. The likely cause is thinking, which
`thinking_off` does not turn off for Haiku 5.5 in CLI 2.1.330, together with the CLI's max_output_tokens recovery
(spikes/mcp-judge/RESULT.md). spikes/mcp-judge re-measures the MCP question with failed grades retried and treated as
missing.
