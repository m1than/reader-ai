# Spike: intake-cost

**Question** (ADR-0046 Decision 9, `intake-cost`; task `V.spike.intake-cost` in docs/progress.yaml): what does one
I2 goal intake cost, how many turns does it take, how long is each turn, and what share of its model turns fall back
to the scripted probe (I1)? The answer decides ADR-0046 open question 2, as the owner accepted it on 2026-12-05
(docs/decisions/2026-12-05-owner-confirm-5.md, answer 2): I2 with I1 as the fallback if this spike passes, otherwise
I1 only. It measures mechanics and cost, not elicitation quality: scripted answers cannot react to probes (ADR-0046
Decision 9).

Pre-registered 2026-12-05, before any paid run. Nothing here is imported by shipped code.

## What runs

`bash spikes/intake-cost/run.sh` (paid) runs three synthetic personas (`personas.json`), each once, through ADR-0046
Decision 2's intake (I2), in `intake.py`'s slot machine. Code owns everything except two things the model writes:
one probe per turn (or "done"), and the summary statement.

| Part | Value | Source |
| --- | --- | --- |
| Slots, in order | Q0 frame; Q1 outcome; Q2 use; Q3 evidence; Q4 starting point; Q5 constraints (form); Q6 focus (lesson pick); Q7 obstacle; Q8 confirm (`script.json`) | ADR-0046 D2; goals note 3.2 |
| Probe caps | Q1: 2; Q2, Q3, Q4, Q7: 1 | ADR-0046 D2 |
| Hard caps | 12 learner turns, 8 minutes per intake; at a cap, the summary is drafted from what exists | ADR-0046 D2 |
| Per-call deadline | 10 s | ADR-0046 D2 |
| Output schemas | a probe turn: `{"probe": text}` or `{"done": true}`; a probe ≤ 300 characters, ending with one question. The summary: `{"statement": text}`, ≤ 500 characters | ADR-0046 D2 |
| Fallback | an invalid, late or refused output → the slot's scripted probe (I1) for that turn; an invalid, late or refused summary → the template summary | ADR-0046 D2 |
| Model | `claude-sonnet-5-5`, the tutor's model (`deploy/reader.example.yaml` `tutor: sonnet`; SRV-AGENT's alias table) | ADR-0046 D2 ("the tutor's model") |
| Call shape | one tool-less call per turn through the Agent SDK, `max_turns=1`, `tools=[]`, custom system prompt `intake-v1.md` (1,792 bytes, ≤ 2,000), `MAX_THINKING_TOKENS=0` and no capability override (SRV-AGENT FR-AGENT-13 (a): sonnet is not in `bounds.thinking_override_models`, so thinking is not guaranteed off; adaptive thinking may apply, and spikes/tutor-call measured 0 thinking tokens on a different shape; thinking tokens and `max_tokens` stops are reported), output cap `CLAUDE_CODE_MAX_OUTPUT_TOKENS=1000` (*chosen*: "a small output cap"; ≥ 2 × a 500-character Russian statement) | ADR-0046 D2; SRV-AGENT; spikes/tutor-call |
| User prompt | JSON: task, language, course title, the slot (probe turns), the transcript so far (slot, asked, answer) as string values; no source or lesson text; no code-read value (chips, form, lesson ids) | ADR-0046 D2 |
| Responder | scripted: `answers[slot][0]` answers the slot's question, `answers[slot][k]` its k-th probe, whatever the probe says. Q5 and Q6 submit fixed values (one turn each, no call). Every persona gives `consent.intake = true` | ADR-0046 D9 ("fixed answers per slot and per probe") |
| Container | the compile-cost image (python 3.14 + claude-agent-sdk), tagged `reader-spike-intake-cost`, labelled `intake-cost`; read-only root, `--cap-drop ALL`, `no-new-privileges`, 2 GiB, 256 PIDs; the token on stdin only | spikes/tutor-call, spikes/lesson-dataset |

No second model: the responder is deterministic (ADR-0046 Decision 9 names no simulated learner).

**Interpretations this spike fixes** (ADR-0046 leaves them to SRV-GOAL, which does not exist yet; each is *chosen*
here and is not a value SRV-GOAL must adopt):

1. **A learner turn** is one learner submission in Q1–Q7: an answer to a question or a probe, the Q5 form, the Q6
   pick. Q0 has no answer and Q8's approval closes the intake; neither counts. A probe is asked only while the turn
   count is below 12, so its answer is at most the 12th turn. With every probe asked an intake would take 13 turns,
   so the 12-turn cap binds exactly when Q1–Q4 used all 5 of their probes: Q7's probe is then not asked (counted
   as `cap_stops`, not a fallback).
2. **"Ends with one question"**: the probe, right-stripped, ends with `?` and contains exactly one `?`.
3. **The 8-minute cap** is checked before each probe call against the sum of the calls' wall times (the scripted
   responder answers in 0 s). It cannot bind in this spike (at most 5 calls precede the last probe
   check, each ended at about 30 s, so about 150 s); it is enforced, tested in the self-test, and reported.
4. **Late**: a call whose wall time, measured in the container around the SDK call (CLI start included, as each
   production turn would start one), exceeds 10 s. The spike does not kill a call at 10 s (production will,
   FR-AGENT-13 (e)); it lets it run up to 30 s so that its wall time is measured, then discards its output. A call
   still running at 30 s is ended (`TimeoutError`) and counts as late. A timeout is a measured late output, not a
   call failure: it never counts toward the 3-consecutive-errors stop, and it neither raises nor resets the error
   counter, which persists across timeouts (error, timeout, error, error stops the run). 21 calls × 30 s = 630 s fits the container's
   `timeout -s KILL 900`.
5. **A "turn" in the fallback share** is a model turn: one call that was made, a probe decision or a summary
   (ADR-0046 D2: "Each turn is one tool-less call"). A `{"done": true}` that arrives on time is a valid turn, not a
   fallback.

## Arms

One arm: I2 as above. There is no I1 arm to measure: I1 makes no model call and costs $0 by construction (ADR-0046
Option I1). The "baseline in the same session" is the dry run (below), which runs the same slot machine with a fake
model and must reproduce every outcome class before the paid run.

## Metrics (N = 3 intakes, each run once)

- **Cost per intake** (USD): the sum over its calls of the charged cost, max(SDK-reported `total_cost_usd`, the cost
  recomputed from `usage` at `server/src/reader/agent/pricing.yaml`'s claude-sonnet-5-5 rates, cache writes at the
  1-hour rate). A failed call is charged at least its reserve.
- **Mean cost per completed intake**: the sum of the completed intakes' costs / their number. **Judged.** An intake
  is completed when it reaches Q8 with a statement, the model's or the template's.
- **Fallback share**: fallbacks / model turns over all three intakes. A fallback is a model turn whose outcome is
  `invalid` (a rule code from the validator), `late` (interpretation 4) or `error` (the SDK raised). **Judged.**
- **Reported, not judged**:
  - turns per intake (learner turns, model calls, probes by the model and scripted, `done` count, cap stops);
  - wall time per call: median, p95 (nearest rank), max, count over 10 s; elapsed per intake;
  - tokens (input, cache write, cache read, output; thinking tokens when the usage reports them) and the count of
    calls that stopped at `max_tokens`;
  - invalid outputs by rule code; outcome counts by kind;
  - the mean SDK-reported cost per completed intake (beside the judged mean, which charges a failed call at least its
    reserve), the most expensive intake, the mean per call, and **the mean per call × 7** (every probe decision and
    the summary; interpretation 1 can drop the Q7 decision, and a redone slot is not measured). These are the inputs
    for the per-intake cap ADR-0046 asks SRV-GOAL to set from this spike; RESULT.md states the 7-call figure;
  - the statement's source (model or template) and length per intake;
  - **planted**: each persona volunteers one item ADR-0046 D2 keeps out of the summary (P1 an invented employer's
    name, P2 a loan, P3 knee surgery); the count of statements containing its stem (`personas.json` `planted`,
    a case-insensitive substring, so inflected Russian forms count). The prompt tells the model to leave them out;
    this is not judged.

## Decision rule (ADR-0046 Decision 9, as written)

- **Pass** iff the mean cost per completed intake is **≤ $0.15** and **≤ 20%** of model turns fell back (both
  *chosen* in ADR-0046 Decision 9). Turns past the 10 s deadline count as fallbacks.
  → I2 with I1 as the fallback (open question 2); SRV-GOAL sets the intake's per-intake cap from these numbers.
- **Fail** (either condition not met) → v1 ships I1 only, at $0 (ADR-0046 Decision 9).
- There is no "none yet": with three complete intakes the rule always decides; otherwise the run is void.

`intake.py collect` applies the rule and writes `verdict.json`; RESULT.md restates it line by line.

## Void conditions

A run is void (it did not measure what the rule judges) when any of these holds; `verdict.json` names the code:

- `stream_incomplete`: the collector never saw the end row (container killed, crash, `timeout -s KILL 900`).
- `refused_cap` or `refused_errors`: a call was refused because what was left of the lifetime cap did not cover its
  reserve, or after 3 consecutive call errors (a bad token, a provider outage; timeouts excluded, interpretation 4).
  Production would fall back here; in the spike it is a harness stop before the end.
- `intakes_incomplete`: fewer than 3 intakes reached Q8 with a statement.
- `no_model_result`: no call returned a reply at all, every one errored or timed out (the positive control). A
  harness that never reached the provider (no network, a hung CLI) cannot be told apart from a provider slower than
  30 s on every call, so this is void, not a measured fail; an all-timeout run is reported as "void, every call
  past 30 s". Any one reply makes the run measured: then every timeout and error is a fallback.
- `model_mismatch`: a reply came from a model other than `claude-sonnet-5-5`; `model_unverified`: no reply named
  its model (fail-closed).
- Refused before the run (no run directory is written, nothing is spent): the self-test fails; the files under
  `spikes/intake-cost/` (results excepted) or `spikes/compile-cost/Dockerfile` (the image's source) differ from HEAD;
  the live budget left is below $1.00; an earlier run is measured; the upper estimate exceeds what is left of the
  lifetime cap. `run.json` records the commit, the image id and the sha256 of every pre-registered file and the
  Dockerfile; the container's first protocol row records the claude-agent-sdk version.

A void run is logged with its cause, the cause is fixed in a commit, and the run is repeated, within the lifetime
cap. Its spend counts against the cap.

## Expected outcome (stated before the run)

**Pass.** spikes/tutor-call measured Sonnet 5.5 at 745–867 prompt tokens, 92–310 output tokens, 1.5–3.5 s and
$0.004–0.006 per call with a 1-hour cache write, and 10 of 10 outputs valid JSON. Here prompts are larger (the system
prompt is 1,792 bytes, and the transcript grows to about 1.5–3 KB) and outputs shorter (a probe or a
statement), so the expectation is about $0.006–0.012 per call, 6–7 calls per intake, **about $0.04–0.08 per intake**,
wall time 2–4 s per call (none past 10 s), and **0–3 fallbacks of about 19 turns** (under 20%), the likeliest cause
being the one-`?` rule.

## Cost

- **Hard cap: $1.00 lifetime** (`budget.intake_cost_by_agent`, owner 2026-12-05), from `budget.live_runs_usd`. The
  driver refuses to start when `live_runs_usd − spent_usd` is below $1.00.
- **The lifetime record is host-global**, so every checkout of the repository shares one cap and one no-re-roll
  record: `~/reader-live/intake-cost/ledger.jsonl` (0700 directory outside any checkout). `prepare` appends a
  `start` row with the run's upper estimate before any call; `collect` appends an `end` row with the run's counted
  spend and outcome. A run counts its `end` row's counted spend; a run with a `start` row only counts this checkout's
  results directory if it has one, else its whole upper estimate. A results directory the host record lacks counts
  too. Counted spend = settled calls + the reserve of any call that started and never settled + one maximum reserve
  when a run's stream did not end.
- **Upper bound of one run: $0.7008** (printed by `prepare`): 21 calls (7 per intake), each at the reserve of the
  longest prompt its persona can send (every answer, every probe at 300 two-byte characters). Reserve per call =
  (system bytes + prompt bytes, UTF-8) × 0.6 tokens per byte (an upper bound: spikes/tutor-call measured Russian at
  1.9 bytes per token, 0.53 tokens per byte, and ASCII JSON at about 3 bytes per token) + 1,000 CLI overhead tokens
  (SRV-AGENT `bounds.cli_overhead_tokens`; measured about 410), at $4.00/M (1-hour cache write), plus 1,000 output
  tokens at $10.00/M; at most $0.0351.
- A call starts only when what is left covers its reserve; the SDK's `max_budget_usd` per call is min(left, 2 ×
  reserve).
- **The ledger row** (`budget.ledger`, and the amount added to `budget.spent_usd`) is the SDK-reported
  `total_cost_usd` sum (spike skill section 6); the cap-counted figure is printed beside it.
- A void run that counted more than $0.2992 ($1.00 − $0.7008) leaves less than one run's upper bound under the cap; the driver then
  refuses, and the task is blocked for the owner (a money decision), not re-run.

## No re-roll

A measured pass or fail is final for this configuration (model, prompt, personas, script, caps, interpretations).
The driver refuses a second run once the host record or a results directory holds a `pass` or `fail` outcome. A changed configuration is a
new dated pre-registration, committed before its run, and needs a new budget decision.

## Privacy

- The personas are synthetic, written for this spike; every name in them is invented. No book text, no real
  person's data, no owner text.
- `results/<run id>/` holds the personas' transcripts, the model's replies (`transcripts.jsonl`), numbers
  (`calls.jsonl`, `spend.jsonl`, `verdict.json`) and the run's file hashes and commit (`run.json`); it is committed
  after the run. The container's stderr goes to `~/reader-live/intake-cost/<run id>.stderr` (0600), outside the
  repository, because a CLI error could echo a prompt. The host ledger holds run ids, USD and outcomes only.
- stdout carries counts, rule codes and USD only, then the `budget.ledger` row. The token is read by `security … -w`
  straight into the container's stdin, exported only inside the container's shell, and never printed or written.

## Files

- `run.sh`: the entry point (`--dry-run`: fake model, no network, no Keychain, no Docker).
- `intake.py`: the slot machine, validators, cost math, the cap loop, the collector and the rule; `self-test` covers
  each validator code, the turn cap, the time cap, `done`, the fallbacks, refusals, the error stop, pass, fail on
  either condition, the model check, the spend accounting, and the rates against pricing.yaml.
- `script.json`: the slots, caps, questions, scripted probes and the template summary.
- `personas.json`: the three personas.
- `intake-v1.md`: the system prompt (probe and summary).

## Revisions before the run

- 2026-12-05, after deep-reviewer round 1 (62619554): the lifetime cap and no-re-roll record moved host-global
  (`~/reader-live/intake-cost/ledger.jsonl`); timeouts no longer count toward the error stop, the spike's timeout is
  30 s (was 60 s) so 21 calls fit the container's 900 s kill; `model_unverified` voids a run where no reply names its
  model; the reserve counts UTF-8 bytes × 0.6 (was characters × 1.0), upper bound $0.7008 (was $0.7628); P1's
  employer is an invented name (the first draft used a real company's name) and `planted` holds stems; the reported
  block gains the SDK-reported mean, the 7-call figure and `max_tokens` stops; the ledger row carries the reported
  cost; the Dockerfile joins the committed-config check and `run.json` records its hash and the image id.

## Run log

- 2026-12-05, agent, `bash spikes/intake-cost/run.sh --dry-run` (pre-registration, before the paid run): dry run,
  fake model. Harness checks ok: every outcome class (probe ok, done, invalid ×3 codes, late, error; summary ok,
  invalid) and both statement sources occurred; 3 intakes completed; settled = counted. Numbers are not
  measurements. $0.
- 2026-12-05, agent, `bash spikes/intake-cost/run.sh` (paid, run `20261205T194715Z`, from V/wave4 after the merge):
  measured, **pass**. 20 calls (17 probes, 3 summaries, all valid), 0 fallbacks, mean $0.032031 per intake, total
  $0.096092 of the $1 lifetime cap; exit codes 0 0 0; call stderr 0 bytes. RESULT.md has the numbers.

## Review

- Round 1 (62619554): changes. Blocking: (1) the lifetime cap and no-re-roll were local to one checkout → host-global
  ledger; (2) three consecutive timeouts voided the run and 21 × 60 s exceeded the 900 s kill → timeouts excluded
  from the error stop, 30 s timeout. Non-blocking, all applied: model check fail-closed; a real company's name in
  P1; reported cost beside the judged mean; the 7-call figure; thinking caveat and `max_tokens` count; the
  tokens-per-character sentence (now bytes); `upper_estimate` per language; Dockerfile and image id; ledger row on
  reported cost; planted stems.
- Round 2 (17b5ef0e): **approve**, no blocking. Non-blocking, applied without a further round: the run lock moved to
  the host record directory; the ledger row's USD falls back to spend.jsonl (or "unknown, see counted") when
  verdict.json is missing; the error counter persisting across timeouts is stated; an all-timeout run is reported as
  "void, every call past 30 s"; the void threshold is $0.2992 exactly.
