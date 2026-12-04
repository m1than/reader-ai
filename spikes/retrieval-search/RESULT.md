# Spike retrieval-search — a systematic search of the retrieval policy on free metrics (owner-run)

**Status: owner run 2026-12-01: no candidate, no tutor pass (formally invalid: the ledger moved because a
concurrent paid run shared the stack; see Results).** Everything above Results was written before the run.

**Question.** spikes/prefix-find (arm E) and spikes/tutor-sources each tested one hand-picked variant. Is there a
retrieval policy, built only from knobs the shipped `find` already reads, that does better than shipped on the
free metrics? The search must not overfit the small question sets.

**What this screen is for.** It is a screen. It names at most one **unconfirmed candidate** and changes no spec.
A candidate needs a paid sufficiency run (spikes/mcp-judge's grader) on fresh pairing before any spec change. A
tutor screen result needs the paid P3 bench.

**Cost: 0 USD, 0 model calls.** Every find is the shipped `find` with judge None, under the shipped `never_judge`
gate. The run is invalid unless all of these hold:
- the `agent_spend` ledger has the same row count and sum before and after;
- every find reports `judge_ran: false` and `judge_skip: gate`;
- nothing is degraded;
- every row's `policy_version` equals its config's.

## Objectives (free)

- **(A) Owner / MCP channel at 2,000 tokens.**
  - Primary: gold-page recall on the 90 brain-eval-v1 questions, meaning a card on a gold page.
  - Guard: **served gold-page characters**, the characters of the served cards on gold pages, summed over a set.
    Page recall alone rewards cutting cards short, because cheaper cards let more pages fit.
  - Reported: cards and tokens per answer.
  - The finds run on the **owner** channel, the MCP stand-in that spikes/judge-gate and prefix-find also used. The
    `mcp` channel cannot serve this material's L1 cards (personal-use, FR-SEARCH-30). The owner and mcp routes are
    identical in policy.json, so a candidate carries over to `mcp.*`.
- **(B) Tutor channel.** Measured on the 40 VEC-TUTOR-7 questions through the tutor's own retrieval
  (spikes/tutor-sources' `ranked` / `variants` / `measure`).
  - Metrics: `gold_in_sources`, the count of P2's 34 found questions with less gold-page text than P2, and
    gold-page bytes.
  - Caps: the shipped 21,000 / 29,000 bytes.
  - Fills: all four (`e`, `g`, `w3`, `W`) for shipped; only the shipped fill `e` for the finalists.

## Knobs: what the shipped find reads under never_judge

Read from server/src/reader/search/find.py, corpus.py, store.py, cards.py, opening.py and greedy.py (V/wave3).
Ranges are from policy.schema.json.

| knob (policy.json) | schema range | read where | searched values (shipped in bold) |
|---|---|---|---|
| `channels.owner.card_context` | bool | Book.span_card: the context on an L1 card counts toward its cost | **true**, false (arm E) |
| `candidates_max` | 1–50 | the dense SQL limit and the pool cap | 10, 20, 30, 40, **50** |
| `card_budgets.L1` | 1–10^6 tokens | the L1 cut, and so each card's cost | **600**, 800 (never below shipped) |
| `objective.relevance_weight` (λ) | 0–100 | greedy objective: each card's relevance element | 0.25, 0.5, **1**, 2, 4 |
| lexeme on / off (`objective.lexeme_weight` 1 or 0) | 0–100 | greedy objective: query lexeme coverage | **on**, off |
| identifier ratio (`identifier_weight / lexeme_weight`) | 0–100 | greedy objective: identifier coverage | 0, 1, **2**, 4 |

**How the objective knobs work.**
- `greedy.elements` normalises the lexeme and identifier weights to sum to 1. So only their ratio matters, plus
  whether lexemes count at all.
- With lexemes off, identifiers alone normalise to 1, so only ratio 0 and ratio > 0 differ. Ratio > 0 is mapped to
  the shipped 2.
- The identifier rules match only 3 of the 90 questions, so the ratio rarely changes an output. The dedupe below
  absorbs that.

**Global knobs.** `candidates_max`, `card_budgets.L1` and `objective` also change the tutor's finds, hence the
tutor guard. A finalist with `card_context` false is flagged **owner decision 2** (2026-11-30: card_context is the
owner's call after a grader run).

**Not searched, and why:**
- **Excluded by decision:** `rrf`, `rrf_k` and `w_dense` on every channel. RRF was dropped by an owner-confirmed
  rule (retrieval-ablation decision 2, ADR-0039).
- **Fixed:** channel budgets (`mcp` / `owner` 2,000 is ADR-0039 B9's target; `tutor` is at its `budget_max`,
  21,000) and the gate, which stays `never_judge` (zero credit).
- **Read only on the judged path:** `expand_cap`, `expand_per_card`, `expand_decay`, `preselect_factor`, route
  `layers` beyond L1, `judge.*` and `thresholds`. Under `never_judge`, `find.separated` is true, so step 5
  (neighbour expansion and preselection) is skipped. Candidates are L1 hits only, and step 7 selects from the
  merged pool.
- **Never read:** `same_point_tau` (the Links port is `no_links`) and `l5_boost` (copied into `Route`, used
  nowhere).
- **Not retrieval:** `k_max`, `budget_min`, `open_depth_max`, `quote_*` and `walk_quote_fraction_max`.

**Follow-ups that need code:**
1. Neighbour expansion without a judge, so that `expand_*` acts under `never_judge` (find.py, FR-SEARCH-24
   step 5).
2. A rerank dimension. The reranker spike adds its own.

## Split (fixed before any run)

**Brain-eval (90).**
- Seed **20261201**. Per question type (exact, fact_check, thematic), the ids are sorted by
  `sha256("20261201:" + id)`. The first 10 are the **holdout**, the next 10 are **rung 0**, the last 10 are
  **rung 1**.
- Train is rung 0 and rung 1 together: 60 questions, 20 per type.
- `analyze.py --split` prints the split, and `--self-test` asserts it.

| part | ids |
|---|---|
| holdout (30) | f01 f04 f10 f13 f14 f19 f20 f21 f26 f28 q03 q10 q11 q15 q16 q22 q28 q30 v07 v09 v19 v20 v22 v24 v25 v26 v32 v33 v34 v40 |
| rung 0 (30) | e01 e02 f02 f06 f07 f08 f15 f17 f18 f22 f24 f27 q02 q20 q23 v10 v11 v12 v13 v14 v15 v17 v18 v21 v27 v31 v35 v36 v38 v39 |
| rung 1 (30) | e03 e04 f03 f05 f09 f11 f12 f16 f23 f25 f29 f30 q12 q18 q26 q27 q29 t01 v01 v02 v04 v05 v06 v08 v16 v23 v28 v29 v30 v37 |

**Tutor (40).**
- Every tutor question is also a brain-eval question, with the same text.
- 12 are in the brain holdout: v07 v09 v19 v20 v22 v24 v25 v26 v32 v33 v34 v40. The other 28 are in train.
- Tutor results are reported for the 40, train 28 and holdout 12.

**No gold reaches the worker** for the 30 holdout or the 40 tutor questions: `analyze.py --driver-input` removes
those gold pages. The worker emits card ids and per-page byte sizes, and the host scores them. Only shipped and the
3 finalists touch the holdout and the tutor questions, once each.

## Method

**One process.** All the work runs in one `docker compose exec -T worker python -c "$(cat driver.py)"`.
- Each config is an in-memory copy of the shipped policy (`dataclasses.replace`, as in e_driver.py).
- Each copy is validated by policy.schema.json and the loader's `_check`. Nothing on disk changes.
- In-process caches:
  - query embeddings, and span candidates per (query, limit); a degraded candidate set is never cached;
  - the pack's Book, loaded once and copied per config with that config's policy;
  - finds per (config, question).
- All finds must share one `brain_version`.

**Configs: 100.** `run.sh --dry-run` prints the plan. The 100 are shipped, 14 one-knob variants (every non-shipped
value of every knob above; arm E is one of them), and 85 distinct draws over the grid. The draws are made by
`sha256(seed:draw:knob)`.

**Successive halving, at most 4,270 finds:**

| stage | configs | questions | finds (at most) |
|---|---|---|---|
| rung 0 | all 100 | rung 0 (30) | 3,000 |
| rung 1 | the top 32 and shipped | rung 1 (30), so each has all 60 train | 990 |
| finalists | the top 3 on the 60 | — | — |
| holdout and tutor | shipped and the 3 finalists | the 30 holdout and the 40 tutor | 280 |

At the measured ~0.2 s per find, that is about 15 minutes. A hard stop at **1,800 s** makes the run invalid.

**Dedupe and ties (train only):**
- Before each ranking, configs whose cards are identical on every question of that rung count once. The one
  with the fewest changes from shipped stands; if that ties, the lowest id stands.
- A config whose output equals shipped's is dropped.
- The ranking orders by more gold-page hits, then fewer knobs changed, then the config id.
- Shipped is measured as the reference but is never a finalist.
- `analyze.py` re-derives both rungs from the rows and requires the same finalists (`selection_reproduced`).

**Not added:** a max-statistic permutation test over all searched configs. It needs per-config resampling code. The
strict holdout bar below is weaker than that test. With no true effect, a finalist reaches a holdout net gain ≥ 3
with exact binomial probability 6–23%, depending on how many holdout questions are discordant (3 to 8). With up
to 3 finalists and the first pass winning, a false candidate is plausible in about 10–40% of null runs
(deep-reviewer round 2). So a candidate is only a lead, and the paid sufficiency run that follows is a real
confirmation, budgeted as such, not a formality.

Outputs hold config knobs, card ids (locators carry pages), token and character counts, per-page byte sizes and
flags. They hold no question, card, span or model text. OUT must be outside the repository.

## Pre-registered decision rules

**(A) MCP / owner: an unconfirmed candidate.** A finalist F is a candidate only if all of these hold:

1. **holdout net gain ≥ 3:** on the 30 holdout, paired against shipped, gains − losses ≥ 3;
2. **no type loses on the holdout:** for each type, losses − gains < 2;
3. **served gold-page characters:** F's sum over the 30 holdout ≥ shipped's;
4. **tutor guard:** on the 40 with fill `e`, F's `gold_in_sources` ≥ shipped's, F's count of
   less-gold-than-P2 questions ≤ shipped's, and the caps hold.

The candidate is the first passing finalist in train order. The 90-question McNemar is reported, but it is
descriptive only: it reuses the train questions, which the selection already saw. A candidate with `card_context`
false is flagged owner decision 2. **No spec change comes from this screen.** A candidate goes to a paid
sufficiency run with the spikes/mcp-judge grader, paired on fresh data.

**(B) Tutor: a screen result only.**
- The pairs are shipped with each of its 4 fills, and each finalist with fill `e`.
- A pair passes T1 (the bar of spikes/tutor-retrieval, prefix-find and tutor-sources) if all of these hold:
  - `gold_in_sources` ≥ 37 of 40;
  - at most 2 of P2's 34 found questions with less gold-page text than P2;
  - sources JSON ≤ 21,000 B and prompt ≤ 29,000 B.
- The screen result is the passing pair with the fewest changes, counted as the config's changed knobs plus the
  fill's changes (e 0, g 1, w3 2, W 2). If that ties, more gold-page bytes wins.
- Shipped `e` passing would mean the stack drifted (tutor-sources measured 37, with 13 less-gold).
- The confirmation is the paid P3 bench.

## Owner command

```bash
bash spikes/retrieval-search/run.sh --out ~/reader-live/retrieval-search-$(date -u +%Y%m%dT%H%M%SZ)
```

- `--dry-run` prints the split and the plan, and touches nothing.
- `--project` selects a compose project other than `reader`.
- The summary goes to `OUT/summary.json`. The exit code is 0 only when the run is valid.

## Results

**Owner run 2026-12-01 21:46 +04** (~/reader-live/retrieval-search-2146, 50.7 s): 100 configs, 4,270 finds, 0 model
calls, 0 errors, nothing degraded, selection reproduced. **The run is formally invalid**, because exactly one check
failed: `ledger_unchanged`. The `agent_spend` ledger grew by 247 rows and $0.316906 during the run. The cause is
outside the screen: the owner's spikes/mcp-judge arm E run (fa3a80fa, 21:45:38 to 21:47) was grading on the same
stack at the same time. The screen's own finds report `judge_ran: false` throughout (`judge_never_ran`,
`gate_never_judge`). The run is not repeated, because the outcome cannot change: the selection is deterministic,
and every finalist already fails a guard (below).

**(A) MCP: no candidate.** Shipped c000: train 39 of 60, holdout 17 of 30, 90-question gold-page recall 56.

| finalist | knobs changed | train | holdout (gains/losses) | net ≥ 3 | type guard | tutor guard | candidate |
|---|---|---|---|---|---|---|---|
| c015 | owner card_context off, candidates 30, L1 600, weight 0.25, ratio 2 | 44 | 18 (2/1) | no | ok | fails (31 < 37) | no |
| c037 | owner card_context off, candidates 20, L1 800, weight 0.25, ratio 2 | 44 | 19 (4/2) | no | ok | fails (31 < 37) | no |
| c074 | owner card_context off, candidates 10, L1 800, weight 1.0, ratio 4 | 42 | 21 (5/1, p 0.22) | yes | ok | fails (27 < 37) | no |

- All three finalists turn owner `card_context` off. The arm E grader run of the same evening
  (spikes/mcp-judge RESULT.md, Arm E grader results) found that cards without context lose sufficiency (E0 24 vs V0
  30). So even c074's holdout recall gain (+4 net) is not evidence of better answers.
- The 90-question numbers (62 to 63 against 56) reuse the train questions and are descriptive only.

**(B) Tutor: no pass.** Shipped `e` reproduces tutor-sources exactly (37 of 40, 13 less-gold), so the stack did
not drift. No fill and no finalist meets T1: the best are `e` (37, 13 less-gold) and `g` (36, 14). The finalists
with fill `e` fall to 27 to 31.

**Decision:** no candidate, no screen result, and no spec change. The free gold-page metrics are exhausted as a
selection signal for `card_context`, because the graded run contradicts them.
