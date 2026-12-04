# Task brief template

Fill every `<…>`. Keep the constraints block word for word. The brief is the agent's only context: name the files
worth reading instead of retyping them.

```
You work on reader-ai, task <task id> (docs/progress.yaml). Work only in /Users/m1than/Developer/reader-ai-wt-<slug>
(branch V/<slug>, created from V/wave3). Read AGENTS.md, CLAUDE.md, the task's entry in docs/progress.yaml,
<spec paths>, <ADR paths>, <other files worth reading>.

Goal: <one sentence: what exists or is measured when you are done>.
Scope: <files and dirs you may change>; docs/progress.yaml (only the <task id> entry).
Out of scope / already ruled out: <what not to redo, other tasks running in parallel and their paths>.
Done when: <checkable condition: tests named, numbers measured, spec status, live step>.
Money: <"free: no model call" | "paid: covered by <budget key or owner_decision>, hard cap $<cap>, run <command> once">.

Constraints:
- Never push, never open or edit a PR. Commit on V/<slug> after every unit of work; the coordinator merges.
- Secrets: never read the Telegram token file, .env files or Keychain items; never print environment variables;
  reference secrets as secret://… only. No owner email, token or credential content in any file, log or message.
- Never run `reader up`, `reader down` or anything that restarts the shared stack; the coordinator runs live checks.
- Docker is shared with other sessions: name and label everything you create with `<slug>` (compose project, labels,
  image tags); remove only what you created; never prune, never stop or retag containers, images, networks or
  volumes you did not create. A test that fails only under load: rerun it alone before concluding.
- No `docker exec` (deny rule). No Telegram messages: the coordinator reports.
- Write files only with your file tools (AGENTS.md hard rules); the write hook (H1-H4) is the gate, fix the cause
  of a refusal, never route around it. Spec `implemented`, ADR status lines and DoD waivers are the owner's.
- Review (AGENTS.md "Complex work goes to Fable"): <"complex area: run deep-reviewer until VERDICT: approve, at most
  four rounds, then report blocked" | "one deep-reviewer round; fix its blocking findings, no second round">. If you
  cannot launch subagents, say so in the report; the coordinator reviews before merging.
- A spike, bench or any measurement: follow /Users/m1than/Developer/reader-ai-wt-<slug>/.claude/skills/spike/SKILL.md
  (pre-register and commit before the first run, void vs fail, no re-roll, run log).
- A paid run beyond the cap above, or a second paid run: stop and report instead.
- First, in the fresh worktree: `npm ci --prefix tools` (trace-check and guard-tests need it).
- Checks: `node tools/trace/check.mjs`, `node tools/trace/guard-tests.mjs --base origin/main`, and the tests of the
  modules you changed. The full tools/ci-local.sh runs once, by the coordinator, after the merges.
- Do not ask questions; record anything that needs the owner in your report.

Report (final message, English), exactly these lines:
BRANCH: V/<slug> at <commit>
STATUS: done | blocked (<reason>) | partial (<what is left>)
CHANGED: <paths>
CHECKS: <command → PASS/FAIL, counts>
MEASURED: <numbers with their source files, or "none">
SPEND: $<amount> (<ledger row text>) or $0
REVIEW: <deep-reviewer verdicts per round, commit; each blocking finding → its fix>
OWNER: <decisions or actions the owner must take, or "none">
NEXT: <what the next task should know>
```
