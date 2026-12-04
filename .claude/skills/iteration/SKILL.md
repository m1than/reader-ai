---
name: iteration
description: Form and run one reader-ai iteration (a wave) end to end as the coordinator. Use when the owner says "итерация", "следующая волна", "делай всё в параллель", "доведи до конца", or asks to take the next ready tasks from docs/progress.yaml; also when resuming a half-merged wave on V/wave3. Covers picking ready tasks, narrow agent briefs, one worktree per task, parallel launch, merging into V/wave3, one full CI, allowed live checks, the spend ledger, PR #51's body and the single final report.
---

# One iteration

You are the coordinator. Task agents do the work in their own worktrees; you pick, brief, merge, verify, record and
report. The rules themselves live in AGENTS.md ("The loop", "Complex work goes to Fable", "Hard rules"); this skill is
the order of operations. Related skills: `spike` (any measured or paid run), `owner-report` (the final report and
pushes), `owner-decisions` (anything the owner decided).

Fixed names for the current wave (owner, 2026-12-04; update here when the owner opens a new wave):
- integration branch `V/wave3`, checked out at `/Users/m1than/Developer/reader-ai-kl-run`; open PR #51 (m1than/reader-ai);
- task worktree `/Users/m1than/Developer/reader-ai-wt-<slug>` on branch `V/<slug>`, created from `V/wave3`;
- no PR per task: finished branches merge into `V/wave3` (single final PR).

## 1. Pick

1. In the V/wave3 checkout: `git status` is clean, then pull as m1than (`owner-report`, "Pushes").
2. Read `docs/progress.yaml`: `budget` (remaining = `live_runs_usd` − `spent_usd`), `owner_review`, then `tasks`.
3. Ready = `status: todo` (or `in_progress` with no live agent) and every `needs` is `done`. A `blocked` task is ready
   only if its `ask` was answered (see `owner-decisions`).
4. Choose tasks that run in parallel without touching the same spec, module paths or fixture. Two tasks on the same
   files: keep one, queue the other for the next iteration.
5. A task that spends credit: run the `spike` budget check now. If it is not covered, it is not in this iteration.

Done when you hold a list of tasks, each with a slug, its spec/ADR ids, its complexity class (complex area per
AGENTS.md or not) and its money (free, or covered paid run with cap).

## 2. Brief and launch

1. Per task: `git -C /Users/m1than/Developer/reader-ai-kl-run worktree add /Users/m1than/Developer/reader-ai-wt-<slug> -b V/<slug> V/wave3`.
2. Write one brief per task from [brief.md](brief.md). Narrow scope: one task id, the files it may touch, the done
   condition, what is already ruled out. Paste the constraints block unchanged.
3. Launch every task agent in one message (Agent tool, background). Then wait. No status messages while waiting, in
   chat or Telegram (`owner-report`).

## 3. Merge (per finished branch, as each agent returns)

Read the agent's report first. A report without its verdict, its checks or its numbers goes back to the agent
(SendMessage), not into V/wave3.

Merge checklist, in the V/wave3 checkout:
- [ ] The branch has commits only in its claimed paths plus `docs/progress.yaml` (`git diff --stat V/wave3...V/<slug>`).
- [ ] No secret, no token path content, no copyrighted text, no file from `~/reader-live` in the diff.
- [ ] Review recorded: complex area → `deep-reviewer` `VERDICT: approve` (round and commit); otherwise one round,
      each blocking finding listed with its fix. Missing → run `deep-reviewer` yourself before merging.
- [ ] Spec status at most `approved`; ADR status lines untouched (H3); no `waived` DoD cell added (H4).
- [ ] `git merge --no-ff V/<slug> -m "merge V/<slug> into V/wave3"`.
- [ ] `docs/progress.yaml` conflict: keep both sides' entries; for the same task id keep the newer status
      (`done` > `in_progress` > `blocked` > `todo`) and the union of its fields; never drop a `done`, a ledger row
      or an `owner_decision`. Resolve with the Edit tool, then `node tools/trace/check.mjs` (T9 must pass).
- [ ] Code conflict you cannot resolve from both sides' intent: abort the merge, send it back to the agent.
- [ ] `git worktree remove /Users/m1than/Developer/reader-ai-wt-<slug>` after the merge commit exists.

## 4. Verify once

After the last merge: `bash tools/ci-local.sh` in the V/wave3 checkout, once (run it in the background; it builds
Storybook and runs pytest with Docker). FAIL: fix on V/wave3 with a commit naming the cause and re-run. The same step
failing after two different fixes goes to `investigator` (AGENTS.md).

Then the live checks the agent may run (allow rules in `.claude/settings.json` and `budget.live_runs_by_agent`), for
the stages the merges touched, against `reader up` from the V/wave3 checkout. A paid live run only after the `spike`
budget check. Record each result (PASS/FAIL, counts, run id, results path) in the task's `measured` or `result` field.

## 5. Record and publish

1. Every paid run: a `budget.ledger` row (`task`, `usd`, `date`, `funding`, `what` with the source file), `spent_usd`
   raised by the same amount, and a `# (+ <task> <usd>, <date>)` comment line under it.
2. Commit `docs/progress.yaml` on V/wave3, push as m1than (`owner-report`, "Pushes").
3. Update PR #51's body: rewrite its wave summary with the merged tasks, their review verdicts (each blocking finding
   with its fix), CI and live results, spend. Write the body with the Write tool into the scratchpad, then
   `gh pr edit 51 --repo m1than/reader-ai --body-file <path>` under the m1than account.

## 6. Stop

Send the final report (`owner-report`): one chat message and one Telegram message. Then stop. Do not start the next
iteration in the same turn; it is the report's last section.
