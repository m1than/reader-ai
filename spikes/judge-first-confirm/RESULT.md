# ADR-0040 stage 2: owner-channel judge-first confirmation runs (prepared 2026-12-04)

**Status: prepared, not run. $0 spent.** Everything down to "Results" is the pre-registration, fixed before the
first run. Its id is the sha256 (12 hex) of run.sh, driver.py, analyze.py, estimate.py, this file down to
"## Results", `spec/fixtures/eval/pilot-eval-v1.yaml` and policy.json. Changing any of them is a new
pre-registration with two new runs; run.sh refuses to reuse a run number under the same id.

**Why.** ADR-0040 (accepted by the owner 2026-12-04) switches the owner channel to judge first (V3: the judge
reads the top 10 of the capped expanded set as snippets before the selection, at budget 4,000) only after two
confirmation runs on the deployed `worker-judge` lane, at least 6 hours apart, with T chosen from {1.5, 2.0} s and
no re-roll. The levers run measured V3 with direct calls plus a lane overhead calibrated on 5 pairs; latency and
completion moved a lot between the levers run and the arm E run (spikes/mcp-judge/RESULT.md; ADR-0040
"Run-to-run spread"). This harness measures V3 through the shipped code, on the lane, twice.

**What is shipped before the runs** (SRV-SEARCH kl_owner_judge_first): `channels.owner.judge_first` = {gate
never_judge, top_k 10, timeout_s 2.0}. The judge-first code is in place, but the owner gate is never_judge, so no
shipped request calls a judge until the flip below.

## Arms (driver.py; 90 questions of `spec/fixtures/eval/pilot-eval-v1.yaml`, owner channel)

| id | policy | budget | judge |
|---|---|---|---|
| J | shipped, with exactly one in-memory change: `channels.owner.judge_first.gate.mode` = always_judge | 4,000 | the shipped `Waiter` on the deployed lane, timeout 2.0 s as shipped |
| D | J's policy | 4,000 | degrades at once with `timeout`, no call (harness-only; what a judged query returns when its judge misses T) |
| V0 | shipped (owner gate never_judge) | 2,000 | none |
| V2 | shipped | 4,000 | none |

- **Order and concurrency.** V0 first (no model call; it checks that the prefixes overlay is active, at least half
  of its L1 cards with a context, and gives the brain version), then J, D and V2, all at concurrency 4 (the
  lane's, as in the measured runs). Then the grades. The lane is restarted and awaited healthy before the run; J's
  first calls are cold, which is accepted as conservative.
- **Same system.** After V0 the driver records the git commit (reported) and a fingerprint: the pre-registration
  id, the git tree ids of server/, deploy/ and sandbox/, the `worker` and `worker-judge` image ids, the shipped
  `policy_version`, V0's brain version, the `judge.find` judge name and model, and the claude-agent-sdk and bundled
  CLI versions. Run 2 stops before any spend when its fingerprint differs from run 1's; a commit that touches none
  of those trees (run 1's ledger row in docs/progress.yaml) does not change it. run.sh refuses uncommitted changes
  under server/, deploy/, sandbox/, spec/fixtures/eval/ and this directory.
- **No recorded outputs.** Before J, the owner's recorded `judge.find` outputs for the pilot pack are deleted with
  the shipped `judges.forget_pack` (a cache with 30-day retention; the trigger-allowed DELETE, every line for that
  pack) in its own committed transaction; the count is recorded, and the run stops before any spend unless none
  remains. Otherwise the levers run's lane outputs, or run 1's, would answer run 2's questions at $0 with no
  latency. SRV-OBS's `judge_inputs` copies are not deleted.
- **Judge context.** As `post_find` builds it (line `mcp`, a fresh run per request, `owner_judge_run_cap_usd`),
  except that `daily_budget_usd` = today's spend in the owner's `mcp` daily scope + what is left of the run's cap,
  so the ledger refuses any call past the cap (judge-gate's mechanism).
- **Wait.** w = the wall time of the whole `Waiter` call (the recorded lookup, the insert, the queue hop, the
  call, NOTIFY and the output read). It is a few milliseconds longer than what the shipped timeout counts (from
  just before the insert), so a reply inside the timeout can still count as degraded at T 2.0: conservative.

## Pre-registered rule (analyze.py `run_report` and `decide`)

**Response at T** (T ∈ {1.5, 2.0}), per question: J's cards when J's judge output was applied live
(`judge_ran`, `judge_source` live) and w ≤ T; otherwise D's cards. **Find time at T** = t_find − w + min(w, T),
over J's questions.

**Grading.** Each distinct (question, ordered card id list) among V0, V2 and the responses at 1.5 s and 2.0 s is
graded once per run (the driver grades every distinct list of V0, V2, J and D, a superset). The grader is judge-gate's Haiku sufficiency prompt (unchanged; analyze.py's self-test checks the text
against spikes/judge-gate/driver.py). It sees each card's title, its context prefix and its text (as in
mcp-judge), through the shipped provider with `thinking_off`, output cap 300. A failed grade is retried once, at
most 30 retries per run (a harness choice bounding cost). A set whose grade never comes back ok is missing, never
insufficient.

**pass(run, T)** holds when all of these hold:

- **(v) Validity.**
  - The run ended (an `end` row) and did not stop at its cap.
  - No arm misses more than 10% of the 90 questions, and no response set (V0, V2, at T) misses more than 10% of its
    grades.
  - No J row has `judge_source` recorded.
  - The live 0-thinking check of ADR-0040 (d), on the owner's `judge.find` settle rows in `agent_spend` since the
    run started, split by run id: the lane's calls (every run id but the grader's) that carry usage (`output` not
    null) number at least one per live J output, and every one reports a thinking count equal to 0 (a null count
    there fails); no grade (the grader's run id) reports thinking above 0. Lane rows without usage (failed calls,
    which settle with no usage) are reported, not gating; (a) already counts their questions as degraded.
- **(a) Degradation.** Of J's questions whose judge was attempted (`judge_ran`, or a `judge_skip` other than gate and
  slice_empty, or a find that raised), at most 20% are not judged at T.
- **(b) Gain.** On the questions graded ok in both:
  - The responses at T beat V0 with an exact two-sided McNemar test at p < 0.05 and more gains than losses.
  - The same holds against V2.
  - No question type (exact, thematic, fact-check) loses a net of more than 2 against either.
  - Find p95 at T (nearest rank) is < 2.5 s.

**Decision.** The rule picks the smallest T in {1.5, 2.0} with pass(run 1, T) and pass(run 2, T). Preferring the
smaller T is a latency choice; both values' numbers are reported. If no T passes in both runs, or a run is invalid,
the outcome is `fail`: the task blocks for the owner, the owner gate stays never_judge, and the runs are not
repeated.

**Timing.** Run 2 starts at least 6 hours after run 1 started. One run starts in the morning (06:00–11:59 Gulf time,
UTC+4) and the other in the evening (18:00–23:59 Gulf time), in either order; the windows are this harness's
reading of ADR-0040's "morning" and "evening", and 00:00 UTC (04:00 Gulf, when the daily ledger scope turns) lies
outside both. run.sh refuses a start outside both windows or in the last 10 minutes of one (the start row is
written after the lane restart and V0), a second run in the first run's window or less than 6
hours after it, a run number that already has a started run under the same pre-registration id, and run 2 when run
1 is invalid or passes at no T (the outcome is already `fail`).

**Reported, not gating.** Judged-path completion at each T, judge USD per query (J's phase spend / 90), mean card
tokens, sufficiency by type, the McNemar counts, D-against-J card-set mismatches on questions J did not judge (0
expected), and `worker-judge`'s cgroup `memory.peak`, `memory.events` oom_kill, `memory.stat` and the `/tmp` use at
the end, and `docker stats` samples (thinking off; the lane is restarted before each run).

**mem_limit.** M = ⌈1.25 × the larger `memory.peak` of the two runs / 128 MiB⌉ × 128 MiB (OPS-DEPLOY FR-DEPLOY-16
(b) as amended). analyze.py prints it. An oom_kill above 0 in either run, a missing memory.events, or a lane
restart during a run (RestartCount and StartedAt recorded before and after) voids it (the limit stays 2g).

## What the outcome changes

- **pick T.** After the SRV-OBS decision on the evaluation (kl_owner_judge_first open point 1), one spec-first
  change under SRV-SEARCH kl_owner_judge_first (9), with a deep-reviewer approve: `channels.owner.judge_first.gate.mode`
  always_judge and `timeout_s` T; `deploy/compose.yaml` `worker-judge` `mem_limit` = `memswap_limit` = M; the tests
  that pin them; the live checks that expect no judge on `/api/find`, which then send a per-run nonce in the
  question, require one `judge_ran` with `judge_source` live, and a thinking count of 0 on an owner `judge.find`
  settle row with usage created during the check.
- **fail.** The task blocks for the owner (ADR-0040 Open question 2 names the likely case: everything but (a)).
  Nothing ships; the owner gate stays never_judge, `mem_limit` stays 2g.

## Cost (estimate.py; funded from `live_runs_usd`)

| per run | calls (max) | USD |
|---|---|---|
| upper: every call at the $0.002 reserve floor | 90 judge + 360 grades + 30 retries = 480 | **$0.96** |
| expected: judge $0.00059 per query (V3, levers run); grades $0.000224 at 2,000 (arm E run: (0.184746 − 180 × 0.00059) / 351) and $0.000335 at 4,000 (scaled by the grader's input tokens) | 90 judge, 90 grades at 2,000, 270 at 4,000 | **$0.16** (judge $0.053, grades $0.111) |

Two runs: upper **$1.92**, expected **$0.33**. Each run's cap is $1.00 (run.sh's default and ceiling). ADR-0040's
own figure was about $0.05 of judge calls and $0.20 of grades per run.

## How to run (the coordinator, after checking the budget)

Needs: the running stack (`reader up`) built from a commit that contains this task's code, `tasks.judge.find: {
model: haiku }` in reader.yaml, the pilot imported with its prefixes overlay active and as the owner's only active
material (the driver scopes `find` to it; the shipped route searches every active material), no compile at the same
time, and no re-import or rebuild of the pilot between the runs (its brain version is in the fingerprint). Find
p95 at T leaves out J questions whose find raised; they count as not judged in (a) and are reported.

```bash
bash spikes/judge-first-confirm/run.sh --run 1 --dry-run   # checks and estimate only; starts nothing
bash spikes/judge-first-confirm/run.sh --run 1             # in a morning or evening window (Gulf time)
bash spikes/judge-first-confirm/run.sh --run 2             # >= 6 h later, in the other window; prints the decision
```

Each run restarts `worker-judge` once and writes `results/<prereg>/run-<n>-<UTC>/` (rows.jsonl, memory files,
summary.json; ids, enums, counts, seconds and USD only). Run 2 ends with the decision line, the `mem_limit` value
and the ledger line for docs/progress.yaml.

## Results

Not run.
