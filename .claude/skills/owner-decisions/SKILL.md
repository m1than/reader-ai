---
name: owner-decisions
description: Record what the reader-ai owner decided, and keep to what only the owner may decide. Use when the owner accepts, rejects or chooses something ("принимаю", "делаем", "да", an answer to a blocker's ask), raises a budget or allows a command, when an ADR status, a spec `implemented` flip or a DoD waiver is due, and before any action that may cross a gate in the never-do list below.
---

# Owner decisions

The owner decides; the agent records the decision where the next session will find it, and applies only what the
agent may apply. Gates and hard rules are defined in AGENTS.md ("What blocks a task", "Gates you never cross",
"Hard rules"); this skill is how to act on them.

## Record a decision

Record it in the same commit as the work it changes, on the branch you are on (V/wave3 during a wave).

| Decision | Where in `docs/progress.yaml` |
| --- | --- |
| About one task (an answer to its `ask`, a choice between options, "dig further") | the task's `owner_decision: "<date>, <channel>: \"<owner's words, verbatim>\" (<what it decides>)"`; several numbered in `owner_decisions` |
| A stage exit or a cross-task rule outcome | `owner_review.closed`: `{ task, kind: decision, date, outcome, what }` |
| Money | the `budget` key: `{ usd, date, by: owner, why: "<verbatim quote>" }`; the old value named in the commit |
| Permission to run a command | a `budget.<name>_by_agent` line with the quote, date and cap; the allow rule in `.claude/settings.json` is the owner's edit |

- Channel: `in the session`, `Telegram`, or `owner-confirm (<commit>)` once a confirm script ran.
- Quote the owner's words in the original language; add the interpretation in English after them.
- A blocked task whose `ask` was answered: `status: todo` (or `done`), drop `reason`/`ask`, keep the decision.
- An ambiguous answer: record the quote, take the reversible reading, and list it in the final report's
  "Не готово и почему" for confirmation. Do not stop to ask (AGENTS.md "The loop" step 8).
- A decision that contradicts an accepted ADR: record it, then draft a new ADR with `status: proposed`
  (`deep-reviewer` approves the draft first).

## Owner gates: prepare, never apply

ADR `accepted`/`rejected`/`superseded`, spec `implemented`, and DoD `waived` cells are the owner's; the H3 and H4
write hooks refuse them, and a shell edit around the hook is a violation, not a workaround.

When the owner has decided one of these:
1. Record the decision as above, with "(H3: the status line changes when the owner runs <script>)".
2. Write a confirm script (`owner-report`, "Owner scripts"): checks each file still has the old status, changes
   exactly those lines, commits with `owner: <decision> (<date>)`, pushes V/wave3 as m1than.
3. Put its one command in the final report's "Что сделать тебе". Never run it yourself.
4. After the owner ran it: cite its commit in `owner_decision` (`owner-confirm (<hash>)`).

## Never do

Each line names its source; the source wins if they differ.

- Change an ADR status, set a spec `implemented`, add or change a DoD waiver (AGENTS.md gates; hooks H3, H4).
- Change `main` other than through a merged PR; force-push; push to `main` (AGENTS.md; deny rules).
- Read the Telegram token file, `.env` files, `~/.config/reader-ai/**` or Keychain items; print environment
  variables; put a secret, the owner's email or a token's content in a file, log, trace, prompt or message
  (AGENTS.md "Secrets"; deny rules). Secrets appear only as `secret://…`.
- Commit copyrighted material, its text, or its local path; reference it by sha256 (AGENTS.md; owner memory).
- Write files through shell redirection or `sed -i`; route around a hook or a deny rule (AGENTS.md; CLAUDE.md).
- Run `docker exec` directly; the allowed live scripts do it internally (deny rules; `budget.live_runs_by_agent`).
- Edit `.claude/settings.json` or the hooks to widen what the agent may do, unless the owner asked for that exact
  change in his own words.
- Publish a package, create a release, push in `m1than/ui-builder-lib-with-agents`, or delete data outside `data/`
  (AGENTS.md "What blocks a task"; that repository's own AGENTS.md).
- Spend credit beyond the budget or without a recorded permission (`spike` §4).
- Open a PR per task or module; work integrates into the wave branch and its one PR (owner memory, single final PR).
- Hand the owner a command the agent may run itself, or a script that prompts on a terminal (owner memory;
  `owner-report`).
- Send interim status messages in chat or Telegram (owner memory; `owner-report`).
- Stop mid-iteration to ask; batch decisions into the final report (AGENTS.md "The loop"; owner memory).
