# Spike: prerequisites-cost + principle-pair-cost — RESULT

Pre-registration: README.md. It was approved by deep-reviewer round 4 on 45fd7930; the runs used fd1c8fd6.

| Task | Outcome |
| --- | --- |
| **V.spike.prerequisites-cost** | **undecided** |
| **V.spike.principle-pair-cost** | **fail** |

**Runs.** The coordinator ran both on 2026-12-05, under `budget.prereq_cost_by_agent`. Command:
`bash spikes/prerequisites-cost/run.sh`, with `data/spikes/compile-cost/source` symlinked to the main checkout's
pages. Both runs are measured; there were 0 void runs.

**Spend:** **$3.259979** of the $16 cap: run 1 $1.366091, run 2 $1.893888.

**Configuration.** Both runs used:
- SDK 0.2.187 and CLI 2.1.330, in image `reader-spike-prereq-cost:fd1c8fd65062`;
- the source at the pre-registered sha256 `5a1972c84277…`;
- input hashes, which are in each `summary.json`.

**Cache.** All five calls report `cache_read` 0, including the same-model review and `prerequisites` calls within run
2 that share the source prefix. So no cache read happened anywhere in this setup. Run 2 was cold, but that does not
show the per-run first line was what kept it cold. The README's "stages share the source prefix" did not
materialise as cache reads.

**No hidden recovery in run 2.** All four of run 2's costs recompute to the cent as single requests at `pricing.yaml`
rates.

Files: `results/<run-id>/{calls.jsonl, steps.jsonl, summary.json}` and `results/verdict.json`. The stage outputs, which
are book-derived, are in the gitignored `data/spikes/prerequisites-cost/runs/<run-id>/`.

## Numbers (measured)

| Run | Stage | USD | Output tokens (thinking) | Stop reason / subtype | Wall | Outcome |
| --- | --- | --- | --- | --- | --- | --- |
| 1 (20261205T201700Z) | draft | 1.366091 | 32,000 (12,935) | end_turn / error_max_budget_usd, 3 assistant messages | 350 s | **truncated**: run stops |
| 2 (20261205T202254Z) | draft | 0.759436 | 26,733 (6,371) | end_turn / success | 213 s | ok; rules 0 failures |
| 2 | fact_check | 0.259528 | 6,104 (1,036) | end_turn / success | 29 s | 85 verdicts, 85 supported, 0 forced |
| 2 | adversarial_review | 0.446020 | 3,211 (2,127) | end_turn / success | 29 s | 7 findings, 0 blocking |
| 2 | prerequisites | 0.428904 | 2,372 (0) | end_turn / success | 18 s | 29 edges kept, 26 cite a source block, 20 point outside `teaches`, 0 dropped |

**Run 2 overall.**
- Stop `passed` with 0 loops: the first pass passed every check.
- `teaches` = **10**. A1 ran on 4 concepts; `findings` removed 1 control-arm pair cell, and the arm invariant holds.
- Final M′: 31 cells (13 explain, 4 principle_pair, 1 check with 20 items, 8 recall, 2 open, 1 tradeoff, 1
  diagnostic, 1 notes); 0 rule failures.

**Run 1** logged one `provider_exception: ResultError` from the SDK. That error follows a result: the SDK raises after an
error result such as `error_max_budget_usd`. The result carried a cost and an output-token count, so the call was
classified as truncated, not void, as the pre-registration says.

## Decision rules, applied

### V.spike.prerequisites-cost: undecided

| Rule | Run 1 | Run 2 |
| --- | --- | --- |
| stop not `stage_failed` / `cap` | `truncated`, so the check holds | `passed`, so the check holds |
| F_r = first_r + 3 × loop_r + P ≤ $8.00 | **not measured** | **$6.8739: pass** |
| run outcome | undecided | pass |

**Why run 1 is not measured.** The draft is the only call of the run. Its output reached the cap, so the harness
classified it `truncated` before parsing it, and the run had no valid notebook. Steps 5 and 6 are skipped when the draft
produced no valid notebook (README, "Stages"), so run 1 has no measured first pass. Per the pre-registration, F_r is
never filled with a floor in that case: "undecided".

**Run 2's formula terms:**
- first_r = 0.759436 + 0.259528 + 0.446020 = $1.464984;
- loop_r = $1.66, ADR-0039's floor, because no loop ran;
- P = $0.428904, the only valid `prerequisites` run;
- F = 1.464984 + 3 × 1.66 + 0.428904 = **$6.873888**.

**Task outcome:** neither run fails and one is undecided, so **undecided**. "Undecided" means the rule could not be
applied to both runs. It is neither a pass nor a fail. The no-re-roll rule forbids re-running the same configuration to
get a second measured run. Deciding it needs a new dated pre-registration, or an owner decision (see "Owner").

### V.spike.principle-pair-cost: fail

| Check | Run 1 | Run 2 |
| --- | --- | --- |
| 1. complete stop and F_r ≤ $8 | F not measured (undecided) | $6.8739, pass |
| 2. no notebook-stage call stopped at `max_output_tokens` | **fail**: the draft's `output_tokens` = 32,000 ≥ 32,000 | pass: 26,733 |
| 3. 10-concept extrapolation on revise calls ≤ 32,000 | not measured (no revise) | **not measured** (0 loops, no revise) |
| 4. A1 rules on M′ (0 failures, ≥ 1 planned concept) and F's arm invariant | evaluator: false (an empty `final` scores as failed); read here as not measured, because there is no notebook. No outcome changes | pass: 0 failures, 4 A1 concepts, invariant holds |
| run outcome | **fail** | undecided |

**Task outcome: fail**, because run 1 fails check 2. ADR-0044's `revisit_when` names this case ("principle-pair-cost
fails its rule on either run"). A1 stays not enabled.

## What made the run-1 draft reach the cap

The question is whether the draft prompt or the A1 slots drove the cap hit. Two kinds of evidence answer it, below.

**Measured on the recorded output.** The run-1 draft text is kept outside the repository. The figures below are counts
of characters in its compact JSON, measured after the run. No token count of its parts exists.

The CLI's recovery completed the text: it ends with `}`, parses, and passes every rule. The harness, as pre-registered,
judged the call by its output-token count and never used this text.

| Part | Run 1 (cut draft, recovered text) | Run 2 (complete draft) |
| --- | --- | --- |
| whole notebook | 73,579 chars, 36 cells, `teaches` 9 | 47,131 chars, 31 cells, `teaches` 10 |
| explain cells | **53,822 chars, 15 cells, 109 claims** | 30,787 chars, 13 cells, 81 claims |
| A1 `principle_pair` cells (4 concepts) | 4,562 chars | 3,731 chars |
| check items (ADR-0041 keys) | 7,145 chars, 18 items | 7,038 chars, 20 items |
| thinking tokens | **12,935** | 6,371 |

**Estimates.** These are labelled as estimates and are not measured.
- **Run 1's total output** is about 44,000–44,600 tokens, from two estimates:
  - characters × run 2's text tokens per character (20,362 / 47,304 = 0.430), plus 12,935 thinking tokens, gives
    ≈ 44,600. The 12,935 thinking tokens are the first request's only; any thinking in the recovery request is unseen,
    so this is a lower figure;
  - the cost: $1.366 minus one capped request ($0.865 = 28,096 × $8/M + 32,000 × $20/M) leaves $0.50. If the 32,000
    tokens the recovery request re-sends are billed as a 1-hour cache write ($8/M), that leaves ≈ 12,000 more output
    tokens, ≈ 44,000 in all. At plain input ($4/M) it would be ≈ 18,400 more. The assumption is not verified.
- **The reported usage is not summed across the recovery (observed once).**
  - `output_tokens` reads exactly 32,000, and `cache_creation` 28,096, `cache_read` 0 and `input_tokens` 2 are
    identical to run 2's single-request usage.
  - A single request at 32,000 output tokens costs at most $0.864776, yet the call cost $1.366091, so the cost covers
    a second request that the usage does not show.
  - This contradicts FR-AGENT-9's assumption that the result's usage is summed. The pre-registered test (output ≥ the
    cap) still caught the truncation.
- **The effect of A1, by subtraction (a hypothesis).** Subtracting only A1's own text gives ≈ 42,600 tokens, and A1
  plus the ADR-0041 items ≈ 39,500. That assumes removing them changes neither the prose nor the thinking, which is
  not measured.

**Conclusion.**
- **A1's own output did not account for the overshoot (estimate).** Run 1's A1 cells are 4,562 characters, about
  2,000 tokens, and differ from run 2's by about 830 characters.
- **What grew instead:** run 1 wrote 23,000 more characters of explain text than run 2 (109 against 81 claims) and
  6,564 more thinking tokens. Explain prose plus thinking alone come to about 36,000 tokens (estimate).
- **Whether keys and A1 lengthen the prose and the thinking indirectly is not measured.** The prompts here differ
  from compile-cost's in keys and A1 at once, and the compile-cost drafts point that way:
  - compile-cost (no keys, no A1): 17,591 and 14,374 output tokens, with about 1,400 thinking tokens by its own
    cross-check;
  - here: 6,371 and 12,935 thinking tokens;
  - at equal claim counts (80 then, 81 in run 2), output grew by about 9,000 tokens.
- **"The 32,000-token cap is not safe for an L02 draft even without A1" is a hypothesis**, not a finding. The same
  prompt landed on both sides of the cap: 26,733 tokens on run 2, over 32,000 on run 1. This is n = 2, and the
  variance is not characterised.

**Budget behaviour, observed once.**
- The truncated draft ran with `max_budget_usd` $0.9812 and cost $1.366: one request past the budget, as the README
  allowed. The cost stayed within the call's bound of $2.7304.
- The CLI stopped after the recovery request completed the JSON. Result subtype `error_max_budget_usd`, stop_reason
  `end_turn`, 3 assistant messages.
- The shipped pipeline would most likely have accepted this recovered draft: it parses and passes the rules, and
  FR-AGENT-9 settles a continued turn. The pre-registered rule counts it as stopped at `max_output_tokens`.

## Reported, not judged

- **10-concept extrapolation on run 2's draft** (not judged: drafts are not judged):
  - A1 ≈ 403 tokens per concept and items ≈ 304 tokens per taught concept, on the compact-JSON share basis;
  - `teaches` is already 10, so the capped form is 26,733 and the uncapped form 29,151.
  - The share basis leans low for key-heavy JSON (README, Metrics).
- **ADR-0044's hypotheses, checked against run 2.** Run 2's two figures are on the compact-JSON share basis, which
  leans low for key-heavy JSON (README, Metrics).

  | Quantity | Hypothesis | Run 2 |
  | --- | --- | --- |
  | A1 output per concept | 750–900 tokens | ≈ 403 tokens |
  | the two items per concept | 680–780 tokens | ≈ 304 tokens (20 items over 10 concepts) |

- **Run 1's draft cost with run 2's checks.** A hypothetical F that uses run 1's draft cost with run 2's checks and P:
  1.366091 + 0.259528 + 0.446020 + 3 × 1.66 + 0.428904 = $7.48. It is reported only; it is not a measured run-1 F.
  It is **a lower bound**:
  - run 1's notebook (73,579 characters, 109 claims) is larger than run 2's (47,131 characters, 81 claims), so its
    fact_check, review and `prerequisites` would cost more, about +$0.2–0.3 (deep-reviewer's estimate);
  - the 3 × $1.66 floor assumes a revise that a notebook of this size could not fit in 32,000 tokens.
- **`prerequisites` stage.** It measured $0.428904 and 2,372 output tokens with 0 thinking tokens, for 10 concepts and
  29 edges, so the stage's floor is **$0.43**. That rests on one valid run (n = 1), where ADR-0041 takes the larger
  of two. All 29 edges were valid: 0 dropped, no cycle.
- **Expected outcome against measured:**

  | Quantity | Expected | Measured |
  | --- | --- | --- |
  | F | $7.0–8.0 | $6.87 (run 2) |
  | first pass | $1.5–1.8 | $1.46 |
  | `prerequisites` | $0.3–0.6 | $0.43 |
  | spend | $9–13 | $3.26 |
  | `teaches` | 5–8 | 10 |
  | loops | revise to be expected | 0 |
  | output headroom | revise output the binding risk | the **draft** truncated |

## Not measured

- **Per-loop cost.** No loop ran in either run, so loop_r is ADR-0039's floor.
- **Revise output size and its extrapolation.**
- **Run 1's checks and `prerequisites`.**
- **The ADR-0041 configuration without A1.** Its output size and cost were not measured; the subtraction above is a
  hypothesis.
- **The constructed cases the owner flags at G2.** There is no G2 here. Run 2's final M′ and F are in
  `data/spikes/prerequisites-cost/runs/20261205T202254Z/` (gitignored).

## Owner

No re-roll applies. Each item below needs the owner's choice; any new run is a new dated pre-registration. The
`prereq_cost_by_agent` line has $12.74 left of its $16. `live_runs_usd` has $19.96 left after this ledger.

1. **prerequisites-cost (undecided).** Choose one:
   - (a) accept run 2's measured F = $6.87, with run 1's hypothetical $7.48 as context (a lower bound, likely
     $7.7–7.8), and treat the task as passed
     on one measured run (a deviation from "both runs");
   - (b) a new pre-registration of two L02 runs of the ADR-0041 configuration without A1, at most $16;
   - (c) first fix the draft's output headroom (below), then re-measure.
2. **principle-pair-cost (fail).** A1 stays off (ADR-0044 `revisit_when`). The binding constraint is the **draft**
   reaching 32,000 output tokens, which patch-based revise (the owner's chosen lever) does not address. Options for the
   notebook stages, each needing its own decision and measurement:
   - turn thinking off for draft and revise; that needs the measured Opus probe still open under V.thinking-off;
   - raise `max_output_tokens` for the draft;
   - constrain the draft's prose (claims per section);
   - split L02 into smaller lessons.

   Then decide whether to re-pre-register principle-pair-cost.
3. **A note for SRV-AGENT.** In CLI 2.1.330 a recovered call's result reported `output_tokens` = 32,000 while its
   cost covered a second request. This contradicts FR-AGENT-9's assumption that the result's usage is summed (see
   "Estimates" above). It was observed once. It does not change this result.

## Run log

See README.md, "Run log".

# Re-measure 2026-12-06 — result

Pre-registration 2 (README "Re-measure 2026-12-06", deep-reviewer approve round 2): two L02 runs without A1, draft
(and, as a measurement setting, revise) output cap 64,000, same rule (ADR-0041 formula F = measured first pass + 3 loops
at the measured per-loop cost, else $1.66 + 1 measured prerequisites run <= $8). Raw: `results/20261206T185145Z/`,
`results/20261206T185903Z/`, `results/verdict-remeasure-2026-12-06.json`.

**Outcome: prerequisites-cost PASS.**

| Run | Stop | Loops | First pass | Loop (measured) | Prerequisites | F | Notebook output max / cap | Thinking max | teaches |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 20261206T185145Z | passed | 1 | $1.408764 | $1.481304 | $0.445684 | **$6.2984** | 24,709 / 64,000 | 2,944 | 10 |
| 20261206T185903Z | passed | 0 | $1.274406 | ($1.66 floor) | $0.395720 | **$6.7001** | 20,551 / 64,000 | 2,630 | 8 |

Spend $4.586662 (runs cost $2.916536 and $1.670126), inside the $12.74 left of `prereq_cost_by_agent`.

**Findings.**
1. With headroom the draft did not need it: 24,709 and 20,551 output tokens, far under 64,000 and under the old 32,000.
   Thinking fell to at most 2,944 tokens per notebook call (run 1 of 2026-12-05: 12,935 of 32,000, truncated). One
   truncated run against two clean ones does not show the cause; the 64,000 cap removes the failure mode either way.
2. A measured loop cost $1.481304 (revise $0.896 + fact_check $0.166 + review $0.419), under the $1.66 floor, so F with
   three loops stays under $8 on the run that looped.
3. principle-pair-cost was not measured (A1 off, per the owner's choice); A1 stays off until its own spike.

**Next.** SRV-PIPELINE amendment: draft cap 64,000 in `stages.yaml` (and the revise cap — 64,000 or patch-based — is
the owner's call per the pre-registration), the prerequisites stage and keyed items (ADR-0041 Rework row 4), with
deep-reviewer; the reserve-versus-task-budget number checked there.
