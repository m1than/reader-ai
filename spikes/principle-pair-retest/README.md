# Spike: principle-pair-retest (ADR-0044 Decision 8, re-test)

Pre-registered 2026-12-09, commit 0e79c68446665ce0ba55094704821a831ff579c4, before any run. Tag `pp-retest-2026-12-09` (prereg.json).

## Question
This re-test stands in for `principle-pair-cost` in ADR-0044's Gates and ADR-0046 D9 under
budget.principle_pair_cost_by_agent (owner 2026-12-09). It answers ADR-0044's revisit_when, which the 2026-12-05 FAIL
met.

Does A1 (principle-pair slots, at most 4 concepts per lesson, owner confirm round 3 item 8) fit ADR-0044 Decision 8's
rule on L02 when the notebook stages have 64,000 output tokens? Source: ADR-0044 Decision 8; docs/progress.yaml
V.spike.principle-pair-cost `next` ("then a new dated pre-registration if A1 is to be re-tested"); owner 2026-12-09,
`budget.principle_pair_cost_by_agent`. The 2026-12-05 joint run failed rule 2 at the 32,000 cap (run 1's draft
stopped at 32,000). A1 has never run at 64,000.

## Arms and baseline
- One arm, two runs: the re-measure configuration of 2026-12-06 (spikes/prerequisites-cost README "Re-measure",
  draft and revise `max_output_tokens` 64,000, as stages.yaml in force), plus A1 on (`a1: true`, the first 4 taught
  concepts), plus a measurement-only revise (below).
- Baseline, cited and not re-run: the re-measure runs 20261206T185145Z (F $6.2984, 1 loop) and 20261206T185903Z
  (F $6.7001, 0 loops), with notebook output max 24,709 of 64,000 (spikes/prerequisites-cost/RESULT.md). They used the
  same harness, source and caps without A1. This deviates from the skill's "baseline in the same session": a
  re-run of a measured configuration would be a re-roll, and the money is bounded.
- Harness: spikes/prerequisites-cost (pipeline.py, rules.py, prompts.py, Dockerfile) at this commit, with the keys of
  prereg.json `cfg`. A missing key keeps the old behaviour (dry run).

## Deviation: the measurement-only revise (chosen)
ADR-0044 judges the extrapolation on "the measured revise output". A run that passes its first pass has no revise
(re-measure run 20261206T185903Z: 0 loops), which leaves rule 3 undecided. After a run that has no valid or truncated
revise, the harness therefore makes one revise call on the final M'. It sends the notebook and the last review report
as the named check (`failed_check: adversarial_review`), the keys a loop's revise gets. That call:
- runs after `prerequisites`, as the last call of the run;
- is judged by rules 2 and 3 only;
- is never a loop and is excluded from F;
- is never the G2 revision;
- is paid inside the run's $8 cap.
Any stop it raises (refused, truncated, stage_failed or a provider error) leaves the run's stop, its status and its
other rules unchanged, and is recorded as `revise:<code>`. A truncated call fails rule 2. Any other stop leaves rule
3 undecided. A provider error on this call does not void the run (chosen: a void would redraw F, a re-roll).

L02's `teaches` count is 10. With 4 A1 concepts the extrapolation then equals the call's own output, so rule 3
reduces to output <= 64,000, which rule 2 already decides. The extra revise mainly turns "undecided" into a judged
line. Rule 3 adds a constraint only when teaches < 10.

## Metrics (N = 2 runs; per run, no pooling)
- F_r = first_r + 3 x loop_r + P, as defined in spikes/prerequisites-cost/README "Decision rules": loop_r is the
  largest measured loop, else ADR-0039's $1.66 floor; P is the larger valid prerequisites cost of this spike's
  measured runs. The measurement-only revise is excluded from F. Measurement-only fact_check and review calls enter only as the cited fallback (prerequisites-cost README, Decision rules).
- Notebook truncation: every draft and revise call, measure-only included.
- The 10-concept extrapolation on every valid revise call (measure-only included): out - A - I + 4a + 10i
  (prerequisites-cost README rule 3, the capped form). The literal 10(a + i) is reported.
- A1 rules on the final M' (the seven A1 rules and rule_check_error) and F's arm invariant.
- Reported, not judged: teaches count, A1 tokens per concept, item tokens per concept, loops, thinking tokens, and
  each run's total cost.

## Decision rule (ADR-0044 Decision 8, all four lines on both runs)
1. The stop is not `stage_failed` or `cap`, and F_r <= $8.00 (budget.compile_cap_usd; ADR-0044 D8).
2. No draft or revise call stops at max_output_tokens (output_tokens >= 64,000 or stop_reason max_tokens) (ADR-0044
   D8).
3. Every valid revise call's extrapolation is <= 64,000 (ADR-0044 D8; the cap is stages.yaml in force; the 4a form is
   the owner's A1 cap).
4. A1's rules have 0 failures on the final M', with at least 1 planned concept, and F's arm invariant holds
   (ADR-0044 D8). The planned count, from 1 to 4 and set by the drafted `teaches`, is reported. 0 planned concepts is
   a fail of this line, never a void.

Each run is pass, fail (a line fails) or undecided (no line fails, one is unmeasured).
- **Pass**: both runs pass. A1 may proceed to its remaining gates (ADR-0044 Gates). It is not enabled by this spike.
  mission-cost may run (ADR-0046 D9).
- **Fail**: either run fails. A1 stays not enabled (ADR-0044 revisit_when). mission-cost is blocked with this result
  as the reason.
- **Undecided**: no fail, but not two passes. The task is blocked with the reason. mission-cost does not run.
- Run 2 is not run when run 1 fails (both-runs rule; the driver's `stop_after_fail`).

## Void conditions (void = did not measure; fix in a commit, log it, re-run)
- No summary.json (`no_summary`); the source does not hash to 5a1972c8...c0b4 (`source_mismatch`); a provider or
  transport failure before the measurement-only call (`void_provider`); the run's tag is not this
  pre-registration's (`wrong_prereg`). A void has one primary cause, its stop. Controls are judged only on runs that
  measured.
- Configuration: the config tree (spikes/principle-pair-retest, spikes/prerequisites-cost and spikes/_lib, with
  READMEs, RESULTs and results excluded, plus the three inputs) must equal the reviewed `approved_tree` before run 1.
  It may change only after a harness void and before any measured run. Any other change blocks the task: a new
  pre-registration. A measured run is never reclassified because a later commit changed docs or results.
- Positive controls on a measured run: the harness did not enable A1 with 4 concepts (`control:a1_instruction`); the
  measurement-only revise was required and not attempted (`control:measure_revise`).
- A void in which every call's cost was assumed (no provider evidence, typically a bad token) does not count toward
  the one allowed re-run. It blocks until the token is checked and `results/<id>/ack.json` is written. Its spend
  stays at its bounds in every money check.
- At most one other void is re-run, and only while the money check allows it. Example: a $6 void plus a measured
  run 1 at $X leaves run 2 refused when 6 + X + 8 > 16.
- A harness void needs a fixing commit first. The void and the fix go into the run log.

## Expected outcome (stated before the run; estimates)
- Line 1: pass, F about $6.6-7.6. The baseline F of $6.30-6.70 gains A1's +$0.08-0.23 per pass and per loop
  (ADR-0044 "Dollars"; the 2026-12-05 run 2 measured A1 at about 403 tokens per concept, below ADR-0044's 750-900).
  This is the tightest line: a measured loop above about $1.85 fails it.
- Line 2: pass (baseline notebook max 24,709; A1 adds about 1,600-3,600 tokens).
- Line 3: pass (a revise near 30,000 tokens extrapolates to about 35,000 << 64,000).
- Line 4: pass (0 A1 failures on 2026-12-05 run 2).
- Overall: pass, most at risk on line 1.

## Cost
- Upper bound per run: $8.00, the hard cap that pipeline.py's Run.stage enforces (a call is refused when its reserve
  would pass the run's cap; a killed call counts at its bound).
- Lifetime hard cap: $16.00 over every run in results/. spikes/_lib/driver.py refuses a run when lifetime + $8 > $16,
  when $8 > live_runs_usd - max(spent_usd, ledger sum) - unledgered spend, or when the permission line lacks "$16".
- Expected spend (estimate): $2.5-4 per run.

## No re-roll
A measured pass or fail is final for this configuration and is never re-run to get another answer. Any change of
flags, thresholds, data, prompt or model is a new dated pre-registration, committed before its run.

## How to run
- `bash spikes/principle-pair-retest/run.sh --dry-run` ($0).
- `SOURCE_DIR=<checkout>/data/spikes/compile-cost/source bash spikes/principle-pair-retest/run.sh`. The agent runs
  it under budget.principle_pair_cost_by_agent; this file names the script.
- Before any re-invocation of run.sh, results/ and results/verdict-*.json must be committed: driver.py's clean()
  refuses otherwise. Until they are committed, a run's spend counts as unledgered in every money check.

## Revisions (before any run)
- 2026-12-09, deep-reviewer pre-registration round 1 (Opus; blocking findings 1 and 2, and two non-blocking items):
  1. Decision rule 3: a valid revise call that is not measurable (no A1 cell or no taught concept) fails line 3, as
     prerequisites-cost README rule 3 states. Undecided remains only when no valid revise call exists (a failed
     measure-only revise, B1). The evaluator and a dry-run case (3b) were changed to match.
  2. Metrics: "Measure-only calls are excluded from loop_r and from first_r" is replaced. Only the measurement-only
     revise is excluded from F; measurement-only fact_check and review calls enter only as the cited fallback.
  3. `log-line` (spikes/_lib/driver.py) takes the commit from the run's summary when present (dry-run case L2).
  4. How to run: results/ and results/verdict-*.json are committed before any re-invocation of run.sh.

## Review

## Run log
- 2026-12-09T16:24:29Z, agent, `bash spikes/principle-pair-retest/run.sh` (f76f4df963ea): pass passed, F 6.0633. cost $2.82
- 2026-12-09T16:37:34Z, agent, `bash spikes/principle-pair-retest/run.sh` (35f506c7781e): pass passed, F 7.0324. cost $4.45
