---
name: iteration
description: Form and run one reader-ai iteration (a wave of docs/progress.yaml tasks) end to end as the coordinator. Use when the owner asks for the next iteration or wave ("итерация", "следующая волна", "возьми готовые задачи"), to run ready progress.yaml tasks in parallel to the end, or to resume a half-merged wave. Covers picking ready tasks, narrow agent briefs, one worktree per task, parallel launch, merging into the wave branch, one full CI, allowed live checks, the spend ledger, the wave PR's body and the single final report.
---

# One iteration

You are the coordinator. Task agents do the work in their own worktrees; you pick, brief, merge, verify, record and
report. The rules live in AGENTS.md ("The loop", "Complex work goes to Fable", "Hard rules"); this skill is the order
of operations. Related skills: `spike` (any measured or paid run), `owner-report` (the final report and pushes),
`owner-decisions` (anything the owner decided).

The wave: `integration` in `docs/progress.yaml` names the branch, its checkout and its PR. Below, `V/wave3`,
`/Users/m1than/Developer/reader-ai-kl-run` and PR #51 are wave 3's values: substitute the current wave's branch,
checkout and PR from `integration` (wave 4: `V/wave4`, `/Users/m1than/Developer/reader-ai-wave4`, PR opened at the
wave's end). Task worktrees: `/Users/m1than/Developer/reader-ai-wt-<slug>` on `V/<slug>` from the wave branch. No PR
per task (single final PR). Never merge the wave PR: it carries ADR changes, so the merge to `main` is the owner's
(AGENTS.md step 6, ADR-0039 A9).

## 0. Resume (a wave already in flight)

`git worktree list` and `git -C <checkout> branch --no-merged V/wave3`: a branch with a finished report goes to §3;
one without goes back to its agent (SendMessage) or gets a new brief on the existing worktree (no `-b`).

## 1. Pick

1. In the wave checkout: `git status` is clean, then pull as m1than (`owner-report`, "Pushes").
2. Read `docs/progress.yaml`: `budget`, `owner_review`, then `tasks`.
3. Ready = `status: todo` (or `in_progress` with no live agent) and every `needs` is `done`. A `blocked` task is ready
   only if its `ask` was answered (`owner-decisions`).
4. Choose tasks that run in parallel without touching the same spec, module paths or fixture. Two tasks on the same
   files: keep one, queue the other for the next iteration.
5. Money for the whole iteration at once: list every paid run (task runs and your own live runs in §4) with its cap.
   The sum of caps must pass the `spike` §4 check against the overall remainder and against each funding key's
   remainder. What does not fit is not in this iteration.

Done when you hold a list of tasks, each with a slug, its spec/ADR ids, its review class (complex area per AGENTS.md,
`e2e/live/**`/allow-listed script, or other) and its money (free, or a reserved cap), and the reserved total.

## 2. Brief and launch

1. Per task: `git -C /Users/m1than/Developer/reader-ai-kl-run worktree add /Users/m1than/Developer/reader-ai-wt-<slug> -b V/<slug> V/wave3`.
2. Write one brief per task from [brief.md](brief.md): one task id, the files it may touch, the done condition, what
   is already ruled out. Paste the constraints block unchanged.
3. Launch every task agent in one message (Agent tool, background). Then wait, silently (`owner-report`).

## 3. Merge (per finished branch, as each agent returns)

A report without its review verdict, its checks or its numbers goes back to the agent, not into the wave branch.

Merge checklist, in the wave checkout:
- [ ] Commits only in the claimed paths plus `docs/progress.yaml` (`git diff --stat V/wave3...V/<slug>`).
- [ ] No secret, no token content, no owner email, no copyrighted text, no file from `~/reader-live` in the diff.
- [ ] Review: complex area → `deep-reviewer` `VERDICT: approve` (round, commit); a diff touching `e2e/live/**` or any
      script in the allow rules of `.claude/settings.json` → `VERDICT: approve` on secret handling
      (`budget.live_runs_by_agent`); otherwise one round with each blocking finding fixed and listed. Missing → run
      `deep-reviewer` yourself. `changes-required` → back to the agent, no merge. No approve after four rounds on
      the same spec → task `blocked` (AGENTS.md "What blocks a task").
- [ ] Spec status at most `approved`; ADR status lines untouched (H3); no DoD waiver or `not_user_facing` change (H4).
- [ ] `git merge --no-ff V/<slug> -m "merge V/<slug> into V/wave3"`.
- [ ] `docs/progress.yaml` conflict: keep both sides' entries; for the same task id keep the newer status
      (`done` > `in_progress` > `blocked` > `todo`) and the union of its fields; never drop a `done`, a ledger row
      or an `owner_decision`. Resolve with the Edit tool, then `node tools/trace/check.mjs` (T9 must pass).
- [ ] A code conflict you cannot resolve from both sides' intent: `git merge --abort`, back to the agent.
- [ ] The task entry records `branch: V/<slug> (merged into V/wave3)` and the merge commit (no per-task `pr`).
- [ ] `git worktree remove /Users/m1than/Developer/reader-ai-wt-<slug>` after the merge commit exists.

## 4. Verify once

After the last merge: `bash tools/ci-local.sh` in the wave checkout, once, in the background. FAIL: fix on the wave
branch with a commit naming the cause; a fix in a complex area needs `deep-reviewer` `VERDICT: approve` first. The
same step failing after two different fixes goes to `investigator` (AGENTS.md).

Then the live checks the agent may run (allow rules in `.claude/settings.json`, `budget.live_runs_by_agent`), for the
stages the merges touched, against `reader up`. The allow rules are relative paths: run them with the wave checkout
as the working directory (`cd /Users/m1than/Developer/reader-ai-kl-run && bash e2e/live/verify-all.sh …`). A refused
run goes to the owner as one command. Paid live runs only within the §1.5 reservation. Record each result (PASS/FAIL,
counts, run id, results path) in the task's `measured` or `result` field.

## 5. Record and publish

1. Every paid run: a `budget.ledger` row (`task`, `usd`, `date`, `funding`, `what` with the source file), `spent_usd`
   raised by the same amount, and a `# (+ <task> <usd>, <date>)` comment line under it.
2. Commit `docs/progress.yaml` on the wave branch, push as m1than (`owner-report`, "Pushes").
3. PR #51's body: rewrite its wave summary (merged tasks, review verdicts with each blocking finding and its fix, CI
   and live results, spend). Write it with the Write tool into the scratchpad, then `gh pr edit 51 --repo
   m1than/reader-ai --body-file <path>` as m1than (`owner-report`, "Pushes").

## 6. Stop

Send the final report (`owner-report`): one chat message and one Telegram message. Then stop. The next iteration is
the report's last section, not this turn's work.
