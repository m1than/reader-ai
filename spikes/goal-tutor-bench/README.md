# Spike: goal-tutor-bench (M3 outcome B, ADR-0046 Decision 9)

Pre-registered 2026-12-09, commit 93258edc, before any run. Tag `m3-2026-12-09` (prereg.json).

## Question
Does sending the learner's goal to the tutor (answer-v4 plus the `goal` key, `goal_framing` `all`) cost grounding on
the 40-question bench, compared with the shipped `off` (answer-v2, no goal)? Sources: ADR-0046 Decision 9, M3
outcome B ("a precondition"); SRV-TUTOR NFR-TUTOR-3 as revised by goal_tutor_revision (pre-registered there);
docs/progress.yaml V.goal-tutor-bench; owner 2026-12-09, `budget.goal_tutor_bench_by_agent` and
`paid_followups_confirm` (3).

## Arms and baseline
- **off** (the baseline): the shipped build at commit C1, `params.GOAL_FRAMING = "off"`, on UTC day 1. No goal is
  sent, and every answer stores `goal_version: null`.
- **all**: the same build inputs, plus one uncommitted line, `GOAL_FRAMING = "all"`, on a later UTC day. The
  synthetic goal (`goal.json`, committed here) is approved on the bench course with `consent.tutor` just before the
  run, so every question gets answer-v4 and the `goal` key.
- The comparison is the framing as a whole (prompt and goal) against the no-goal baseline (goal_tutor_revision (2)).
- The two runs are confounded with their day and with any provider drift. No same-configuration repeat exists.

## Metrics
- N = 40 paired questions (VEC-TUTOR-7's set), paired by bench id.
- Judged: lost = grounded in off and not in all; gained = the reverse. `grounded` is the stored column (full
  grounded; partial is false, tutor_partial_v2). A non-answered terminal state is not grounded.
- Reported, not judged:
  - the grounded share per arm and the outcome counts (grounded, partial, ungrounded);
  - the verified share (blocks with a verified quote / blocks);
  - the closing-question rate in `all`;
  - the insufficient share and the `gold_in_find` split;
  - p95 wall seconds, mean and total usd per arm;
  - McNemar exact two-sided p on (lost, gained);
  - failed and refused counts.

## Decision rule
- **Pass** iff lost - gained <= 2 (chosen in ADR-0046 D9 and the revised NFR-TUTOR-3). The owner may then switch
  `goal_framing` to `m3`; the agent does not.
- **Fail** otherwise. `goal_framing` stays `off`, and ADR-0046 revisit_when is checked.
- This guards against a large regression only. It cannot show equivalence (NFR-TUTOR-3). With no true effect and 10
  discordant pairs, P(lost - gained >= 3) = P(Bin(10, 0.5) >= 7), about 0.17: the false-fail rate is not small.

## Void conditions (did not measure; nothing judged)
The causes are the names evaluate.py writes (`causes` in verdict-<tag>.json). A run with a layout cause is judged
as void before any other check.
- `runs_in_dir`: the run directory does not hold exactly one `tutor-bench-*.json`.
- `sidecar_in_dir`: it does not hold exactly one `goal-sidecar-<stamp>.json`.
- `sidecar_stamp`: the sidecar's stamp is not the run file's stamp (`YYYYMMDDTHHMMSSmmmZ`).
- `framing_mismatch:off` or `framing_mismatch:all`: the sidecar's `framing` is null or is not the arm's value.
- `n_lt_40`: a run has fewer than 40 terminal records. That includes a stop by the daily cap, the spend cap or the
  UTC-day guard before question 40, which leaves the record file short (it has no `stopped_by` field).
- `ids_not_bench_set`: a run's ids are not 40 unique ids, or the two runs' id sets differ.
- `same_utc_day`: both runs share a UTC date.
- `day_order`: the `off` run's date is not before the `all` run's date.
- `build_differs`: `git diff --name-only C1 C2` lists any path other than docs/progress.yaml, this README and this
  spike's results/ (`ALLOWED_BETWEEN`; a directory entry matches its prefix). `goal.json` must be unchanged. The `all`
  tree must differ from C2 by the one line only (checked before the run and logged).
- Positive controls:
  - `control:goal_sent`: in `all`, an answered record whose sidecar `goal_version` is not the approved synthetic
    version (or no approved version is recorded);
  - `control:off_clean`: in `off`, a non-null sidecar `goal_version`.
- `failures_gt_2`: more than 2 records in either run in state `failed` or `expired` (chosen: P4 and P5 had at most 1
  failed of 40).
- `voids_allowed` is 0. A void blocks the task with its cause and an ask. A crashed run is not resumed.

## Revisions: readings of NFR-TUTOR-3 (recorded before the run, for the review)
1. "Two builds of one commit" is read as C1 and C2 with identical build and bench inputs. Between them only
   docs/progress.yaml and this spike's README and results may change.
2. "Exports ... restores the export (import_goals)" is replaced by a precondition that the course has no goal
   versions, draft or re-ask, plus `DELETE /api/goal` after the run, checked to leave versions 0 and current null.
   With an empty export, the two are the same. A non-empty export blocks the run for the owner.
3. "Each run's record carries its GOAL_FRAMING value" is met by the sidecar `goal-sidecar-<stamp>.json` beside the record
   file (`framing`), whose value the controls check against the answers. The record file's schema (VEC-OBS-5) is
   unchanged.

## Expected outcome (stated before the run; estimates)
- off: about $1.05 (P4, $1.050638); grounded share about 0.40 (P4).
- all: about $1.9-2.2 (ADR-0046 D9's projection; VEC-TUTOR-3 `typical_goal` is $0.053 a question).
- lost - gained within -2..+2. Pass is more likely than fail. The flip rate between two runs is unknown.

## Cost
- Upper bound per run: $3.15. FR-TUTOR-1 admits a question while the day's tutor spend plus the $0.150 reserve is at
  most `daily_cap_usd` $3.00, and a question spends at most `question_cap_usd` $0.30 (INV-TUTOR-5). The UTC-day
  guard keeps a run inside one day.
- The bound assumes no settlement above a reserve (`reserve_exceeded`, which FR-TUTOR-7 logs). It is not checked
  here.
- Hard cap: $6.30 in total (goal_tutor_bench_by_agent, raised by paid_followups_confirm (3) for the case where run 1
  spends more than $2.85). `spikes/_lib/driver.py covered` runs before each run, and the spend counts each
  non-terminal record at $0.30.

## No re-roll
A measured pass or fail is final for this configuration and is never re-run. A changed prompt, goal, framing, bench
set or threshold is a new dated pre-registration, committed before its run.

## How to run
The agent runs it with `reader up` and slice.sh; the agent reads no Keychain item. The steps:
- Day 1: from a clean tree, the $0 dry run, then `--steps tutor-bench --tutor-bench-framing off`.
- Day 2:
  - the one-line edit, then `reader up`;
  - `--steps tutor-bench-goal`, then `--steps tutor-bench --tutor-bench-framing all`, then
    `--steps tutor-bench-restore`, each in its own invocation;
  - revert the edit, then `reader up`.
- Then evaluate.py.

### Run procedure

**Own worktree and branch (review C round 2):** M3 runs from its own worktree on its own branch, so commits of the
other units cannot void day 2 (`build_differs`). Before day 1, the coordinator runs, from the repository root:
`git worktree add ../reader-ai-m3 -b V/m3-bench <commit with units 01, 08, 08b, 09>`, and records the branch
`V/m3-bench` in `V.goal-tutor-bench`. Every command of both days (`reader up`, every slice.sh command, evaluate.py)
and every commit of both days is made from `../reader-ai-m3`. The only commits there between the days are the day-1
run log, progress.yaml and results. After day 2 and RESULT.md, the branch is merged into V/paid-followups.

**One stack (review C round 3, note 1):** the Compose project name `reader` is shared by every checkout. A
`reader up` (or `reader down`) from any other checkout during M3's windows would rebuild the stack mid-run and void
day 2. The windows run from day 1 step 2 to step 5, and from day 2 step 2 to step 9. In them, no other agent or unit
runs `reader up`, `reader down`, `stage-N.sh` or `verify-all.sh`. The coordinator holds the stack for M3, and says so
in progress.yaml (`V.goal-tutor-bench.stack_hold`) before each window and clears it after.

Start each paid run early in the UTC day: at least 150 minutes before 00:00 UTC (the test timeout), and before the
owner uses the tutor that day, because the owner's own tutor spend counts against the same $3.00. Tell the owner in
one Telegram line (Russian) not to use the tutor until the run's message arrives. On the `all` day, the framing
applies stack-wide.

Day 1 (UTC), arm `off`:
1. `git status --porcelain` must be empty. Note `C1 = git rev-parse HEAD`. `driver.py covered ...` must print
   `covered`.
2. `reader up`.
3. Dry: `bash e2e/live/slice.sh --config "$CFG" --out ~/reader-live/m3-dry --no-ingest --steps tutor-bench --tutor-bench-dir ~/reader-live/m3-dry-bench --tutor-bench-dry --tutor-bench-framing off`
   must report versions 0, no draft and no reask.
4. Paid: `bash e2e/live/slice.sh --config "$CFG" --out ~/reader-live/m3-off --no-ingest --steps tutor-bench --tutor-bench-dir ~/reader-live/m3-off-bench --tutor-bench-framing off`
5. `python3 -E spikes/_lib/driver.py bench-spend ~/reader-live/m3-off-bench spikes/goal-tutor-bench/results/m3-off`.
   Paste `ledger-row` and `log-line` with the Edit tool. Commit only docs/progress.yaml, the results directory, and
   the `## Run log` section of README.md (no other README section changes). Nothing else may change before day 2.

Day 2 (a later UTC day), arm `all`. No commit between steps 2 and 9:
1. `driver.py covered ...` must print `covered`. Also count day 1's settlements above their reserve. Check first that
   the worker container has run since day 1's run began: `docker inspect -f '{{.State.StartedAt}}'
   "$(docker compose -p <reader project> ps -q worker)"` must show a start time before day 1's run start (recorded in
   the run log). `docker compose logs` covers only the current container, so a later start means day 1's lines are
   gone: block run 2 with that reason. Otherwise run
   `docker compose -p <reader project> logs worker --since <day-1 run start> | grep -c reserve_exceeded`, which must
   print 0. Only the count is printed; FR-OBS logs hold no secrets. The $3.15 bound assumes none. If the count is not
   0, or the command is refused, block run 2 with the count as the reason.
2. With the Edit tool, change `server/src/reader/tutor/params.py` line 21 to `GOAL_FRAMING: str = "all"`.
3. `git status --porcelain` must print exactly ` M server/src/reader/tutor/params.py`, which also catches untracked
   files. `git diff -U0` must show only that one line. `driver.py clean spikes/goal-tutor-bench/prereg.json` must
   pass.
4. `reader up`.
5. `bash e2e/live/slice.sh --config "$CFG" --out ~/reader-live/m3-goal --no-ingest --steps tutor-bench-goal --tutor-bench-dir ~/reader-live/m3-all-bench --tutor-bench-goal "$(pwd -P)/spikes/goal-tutor-bench/goal.json"`
   ($0; fresh session). If its precondition fails (for example, the owner ran the intake since day 1), stop: revert
   step 2, run `reader up`, and block the task (O4). **Do not run step 7**: no `approve-goal.json` exists, and the
   owner's goal must not be touched.
6. Paid: `bash e2e/live/slice.sh --config "$CFG" --out ~/reader-live/m3-all --no-ingest --steps tutor-bench --tutor-bench-dir ~/reader-live/m3-all-bench --tutor-bench-framing all`
7. Restore ($0, fresh session): `bash e2e/live/slice.sh --config "$CFG" --out ~/reader-live/m3-restore --no-ingest --steps tutor-bench-restore --tutor-bench-dir ~/reader-live/m3-all-bench`.
   Repeat it only while its guard passes (C6). If it refuses or keeps failing, block the task and notify the owner.
   The synthetic goal must never stay current, and the owner's own goal is never deleted.
8. With the Edit tool, revert line 21 to `"off"`. `git status --porcelain` must be empty.
9. `reader up` (the shipped `off`).
10. bench-spend, ledger row and log line. Then
    `python3 -E spikes/goal-tutor-bench/evaluate.py ~/reader-live/m3-off-bench ~/reader-live/m3-all-bench spikes/goal-tutor-bench/results`.
    Write RESULT.md, set the task result, commit.

If anything fails between steps 2 and 8: run step 7 only if `approve-goal.json` exists (its guard refuses
otherwise), then step 8. Only then investigate. A crashed run is
never resumed. It is a void (`voids_allowed` 0), and the task is blocked.

## Review

## Run log
