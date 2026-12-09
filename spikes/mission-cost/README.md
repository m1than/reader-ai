# Spike: mission-cost (ADR-0046 Decision 9)

Pre-registered 2026-12-09, commit 6bc6a225, before any run. Tag `mission-cost-2026-12-09` (prereg.json).

## Question
With the owner's mission in the drafter's input and L02's A1 far cases forced onto the mission surface
(`far_label: context`), does the compile still fit ADR-0041's formula and the output cap, without the far cases
stating uncited facts? Sources:
- ADR-0046 Decision 9 `mission-cost`, and Decision 5, the mission as {outcome, use_contexts}, with `far_label:
  context`;
- SRV-SKILLS A11;
- owner 2026-12-09 `budget.mission_cost_by_agent`.
principle-pair-retest stands in for `principle-pair-cost` in D9's "only after principle-pair-cost has passed"
(budget.principle_pair_cost_by_agent). It gates A11, together with A1 enabled and the SRV-SKILLS and SRV-PIPELINE
revisions.

## Arms and baseline
- One arm, one L02 run, at the configuration principle-pair-retest passed: A1 on with 4 concepts, draft and revise at
  64,000. The harness is checked by `same_harness_as: V.spike.diagram-cost` (see Deviation below): the harness and lib
  subtree hashes must equal the approved harness tree of diagram-cost.
- Its measurement-only revise is not used. It was a measurement tool for ADR-0044's rule 3, which D9 does not have.
- Added:
  - the key `mission` in the draft and revise user messages: `{outcome, use_contexts}`, outcome at most 500 chars,
    at most 3 use contexts of where <= 120 and how <= 200 (ADR-0046 D5);
  - the A1 instruction that each far case takes its surface from the mission, with `far_label: context`.
- The surface is forced whatever `sha256(lesson_id, mission_salt)` gives. This compile is excluded from A11's
  estimate (ADR-0046 D9).
- Baseline, cited and not re-run: principle-pair-retest's two runs.
- The mission is described in the repository by its length and field counts only (ADR-0046 D9). Those are the
  values `driver.py prep` prints at run time, recorded in the run log.
- The owner's mission (`~/reader-live/mission.md`), its sha256 (kept for the no-re-roll identity check in
  `~/reader-live/mission-cost/<run>/mission.sha256`) and the drafted far cases stay outside the repository, as
  learner data.

## Deviation: the harness tree (2026-12-09, coordinator)
The plan bound mission-cost to principle-pair-retest's harness (a9dd5a41…). After that spike ran, the harness gained
the reviewed usage_missing fix (a587097, 0705a452; investigator + deep-reviewer Opus approve): it changes only rows
whose provider result is error_max_budget_usd with all-zero usage, and dryrun_baseline.json is byte-identical. On
such rows the evaluators leave rule 2 undecided when the harness marks `truncation_unknown`, and judge rule 3 on the
cost bound; here that means a budget stop with zero usage on a draft or revise call leaves line 2 undecided, where
before the fix it would have been read as 0 tokens.
mission-cost therefore runs on the harness diagram-cost was approved on (a403cb42…), checked through
`same_harness_as: V.spike.diagram-cost`; its compile configuration is principle-pair-retest's.

## Metrics (N = 1 run)
- F = first + 3 x loop + P (spikes/prerequisites-cost/README "Decision rules"; P = this run's valid prerequisites
  cost).
- Truncation of every draft and revise call at 64,000.
- The owner's count of the run's mission far cases that state an uncited fact about the material.
- Reported: A1 rule failures on M', the far case count and how many are on the mission surface, the mission's
  length and field counts, loops, cost.

## Decision rule (ADR-0046 D9, all must hold)
1. The stop is not `stage_failed` or `cap`, and F <= $8.00 (ADR-0046 D9: ADR-0041's formula; compile_cap_usd).
2. No draft or revise call stops at max_output_tokens (ADR-0046 D9).
3. The owner flags at most 1 of the run's mission far cases as stating an uncited fact about the material (ADR-0046
   D9, chosen there).
   - Deviation: the spike has no G2 screen. The owner reading `F.json` stands in for "at G2", as
     spikes/prerequisites-cost/README did for its G2-only measures.
- Outcomes:
  - **Pass**: A11 may proceed to its other gates.
  - **Fail**: A11 is not enabled, and the task records the result.
  - **Undecided** (a line unmeasured, including no owner answer yet): the task is blocked with the reason.

## Void conditions
- `no_summary`, `source_mismatch`, `void_provider`, `wrong_prereg`. A void has one primary cause, its stop. Controls are
  judged only on runs that measured.
- Configuration: the config tree (spikes/mission-cost, spikes/prerequisites-cost and spikes/_lib, with READMEs, RESULTs
  and results excluded, plus the inputs) equals the reviewed `approved_tree`. principle-pair-retest must have passed
  (the driver checks the task's result, which must start with `pass`).
- Positive controls:
  - the mission was not in every draft and revise message, or is 0 bytes (`control:mission_sent`);
  - not every far case is on the mission surface, or there is none (`control:far_case_on_mission`);
  - the harness did not enable A1 with 4 concepts (`control:a1_instruction`).
- The lifetime cap equals one run's cap, so a paid void blocks with a money ask. This is narrower than ADR-0046's
  "re-run once", because of the $8 permission. The far-case control depends on model output. If the owner funds a
  re-run after such a void, RESULT.md states that F was redrawn.
- A void with no provider evidence blocks until the token is checked (`ack.json`). A void where no call was made
  costs $0, so the run may follow it. A void with calls at assumed costs keeps its booked bounds in the lifetime sum,
  which leaves less than $8: a money ask to the owner.

## Expected outcome (estimates)
- Lines 1 and 2 as in principle-pair-retest's runs. The mission adds about 300-700 input tokens to the draft and
  revise calls (under $0.01 a call).
- Line 3: 0-1 flags.
- Overall: pass if principle-pair-retest's margin on line 1 holds.

## Cost
- Upper bound and hard cap: $8.00 for the run (pipeline.py Run.stage), and a lifetime of $8.00 enforced by
  spikes/_lib/driver.py, together with the overall live_runs_usd check.
- Expected (estimate): $3-4.

## No re-roll
A measured pass or fail is final for this configuration and is never re-run. A changed mission (a different
sha256), flags, thresholds, prompt or model is a new dated pre-registration, committed before its run.

## Not shown by this spike
- The harness F does not show that the shipped configuration reaches G2 (phase C: `loop_cap_task` at the $4.00 draft
  task budget).
- Another learner's mission is not measured.

## How to run
- `bash spikes/mission-cost/run.sh --dry-run` ($0; synthetic mission only).
- `SOURCE_DIR=<checkout>/data/spikes/compile-cost/source bash spikes/mission-cost/run.sh`. MISSION_FILE defaults to
  ~/reader-live/mission.md. The agent runs it under budget.mission_cost_by_agent (paid_followups_confirm (1)).
- Then the owner's answer goes into `results/<run-id>/g2-flags.json` (`{"flagged", "far_cases", "by": "owner", "date"}`),
  and `python3 -E spikes/mission-cost/evaluate.py spikes/mission-cost/results` judges the run. Without that file line 3
  is undecided.

## Revisions (before any run)
- 2026-12-09, coordinator: the harness tree deviation above (`same_harness_as: V.spike.diagram-cost`, replacing the
  plan's binding to principle-pair-retest's harness). The compile configuration is unchanged.
- 2026-12-09, unit 07 (the plan's `requires` string): the result prefix is `pass`, the lower-case word principle-pair-retest
  recorded (its result begins "pass (both runs pass; ...)"); the plan's `PASS` would never match.

## Review

## Run log
- 2026-12-09T18:40:42Z, agent, `bash spikes/mission-cost/run.sh` (60190c780d9f): undecided passed, F 5.6501. cost $3.15
