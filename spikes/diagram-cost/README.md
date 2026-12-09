# Spike: diagram-cost (ADR-0047 Decision 2)

Pre-registered 2026-12-09, commit dd22c4757797c3e7d2f1a65a053436154035a5c9, before any run. Tag `diagram-cost-2026-12-09` (prereg.json).

## Question
Can the drafter write diagrams within ADR-0041's cost formula and the notebook-stage output cap, with edge claims
that fact-check supports? Source: ADR-0047 Decision 2 ("The gate for drafter-written diagrams"), open question 8;
docs/progress.yaml V.spike.diagram-cost; owner 2026-12-06 confirm round 9, `budget.diagram_cost_by_agent`. It feeds
SRV-PIPELINE Rework row 5 (ADR-0047). Drafter-written diagrams and graph items stay disabled until this passes.

## Arms and baseline
- One arm, two L02 runs: the re-measure configuration of 2026-12-06 (draft and revise at 64,000, as stages.yaml in
  force), A1 off, and a drafter prompt that asks for exactly 3 diagrams (`diagram/v1`, ADR-0047 D2) and allows graph
  items (ADR-0047 D3, at most 1 per concept and 2 per lesson). Revise keeps and fixes diagrams. Every edge is a
  fact-check claim.
- "Every drafter change enabled at the time" (ADR-0047 D2): A1 is not enabled. Its ADR-0044 Gates need SRV-PIPELINE's
  revision and a status change, so A1 is off. The combination of diagrams and A1 is not measured here. This result
  is valid as the gate only while A1 is not enabled. If A1 is enabled before drafter diagrams, a joint run is required
  first (owner 2026-12-09: a joint run is decided later).
- Baseline, cited and not re-run: re-measure runs 20261206T185145Z (F $6.2984) and 20261206T185903Z (F $6.7001),
  the same configuration without diagrams (spikes/prerequisites-cost/RESULT.md). The same deviation as in
  principle-pair-retest applies: a re-run would be a re-roll.
- Harness: spikes/prerequisites-cost at this commit, `cfg.diagrams = 3` (unit 03; dry run).

## How edge cites are resolved (spike only)
An edge's `cite` is `{span: <alias>}` of the rendered source, checked like any claim citation: an unknown alias is
stripped and fails `edge_uncited`. Fact-check judges each edge as a key `{cell: "diagram:<id>", claim: <edge id>}`
with the whole source. The harness uses no quote_sha256 anywhere. The shipped path's hashless-cite question
(V.diagram-server open_points) is neither measured nor decided here.

## Metrics (N = 2 runs; per run)
- F_r = first_r + 3 x loop_r + P, defined as in spikes/prerequisites-cost/README "Decision rules" (floor $1.66 when
  no loop ran; P the larger valid prerequisites cost of this spike's measured runs).
- Truncation of every draft and revise call at 64,000.
- The final M' (the revision that reaches G2): its diagram count. Edge verdicts come from a fact-check report
  produced on the final M' itself (matched by the notebook's hash): the last pass's own report, else a
  measurement-only fact-check on the final M'. A report on an earlier revision never counts (B7).
- A measurement-only fact-check on the final M' may serve as the fallback cost of a loop that lacks its own
  fact-check, as the existing measurement-only checks do (prerequisites-cost README "Decision rules"). That can raise
  loop_r and F.
- The denominator of the 80% is the final M' edges before the uncited-edge strip. A stripped edge counts as not
  supported.
- Reported, not judged: added output tokens per diagram (the diagrams' share of each notebook call's text tokens,
  divided by the diagram count), the diagram rules' first-try failures on the draft, loops, graph items written, and
  the owner's G2 rating of each diagram (helps / neutral / misleading), collected after the run.

## Decision rule (ADR-0047 D2; both runs)
1. The stop is not `stage_failed` or `cap`, and F_r <= $8.00 (budget.compile_cap_usd; ADR-0047 D2 "ADR-0041's cost
   formula").
2. No draft or revise call stops at max_output_tokens (64,000) (ADR-0047 D2).
3. The final M' holds >= 1 diagram, and >= 80% of its edges (counted before the strip) are `supported` in a
   fact-check report on the final M' (80%: chosen in ADR-0047, visual note 7.2). A run with no edge fails. If no
   report on the final M' exists, this line is unmeasured and the run is undecided.
- **Pass**: both runs pass. Drafter-written diagrams and graph items may proceed to SRV-PIPELINE Rework row 5.
- **Fail**: either run fails. They stay owner-written only (ADR-0047 D2).
- **Undecided** (a line unmeasured, e.g. no valid prerequisites output): the task is blocked with the reason.
- Run 2 is not run when run 1 fails.

## Void conditions
- `no_summary`, `source_mismatch`, `void_provider`, `wrong_prereg` (one primary cause, the stop; controls are judged
  only on runs that measured).
- Configuration: the config tree (spikes/diagram-cost, spikes/prerequisites-cost and spikes/_lib, with READMEs,
  RESULTs and results excluded, plus the inputs) equals the reviewed `approved_tree` before run 1. It may change only
  after a harness void and before any measured run. Any other change blocks the task: a new pre-registration.
- Positive control: the draft instruction lacks the diagram request (`control:diagram_request`). The final diagram
  count is reported beside it.
- A void with no provider evidence (every cost assumed) does not count toward the re-run, and blocks until checked
  (`ack.json`). At most one other void is re-run, while the money check allows it. A harness void needs a fixing
  commit first.

## Expected outcome (estimates)
- Line 1: pass, F about $6.6-7.5. Three diagrams of up to 12 nodes and 16 edges are about 600-1,200 output tokens each
  (estimate), so +$0.04-0.07 per notebook emit at $20 per million, plus their fact-checking. Edge failures can add a
  loop, the main risk.
- Line 2: pass (baseline max 24,709).
- Line 3: pass with high support (edges restate cited explain claims).
- Overall: pass, with a loop the main risk to line 1.

## Cost
- Upper bound per run: $8.00, the hard cap that pipeline.py's Run.stage enforces.
- Lifetime hard cap: $16.00 over results/, enforced by spikes/_lib/driver.py, together with the overall check
  against live_runs_usd.
- Expected (estimate): $2.5-4 per run.

## No re-roll
A measured pass or fail is final for this configuration and is never re-run. A changed configuration (flags,
thresholds, data, prompt, model) is a new dated pre-registration, committed before its run.

## Not shown by this spike
F <= $8 in the harness does not show that the shipped configuration reaches G2. Phase C found `loop_cap_task` at the
$4.00 draft task budget. RESULT.md states this.

## How to run
- `bash spikes/diagram-cost/run.sh --dry-run` ($0).
- `SOURCE_DIR=<checkout>/data/spikes/compile-cost/source bash spikes/diagram-cost/run.sh`. The agent runs it under
  budget.diagram_cost_by_agent (covering this script: paid_followups_confirm (1), owner 2026-12-09).

## Revisions (before any run)
- 2026-12-09, before run 1 (harness and evaluator, deep-reviewer Opus approve on 0705a452): the principle-pair re-test
  showed a late-run call clamped to max_budget_usd $0.01 returning error_max_budget_usd with all-zero usage and a
  correct cost (run 20261209T162429Z seq 6). The harness now marks such rows usage_missing with an output bound
  floor(cost / output price); truncation comes from stop_reason when no recovery was possible, else
  truncation_unknown; rule 2 is undecided (never failed) on truncation_unknown, and tokens per diagram leaves those
  rows out (a587097, 0705a452). The decision rule's text is unchanged. Config tree 6e9ee803… replaces a738e2af….

## Review

## Run log
- 2026-12-09T17:07:29Z, agent, `bash spikes/diagram-cost/run.sh` (1e588d99389f): pass passed, F 7.2074. cost $3.30
- 2026-12-09T17:15:55Z, agent, `bash spikes/diagram-cost/run.sh` (8f85058ec501): pass passed, F 7.4225. cost $2.41
