# Spike retrieval-search — a systematic search of the retrieval policy on free metrics (owner-run)

**Status: pre-registered 2026-12-01, not run.** Everything below the results heading is empty until the owner runs
it.

**Question.** spikes/prefix-find (arm E) and spikes/tutor-sources each tested one hand-picked variant. Is there a
retrieval policy, made only of knobs the shipped `find` already reads, that beats the shipped one on the free
metrics? The search must not overfit the small question sets.

**Cost: 0 USD, 0 model calls.** Every find is the shipped `find` with judge None under the shipped `never_judge`
gate. The run is invalid unless the `agent_spend` ledger has the same row count and sum before and after, every
find says `judge_ran: false` and `judge_skip: gate`, and nothing is degraded.

## Objectives (free)

- **(A) owner / MCP channel at 2,000 tokens.** Primary: gold-page recall on the 90 brain-eval-v1 questions (a card
  on a gold page). Reported: cards and tokens per answer. The finds run on the **owner** channel at budget 2,000, the
  MCP stand-in of spikes/judge-gate and prefix-find. The `mcp` channel itself cannot serve this material's L1 cards
  (personal-use, FR-SEARCH-30). The owner and mcp routes are identical in policy.json, so a pick carries over to
  the `mcp.*` routes.
- **(B) tutor channel.** On the 40 VEC-TUTOR-7 questions, through the tutor's own retrieval (spikes/tutor-sources'
  `one`): `gold_in_sources`, the number of P2's 34 found questions with less gold-page text than P2, and gold-page
  bytes. Caps stay at the shipped 21,000 / 29,000 bytes. All four fills of tutor-sources are measured: `e`
  (shipped rule (e)), `g`, `w3` and `W`.

## Knobs: what the shipped find reads under never_judge

Read from server/src/reader/search/find.py, corpus.py, store.py, cards.py, opening.py and greedy.py (branch
V/wave3). Ranges are from policy.schema.json.

| knob (policy.json) | schema range | read where | searched values (shipped in bold) |
|---|---|---|---|
| `channels.owner.card_context` | bool | Book.span_card: the context on L1 cards counts toward the card cost | **true**, false (arm E) |
| `routes.owner.*.rrf` | bool | store.candidates: dense only, or dense + FTS through weighted RRF | **false**, true |
| `rrf_k` | 1–1000 | the RRF constant, used only when rrf is on | 20, **60**, 120 |
| `w_dense` | (0, 100] | the RRF dense weight, used only when rrf is on | 1, 2, **5**, 10 |
| `candidates_max` | 1–50 | the dense / FTS SQL limit and the pool cap | 10, 20, 30, 40, **50** |
| `card_budgets.L1` | 1–10^6 tokens | the L1 cut, so each card's cost | 300, 400, 500, **600**, 800 |
| `objective.relevance_weight` | 0–100 | greedy objective: each card's relevance element | 0.25, 0.5, **1**, 2, 4 |
| `objective.lexeme_weight` | 0–100 | greedy objective: query lexeme coverage | 0, 0.5, **1**, 2 |
| `objective.identifier_weight` | 0–100 | greedy objective: identifier coverage | 0, 1, **2**, 4 |
| `routes.tutor.*.rrf` | bool | as above, on the tutor channel (B only) | **false**, true |

When rrf is off, `rrf_k` and `w_dense` stay at their shipped values, so configs that differ only in unread values
collapse. `candidates_max`, `rrf_k`, `w_dense`, `card_budgets.L1` and `objective` are global, so they also change
the tutor's finds. That is why the tutor guard below exists.

**Not searched, and why:**
- Fixed by the task: channel budgets. `mcp` / `owner` at 2,000 are ADR-0039 B9's target, and `tutor` already sits
  at its `budget_max` of 21,000. The gate also stays `never_judge` (zero credit).
- Read only on the judged path: `expand_cap`, `expand_per_card`, `expand_decay` (neighbour expansion),
  `preselect_factor`, the route `layers` beyond L1, `judge.*` and `thresholds`. Under `never_judge`,
  `find.separated` is true, so step 5 is skipped (`skip = gate`). Candidates come only from L1 hits, and step 7
  selects from the merged pool. Without a judge, `preselect_factor` never changes the output, because step 7
  ignores the preselection when nothing is kept.
- Never read: `same_point_tau` (the Links port is `no_links` until SRV-KB) and `l5_boost` (copied into `Route`,
  used nowhere).
- Not retrieval knobs: `k_max` and `budget_min` (request validation), and `open_depth_max`, `quote_*` and
  `walk_quote_fraction_max` (open / walk).

**Follow-ups that need code (not searched):**
1. Neighbour expansion without a judge, so that `expand_*` act under `never_judge`. That is a find.py change to
   FR-SEARCH-24 step 5.
2. A `rerank` dimension (on / off, depth). driver.py carries the hook: knob `rerank`, whose only value today is
   None (off), and `rerank()`. The reranker spike adds its values there and to `GRID`.

## Split (fixed before any run)

- Seed **20261201**. Per question type (exact, fact_check, thematic), the ids are sorted by
  `sha256("20261201:" + id)`. The first 10 are **holdout**, the next 10 are **rung 0**, and the last 10 are
  **rung 1**. Train is rung 0 + rung 1 (60 questions, 20 per type). The split comes from `analyze.py --split`,
  which is deterministic and asserted in `--self-test`.
- holdout (30): f01 f04 f10 f13 f14 f19 f20 f21 f26 f28 q03 q10 q11 q15 q16 q22 q28 q30 v07 v09 v19 v20 v22 v24 v25
  v26 v32 v33 v34 v40
- rung 0 (30): e01 e02 f02 f06 f07 f08 f15 f17 f18 f22 f24 f27 q02 q20 q23 v10 v11 v12 v13 v14 v15 v17 v18 v21 v27
  v31 v35 v36 v38 v39
- rung 1 (30): e03 e04 f03 f05 f09 f11 f12 f16 f23 f25 f29 f30 q12 q18 q26 q27 q29 t01 v01 v02 v04 v05 v06 v08 v16
  v23 v28 v29 v30 v37
- The holdout's gold pages never enter the worker: `analyze.py --driver-input` removes them, and the holdout is
  scored on the host.
- The 40 tutor questions are holdout as a whole. Only the shipped config, the 3 finalists and the tutor-only rrf
  config touch them, once each.

## Method

One `docker compose exec -T worker python -c "$(cat driver.py)"`, one process. Each config is an in-memory copy of
the shipped policy (`dataclasses.replace(policy, data=…)`, as in e_driver.py), validated by policy.schema.json
and the loader's `_check`. Nothing on disk changes.

The process holds these caches:
- query embeddings and span candidates, keyed by (query, limit, fusion knobs), by wrapping `store.embed_query`
  and `store.candidates`;
- the pack's Book, loaded once and copied per config with that config's policy (the knobs searched are read at
  call time);
- one find per (config, question).

All finds must share one `brain_version`, a single index state.

**Configs, 101 at most** (`run.sh --dry-run` prints the plan):
- the shipped config;
- 20 one-knob variants: every non-shipped value of every knob above except `rrf_k` and `w_dense`; arm E is one of
  them;
- 79 distinct uniform random draws over the grid, `random.Random(20261201)`;
- 1 tutor-only config: tutor routes with rrf on, everything else shipped.

**Successive halving, (A) at 2,000 tokens:**

| step | configs | questions | finds |
|---|---|---|---|
| rung 0 | the 100 searched configs | rung 0 (30) | ≤ 3,000 |
| rung 1 | the top 32 and shipped | rung 1 (30), so each has all 60 train | ≤ 990 |
| finalists | the top 3 on the 60 | — | — |
| holdout | shipped + the 3 finalists | holdout (30) | ≤ 120 |
| tutor | shipped + finalists + tutor-only config | the 40, fills e g w3 W | ≤ 200 |

- At most **4,310 finds**. At the measured ~0.2 s per in-process find that is about 15 minutes. A hard stop at
  **1,800 s** makes the run invalid (`timeout`).
- **Ranking (train only):** more gold-page hits, then fewer knobs changed from shipped, then the config id.
  Shipped is always measured as the reference but is never a finalist. `analyze.py` re-derives both rungs from
  the rows and requires the same finalists (`selection_reproduced`).

Outputs hold config knobs, card ids (locators carry pages), token estimates, counts, flags and byte sizes. They hold
no question, card, span, prefix or model text. OUT must be outside the repository.

## Pre-registered decision rules

**(A) MCP / owner pick.** A finalist F passes only if all of these hold:
1. **holdout gain not negative:** F's gold-page hits on the 30 holdout ≥ shipped's;
2. **no type loses on holdout:** for each type, losses − gains < 2 against shipped;
3. **significant on the 90:** gains > losses against shipped, and the exact two-sided McNemar p, Holm-adjusted
   over the 3 finalists, is < **0.05**;
4. **tutor guard:** on the 40 with fill `e`, F's `gold_in_sources` ≥ shipped's, F's count of
   less-gold-than-P2 questions ≤ shipped's, and the caps hold. A config that changes only owner knobs passes this
   by construction.

The pick is the first passing finalist in train order. If none passes, there is no pick. Condition 3 includes the
train questions, so it is biased toward the finalists; conditions 1 and 2 are the guard against that bias.

**(B) tutor pick.** This is over the configs measured on the 40 (shipped, finalists, tutor-only rrf) × fills
{e, g, w3, W}. A pair passes T1 (the bar of spikes/tutor-retrieval, prefix-find and tutor-sources) if:
- `gold_in_sources` ≥ 37 of 40;
- at most 2 of P2's 34 found questions get less gold-page text than P2;
- sources JSON ≤ 21,000 B and prompt ≤ 29,000 B on every question.

The pick is the passing pair with the fewest changes: the config's knobs changed plus the fill's changes (e 0,
g 1, w3 2, W 2). A tie goes to more gold-page bytes over the 40. If none passes, there is no pick. Shipped + `e`
passing would mean the stack drifted since tutor-sources (37, 13 less).

**What a pick leads to.**
- An (A) pick that changes only policy.json values is a SRV-SEARCH spec change (policy values plus VEC pins).
  `deep-reviewer` must approve it first, then Red / Green.
- If the pick changes a global knob, the tutor's finds change too. The (B) results report that, and a paid P3
  tutor bench re-checks grounding.
- A (B) pick is a SRV-TUTOR / SRV-SEARCH spec change on the same path, followed by the paid P3 bench (~$1.1).
- No pick: nothing changes, and the follow-ups above stay the levers.

## Owner command

```bash
bash spikes/retrieval-search/run.sh --out ~/reader-live/retrieval-search-$(date -u +%Y%m%dT%H%M%SZ)
```

- `--dry-run` prints the split and the plan and touches nothing.
- `--project` names a compose project other than `reader`.
- The summary is in `OUT/summary.json`. The exit code is 0 only when the run is valid.

## Results

Not run yet.
