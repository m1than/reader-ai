---
name: spike
description: Run a measurement in reader-ai the pre-registered way. Use before any spike under spikes/, any benchmark or bench run, any number that will go into a spec or ADR, and before every run that spends Agent SDK credit (paid live check, compile, tutor bench, model call). Covers the pre-registration, void vs fail, no re-roll, the run log, RESULT.md, who runs it, and the budget check.
---

# Spike: pre-register, measure, record

AGENTS.md "How to work" says unknown numbers are measured in `spikes/<name>/` and recorded in `RESULT.md`; this
skill is how. The worked example to copy is `spikes/kernel-microvm/README.md` (arms, metrics, decision rule, void
rule, no re-roll, run log).

## 1. Pre-register (before any measured run)

Write `spikes/<name>/README.md` with:
- **Question**, with its source (research doc, ADR, task id).
- **Arms**: what differs between them, and the baseline run in the same session.
- **Metrics**: how each is measured, N, the statistic (median, p95 nearest rank), what is reported vs judged.
- **Decision rule**: every threshold either cites a source or is marked `(chosen, initial value: <why>)`. Say which
  outcome picks what, including "none yet".
- **Void conditions**: every way a run can fail to measure what the rule judges (harness error, missing positive
  control, fewer than N samples, wrong image or commit, a cap hit before the end).
- **Expected outcome**, stated before the run.
- **Cost**: $0, or the upper bound per run and the hard cap the driver enforces.
- **No re-roll** (below), stated in the file.

Commit it. Then one `deep-reviewer` round on the pre-registration; a spike in a complex area (AGENTS.md) or one whose
numbers go into a spec or ADR: rounds until `VERDICT: approve`. Revisions after review are dated in the file, before
the run. Done when the pre-registration commit exists and the review verdict is recorded in progress.yaml.

## 2. Void vs fail

- **Void**: the run did not measure what the rule judges. Fix the cause in a commit, log the void and its fix, re-run.
- **Fail**: measured, and the rule is not met. Final for that configuration.
- **Pass**: measured, and the rule is met.
- **No re-roll**: a measured fail or pass is never re-run to get another answer. A changed configuration (flags,
  thresholds, data, prompt, model) is a new dated pre-registration, committed before its run.

## 3. Who runs it

Run it yourself (Bash; long runs in the background). Hand it to the owner only when a hook, deny rule or the
classifier refuses it, or it needs sudo, a passkey, an install on the host or another prompt only the owner can
answer. Then give one command with flags (`owner-report`, "Owner scripts") and say in one line why. Record who ran
each run in the run log.

## 4. Budget check (before every paid run)

1. Read `budget` in `docs/progress.yaml`: `live_runs_usd`, `spent_usd`, the funding key (`test_budget_usd`,
   `compile_cap_usd`, a `*_by_agent` permission) and any `daily_cap_usd` for today.
2. Remaining = `live_runs_usd` − `spent_usd`. Projected = the run's upper bound (pre-registered), not its mean.
3. The run is covered only if projected ≤ remaining, the driver enforces the cap, and a recorded owner permission
   covers this kind of run (a `budget` key or the task's `owner_decision`).
4. Not covered: do not run. Set the task `blocked` with `reason` (numbers) and `ask` (the amount and what it buys);
   it goes into the final report as a money decision (`owner-decisions`).

## 5. Run log

Append to the README's run log after every run, void ones included:

```
- <UTC timestamp>, <owner | agent>, `<command and flags>` (<commit>): <arm> <measured pass | measured fail | void>
  <numbers or the void cause>. <Fix: what changed, commit> <cost $x.xx>
```

## 6. RESULT.md

- Only measured numbers, each traced to its run (timestamp, commit, results file). Estimates are labelled as such and
  never stand in for a measurement; what was not measured is named "not measured" with the reason.
- The decision rule applied line by line: each rule, the value, pass/fail; then the pick.
- Reported (not judged) values in their own section.
- Cost: the sum of the run's records as reported (`total_cost_usd`), equal to the ledger rows.

Then: the task's `result` in progress.yaml (pick, key numbers, path), one ledger row per paid run (`iteration` §5).

## Fixed rules for spike code

- Spike code is never imported by shipped code. Results with book text stay outside the repository
  (`~/reader-live/…`); copyrighted material is passed as an argument and referenced by sha256 (AGENTS.md).
- Secrets reach a spike container only the way `spikes/tutor-call/run.sh` does (read straight into the container,
  never printed); the agent never reads them.
