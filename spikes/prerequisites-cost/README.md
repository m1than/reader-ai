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

Pre-registered 2026-12-05, before any measured run. Paid. The dry run (`--dry-run`) uses a fake model and spends $0.

## Configuration (one arm, two runs)

Both runs use the same configuration. Everything here is fixed by the commit that `run.sh` records in each
`summary.json`.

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
5. `prerequisites`: once, on the final model-written notebook.
6. `findings` (code: arms).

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
- up to 3 attempts per stage, as `bounds.stage_max_attempts`, retried on `output_invalid` or a provider error.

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
- `lab_present` (spike only: there is no kernel here, and L02 has no labs);
- ADR-0041's rules: `teaches_invalid`, `pretest_ungraded`, `pretest_concept_untaught`, `check_cell_count`,
  `check_items_count`, `item_invalid`, `answer_invalid`, `check_concept_untaught` (*chosen*: check items name taught
  concepts), `concept_items_missing`, `recall_concepts_invalid`;
- SRV-SKILLS FR-SKILLS-5's A1 rules, on the plan recomputed from the drafted `teaches`: `skill_incomplete`,
  `skill_unplanned`, `facet_unplanned`, `case_too_long`, `principle_uncited`, `facet_items_missing`,
  `options_unbalanced`.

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
- **No `lab_verification`.**
- **No step reuse** across runs.
- **No G2 and no `append_findings`.**
- **Admission estimates.** The loop rule and the per-call guards use the spike's own reserve estimate (below), not
  SRV-AGENT's reservation table.

## Metrics

Per run, from `results/<run-id>/summary.json`, `calls.jsonl` and `steps.jsonl`. N = 2 runs; each value is reported
per run.

- **Cost per stage call**: `total_cost_usd` as the SDK reports it, which ADR-0005 makes authoritative. The cost of a
  stage invocation is the sum of its attempts.
- **Usage per call**: `output_tokens` and the cache usage; `thinking_tokens` where the SDK reports them.
- **Per call**: `stop_reason`, `subtype`, and the assistant-message count, which is the evidence of a recovery.
- **The notebook**: `teaches` count (**reported**, as both tasks ask), A1 concepts, cells by kind, items.
- **A1 tokens per concept**, per notebook-stage call. The tokens of the A1 cells are estimated as their characters in
  the call's output times the call's text tokens per character. Text tokens = output tokens minus thinking tokens
  when the SDK reports thinking; otherwise all output tokens, which overstates them.
- **Check-item tokens per taught concept**, measured the same way.
- **`prerequisites` edges**: kept, dropped by reason, and edges that cite a source block.
- **Loops**: count and stop code.

## Decision rules

Let, per measured run r:
- **draft_r**: the draft's cost.
- **fc_r**: the largest measured `fact_check` invocation cost of the run (floor 0.25 if none ran).
- **rv_r**: the largest measured `adversarial_review` invocation cost (floor 0.53 if none ran).
- **first_r** = draft_r + fc_r + rv_r. This is "the measured first pass (all stages of one pass)". The largest check
  costs are used because a first pass that stops at `rules` never runs the model checks.
- **loop_r** = the largest measured `revise` cost + fc_r + rv_r. When no loop ran, loop_r = **$1.66**, ADR-0039's
  floor sum (ADR-0041 Consequences).
- **P**: the larger of the measured `prerequisites` costs of the measured runs (ADR-0041: "the stage's floor is the
  larger measured cost").
- **F_r** = first_r + 3 × loop_r + P.

A run is **complete** when its stop is `passed`, `loop_limit`, `loop_cap` or `budget_refused` and its
`prerequisites` call succeeded. ADR-0044 Decision 8 says the formula is "applied to the measured values however a run
stopped". A run that does not complete (`truncated`, `budget_stop`, `cap`, `stage_failed`) means this configuration
cannot compile L02, so it fails both rules.

**V.spike.prerequisites-cost passes** if and only if both runs are complete and F_r ≤ $8.00 on both
(`budget.compile_cap_usd`, ADR-0041). It reports L02's `teaches` count.

On a fail: the joint configuration includes A1. A fail means "this configuration does not fit". The configuration
without A1 is then **not measured**; deciding it needs a new pre-registration (no re-roll).

**V.spike.principle-pair-cost passes** if and only if, on both runs (ADR-0044 Decision 8):
1. the run is complete and F_r ≤ $8.00;
2. no notebook-stage call (`draft`, `revise`) stopped at `max_output_tokens`, meaning `output_tokens` ≥ 32,000 or
   `stop_reason` = `max_tokens`;
3. the **10-concept extrapolation** fits on every notebook-stage call:
   out − A − I + 4·a + 10·i ≤ 32,000, where:
   - out is the call's output tokens;
   - A and I are its A1-cell and check-item tokens;
   - a = A / (A1 concepts) and i = I / (taught concepts).

   The "4" is the owner's cap: ADR-0044's form, 10 × (A1 + items), predates it. That uncapped form is
   **reported**, not judged. A call with no A1 cell or no taught concept is not measurable, so it fails;
4. A1's rules pass on the final M′ (0 failures of the seven A1 rules, with ≥ 1 planned concept), and F's arm invariant
   holds: no control concept keeps a `principle_pair` cell, and every taught concept has a stamp.

It reports L02's `teaches` count and A1 tokens per concept.

The constructed cases the owner flags at G2 are **not measured** here, because there is no G2. The final M′ and F
are kept for the owner in `data/spikes/prerequisites-cost/runs/<run-id>/` (`final-M.json`, `F.json`).

**Run 2 is not run when run 1 already fails both rules.** P can only grow and both rules need both runs, so run 2
could not change either decision. `driver.py decide` applies this.

**Outcome of each task:** `pass`, or `fail`. `undecided` when fewer than two measured runs exist and neither rule has
failed; that ends `blocked` with the reason.

## Stops, void and fail

| Stop | Meaning | Class |
| --- | --- | --- |
| `passed` | all checks pass | measured |
| `loop_limit` | the 4th check failure (3 loops done) | measured |
| `loop_cap` | the loop rule refused a loop: what is left of the $8 is below the reserves of revise + fact_check + review + prerequisites (FR-PIPELINE-23's shape) | measured; the formula applies |
| `budget_refused` | a check inside a loop was refused by its per-call guard | measured; the formula applies |
| `truncated` | a call reached its `max_output_tokens` | measured **fail** (both) |
| `budget_stop` | the CLI stopped a call at `max_budget_usd`, and its output was incomplete | measured **fail** (cap) |
| `cap` | the `prerequisites` call was refused by the guard | measured **fail** (cap) |
| `stage_failed` | 3 invalid outputs in one stage | measured **fail** |
| `void_provider` | 3 attempts ended in a provider or CLI error | **void** |
| `source_mismatch`, `refused` (the draft), `no_summary` (killed or crashed container) | did not measure | **void** |

**Void runs.** A void run is fixed in a commit (when the cause is the harness), logged, and re-run once. Its spend
counts against the $16. A second void run blocks the task for the owner.

**Fails.** A measured fail is final for this configuration.

## Money: the caps the driver enforces

- **Before the first run** `driver.py` refuses unless both hold:
  - `budget.live_runs_usd − budget.spent_usd` (`docs/progress.yaml`) ≥ the invocation's cap: min($16 − the spike's
    recorded spend, $8 × the runs still needed);
  - the spike's lifetime spend + $8 ≤ $16.
- **Before every later run** the same checks repeat, with the invocation's spend subtracted.
- The spike's lifetime spend is the sum of every `calls.jsonl` under `results/`, void runs included.

**Per run, $8** (`budget.compile_cap_usd`). Two estimates are used:
- **R(stage)**: one response at the stage's output cap, with every input token at the 1-hour cache-write rate (the
  dearest input rate). Input tokens are estimated as prompt characters / 2.0 + 7,000. The measured ratio is
  2.51 characters a token on this source (compile-cost), so /2.0 is a margin; the 7,000 covers the CLI's own prompt.
- **R_rec**: R plus 3 re-sent capped outputs, the CLI's recovery bound (`bounds.cli_output_recovery_max`).

Prices are from `spec/fixtures/SRV-AGENT/pricing.yaml`.

**Before each call**, the guard computes limit = $8 − spent − the R of the stages still planned in this pass (the
`prerequisites` R is always held back).
- The call is refused when limit < R(stage).
- Otherwise it runs with `max_budget_usd` = max($0.01, limit − R_rec).

The CLI 2.1.330 checks `max_budget_usd` on every message of the turn: read in the bundled binary, `rt =
"budget_exhausted"` in the message loop. So a call stops after the first request that crosses that value, and the
crossing request costs at most R_rec. This keeps each call within its limit, so each run stays within $8.

The CLI's budget check is read, not tested: no measured run has hit it (compile-cost's per-stage budgets were never
reached). If the check did not hold, the bound would degrade to $8 plus one recovered call.

Two edge cases:
- **A complete output flagged by the budget.** A single-request response that is complete (it parses and is under
  the output cap) but is flagged `error_max_budget_usd` is accepted. Otherwise the stop is `budget_stop`.
- **Recovery.** CLI recovery past the output cap happens only on a truncated call, which already fails both rules.

**In all, $16** for both runs, void runs included (the owner's `prereq_cost_by_agent` line). The lifetime check plus
the per-run bound keep the total at or under $16.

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

**Teaches count:** 5–8.

**Spend:**

| | Estimate |
| --- | --- |
| Per run | $4.5–6.5 |
| Two runs | $9–13 |
| Hard cap | $16 |

**Loops:** the loop rule is expected to refuse the third loop of a run. Its reserve sum is about $3.7 against
about $3 left. That stop is `loop_cap`, and the formula still applies.

## No re-roll

A measured pass or fail is never re-run to get another answer. A changed configuration needs a new dated
pre-registration, committed before its run. That covers the prompt, the A1 cap, the output cap, the models, the
thresholds and the source rendering.

## How to run

- `bash spikes/prerequisites-cost/run.sh --dry-run`: fake model, synthetic source, $0, no network, no Keychain.
- `bash spikes/prerequisites-cost/run.sh`: paid.

The paid script needs:
- the committed pre-registration (`run.sh` refuses uncommitted changes in this directory outside `results/`);
- the source pages at the pre-registered sha256;
- Docker.

It reads the Keychain item `reader-ai/claude-oauth-token` straight into the container, never printed (the
`spikes/compile-cost` pattern).

**Who runs it.** The owner, or the agent only under a `budget.prereq_cost_by_agent` line naming this exact script
(spike skill §3).

**Docker objects.** The image is `reader-spike-prereq-cost:<commit>` and the containers are
`prereq-cost-<run-id>`, all labelled `prereq-cost`.

**After the runs**, commit `results/` (numbers only, no book text). Then write RESULT.md with the rules applied line
by line, add one `budget.ledger` row per run, and update both tasks in `docs/progress.yaml`.

## Dry run (2026-12-05, commit of this file)

`bash spikes/prerequisites-cost/run.sh --dry-run`:

```
{"dry_run": "PASS", "checks": 79, "fake_runs": 12, "fake_model_calls": 54, "rule_mutations": 27, "network": false, "keychain": false, "spend_usd": 0}
```

It covers:
- every stop: passed, three loops, loop_limit, loop_cap, a refused draft, truncated, void_provider, stage_failed,
  output_invalid retry, an accepted budget-flagged output, budget_stop, source_mismatch;
- 27 single-rule mutations, each firing its rule;
- the fact-report and review validators;
- `prerequisites` edge drops;
- `strip_arms` and the arm invariant;
- the evaluator (the formula, the $1.66 floor, the larger P, truncation, a formula above $8, the extrapolation, A1
  rules, the arm invariant);
- the driver's budget, lifetime, void and run-2 decisions.

## Review

deep-reviewer (Fable): pending.

## Run log

(none yet)
