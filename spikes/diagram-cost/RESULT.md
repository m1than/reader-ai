# diagram-cost: RESULT (diagram-cost-2026-12-09)

Task V.spike.diagram-cost (ADR-0047 Decision 2). **Pick: pass. Gate: pass** (both runs pass). The gate is the ADR-0047
D2 gate, valid only while A1 is not enabled in the product (both runs had `a1: false`, 0 A1 concepts). Drafter-written
diagrams and graph items may proceed to SRV-PIPELINE Rework row 5. A joint diagrams + A1 run is decided later by the
owner (prereg, "Arms and baseline").

Pre-registration: `README.md` and `prereg.json` at commit dd22c4757797c3e7d2f1a65a053436154035a5c9, tag
`diagram-cost-2026-12-09`. Approved config tree 6e9ee80351782a931b178568d6923b03b25ec51a8299e1be0c785508521bceb3
(equal to `config_tree` in both summaries). Source sha256 5a1972c8427750de9af371eba3dd45fa67a431077cc91f34323cdc8a99f3c0b4
(L02, 25 pages). Both runs were executed by the agent under budget.diagram_cost_by_agent (and paid_followups_confirm). No
void, no re-run.

Sources, per run:

| Run | Harness commit | Results | Run log line |
|---|---|---|---|
| 20261209T165821Z | 1e588d99389f830a01dda3453c024cb287f1f900 | `results/20261209T165821Z/` (summary.json, calls.jsonl, steps.jsonl) | README "Run log", 17:07:29Z |
| 20261209T170730Z | 8f85058ec50153a7b24f03c32720c7120b15910f | `results/20261209T170730Z/` (summary.json, calls.jsonl, steps.jsonl) | README "Run log", 17:15:55Z |

Verdict: `results/verdict-diagram-cost-2026-12-09.json` (task pass, gate pass).

## Decision rule, line by line (ADR-0047 D2; README "Decision rule")

Line 1: stop is not `stage_failed` or `cap`, and F <= $8.00. Line 2: no draft or revise call stops at max_output_tokens
(64,000). Line 3: the final M' holds at least 1 diagram, and at least 80% of its edges (counted before the uncited-edge
strip) are `supported` in a fact-check report on the final M'. The five checks in the verdict are: stop_completes and
formula_le_8 (line 1), no_notebook_truncation (line 2), diagram_on_g2 and edges_supported_80 (line 3).

| Check | Run 1: 20261209T165821Z | Run 2: 20261209T170730Z |
|---|---|---|
| 1a stop_completes (stop) | passed: pass | passed: pass |
| 1b formula_le_8 (F) | 7.2074 <= 8.00: pass | 7.4225 <= 8.00: pass |
| 2 no_notebook_truncation | max draft/revise output 30,376 (draft), 24,624 (revise), all stop_reason end_turn: pass | max output 33,240 (draft attempt 1, output_invalid, end_turn), 21,922 (draft attempt 2): pass |
| 3a diagram_on_g2: final diagrams | 3 (requested 3): pass | 3 (requested 3): pass |
| 3b edges_supported_80 | 15 of 15 supported (100%), 15 edge claims before strip, last report on the final M': pass | 15 of 15 supported (100%), 15 before strip, last report on the final M': pass |
| Run outcome | **pass** | **pass** |

Pick: both runs pass; gate **pass**. Run 2 was run after run 1 passed (`stop_after_fail` did not apply).

## Measured values

| Value | Run 1 | Run 2 |
|---|---|---|
| F, formula_usd | 7.2074 | 7.4225 |
| first_pass_usd (draft + fact_check + review) | 1.672579 | 1.997587 |
| loop_usd (revise + fact_check + review of the loop) | 1.696615 (loop 1; loop_measured true) | 1.66 (no loop ran: ADR-0039 floor, loop_measured false) |
| prerequisites_usd | 0.444936 | 0.413156 |
| P in F (larger valid prerequisites of this spike) | 0.444936 | 0.444936 |
| total_cost_usd (sum of calls) | 3.298172 | 2.410743 |
| loops | 1 | 0 |
| diagrams final / requested | 3 / 3 | 3 / 3 |
| edges before strip / supported in last report | 15 / 15 | 15 / 15 |
| first_try_rule_failures | 0 | 0 |
| tokens_per_diagram (every notebook call, divided by final count) | 1043.1 | 419.0 |

The F inputs match the evaluator: 1.672579 + 3 x 1.696615 + 0.444936 = 7.2074 and 1.997587 + 3 x 1.66 + 0.444936 = 7.4225.
Run 1's loop term includes the output_invalid review attempt and its retry (0.455872 + 0.060085 = 0.515957 for that
review invocation). Run 2's first-pass draft includes its output_invalid attempt (0.891408). The evaluator pays retries
as shipped (`invocations()` in `spikes/prerequisites-cost/evaluate.py`).

## Reported, not judged

Tokens per diagram follow the verdict's definition: the diagrams' share of each notebook call's text tokens (output minus
thinking), summed over every notebook call, divided by the final diagram count. Per call, from the summaries (share of the
call's compact JSON characters times text tokens; the divisor is 3):

| Call | Diagram tokens (call) | Per diagram |
|---|---|---|
| Run 1, seq 1 draft | 1,590.0 | 530.0 |
| Run 1, seq 3 revise | 1,539.3 | 513.1 |
| Run 1 sum (verdict) | 3,129.3 | 1,043.1 |
| Run 2, seq 2 draft (attempt 2) | 1,256.9 | 419.0 |

The run 2 sum is the same call, since only one notebook call produced a valid output. Run 2 seq 1 (output_invalid)
produced no parts and is not counted.

- First-try rule pass rate: 0 rule failures in both runs. In run 2 the first draft attempt was output_invalid before any
  rule check, so it produced no rule result; its retry passed the rules.
- Edge counts: run 1 15 before strip, 15 supported; run 2 15 before strip, 15 supported. Fact-check verdicts on the final
  report: run 1 114 of 114 (loop 1 report); run 2 86 of 86 (loop 0 report).
- Loops: run 1 had one loop, triggered by a loop-0 fact-check with 3 failing verdicts out of 117 (all claims, not edges
  only); run 2 had none.
- Output-invalid retries (both paid, both retried and valid afterwards): run 1 adversarial_review attempt 1 $0.455872,
  retry $0.060085; run 2 draft attempt 1 $0.891408, retry $0.446835. The records show only `output_invalid: Invalid`.
- Prerequisite edges (not the diagram edges): run 1 22 edges, 19 sourced, 12 outside teaches; run 2 37 edges, 35 sourced,
  24 outside teaches.
- Graph items written: not reported by the summaries (no field).
- Expected outcome (stated before the runs, reported only): line 1 F about $6.6-7.5. Run 1 (7.2074) and run 2 (7.4225)
  are inside that range.
- **Owner's G2 rating of each diagram: pending. The owner rates each diagram at G2 (helps / neutral / misleading),
  collected after the run. Reported, not judged.**

## Anomalies and cases checked

- No `usage_missing` or `truncation_unknown` rows occurred in either run.
- No truncation at 64,000 in any call.
- Neither run had an A1 concept: `a1_concepts_planned` 0, `a1_rule_failures` 0.

## Cost

Sum of `total_cost_usd`: 3.298172 + 2.410743 = **$5.708915**, equal to the two `budget.ledger` rows
(V.spike.diagram-cost, funding live_runs_usd). `budget.spent_usd` after the ledger rows: 66.347212.

Run log discrepancy: the driver printed "spent $3.298173" for run 1 in its run-log line, against 3.298172 in the summary,
the verdict and the ledger row. The summary value is used here.

## Caveats

- The pass is the ADR-0047 gate only while A1 is not enabled in the product. A joint diagrams + A1 run is required before
  drafter diagrams if A1 is enabled first; the owner decides when (paid_followups_confirm, item 4).
- A spike F <= $8 does not show that the shipped configuration reaches G2. Phase C (stage-5 run 1, V.phase-c,
  $2.713907) ended `budget_exhausted` with refusal `loop_cap_task`: the draft task budget (the owner's $4.00) refused
  loop 2, so G2 was not reached.
