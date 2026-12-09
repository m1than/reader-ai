# mission-cost: RESULT (mission-cost-2026-12-09)

Task V.spike.mission-cost (ADR-0046 Decision 9). **Task: undecided.** The run is measured. Lines 1 and 2 pass. Line 3
(the owner's G2 flags on the mission far cases) is undecided, pending the owner's flags: the owner deferred the G2
ratings ('пока не делаем', `budget.paid_followups_answers`). A11 is not enabled by this result.

Pre-registration: `README.md` and `prereg.json` at commit 6bc6a225, tag `mission-cost-2026-12-09`. Approved config tree
9c8d025db0364b84b9f9fa2a8dd032de7ad3748c31800baa4293a089eb741566 (equal to `config_tree` in the summary). Harness tree
checked by `same_harness_as: V.spike.diagram-cost`, approved harness tree a403cb4249f5d18354fff88185990a540c63dfb3df62db13ecfde983b1ea3ff5.
Source sha256 5a1972c8427750de9af371eba3dd45fa67a431077cc91f34323cdc8a99f3c0b4 (L02, 25 pages). Run executed by the agent
under budget.mission_cost_by_agent (paid_followups_confirm (1)). No void, no re-run.

Source of the run:

| Run | Harness commit | Results | Run log line |
|---|---|---|---|
| 20261209T183201Z | 60190c780d9fc726759a25f692602f6a2277d30d | `results/20261209T183201Z/` (summary.json, calls.jsonl, steps.jsonl) | README "Run log", 18:40:42Z |

Verdict: `results/verdict-mission-cost-2026-12-09.json` (task undecided; run outcome undecided; `owner_flags_le_1` null).

## Decision rule, line by line (ADR-0046 D9; README "Decision rule")

Line 1: the stop is not `stage_failed` or `cap`, and F <= $8.00. Line 2: no draft or revise call stops at
max_output_tokens (64,000). Line 3: the owner flags at most 1 of the run's mission far cases as stating an uncited fact
about the material.

| Line | Run 20261209T183201Z |
|---|---|
| 1a stop_completes | passed: pass |
| 1b formula_le_8 (F) | 5.6501 <= 8.00: pass |
| 2 no_notebook_truncation | draft 26,975 output tokens (end_turn), revise 22,128 (end_turn), both < 64,000: pass |
| 3 owner_flags_le_1 | **undecided**: no `g2-flags.json` yet (`null` in the verdict) |
| Run outcome | **undecided** (lines 1 and 2 pass; line 3 unmeasured) |

Task outcome: undecided, so the task stays `in_progress` (the README's undecided outcome is "blocked with the reason";
the coordinator's instruction for this record is `in_progress` with this result, and the block is recorded in
docs/progress.yaml). mission-cost does not allow A11 to proceed until line 3 is decided.

## How line 3 is decided

The owner's flags go into `spikes/mission-cost/results/20261209T183201Z/g2-flags.json` with the fields
`{"flagged", "far_cases", "by": "owner", "date"}`. Then `python3 -E spikes/mission-cost/evaluate.py spikes/mission-cost/results`
judges the run again. The run is not re-drawn: the far cases are those of this run, and the file only adds the owner's
reading. The verdict then reads pass (flagged at most 1) or fail (flagged 2 or more).

## Measured values (reported, not judged)

| Value | Run 20261209T183201Z |
|---|---|
| F, formula_usd | 5.6501 |
| first_pass_usd (draft + fact_check + review) | 1.478134 |
| loop_usd (revise + fact_check + review of loop 1) | 1.247677 (loop_measured true) |
| prerequisites_usd (= P) | 0.428972 |
| total_cost_usd | 3.154783 |
| loops | 1 |
| A1 concepts planned / A1 rule failures on M' | 4 / 0 |
| far cases / far cases on the mission surface | 4 / 4 |
| mission: outcome characters, use contexts | 260, 3 |
| mission: bytes | 1,315 (verdict); the run log prep line printed 1,447 (see the discrepancy below) |
| notebook output max | 26,975 (draft) |

The F inputs match the evaluator: 1.478134 + 3 x 1.247677 + 0.428972 = 5.6501. The loop term is the revise
(0.844160), fact_check (0.163762) and review (0.239755) of loop 1.

Mission field counts, as the driver printed them at prep time (counts only; the mission text is not in the repository):
keys `outcome` and `use_contexts`; outcome 260 characters; 3 use contexts.

Discrepancy, not resolved here: the verdict's mission `bytes` is 1,315, and the prep line in the run log printed
`mission_bytes` 1,447. The two are different measures or different encodings. Neither changes a line of the decision
rule. The verdict value is what the evaluator reads; the log value is what the driver printed.

Stated for the record, not judged: the mission's text is not in the repository and not in this file. It is held in the
owner's private file, and its sha256 identity is kept outside the repository.

## Caveats

- **The mission file was drafted by the agent at the owner's request.** `budget.paid_followups_answers`, (mission): "сам
  примерно создай": the agent drafted the mission file (ADR-0046 D5 shape). It stands in for the owner's own mission for
  this measurement. The owner's own mission, if different, is not measured; the spike's "Not shown" section says so.
- **A1-off product caveat.** Line 1 and line 2 are measured with A1 on at 4 concepts (principle-pair-retest's
  configuration). A11 is a product feature that depends on A1 being enabled, and A1 is not enabled in the product (ADR-0044
  Gates). The mission-cost result does not show A11 in the shipped product.
- **Phase C G2 caveat.** A spike F <= $8 does not show that the shipped configuration reaches G2. Phase C (stage-5 run
  1, V.phase-c, $2.713907) ended `budget_exhausted` with refusal `loop_cap_task`: the draft task budget (the owner's
  $4.00) refused loop 2, so G2 was not reached.

## Cost

Sum of `total_cost_usd`: $3.154783, equal to the `budget.ledger` row (V.spike.mission-cost, funding live_runs_usd).
`budget.spent_usd` after the row: 69.501995.

Run log: the run's spent line printed "$3.154783", the same as the summary, verdict and ledger row. The log's line
"cost $3.15" is rounded.
