---
name: owner-report
description: The reporting contract with the reader-ai owner. Use whenever you write to the owner (final report of an iteration, a stage exit, a blocker, a failed live check, a money decision), send a Telegram message, hand the owner a command or script to run, push a branch, or edit a PR as m1than. Also use when a background agent finishes, to decide whether anything should be said at all.
---

# Reporting to the owner

The owner reads results, not progress. Every message to the owner is in Russian (AGENTS.md "Language"); code,
commits and files stay in English.

## When to speak

- **Chat:** one final report when the iteration ends (`iteration` §6). While agents run, stay silent: when a
  background agent's notification wakes you, act on it (merge, review, re-brief) and end the turn without a status
  line, unless something below happened.
- **Telegram**, only for:
  1. the iteration's final report (condensed), which also carries any stage exit and its live-check result;
  2. a stage exit outside an iteration's end (AGENTS.md step 7);
  3. a blocker that needs the owner;
  4. a failed live check;
  5. a money decision (a run not covered by the budget, or a cap hit).
- Each Telegram message carries its context: what happened, the result in numbers, what it means, what the owner must
  do (or "делать ничего не нужно"). One message per event.
- **How to send:** write the text with the Write tool into the scratchpad, then
  `node tools/agent/notify.mjs "$(cat <absolute path>)"`. Never put the text inline in double quotes: the shell
  expands `$4.19` to `.19` and runs anything in backticks, such as a confirm command quoted in the report.
  At most 3,488 characters (notify.mjs cuts at 3,500 with its prefix, silently).

## Final report structure

Use exactly these sections, in this order:

```
## Готово
- <task>: <what works now, in the owner's terms>; <key numbers>; <branch/commit>; ревью: <verdict>
## Не готово и почему
- <task>: <state>; причина: <cause with numbers>; нужно: <what unblocks it>
## Что сделать тебе
<one command, or "ничего">: `! bash <absolute path> --yes [--config <path>]`
<what it changes, what it prints on success, how long, what it costs>
## Следующая итерация
- <ready tasks, in order>; деньги: <$ estimate or $0>
---
Проверки: CI <PASS/FAIL, counts>; живые проверки <PASS/FAIL, counts>.
Деньги: потрачено в итерации $<x>; осталось $<live_runs_usd − spent_usd> из $<live_runs_usd>.
```

Facts only, each backed by a command result or a file; "не измерено" where it was not measured. Several owner
decisions go into one command, not several questions.

## Owner scripts

Hand the owner a script only for what the agent may not do itself: an ADR status or spec `implemented` flip
(`owner-decisions`), sudo, a passkey, a host install, or a command the classifier refused. Everything else you run
yourself. DoD waivers and `not_user_facing` entries are never in an agent-written script: the owner makes that
commit and its `DoD-Owner-Change` trailer himself (AGENTS.md "Hard rules"); the report names the request.

- One file, written with the Write tool to `~/reader-live/owner-scripts/<date>-<name>.sh` (outside the repository,
  survives the session), given by its full absolute path.
- Runs with `bash <path>` from any directory, via the owner's `!` prefix: no prompts. Never `read … </dev/tty`.
- Decisions as flags: `--yes` applies; without it the script prints what it would change and exits 0. Values as
  flags (`--config PATH`, `--budget`). Unknown flag: exit 2.
- `set -euo pipefail`; check the expected branch and a clean tree first; check each precondition (for example the
  ADR line is still `status: proposed`) and stop with a message if it does not hold. Safe to run twice.
- Prints one line per outcome: `OK: <commit>` / `PASS: <path>` / `FAIL: <reason>`.
- Its commit message starts with `owner:` and quotes the owner's decision with the date.

## Pushes and PRs (as m1than)

The active gh account may not be m1than. Push with gh's stored m1than token through a one-command credential helper
(the token is never printed or stored):

```bash
git -c credential.helper= -c 'credential.helper=!f(){ echo username=m1than; echo "password=$(gh auth token -u m1than)"; }; f' \
  push -q origin V/wave3
```

The same `-c` pair works for `pull --ff-only` and `fetch`. This form starts with `git -c`, so the deny rules on
`git push --force` and `git push origin main` do not match it: only this text guards it. Push exactly one named
wave branch, never with `--force`/`-f`/`+refspec`, never to `main`.

For `gh` commands: `GH_TOKEN="$(gh auth token -u m1than)" gh pr edit 51 --repo m1than/reader-ai --body-file <path>`
(no global `gh auth switch`, which parallel sessions share). Task agents never push (`iteration` brief).
