# Spike: prerequisites-cost + principle-pair-cost (joint)

**Question.** With ADR-0041's keyed items and `prerequisites` stage and ADR-0044's `skills_plan` and A1 slots in the
compile, does one L02 lesson still fit the $8 per-lesson cap and the 32,000-token notebook-stage output cap?

- **V.spike.prerequisites-cost**, from ADR-0041 Consequences: two L02 runs of the new drafter prompt plus
  `prerequisites`. It must pass before the SRV-PIPELINE revision is approved (ADR-0041 Rework row 4).
- **V.spike.principle-pair-cost**, from ADR-0044 Decision 8: two L02 compiles with `skills_plan`, keyed items,
  `prerequisites` and A1 slots. It must pass before A1 is enabled (ADR-0044 Decision 7, Gates).
- The owner's answers (confirm round 3, `docs/decisions/2026-12-04-owner-confirm-3.md`):
  - item 7: the two spikes run jointly, as two L02 runs with both drafter changes;
  - item 8: until patch-based revise lands, A1 is capped at **4 concepts per lesson**, and the output cap stays
    32,000.

**A second pre-registration, "Re-measure 2026-12-06", is at the end of this file.** It measures prerequisites-cost
alone, without A1, with the draft's output headroom raised. It replaces nothing above for the 2026-12-05 runs.

Pre-registered 2026-12-05, before any measured run. Revised the same day after deep-reviewer rounds 1 and 2, still
before any run (see "Revisions"). Paid. The dry run (`--dry-run`) uses a fake model and spends $0.

## Configuration (one arm, two runs)

Both runs use the same configuration. Everything here is fixed by the commit that `run.sh` records in each
`summary.json`. `summary.json` also records the sha256 of the three inputs read from outside this directory:
`spec/fixtures/SRV-SKILLS/skills.yaml`, `spec/fixtures/SRV-AGENT/pricing.yaml` and
`spikes/compile-cost/lesson-L02.json`. `run.sh` refuses uncommitted changes to them.

### Material

- Lesson L02 "Децентрализация", PDF pages 60–84: the 25 Docling pages of `spikes/compile-cost`, read from
  `data/spikes/compile-cost/source/` (gitignored, never committed).
- The pages are rendered as source blocks `s1..s202` (66,385 characters). The rendering must hash to the
  pre-registered sha256 `5a1972c8427750de9af371eba3dd45fa67a431077cc91f34323cdc8a99f3c0b4` (`driver.py`).
  `run.sh` refuses to start on any other rendering, before any spend.

### Stages

The stage order follows SRV-PIPELINE FR-PIPELINE-5 as ADR-0039 revised it (`pipeline.py`):

1. `skills_plan` (code, $0).
2. `draft`.
3. The checks, cheapest first: `rules` (code), `fact_check`, `adversarial_review`.
4. The first check that fails loops back to `revise`, then the checks run again from `rules`. At most 3 loops
   (`stages.yaml` `max_loops`). Each loop starts only under the loop rule below.
5. **Measurement only.** If the run never got a valid `fact_check` or `adversarial_review` output, that stage runs once
   on the last valid notebook. This happens, for example, when every pass failed earlier, or after a truncated
   revise. Its verdict changes nothing.
   - A stage that already reached its output cap without a valid output is not re-run: it would repeat the cut, so it
     stays unmeasured.
6. `prerequisites`: once, on the last valid model-written notebook. Its `teaches` is filtered to strings.
7. `findings` (code: arms).

Steps 5 and 6 also run after a truncated call, so the formula is still measured. They are skipped after a void, after
`stage_failed`, and when the draft itself produced no valid notebook. `stage_failed` (3 invalid outputs) in step 5 or
6 stops the run as `stage_failed`, like anywhere else.

| Stage | Model | `max_output_tokens` | Source of the setting |
| --- | --- | --- | --- |
| draft, revise | claude-opus-5-5 | 32,000 | stages.yaml (draft task class) |
| fact_check | claude-sonnet-5-5 | 16,000 | stages.yaml |
| adversarial_review | claude-opus-5-5 | 16,000 | stages.yaml |
| prerequisites | claude-opus-5-5 | 16,000 | *chosen*: the draft task class, the dearer model, so a Sonnet choice later costs no more; the report cap |

**Calls.** Each call is made as the shipped provider makes it (SRV-AGENT FR-AGENT-6, -13):
- the Agent SDK `claude-agent-sdk==0.2.187` (CLI 2.1.330), the server's pin;
- `tools=[]`, `max_turns=1`, `setting_sources=[]`;
- the system prompt from a file: the rendered source, then the shipped preamble, then the stage instructions, so
  every stage shares the source prefix;
- `CLAUDE_CODE_MAX_OUTPUT_TOKENS` set to the stage's cap;
- thinking at its default, as for pipeline stages, which do not set `thinking_off`;
- up to 3 attempts per stage (`bounds.stage_max_attempts`), retried only after `output_invalid`, which includes any
  validator exception on the model's output;
- a **provider error voids the run at once**, without a retry. A provider error is an error result other than
  `error_max_budget_usd`, a call with no result or no reported cost, or a call past the 1,200 s per-call timeout
  (*chosen*: 6 × the slowest measured stage, 190 s). ADR-0044 Decision 8: "a run stopped for a reason outside the
  compile (a transient provider failure) is void". The CLI already retries 429, 529 and 5xx itself, so an error that
  reaches the harness is not a blip. A call with no reported cost is booked at its bound for the caps only; it never
  enters a formula term, because the run is void.

**Prompts** (`prompts.py`). Each is the shipped v1 prompt at 83bb8095, copied into the spike, plus:
- **Keys and concepts** (ADR-0041 Decision 1, in SRV-LESSON FR-LESSON-33's shapes):
  - a top-level `teaches` (1–10 `con:` ids);
  - a graded `diagnostic` pretest;
  - exactly one `check` cell (1–20 items, each taught concept with ≥ 2 machine-graded items);
  - recall `concepts`.
- **A1 slots** (ADR-0044 Decisions 3, 5, 7). The plan is made by code and is the same for every lesson: A1 for
  **the first min(4, n) concepts of `teaches`**, and for no other concept. Per planned concept the drafter writes:
  - a `principle_pair` cell: 2 constructed cases of at most 120 words each, `prompt`, a self-graded `compare` and
    `principle_item`;
  - two `choice` check items with `skill: A1`: `facet: principle` carrying the cited `principle`, and
    `facet: far_case` with a `far_label`.

  These two items are the concept's 2 required items. Case length, case count and the option ratio come from
  `spec/fixtures/SRV-SKILLS/skills.yaml`. The plan carries no arm and no salt.
- **Review rubric**: the five questions of ADR-0044 Decision 5.
- **Fact check**: the principle claim gets its own verdict key: (check cell id, item id).
- **Revise** receives only the report of the check that failed (FR-PIPELINE-3 as revised).
- **`prerequisites`** (ADR-0041 Decision 4) gets the final notebook and `teaches`, and returns
  `edges [{from, to, source | null, reason}]`, at most 5 per concept (*chosen*: this bounds the output).

### Code steps (`rules.py`)

**`rules`** runs on M′, the model output with model-written `arms`, `provenance`, `verified` and `credibility`
dropped:
- the shipped rules that apply without labs: `explain_without_claims`, `claim_uncited`, `cell_uncited`,
  `citation_stripped`;
- `claim_invalid` (spike only: a claim needs a unique slug id, because it keys the fact report);
- `lab_present` (spike only: there is no kernel here, and L02 has no labs);
- ADR-0041's rules: `teaches_invalid`, `pretest_ungraded`, `pretest_concept_untaught`, `check_cell_count`,
  `check_items_count`, `item_invalid`, `answer_invalid`, `check_concept_untaught` (*chosen*: check items name taught
  concepts), `concept_items_missing`, `recall_concepts_invalid`;
- SRV-SKILLS FR-SKILLS-5's A1 rules, on the plan recomputed from the drafted `teaches`: `skill_incomplete`,
  `skill_unplanned`, `facet_unplanned`, `case_too_long`, `principle_uncited`, `facet_items_missing`,
  `options_unbalanced`.

An unforeseen value in the model's output gives the rule failure `rule_check_error`, never a crash. That failure is
counted as an A1 rule failure on the final M′.

**Reports.** A fact report must have exactly one verdict per key, with credibility 1–6; otherwise it is
`output_invalid`. Code forces `unsupported` on a `supported` verdict that cites no known span. A review report must
carry a boolean `blocking`.

**Checks.** `fact_check` fails if any verdict is unsupported or contradicted. The review fails if any finding is
blocking.

**`prerequisites`.** Code drops invalid edges, self-edges, duplicate edges, edges over the per-concept cap, and any
edge that would close a cycle. It reports how many it dropped and why.

**`findings`.** F = `strip_arms(M′)`:
- every taught concept gets an arm stamp, `arm` = SHA-256 of (`policy.arm.salt` + ":" + concept), with
  `prior_arms` empty;
- control-arm `principle_pair` cells are removed.

`append_findings` (open cells) is not run here, because it costs nothing.

### Deviations from the shipped pipeline

None of these changes a model call's inputs in kind:
- **Source blocks.** The source is split into blocks at blank lines, not read as SRV-INGEST spans from the database.
- **A per-run first line.** Every system prompt starts with "Compile run <run-id>.", so run 2 cannot read run 1's
  1-hour cache. A real first compile of a lesson is cold: compile-cost measured a warm draft at $0.296 against a cold
  one at $0.605. Within a run, stages still share the source prefix, as shipped.
- **No `lab_verification`.**
- **Credibility stamps.** The review gets the notebook without the credibility stamps (FR-PIPELINE-5 revised gives
  it the stamped revision). The stamps are short, code-written integers.
- **No step reuse** across runs.
- **No G2 and no `append_findings`.**
- **Measurement-only checks** (stage 5 above).
- **The fact report revise sees.** Revise gets the model's own fact report. The shipped pipeline gives it the report
  with code's forced `unsupported` verdicts. When the only failure is a forced verdict, the reviser sees no failing
  verdict and that loop may not converge. This changes the loop count, not the cost of a loop.
- **A refused revise retry.** When a revise retry is refused after an `output_invalid` first attempt, `loops` reads
  one low, and that partial loop enters loop_r as its paid revise plus fallback checks. If this happens, RESULT.md
  reports it.
- **Admission estimates.** The loop rule and the per-call guards use the spike's own reserve estimate (below), not
  SRV-AGENT's reservation table:
  - it counts 7,000 CLI-overhead tokens per call, where the shipped `cli_overhead_tokens` is 1,000 (about $0.05 more
    per Opus call);
  - the loop rule also holds back the `prerequisites` reserve.

## Metrics

Per run, from `results/<run-id>/summary.json`, `calls.jsonl` and `steps.jsonl`. N = 2 runs; each value is reported
per run.

- **Cost per stage call**: `total_cost_usd` as the SDK reports it, which ADR-0005 makes authoritative. A call that
  returned no cost (an exception, a timeout, a killed container) is booked at its bound (below) and flagged
  `cost_assumed`. The cost of a stage invocation is the sum of its attempts.
- **Usage per call**: `output_tokens`, the cache usage (`cache_read` included); `thinking_tokens` where the SDK
  reports them.
- **Per call**: `stop_reason`, `subtype`, and the assistant-message count. The count is recorded only: it is not
  evidence of a recovery (see "Stops").
- **The notebook**: `teaches` count (**reported**, as both tasks ask), A1 concepts, cells by kind, items.
- **A1 tokens per concept**, per notebook-stage call: A = text tokens × (characters of the A1 cells / characters of the
  whole notebook), both measured on the notebook's compact JSON, divided by the A1 concept count.
  - Text tokens = output tokens minus thinking tokens when the SDK reports thinking. Otherwise all output tokens are
    used, which overstates A.
- **Check-item tokens per taught concept**: I, measured the same way, divided by the taught concept count.
- **Known bias of the share basis.** Key-heavy JSON (items, answers) has more tokens per character than Russian prose,
  so I, and with it the 10-concept extrapolation, leans low. RESULT.md must state this beside every extrapolated
  value.
- **`prerequisites` edges**: kept, dropped by reason, and edges that cite a source block.
- **Loops**: count and stop code.

## Decision rules

Let, per measured run r. An invocation's cost is the sum of its attempts: an `output_invalid` retry is paid, as
shipped. A stage is *measured* in the run when at least one of its invocations produced a valid output.
- **draft_r**: the draft's cost; it needs a valid draft.
- **first_r** = draft_r + the first pass's own `fact_check` + its own `adversarial_review`. This is "the measured
  first pass (all stages of one pass)".
  - **Fallback.** For a check the first pass did not run (it stopped at `rules` or at the fact check), the run's
    largest invocation of that stage is used.
- **loop_r** = the largest observed loop. Loop k = its `revise` (a truncated revise included) + loop k's own
  `fact_check` + its own `adversarial_review`, with the same fallback for a check that loop did not run.
  - When no loop ran, loop_r = **$1.66**, ADR-0039's floor sum (ADR-0041 Consequences). This is the only floor used.
  - The composed maximum (the largest revise + the largest fact_check + the largest review) is **reported** beside
    it, not judged.
  - A measurement-only check (step 5) belongs to no pass; it serves only as the fallback.
- **P**: the larger of the valid `prerequisites` costs of the measured runs (ADR-0041: "the stage's floor is the
  larger measured cost").
- **F_r** = first_r + 3 × loop_r + P.

**When F_r is not measured.** F_r is not measured when the run has no valid draft, no valid fact_check, no valid
review, or no valid prerequisites output. Steps 5 and 6 make this rare. F_r is never filled with a floor.

Each rule below gives each run one of three outcomes:
- **fail**: one of its checks failed;
- **undecided**: no check failed, but one was not measured;
- **pass**: every check passed.

A task passes only when both runs pass. It fails when either run fails. Otherwise it is undecided, which ends the
task `blocked` with the reason.

**Stops that fail both rules.** `stage_failed` (3 invalid outputs in any one stage, `prerequisites` and
measurement-only checks included) and `cap` fail both.
- `cap` means a `prerequisites` attempt was refused by its guard. This includes a retry refused after an
  `output_invalid` first attempt.
- A compile that cannot finish within the cap fits no budget. This is the task's own rule: docs/progress.yaml
  V.spike.principle-pair-cost says "a run stopped by it has failed the formula". ADR-0044 Decision 8 makes the
  formula "the only dollar pass criterion".

**All other measured stops apply the formula.** That covers `passed`, `loop_limit`, `loop_cap`, `budget_refused` and
`truncated`, because ADR-0044 Decision 8 says the formula is "applied to the measured values however a run stopped".

**V.spike.prerequisites-cost**, per run (ADR-0041):
- the stop is not `stage_failed` or `cap`;
- F_r ≤ $8.00 (`budget.compile_cap_usd`).

It reports L02's `teaches` count.

**A truncated revise.** Its cost includes the CLI's recovery requests, up to `max_budget_usd`, and it enters loop_r
three times. So a truncated revise will usually fail the dollar rule too. RESULT.md reports loop_r with and without
that revise, as reported values.

On a fail: the joint configuration includes A1. A fail means "this configuration does not fit". The configuration
without A1 is then **not measured**; deciding it needs a new pre-registration (no re-roll).

**V.spike.principle-pair-cost**, per run (ADR-0044 Decision 8):
1. the stop is not `stage_failed` or `cap`, and F_r ≤ $8.00;
2. no notebook-stage call (`draft`, `revise`) stopped at `max_output_tokens`, meaning `output_tokens` ≥ 32,000 or
   `stop_reason` = `max_tokens`;
3. the **10-concept extrapolation** fits on every valid **revise** call (ADR-0044: "the measured revise output"):
   out − A − I + 4·a + 10·i ≤ 32,000, where:
   - out is the call's output tokens;
   - A and I are its A1-cell and check-item tokens (Metrics);
   - a = A / (A1 concepts) and i = I / (taught concepts).

   A call with no A1 cell or no taught concept is not measurable, so it fails. A run with no valid revise leaves this
   check **unmeasured** (undecided): the draft is reported, not judged, because compile-cost measured revise at
   1.47 × the draft.

   **Deviation from ADR-0044's literal text.** ADR-0044 writes "10 × the measured A1-and-item tokens per concept". It
   predates the owner's cap of 4 A1 concepts, so the judged form is 4·a + 10·i. The literal form, out − A − I +
   10·(a + i), is computed and **reported** beside it.
4. A1's rules pass on the final M′ (0 failures of the seven A1 rules or `rule_check_error`, with ≥ 1 planned
   concept), and F's arm invariant holds: no control concept keeps a `principle_pair` cell, and every taught concept
   has a stamp.

It reports L02's `teaches` count and A1 tokens per concept.

The constructed cases the owner flags at G2 are **not measured** here, because there is no G2. The final M′ and F
are kept for the owner in `data/spikes/prerequisites-cost/runs/<run-id>/` (`final-M.json`, `F.json`).

**Run 2 is not run when run 1 already fails both rules.** Both rules need both runs and P can only grow, so run 2
could not change either decision (`driver.py decide`). A run 1 that fails only principle-pair-cost (for example a
truncated revise) is followed by run 2.

## Stops, void and fail

| Stop | Meaning | Class |
| --- | --- | --- |
| `passed` | all checks pass | measured |
| `loop_limit` | the 4th check failure (3 loops done) | measured |
| `loop_cap` | the loop rule refused a loop: what is left of the $8 is below the reserves of revise + fact_check + review + prerequisites (FR-PIPELINE-23's shape) | measured |
| `budget_refused` | a check inside a pass was refused by its per-call guard | measured |
| `truncated` | a call reached its `max_output_tokens`: `output_tokens` ≥ the cap or `stop_reason` = `max_tokens`. The result's usage sums every recovery request (FR-AGENT-9), so a recovery stopped by the budget is caught by the same test | measured; principle-pair-cost fails if it is a notebook stage |
| `cap` | the `prerequisites` call was refused by its guard | measured; **fails both** |
| `stage_failed` | 3 invalid outputs in one stage, wherever it ran | measured; **fails both** |
| `void_provider` | a provider error, a timeout or a call with no result or cost, at the first occurrence | **void**, from outside the compile |
| `source_mismatch`, `refused` (the draft), `no_summary` (a killed or crashed container) | did not measure | **void**, a harness cause |

**Responses flagged `error_max_budget_usd`.** The assistant-message count is not evidence of a recovery: the CLI emits
one message per content block, such as thinking and then text.
- A flagged response under the output cap that parses and validates is accepted.
- A flagged response under the output cap that is invalid is `output_invalid` and is retried under the guard.

**Void runs.**
- A void run is logged and re-run once; its spend counts against the $16.
- `void_provider` is re-run at the same commit.
- A harness void stops `run.sh` until a commit fixes its cause: `driver.py decide` refuses a re-run at the void
  run's commit.
- A container that left no summary and spent $0 (for example no token reached it) is not counted as a void. It
  still stops `run.sh`, so it is investigated before the next run.
- A second void run blocks the task for the owner.
- **A void run can block a measured run.** A void run's spend can leave too little of the $16 for the remaining
  runs. For example, a $6 void plus a $5 measured run refuses the next run (11 + 8 > 16), and the task ends blocked
  with the money decision for the owner. That is the hard cap working.

**Fails.** A measured fail is final for this configuration.

## Money: the caps the driver enforces

**Before every run** `driver.py` refuses unless both hold:
- `budget.live_runs_usd − budget.spent_usd − this spike's recorded spend` ≥ min($16 − the spike's recorded spend,
  $8 × the runs still needed). This is conservative: spend already in the ledger is counted twice, which can only
  refuse.
- The spike's recorded spend + $8 ≤ $16.

The recorded spend is the sum of every completed call in `results/*/calls.jsonl`, void runs included, plus the bound
of any call whose intent row has no completed row (a call cut by a killed container).

**Per run, $8** (`budget.compile_cap_usd`). Two estimates are used:
- **R(stage)**: one response at the stage's output cap, with every input token at the 1-hour cache-write rate (the
  dearest input rate). Input tokens are estimated as prompt characters / 2.0 + 7,000. The measured ratio is
  2.51 characters a token on this source (compile-cost), so /2.0 is a margin; the 7,000 covers the CLI's own prompt.
- **R_rec**: R plus 3 re-sent capped outputs, the CLI's recovery bound (`bounds.cli_output_recovery_max`).

Prices are from `spec/fixtures/SRV-AGENT/pricing.yaml`.

**Before each call**, the guard computes limit = $8 − spent − the R of the stages still planned in this pass (the
`prerequisites` R is always held back).
- The call is refused when limit < R(stage).
- Otherwise it runs with `max_budget_usd` = max($0.01, min(limit − R_rec, R)).
- An intent row with the call's bound, min(limit, `max_budget_usd` + R_rec), is written before the call.

**Why each call stays within its limit.** The CLI 2.1.330 checks `max_budget_usd` on every message of the turn: read
in the bundled binary, `rt = "budget_exhausted"; break` in the engine's message loop, as deep-reviewer round 1
confirmed. So a call stops after the first request that crosses `max_budget_usd`, and the crossing request costs at
most R_rec. The call therefore costs at most its bound, which is at most the limit, and each run stays within $8.

- A call that returns no cost is booked at its bound, so the guards never undercount.
- **The budget flag is the normal case late in a run, not an edge case.** With $4.0–5.0 left, a loop-2 revise gets
  `max_budget_usd` of $0.01–0.71, against a revise cost near $0.8 (computed on the real source). Its single response
  then comes back `error_max_budget_usd`. It is still complete, because the CLI credits the cost at `message_delta`,
  after the content blocks, and checks the budget after that (deep-reviewer round 3, bundled binary). So it is
  accepted as above.
- With `max_budget_usd` ≤ R, a call cut at the cap stops once its cost crosses `max_budget_usd`. For an Opus notebook
  stage that is after at most one recovery request. For the 16,000-token stages, two or three requests may fit under
  R. The money bound holds either way: cost < `max_budget_usd` + R_rec ≤ limit.
- The CLI's budget check is read, not tested: no measured run has hit it (compile-cost's per-stage budgets were never
  reached). If the check did not hold, the bound would degrade to $8 plus one recovered call.

**In all, $16** for both runs, void runs included (ADR-0044 Decision 8; `budget.prereq_cost_by_agent`). The lifetime
check plus the per-run bound keep the total at or under $16.

## Expected outcome (stated before the run)

These are estimates from compile-cost's L02 numbers and ADR-0044 Decision 8's per-concept hypothesis. They are not
measurements.

**prerequisites-cost: pass, close to the cap.**

| Component | Estimate |
| --- | --- |
| first pass | about $1.5–1.8 |
| one loop | about $1.7–1.9 |
| `prerequisites` | about $0.3–0.6 |
| **F** | **about $7.0–8.0** |

**principle-pair-cost: uncertain, leaning fail on output headroom.**
- At about 7 taught concepts and 4 A1 concepts, notebook outputs are about 24,000–31,000 tokens. That is the measured
  17,591 (draft) and 25,825 (revise), plus about 5,100 tokens of items and 3,300 of A1.
- Thinking counts against the same cap.
- A revise near 30,000 makes the 10-concept extrapolation (+6 concepts' items, about 4,400) exceed 32,000.
- A run that passes its first pass with no revise leaves rule 3 undecided.

**Teaches count:** 5–8.

**Spend:**

| | Estimate |
| --- | --- |
| Per run | $4.5–6.5 |
| Two runs | $9–13 |
| Hard cap | $16 |

**Loops:** the loop rule is expected to refuse the third loop of a run. Its reserve sum is about $3.7 against about
$3 left (computed on the real source: $3.4–4.0 for notebooks of 50,000–90,000 characters). That stop is `loop_cap`,
and the formula still applies.

## No re-roll

A measured pass or fail is never re-run to get another answer. A changed configuration needs a new dated
pre-registration, committed before its run. That covers the prompt, the A1 cap, the output cap, the models, the
thresholds and the source rendering.

## How to run

- `bash spikes/prerequisites-cost/run.sh --dry-run`: fake model, synthetic source, $0, no network, no Keychain.
- `bash spikes/prerequisites-cost/run.sh`: paid.

The paid script needs:
- the committed pre-registration (`run.sh` refuses uncommitted changes in this directory outside `results/`, and in
  its three inputs);
- the source pages at the pre-registered sha256. They are in the main checkout's `data/` (gitignored). From another
  worktree, set `SOURCE_DIR=<main checkout>/data/spikes/compile-cost/source`;
- the Keychain item to exist (checked without reading its value);
- no running container labelled `prereq-cost`;
- Docker.

Run it from a single checkout and **commit `results/` after each run**. The $16 lifetime check reads `results/` of
the checkout it runs in. At the start of `next`, a run directory left without a summary (a killed `run.sh`) is closed
and its spend counted, in-flight calls at their bound.

It reads the Keychain item `reader-ai/claude-oauth-token` straight into the container, never printed (the
`spikes/compile-cost` pattern).

**Who runs it.** The owner, or the agent under `budget.prereq_cost_by_agent` (owner, 2026-12-05, confirm round 5:
this exact script, after deep-reviewer approval of this pre-registration, $16 lifetime).

**Docker objects.** The image is `reader-spike-prereq-cost:<commit>` and the containers are
`prereq-cost-<run-id>`, all labelled `prereq-cost`.

**After the runs**, commit `results/` (numbers only, no book text). Then write RESULT.md with the rules applied line
by line, add one `budget.ledger` row per run, and update both tasks in `docs/progress.yaml`.

## Dry run (2026-12-05)

`bash spikes/prerequisites-cost/run.sh --dry-run`:

```
{"dry_run": "PASS", "checks": 509, "fake_runs": 20, "fake_model_calls": 85, "rule_mutations": 30, "fuzz_rounds": 400, "network": false, "keychain": false, "spend_usd": 0}
```

It covers:
- **Every stop:** passed, three loops, loop_limit, loop_cap, budget_refused with an unmeasured review, cap, a refused
  draft, a truncated revise followed by measurement-only checks and prerequisites, void_provider, timeouts booked at
  their bound, stage_failed, the output_invalid retry, an accepted budget-flagged output, a budget-flagged invalid
  output retried, a budget-stopped recovery, source_mismatch.
- **Rules:** 30 single-rule mutations, each firing its rule.
- **Fuzzing:** 400 rounds that put wrongly typed values anywhere in a notebook or a report. They produce no exception
  other than `output_invalid`.
- **Validators and arms:** the fact-report and review validators; `prerequisites` edge drops; `strip_arms` and the arm
  invariant.
- **The per-run first line** and the intent rows.
- **The evaluator:** the formula, the $1.66 floor, the larger P, undecided without a revise, thinking unknown,
  truncation, stage_failed, cap, an unmeasured review, a formula above $8, the extrapolation on the share basis, A1
  rules, the arm invariant.
- **The driver:** budget, lifetime, provider and harness voids, the killed-container booking, `close`, `prep`, and the
  run-2 decision.

## Revisions (before any run)

**2026-12-05, after deep-reviewer round 1 (changes, 8 blocking):**
1. No floor stands in for an unmeasured fact_check or review. Missing checks run once as measurement-only calls; if
   still missing, the run is undecided.
2. A per-run first line keeps run 2 cold.
3. A call with no cost is booked at its bound. Intent rows let a killed container's in-flight call be counted.
4. A truncated call no longer ends the measurement: checks and prerequisites run on the last valid notebook.
   Truncation fails only principle-pair-cost; ADR-0041's question stays a dollar rule.
5. The validators are hardened against wrongly typed values and fuzzed, with a safety net in the harness. A harness
   void stops `run.sh` until a fixing commit.
6. A budget-flagged invalid single response is retried as `output_invalid`. `budget_stop` is gone.
7. Rule 3 is judged on revise calls only. No revise means undecided.
8. Part tokens use one basis: the share of the compact JSON.

Non-blocking changes in the same revision:
- `max_budget_usd` ≤ R;
- inputs hashed and checked;
- a per-call timeout;
- the loop count after a refused revise;
- void if any attempt was a provider error;
- the deviations listed;
- the extrapolation deviation named;
- the budget line cited;
- the driver subtracts the spike's recorded spend;
- dry-run coverage.

**2026-12-05, after deep-reviewer round 2 (changes, 4 blocking):**
1. A provider error voids the run at once, without a retry. So an assumed cost (a call with no reported cost, booked
   at its bound) never reaches a formula term, a refusal or a `cap` stop. Retries are for `output_invalid` only.
2. A budget-stopped recovery sets the row's `truncated` flag, and rule 2 also reads the outcome.
3. `stage_failed` in `prerequisites` or in a measurement-only check stops the run as `stage_failed` (fails both), as
   the text says.
4. first_r uses the first pass's own checks, and loop_r the largest observed loop, each with the per-stage maximum
   only as the fallback for a check that pass did not run. The composed maximum is reported.

Non-blocking changes in the same revision:
- `run.sh` refuses while a `prereq-cost` container is running;
- it checks that the Keychain item exists, without its value;
- it stops after a summary-less container;
- `next` closes summary-less run directories;
- a $0 summary-less container is not a void;
- `prerequisites` gets string-only `teaches`;
- a check cut at its output cap is not re-run as measurement only;
- the truncated-revise effect on loop_r is stated;
- the share-basis bias is named;
- "How to run" names `SOURCE_DIR` and commit-after-each-run;
- dry-run cases for each.

**2026-12-06, after deep-reviewer round 3 (changes, 1 blocking):**
1. Recovery is no longer inferred from the assistant-message count (one message per content block). A recovery is
   output ≥ the cap, because the result's usage is summed. A budget-flagged invalid response under the cap is
   `output_invalid` and retried. Dry-run cases: a flagged invalid response with 2 messages is retried; a
   budget-stopped recovery has summed output ≥ the cap.

Non-blocking changes in the same revision:
- the budget flag is documented as the normal late-run case;
- the "stopped by the cap" quote is cited to the task, not ADR-0044;
- `part_chars` guards a non-list `items`;
- `cap` through a refused retry is stated;
- a check cut at its cap is not held back in reserves;
- a pass's own check counts only when it produced a valid output, else the fallback;
- the stale comments are fixed;
- the void-blocks-a-run case is stated.

**2026-12-06, after deep-reviewer round 4 (approve, no blocking).** Its non-blocking notes were applied without a
further round. None changes a decision rule or a cap:
- text: the assistant-message count is recorded only; the recovery-request sentence is corrected for the
  16,000-token stages; two deviations are listed (revise sees the model's own fact report; the loop count after a
  refused revise retry);
- a guard: a result with a cost but no output-token count is a provider failure (void);
- ids in rule-failure rows are id-shaped or null, so no free model text reaches the committed `steps.jsonl`;
- a stale dry-run comment fixed.

## Review

deep-reviewer (Fable):
- round 1 on e1bf59e7: changes, 8 blocking;
- round 2 on 98e356ea: changes, 4 blocking;
- round 3 on e5876660: changes, 1 blocking;
- round 4 on 45fd7930: **VERDICT: approve**.

Each round's findings, with its fix, are listed under Revisions.

## Run log

- 2026-12-05T20:17:00Z, coordinator (agent, under `budget.prereq_cost_by_agent`), `bash spikes/prerequisites-cost/run.sh`
  (fd1c8fd6; the source symlinked to the main checkout's pages): run 20261205T201700Z, **measured, stop `truncated`**
  at the draft: 32,000 output tokens (12,935 thinking), `error_max_budget_usd` after a CLI recovery request, and one
  logged SDK ResultError. No valid notebook, so no checks or prerequisites ran. Cost $1.366091.
- 2026-12-05T20:22:54Z, same invocation: run 20261205T202254Z, **measured, stop `passed`**, 0 loops. Draft $0.759436
  (26,733 output tokens), fact_check $0.259528, review $0.446020, prerequisites $0.428904. `teaches` 10. Cost $1.893888.
- `driver.py next`: "done: two measured runs". `evaluate.py`: prerequisites-cost **undecided**, principle-pair-cost
  **fail**, spend $3.259979. Applied in RESULT.md.

---

# Re-measure 2026-12-06 (pre-registration 2)

**Task:** V.spike.prerequisites-cost only. The owner chose, in confirm round 6
(`docs/decisions/2026-12-06-owner-confirm-6.md`, item 1), option (c) then (b):
1. first fix the draft's output headroom: thinking off if the probe passes, "else a raised draft output cap or a
   constrained prose length, chosen by the agent with deep-reviewer approval";
2. then two L02 runs without A1, inside the $12.74 left of `prereq_cost_by_agent`, run by the agent. Run 2's F of $6.87
   is not accepted on its own.

Pre-registered 2026-12-06, before any run of this configuration. Paid. Tag: `remeasure-2026-12-06`
(`evaluate.PREREG`); every summary of this pre-registration carries it.

## Decision: the headroom lever

**Chosen: raise `max_output_tokens` of the notebook stages (draft and revise) from 32,000 to 64,000.** Everything
else is the 2026-12-05 configuration, minus A1.

### What the 2026-12-05 runs showed (RESULT.md)

| | Run 1 | Run 2 |
| --- | --- | --- |
| draft output tokens | ≥ 32,000, cut (12,935 thinking) | 26,733 (6,371 thinking) |
| text tokens | ≈ 31,000–31,700 (estimate: about 44,000–44,600 in all, minus thinking) | 20,362 |
| explain text | 53,822 characters, 109 claims | 30,787 characters, 81 claims |

Two facts drive the decision:
- The same prompt landed on both sides of the cap. The spread comes mostly from prose: 23,000 more characters of
  explain text, and about 6,500 more thinking tokens.
- A1's own cells were about 2,000 tokens of run 1. Removing A1 leaves an estimated ≈ 42,600 tokens (RESULT.md, "The
  effect of A1, by subtraction"), still above 32,000.

### The candidates, with evidence

**(1) Raise the notebook cap. Chosen.**
- *The model allows it.* Claude Opus 5.5's maximum output is 128K tokens on the synchronous Messages API
  (https://platform.claude.com/docs/en/models/overview, "Max output", read 2026-12-06).
- *The CLI allows it.* The bundled CLI 2.1.330 (claude-agent-sdk 0.2.187, the server's pin) has
  `max_output_tokens: {default: 128000, upper: 128000}` for `claude-opus-5-5` in its model table.
  CLAUDE_CODE_MAX_OUTPUT_TOKENS above `upper` is capped to it; at or below, it is used as is (function `bGn`).
- *Why 64,000 and not 128,000:*
  - The CLI's non-streaming fallback (used when a stream fails) sends at most `Ckr = 64000` output tokens:
    `Math.min(RR, Ckr)`. Its message says "The CLAUDE_CODE_MAX_OUTPUT_TOKENS environment variable cannot raise this
    limit". At 64,000 a call has the same cap whether the CLI streams or falls back. Above it, a fallback would cut the
    output at 64,000 and look like a truncation.
  - For the **draft**, 64,000 is about 1.44 × run 1's estimated ≈ 44,600 tokens, and 2.4 × run 2's 26,733. The
    margin is for the draft only (see the revise below).
  - The reserve grows with the cap. R(draft) is $1.615 at 64,000 against $0.981 at 32,000. At 128,000 it would be
    about $2.9, with R_rec about $6. That would starve the per-run guard and the loop rule.
- *Cost:* a call pays only for the tokens it writes, at $20/M. A 44,000-token draft costs about $1.10 in one request.
  Run 1's cut draft cost $1.366, because its CLI recovery request re-sent the first output.
- *Revise at 64,000 is a measurement setting, beyond the grant's wording.* The owner granted "a raised draft output
  cap". On the revise cap, the owner already chose "adopt patch-based revise first" (confirm round 3, item 8).
  - The full-rewrite revise is still what the pipeline ships. compile-cost measured its output at 1.41–1.47 × the
    draft's (25,825 / 17,591; 20,214 / 14,374).
  - At 32,000 a revise of any notebook over about 22,000 tokens would be cut on every loop, and loop_r could not be
    measured. So revise runs at 64,000 here **only so that a loop can be measured**.
  - At 1.41–1.47 ×, a run-1-size draft (≈ 44,600 tokens) revises to ≈ 62,900–65,600 tokens, at or over 64,000.
    Such a revise is cut, gets no recovery request (see "Money"), and enters loop_r as a truncated revise.
- *Shipped effect:* `stages.yaml` sets 32,000 for `draft` and `revise` (task `draft`). This spike can support at most a
  shipped **draft** cap of 64,000 (a NEXT item, only if the re-measure supports it). The shipped **revise** cap
  (64,000 or patch-based revise) goes to the owner with the result.

**(2) Lower thinking through effort. Rejected as the lever.**
- The SDK exposes `ClaudeAgentOptions.effort` (`low` … `max`), passed as `--effort`. The CLI also reads
  CLAUDE_CODE_EFFORT_LEVEL. Without them, the CLI sends `output_config.effort: medium`, Opus 5.5's default (probe 2's
  wire capture).
- Thinking on Opus 5.5 is "always on and can't be turned off, so effort is the primary control for how much the model
  reasons". Effort "affects **all tokens** in the response, including text responses and explanations, … thinking";
  and it "is a behavioral signal, not a strict token budget"
  (https://platform.claude.com/docs/en/build-with-claude/effort, read 2026-12-06).
- Why rejected:
  - Even with thinking at 0, run 1's text alone is an estimated ≈ 31,000–31,700 tokens. That is under 1,000 tokens from
    the cap, so effort alone cannot give the headroom.
  - Lowering effort also changes the lesson text. The docs say it trades "some capability reduction" for tokens. Its
    effect on the drafter's coverage and on fact-check pass rates is unmeasured.
  - The shipped provider has no effort field (SRV-AGENT FR-AGENT-6), so this would be a spec change measured on two
    runs.

**(3) Constrained prose. Rejected.** A per-cell length limit works against the drafter's instruction to "teach
everything the source teaches". Its effect on coverage is unmeasured, and the fact-check and review would judge a
different lesson. That is a content decision, not a headroom fix.

**(4) Draft on Sonnet 5.5 with thinking off. Rejected.**
- `deploy/reader.example.yaml` binds the draft to Opus, so this changes the model, not the headroom.
- Thinking-probe 3 passed on the wire, but its two answers wrote their working out as answer text where the control
  obeyed. The JSON output contract is unmeasured, and SRV-AGENT requires that contract to be measured before any caller
  sets `api_thinking_off` (FR-AGENT-13 a2).
- Opus 5.5 accepts no thinking-off value (probes 1–2).

## Configuration

Everything is as in the 2026-12-05 pre-registration ("Configuration", "Calls", "Code steps", "Stops, void and fail",
"Money"), except:

| Item | 2026-12-05 | This re-measure |
| --- | --- | --- |
| A1 | first min(4, n) taught concepts | **off**: no skills plan, 0 planned concepts |
| draft, revise `max_output_tokens` | 32,000 | **64,000** (`driver.NOTEBOOK_CAP`) |
| fact_check, review, prerequisites | 16,000 | unchanged |
| draft and revise prompts | ADR-0041 keys + A1 text + `principle_pair` kind | ADR-0041 keys only: the A1 block and the `principle_pair` kind line are dropped; the rest is byte-identical |
| review prompt | the five ADR-0044 Decision 5 questions | ADR-0041's keyed-item question only: "Does each keyed option of every pretest and check item follow from the source?" (`prompts.REVIEW_NO_A1`) |
| rules | all, A1 rules on the plan of 4 | all. A1 rules plan 0 concepts, so a `principle_pair` cell is `skill_unplanned` and a `facet` item is `facet_unplanned`, both rule failures that loop to revise |
| fact_check prompt | unchanged | unchanged (no principle claims are keyed without A1) |
| `findings` | arms, control pair cells removed | unchanged code. No pair cell can survive the rules, so nothing is removed |
| results | `results/<run-id>/`, untagged | `results/<run-id>/`, `"prereg": "remeasure-2026-12-06"` in summary.json; verdict in `results/verdict-remeasure-2026-12-06.json` |

`run.sh`, the Docker image, the source, its sha256, the attempts, the void rules and the per-call guards are
unchanged. The image is rebuilt at the run's commit.

**Per-call timeout: 2,400 s** (was 1,200 s). A 64,000-token call plus one recovery request is up to 128,000 output
tokens. At the measured ≈ 125 tokens/s (26,733 in 213 s; ≈ 44,000 in 350 s) that is about 1,020 s, so 2,400 s is a
2.3 × margin. At 1,200 s the margin would be 18 %, and a timeout would turn a measured "lever failed" into a void.

## Decision rule (as before)

Per measured run r, exactly as "Decision rules" above:
- **first_r** = the draft + the first pass's own fact_check + its own review, with the same fallback;
- **loop_r** = the largest observed loop, or ADR-0039's **$1.66** floor when no loop ran;
- **P** = the larger valid `prerequisites` cost of this re-measure's measured runs;
- **F_r** = first_r + 3 × loop_r + P.

**Per run:**
- **pass**: the stop is not `stage_failed` or `cap`, and F_r ≤ **$8.00**;
- **fail**: `stage_failed`, `cap`, or F_r > $8.00;
- **undecided**: F_r not measured, because the run has no valid draft, fact_check, review or `prerequisites` output.

**The task:**
- **passes** only when both measured runs pass;
- **fails** when either fails;
- otherwise it is **undecided**, and the task is blocked with the reason.

Only this re-measure's runs count (`evaluate.load` filters on the tag). The 2026-12-05 runs are not judged again.
principle-pair-cost is **not measured** (`"not_measured"`), because A1 is off.

**Reported, not judged** (`headroom` in the verdict):
- the largest notebook-stage output and thinking tokens;
- the notebook-stage calls that reached 64,000.

Also reported, not judged: F_r with the loop priced from the run's own notebook, when no loop ran. It is shown beside
the judged F, because a no-loop pass rests on ADR-0039's $1.66 floor, and this document's own loop estimate exceeds
it. The recipe is fixed before the run, computed by hand in RESULT.md from `calls.jsonl`:
- revise input = the run's first-pass review call's `cache_creation_input_tokens` + 16,000 (a report), at
  `cache_write_1h` $8/M;
- revise output = min(64,000, 1.47 × the draft's `output_tokens`), at $20/M;
- the loop = that revise + the first pass's own fact_check and review costs;
- F_priced = first_r + 3 × that loop + P.

A draft cut at 64,000 leaves that run undecided, as on 2026-12-05. It also shows the lever failed for the draft, and
RESULT.md says so. A revise cut at 64,000 enters loop_r as before, and RESULT.md reports it as revise headroom.

**Run 2 is not run when run 1 fails** (`driver.decide`: "run 1 fails every measured rule"). P can only grow, so run 2
cannot change a fail.

## Void, fail and no re-roll

As "Stops, void and fail" above:
- a provider error voids the run at once;
- one void run is re-run, at the same commit for `void_provider`, after a fixing commit for a harness void. A void
  draft call with no reported cost is booked at its bound, $4.766. Then $3.26 + $4.77 + $8 > $16, so the re-run is
  refused (`blocked:lifetime`) and the task goes to the owner. At 32,000 that bound was $2.73, and the re-run fitted;
- a second void blocks the task;
- a measured pass or fail is final. Any change to the lever, the caps, the prompts or the models needs a third dated
  pre-registration.

## Money

| Cap | Value | Enforced by |
| --- | --- | --- |
| Per run | **$8.00**, as before: per-call guard, R and R_rec at the new caps | `pipeline.Run.stage` |
| Lifetime | **$16** over every run in `results/`, the 2026-12-05 runs' $3.259979 included, so **≤ $12.74 for this re-measure** | `driver.budget_check` |
| Live budget | refuses unless `live_runs_usd − spent_usd − this spike's recorded spend` ≥ min($16 − lifetime, $8 × runs still needed). On 2026-12-06 that is 90 − 46.06 − 3.26 = $40.68 ≥ $12.74 | `driver.budget_check` |

A run starts only when lifetime + $8 ≤ $16:
- run 1 needs $3.26 + $8 ≤ $16: admitted;
- run 2 needs run 1 ≤ **$4.74**.

When run 1 costs more and has not failed, run 2 is refused (`blocked:lifetime`). The task is then blocked for the
owner's money decision, as the hard cap requires. This is expected only when run 1 passes after two loops. A run 1
with one or more large loops fails the rule and ends the task without run 2.

**Reserves at the new caps,** computed with the harness on a source of L02's 66,385 characters:

| | 32,000 (2026-12-05) | 64,000 |
| --- | --- | --- |
| R(draft) / R_rec(draft) | $0.981 / $1.749 | $1.615 / $3.151 |
| draft `max_budget_usd` / bound | $0.981 / $2.730 (run 1 recorded $0.9812 / $2.7304) | $1.615 / $4.766 |
| loop rule need, 47,131- / 73,579-character notebook | $3.39 / $3.77 | $4.03 / $4.40 |

What the reserves mean:
- A draft of up to 64,000 tokens costs at most ≈ $1.51 (28,096 input tokens at $8/M + 64,000 × $20/M). That is under
  its $1.615 `max_budget_usd`, so the draft finishes in one request without the budget flag.
- Loop 1 is admitted after a typical first pass (about $6 left).
- Loop 2 is usually refused (`loop_cap`, measured). The formula still applies.
- **Every loop-1 revise that follows a paid check runs with `max_budget_usd` below its own cost** (deep-reviewer
  round 1, computed with the harness at $1.5–2.3 spent). A revise right after the draft, when the rules fail, has less
  spent; it may run unflagged and get one recovery request, and the money bound still holds. The figures: $0.22–1.06 for a 47,131-character notebook, $0.01–0.68 for 73,579, $0.01 from about
  130,000. At 32,000 the same call got its full R ($1.18–1.32).
  - So the loop's revise always comes back through the `error_max_budget_usd` path. Its single response is still
    complete and accepted (README "Why each call stays within its limit"; observed once, on 2026-12-05's run 1).
  - A revise cut at 64,000 gets no recovery request.
  - The money bound holds: cost ≤ limit.
  - If a revise ends `stage_failed` with every attempt budget-flagged and under the cap, RESULT.md reports it as this
    budget path, a harness cause, beside the rule's outcome. The rule's outcome is not changed.

**The $12.74 bound needs the 2026-12-05 runs in `results/`.** `driver.py next` refuses (`blocked:the 2026-12-05
runs … are missing`) unless the untagged runs in `results/` account for at least $3.259979
(`driver.prior_counted`). Run from the checkout that holds them.

**The live budget is shared.** `diagram_cost_by_agent` ($16) and `spikes_by_agent` ($25) draw on the same
`live_runs_usd` remainder. The check reads this checkout's `docs/progress.yaml`, so bring its `budget` block up to
date (merge or rebase) before the run if another branch has spent since.

## Expected outcome (stated before the run; estimates, not measurements)

| Component | Estimate | Basis |
| --- | --- | --- |
| draft | $0.75–1.15 (27,000–45,000 output tokens) | run 2 measured $0.759; 28,096 input tokens at $8/M + output at $20/M |
| first pass | $1.5–2.0 | + fact_check $0.26–0.35, review $0.45–0.55 (run 2: $0.260, $0.446; larger for a larger notebook) |
| one loop, if one runs | $1.85–2.7 | revise ≈ 50,000–63,000 input tokens at $8/M + 1.41–1.47 × the draft's output (≈ 37,700–64,000 tokens): $1.15–1.78; + the checks |
| `prerequisites` | $0.43–0.6 | run 2 $0.429 |
| **F, no loop** | **$6.9–7.6: pass** | loop_r = $1.66 floor |
| **F, a loop measured** | **$7.5–10.6: most likely fail** | pass only if the loop is ≤ about $1.9 |

- **Teaches:** 8–10 (run 2: 10).
- **Headroom:**
  - the draft is expected under 64,000 (run 1's estimated ≈ 44,600 is the largest seen);
  - a revise of a run-1-size notebook is expected at or over 64,000, and enters loop_r as a truncated revise;
  - a revise of a run-2-size notebook (≈ 37,700–39,300) is expected to fit.
- **Spend:** about $2.2–2.7 per run without a loop and about $3.8–5.4 with one. So **$4.4–10** for two runs, or one run
  only when run 1 fails; hard cap $12.74.
- **The likely fail mode is the loop term, not the draft cap.**
  - A revise of a 40,000-token notebook costs more than ADR-0039's $0.88 floor revise.
  - So almost any measured loop puts F above $8.
  - The task passes only if both runs pass their first pass, as 2026-12-05's run 2 did, so that loop_r is the floor.
  - A fail would be a finding about ADR-0041's formula with this drafter, not about the draft's headroom.

## How to run

Same command, from a single checkout with the 2026-12-05 `results/` present, so the lifetime spend counts:

```bash
SOURCE_DIR=<main checkout>/data/spikes/compile-cost/source bash spikes/prerequisites-cost/run.sh
```

- `run.sh` refuses uncommitted changes, a source with the wrong hash, a missing Keychain item and a running
  `prereq-cost` container.
- `driver.py next` decides each run under the caps above. `evaluate.py` writes
  `results/verdict-remeasure-2026-12-06.json`.
- Commit `results/` after each run. Then write the result as a new RESULT.md section, add one `budget.ledger` row per
  run (`funding: live_runs_usd`, line `prereq_cost_by_agent`), and update V.spike.prerequisites-cost.

## Dry run (2026-12-06)

`bash spikes/prerequisites-cost/run.sh --dry-run`:

```
{"dry_run": "PASS", "checks": 526, "fake_runs": 24, "fake_model_calls": 108, "rule_mutations": 30, "fuzz_rounds": 400, "network": false, "keychain": false, "spend_usd": 0}
```

New cases (`dryrun.remeasure_cases`), beyond the 509 checks of the first pre-registration, which all still pass:
- the configuration reaches the model: draft and revise at 64,000 and the other stages at 16,000. No prompt carries
  the A1 block, the `principle_pair` kind or the far-case questions. The rest of each prompt is byte-identical,
  including revise's mention of "skill slots" in a rule report and fact_check's item `principle`, which no key
  reaches without A1;
- the summary is tagged; the final notebook has 0 planned A1 concepts and 0 rule failures;
- a `principle_pair` cell drafted anyway fails `skill_unplanned` and loops to a 64,000 revise;
- a draft cut at 64,000 is `truncated` and leaves the run undecided, reported under `headroom`;
- two clean runs pass prerequisites-cost with principle-pair-cost `not_measured`;
- F > $8 fails, and a failed run 1 ends the re-measure;
- `evaluate.load` keeps only tagged runs, while the lifetime spend counts the untagged 2026-12-05 runs;
- run 2 is refused when run 1 spent more than $4.74;
- the live budget is checked against $12.74;
- `next` refuses unless the 2026-12-05 runs' $3.259979 is in `results/` (`prior_counted`);
- a no-A1 verdict carries only ADR-0041's checks;
- `prep` writes the configuration.

Round 1 fixes re-ran the dry run: **PASS, 528 checks** (24 fake runs, 108 fake calls). On the real `results/`,
`driver.py next` answers `run`.

The A1-on prompts are byte-identical to 2026-12-05's (checked against the committed version).

## Review (re-measure)

**deep-reviewer (Fable) round 1, on 50099b4c: changes, 2 blocking.** Each finding and its fix:
1. **The revise estimates used 1.0 × the draft, while the text cites revise at 1.47 ×.** The revise estimates are now
   at 1.41–1.47 ×: one loop $1.85–2.7, "F, a loop measured" $7.5–10.6. "Headroom" says a run-1-size revise is expected
   at or over 64,000, and "Why 64,000" says the margin is for the draft only.
2. **The revise cap goes beyond the owner's grant ("a raised draft output cap"; confirm round 3 item 8 chose
   patch-based revise).** Revise at 64,000 is now stated as a measurement setting, used only so that a loop can be
   measured. The spike can support at most a shipped draft cap. The shipped revise cap goes to the owner with the
   result (also in docs/progress.yaml).

Non-blocking findings, all applied:
- the starved loop-1 revise budget is stated, with how a budget-path `stage_failed` is reported;
- a void draft booked at its $4.766 bound refuses the re-run;
- the per-call timeout is now 2,400 s, with its margin;
- `driver.prior_counted` makes the $12.74 bound unconditional;
- F with a loop priced from the run's own notebook is reported beside the judged F;
- the dry-run sentence on prompts now matches the Configuration table;
- the stale docstrings in `evaluate.py` and `run.sh` are fixed;
- a no-A1 verdict carries only ADR-0041's checks;
- the note on the shared live budget.

**Round 2, on cc161db1: VERDICT approve, no blocking findings.** The lever is approved: the draft at 64,000 for this
re-measure, and revise at 64,000 as a measurement setting only. Its non-blocking notes were applied without a further
round. All are pre-run text:
- the starved-budget note is scoped to a revise that follows a paid check;
- the recipe for the notebook-priced loop F is fixed before the run;
- the one-loop spend's low end is now ≈ $3.8;
- the reserve-versus-task-budget number in docs/progress.yaml is marked unreviewed.

## Run log (re-measure)

- 2026-12-06T18:51:45Z, coordinator (agent, under `budget.prereq_cost_by_agent`), `bash spikes/prerequisites-cost/run.sh`
  from V/wave5 c8bc8170 (source symlinked to the main checkout's pages): run 20261206T185145Z, **measured, stop
  `passed`**, 1 loop. Draft $0.714492 (24,709 output tokens), fact_check $0.275056, revise $0.896372 (22,427), fact_check
  $0.165716, review $0.419216, prerequisites $0.445684. `teaches` 10. Cost $2.916536. Integrity note: during this run
  the coordinator started a `git merge origin/main` in the same checkout; it stopped on conflicts in this spike's files
  and was aborted within seconds (`git merge --abort`), restoring the committed files. The run had loaded its code at
  start; every stage completed with valid outputs and no error was logged, so the run is counted as measured.
- 2026-12-06T18:59:03Z, same invocation: run 20261206T185903Z, **measured, stop `passed`**, 0 loops. Draft $0.631332
  (20,551), fact_check $0.238126, review $0.404948, prerequisites $0.395720. `teaches` 8. Cost $1.670126.
- `evaluate.py`: prerequisites-cost **pass** (F $6.2984 and $6.7001, both <= $8; no notebook truncation; thinking at
  most 2,944 of the notebook calls' output); principle-pair-cost not measured (A1 off). Spend $4.586662. RESULT.md.
