# principle-pair-retest: RESULT (pp-retest-2026-12-09)

Task V.spike.principle-pair-retest. **Pick: pass** (both runs pass). Pre-registration: `README.md` and `prereg.json`
at commit 0e79c68446665ce0ba55094704821a831ff579c4, tag `pp-retest-2026-12-09`, approved config tree
f423a027d75429c1ea6068e223aef5ebd47c0ab394a7d26db8af396bb553bc03 (equal to `config_tree` in both summaries). Source
sha256 5a1972c8427750de9af371eba3dd45fa67a431077cc91f34323cdc8a99f3c0b4 (L02, 25 pages). Both runs were executed by
the agent under budget.principle_pair_cost_by_agent. No void, no re-run.

Sources, per run:

| Run | Harness commit | Results | Run log line |
|---|---|---|---|
| 20261209T161656Z | f76f4df963eaedbbceb39b5069114aa9b0b7f877 | `results/20261209T161656Z/` (summary.json, calls.jsonl, steps.jsonl) | README "Run log", 16:24:29Z |
| 20261209T162429Z | 35f506c7781eabcf4cba28b84eab72eac177ba80 | `results/20261209T162429Z/` (summary.json, calls.jsonl, steps.jsonl) | README "Run log", 16:37:34Z |

Verdict: `results/verdict-pp-retest-2026-12-09.json` (committed in 3163087b with the run results). Commit of this
file: see the task's `result` in docs/progress.yaml.

## Decision rule, line by line (ADR-0044 Decision 8; README "Decision rule")

Line 1 is stop not `stage_failed` or `cap`, and F <= $8.00. Line 2 is no draft or revise call at max_output_tokens
(output_tokens >= 64,000 or stop_reason max_tokens). Line 3 is every valid revise call's extrapolation (capped form,
out - A - I + 4a + 10i) <= 64,000. Line 4 is A1 rule failures = 0 on the final M' with at least 1 planned concept, and
the arm invariant on F.

| Line | Run 1: 20261209T161656Z | Run 2: 20261209T162429Z |
|---|---|---|
| 1a stop | passed | passed |
| 1b F (formula_usd) | 6.0978 <= 8.00: pass | 7.0324 <= 8.00: pass |
| 2 truncation | draft 24,946 out, revise 20,628; max 24,946 < 64,000: pass | draft 32,328, revise 25,748, loop-2 revise 0 (see Anomaly); max 32,328 < 64,000: pass |
| 3 extrapolation, revise calls | loop 1 revise: 20,934 (literal 23,643) <= 64,000: pass | loop 1 revise: 26,525 (literal 29,347) <= 64,000: pass; loop 2 revise: 0 (usage missing), passes trivially |
| 4 A1 rules on M' | 0 failures, 4 planned: pass | 0 failures, 4 planned: pass |
| 4 arm invariant on F | true: pass | true: pass |
| Run outcome | **pass** | **pass** |

The measurement-only revise did not run in either run: both runs had at least one loop, so rule 3 was judged on the
loop revises only (the prereg's "measure-only revise never ran" case). Rule 3 uses the capped form; the literal
10(a + i) is reported below.

Pick: both runs pass, so the task is **pass**. Per the pre-registration, A1 may proceed to its remaining gates (ADR-0044
Gates); this spike does not enable A1. mission-cost may run (ADR-0046 D9).

## Measured values (judged and reported)

| Value | Run 1 | Run 2 |
|---|---|---|
| F, formula_usd | 6.0978 | 7.0324 |
| first_pass_usd (draft + fact_check + review, pass 1) | 1.417310 | 1.635224 |
| loop_usd (largest loop: revise + fact_check + review) | 1.408722 (loop 1) | 1.647628 (loop 1) |
| prerequisites_usd (run's own) | 0.419844 | 0.454276 |
| P in F (larger valid prerequisites of this spike) | 0.454276 | 0.454276 |
| total_cost_usd (sum of calls) | 2.824860 | 4.454028 |
| loops | 1 | 2 |
| teaches | 9 | 8 |
| A1 concepts planned | 4 | 4 |
| A1 tokens per concept, notebook calls (draft, revise) | 436, 452 | 457, 470 (loop-2 revise: not measured) |
| item tokens per concept (draft, revise) | 295, 306 | 377, 389 (loop-2 revise: not measured) |
| 10-concept extrapolation, capped (draft, revise) | 25,241; 20,934 | 33,083; 26,525 |
| 10-concept extrapolation, literal 10(a + i) (draft, revise) | 27,855; 23,643 | 35,822; 29,347 |
| thinking_tokens max (draft) | 5,381 | 7,189 |
| notebook output max | 24,946 (draft) | 32,328 (draft) |
| wall_s | 448.1 | 781.0 |

Notes on the values above. The literal extrapolation column is the one `verdict-pp-retest-2026-12-09.json` lists as
`extrapolated_10_literal`; that list includes the draft as well as the revise. Rule 3 is judged on revise calls only, in
the capped form. The F inputs match `evaluate.py`: 1.41731 + 3 x 1.408722 + 0.454276 = 6.0978 and
1.635224 + 3 x 1.647628 + 0.454276 = 7.0324.

Expected outcome (stated before the runs, reported only): line 1 F about $6.6-7.6. Run 1 (6.0978) is below that range;
run 2 is inside it. Lines 2-4 were expected to pass; they did.

## Cost

Sum of `total_cost_usd`: 2.824860 + 4.454028 = **$7.278888**, equal to the two `budget.ledger` rows
(V.spike.principle-pair-retest, funding live_runs_usd). `budget.spent_usd` after the ledger rows: 60.638297.

Run log discrepancy: the driver printed "F 6.0633" for run 1 in its run-log line. The verdict file's formula_usd is
6.0978, and the components above reproduce 6.0978 from the summary. The verdict value is used here; the log line is kept
as printed in the README run log.

## Anomaly: run 2, loop-2 revise (seq 6)

The driver logged `{"provider_exception": "ResultError"}` after the loop-1 adversarial review (seq 5) and before the
loop-2 revise (seq 6). That line is in the run log, not in `results/`. The seq 6 record in `calls.jsonl` has:
outcome `ok`, usage all zero, output_tokens 0, total_cost_usd 0.741393, `subtype` `error_max_budget_usd`,
`is_error` true, and `max_budget_usd` 0.01 (reserve 1.8648, bound 2.96426). The cause is established by an Opus investigation: 0.01 is the
harness's designed floor (`pipeline.py` budget = max(0.01, min(limit − R_rec, R))). At seq 6 the limit is 2.96426 and
R_rec is 3.4008, so the expression is negative and the floor applies. The CLI completed the single request; there was
no recovered pair (a capped first request alone would cost at least $1.28, and seq 6 cost $0.741393). The CLI labelled
the result `error_max_budget_usd` with all-zero usage. The SDK raised `ResultError` after yielding the result, and the
harness took the notebook from the request's text blocks. Effects on the six checks: none changes. `stop_completes`,
`formula_le_8` (loop 2 = $1.1866 < loop 1 = $1.647628), `a1_rules_on_M` and `arm_invariant_on_F` are on the real final
M′. `no_notebook_truncation` and `extrapolation_fits` passed on a 0 but hold independently: output is at most 37,069
tokens by cost, stop_reason is end_turn, and the JSON parsed whole; the extrapolation is at most 38,208 at the cost
bound, below 64,000. The run is measured under the pre-registration's void rules (`error_max_budget_usd` is not a
provider error); no re-roll. The 0 entries for this call (a1_tokens_per_concept, item_tokens_per_concept,
extrapolated_10_literal) are "not measured". The harness now records such rows as `usage_missing` with an output bound
(commits a587097, 0705a452, reviewed) for later spikes.

Effect on the result:
- The notebook from this call was valid for the run. Its rules check (loop 2) had 0 failures, its fact_check had 93 of 93
  verdicts supported, the loop-2 adversarial review had 0 blocking findings, the prerequisites stage ran, and the stop
  passed (`steps.jsonl`).
- Rule 2: the call is not truncated: pass.
- Rule 3: the call's extrapolation is 0 (no output, usage missing). It passes trivially; the judged revise maximum is the
  loop-1 revise at 26,525 (capped), which is <= 64,000.
- F: F's loop term is the largest loop, which is loop 1 ($1.647628). Loop 2 with this call sums to $1.186600 and does
  not set the maximum, so the call's $0.741393 enters the total cost ($4.454028) and not F. F is not understated by it.
- A1 and arm-invariant values for this call are not measured (no usage); the final M' values come from the notebook
  checked after it.

The result stands on these facts.

## Not measured

- The measurement-only revise: not run (both runs had loops).
- The loop-2 revise's tokens, A1 and item extrapolation (run 2): the call reports no usage.
- A pass here does not show that the shipped configuration reaches G2. Phase C (`budget.ledger`, V.phase-c, 2026-12-09,
  stage-5 run 1, $2.713907) ended `budget_exhausted` with refusal `loop_cap_task`: the draft task budget (owner's $4.00)
  refused loop 2, so G2 was not reached. A spike F <= $8 is a cost measurement of this configuration, not a G2 result.
