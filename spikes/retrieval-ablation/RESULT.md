# Spike retrieval-ablation — RESULT (free arms 2026-11-26, paid arms 2026-11-26..28, decisions 2026-11-29)

**Question (ADR-0039 B10; docs/plans/adr-0039-execution.md V.spike.retrieval-ablation):** which retrieval steps earn
their place on one source.

## Decisions (ADR-0039 B10: keep a step only if its gain on its question type is significant, exact McNemar p < 0.05)

Sufficiency is judge.eval (Sonnet 5.5) on the top 10 cards; recall@10 on gold pages; 30 questions per type.

| Step | Recall@10 (exact / thematic / fact-check; gains/losses, p) | Sufficiency (same) | Decision |
| --- | --- | --- | --- |
| Context prefixes (V0 → V1), FR-INGEST-47 | 3/0 p 0.25 · 3/0 p 0.25 · 1/1 p 1.0 | 2/1 p 1.0 · 1/1 p 1.0 · **8/0 p 0.0078** | Passes B10 on fact-check (net 8); **deferred, not built now** (owner) |
| L2 summaries (V1 → V2), FR-INGEST-48 | 0/0 · 0/0 · 0/0 | 1/0 · 1/0 · 0/0 | **Dropped** |
| `form` filter (V0 → V3) | 0/0 · 0/0 · 1/0 | 1/0 · 0/0 · 3/0 p 0.25 | **Dropped** |
| RRF hybrid, w 5 (V0 → H) | 0/1 · 0/1 · 1/1 | 1/1 · 0/0 · 3/1 p 0.625 | **Dropped**, stays off |
| Exact scan vs HNSW | vector step p95 31.35 ms at 9,104 spans (≤ 150 ms) | — | **Exact scan stays** |
| Fact-check route (spans + prefixes, top 10) vs whole-section (whole-chapter proxy) | — | route 27, baseline 30 of 30; 0/3, p 0.25, **net −3** | **Rule not met**: `section` stays (owner confirmed) |

- **Prefixes:** cost per pack **$4.7897** (9,104 spans; 9,158 Haiku calls incl. 84 failed; ≈ 72 min of runs at
  concurrency 4) plus the span re-embedding (30.1 min, local, free); `budgets.index_usd_per_pack` would be
  **$5.75** (cost + 20%, B7). **Deferred, not built now (owner, 2026-11-29):** the gain is on fact-check
  sufficiency, which counts only through the fact-check route, and the route was not adopted; for search and the
  tutor it is unproven (thematic 3/0 and 1/1, p 0.25 and 1.0). Revisited together with the route after V.kl-live
  (task V.kl-prefixes; draft revision on branch V/kl-prefixes). The summaries overlay is dropped.
- **Fact-check route:** not significantly worse, but worse by a net 3 of 30, above the allowed 2, so SRV-PIPELINE's
  `fact_source` stays `section` (B10, decision 22): sufficient 27 vs 30 of 30; claim verdict correct 29 vs 30; cost
  per check ≈ $0.0067 (route, 1.3 k-token cards) vs $0.063 (whole chapter, ≈ 31 k tokens). Rule applied, owner
  confirmed (2026-11-29); recorded in `docs/progress.yaml` `owner_review.closed`.
- **Unblocks:** V.kl-ingest-packs (SRV-INGEST deletes FR-INGEST-48 and its overlay kind; FR-INGEST-47 waits with
  V.kl-prefixes); V.kl-search-find (no RRF, no form filter in the routes, exact scan); V.spike.judge-gate (no
  longer waits on this spike; still needs the judge slots and lane). V.kl-pipeline-checks' route mode (FR-PIPELINE-26) is
  deferred, not built; revisit after V.kl-live.
- **Spend:** $10.1418 of the owner's $12.51 from `test_budget_usd`, every paid run by the owner through `paid.sh`:
  stage1 $0.4493, prefixes $4.3404, summaries $0.4545, judge $3.0021, factcheck $1.8955.

Free arms below were measured first with no model call; the paid arms follow in the order they ran.

## Method

- **Spans.** The pilot PDF (sha256 `61e8d4c3…c9e2b2`) re-converted on the host with the stack's own pinned
  converter (`reader.ingest.host.convert`, docling 2.151.1+r2, the `+r2` converter venv and models of `reader-ingest
  --setup`) into the gitignored `data/spikes/retrieval-ablation/convert/out`. Same artifact as the stack's
  `material_spans`: 9,463 spans, 494 outline entries (bookmarks), code line 360/10/7/0, `spans_sha256 8b1b3db9…`
  (V.live recorded 9,463 spans, 494 outline entries and the same code line). 702 s wall, peak RSS 4.36 GB. The
  owner's stack and database were not touched.
- **Variants** (recall@10: a question hits when any of the top 10 results' pages is a gold page):
  - `C_chunks`: today's reference: `search/chunking.py` `chunk_spans` (loaded from the repository file) over every
    span, 1,200/200/80 characters → 2,247 chunks; dense top 10.
  - `V0_spans`: one Docling element per span (B1); the 359 spans with empty text (figures without caption,
    undecoded formulas) cannot be embedded and are not indexed → 9,104 spans; dense top 10.
  - `V3_form`: `form` by rule from span kind (B3): text and list_item → prose, code → code or test_vector (≥ 32
    non-space characters, ≥ 60% hex digits), formula, table, figure; a heading is structure (L2) and has no form.
    Route filter from the B6 table: exact and fact-check keep {prose, code, test_vector, formula, table};
    thematic has no form filter. Declared in `analyze.py` before any result was computed.
  - `H_w5` / `H_w1`: RRF over dense top 50 and the full-text list, exactly as SRV-SEARCH builds it (OR of the
    query's russian lexemes, `ts_rank_cd`, top 50; `search/fusion.py` rrf, k = 60) with w_dense 5 (today's
    `params.W_DENSE`, primary) and 1 (equal weight). `V3H_*`: the same after the form filter.
  - `V0_spans_eqchars` (informative, not a B10 variant): spans in dense order until they hold as many characters
    as that question's top 10 chunks.
- **Embedding.** The embed service's own image (`reader-embed:local`) and encoder class (`SentenceEncoder`,
  BAAI/bge-m3@5617a9f6, CPU fp32, max_seq_length 1,024, normalised), one `encode` per batch of 8 in seq order
  as the `search.embed` job sends them; a new container with `--network none`, Docker VM 13 CPUs, 13 torch threads.
- **Latency.** A throwaway `pgvector/pgvector` container (pgvector 0.8.7, Postgres 18.7, digest pinned in
  `run.sh`, `--network none`, cluster on tmpfs, default `shared_buffers` as in the stack): the vector step alone,
  `SELECT seq FROM vec ORDER BY embedding <=> q LIMIT 50` (the candidate count), timed inside plpgsql, 90 queries ×
  5 repetitions after one warm-up pass. HNSW with the defaults (m 16, ef_construction 64); the plan files confirm a
  sequential scan for exact and an index scan for HNSW.
- **Statistics.** Exact two-sided McNemar on the discordant questions, stdlib (`math.comb`), per question type
  (30 each), as B10 states.
- **Copyright.** Book text exists only in memory and in the gitignored `data/`. `results/*.json` hold ids, page
  numbers, counts and numbers. Run: `bash spikes/retrieval-ablation/run.sh data/spikes/retrieval-ablation/convert/out`.

## Results: recall@10, hits of 30 per type (`results/recall.json`)

| Variant | exact | thematic | fact-check | all (90) | mean chars in top 10 |
| --- | --- | --- | --- | --- | --- |
| C_chunks (today) | 27 | 20 | 29 | 76 | 10,454 |
| V0_spans | 25 | 17 | 29 | 71 | 2,750 |
| V3_form | 25 | 17 | 30 | 72 | 3,509 |
| H_w5 (spans + RRF) | 24 | 16 | 29 | 69 | 4,196 |
| H_w1 | 24 | 17 | 28 | 69 | 9,620 |
| V3H_w5 | 23 | 16 | 30 | 69 | 4,744 |
| V3H_w1 | 23 | 17 | 28 | 68 | 9,884 |
| full text alone | 17 | 5 | 18 | 40 | 15,971 |
| V0_spans_eqchars (informative) | 30 | 23 | 30 | 83 | 11,705 |

No full-text list was empty (0 of 90).

## McNemar between neighbouring variants (`results/mcnemar.json`)

Gains / losses are discordant questions (new hit, base missed / base hit, new missed).

| Base → new | exact: g/l, p | thematic: g/l, p | fact-check: g/l, p |
| --- | --- | --- | --- |
| C_chunks → V0_spans | 1/3, 0.625 | 1/4, 0.375 | 1/1, 1.0 |
| V0_spans → V3_form | 0/0, 1.0 | 0/0, 1.0 | 1/0, 1.0 |
| V0_spans → H_w5 | 0/1, 1.0 | 0/1, 1.0 | 1/1, 1.0 |
| V0_spans → H_w1 | 0/1, 1.0 | 2/2, 1.0 | 1/2, 1.0 |
| V3_form → V3H_w5 | 0/2, 0.5 | 0/1, 1.0 | 0/0, 1.0 |
| V3_form → V3H_w1 | 0/2, 0.5 | 2/2, 1.0 | 0/2, 0.5 |
| C_chunks → V0_spans_eqchars | 3/0, 0.25 | 4/1, 0.375 | 1/0, 1.0 |

No comparison is significant (all p ≥ 0.25).

## Vector step and re-embedding (`results/latency.json`, `results/projection.json` `embed`)

| Vector step, 9,104 spans, LIMIT 50 | p50 ms | p95 ms | max ms | overlap with exact top 10 / top 50 |
| --- | --- | --- | --- | --- |
| exact (sequential scan) | 26.44 | 31.35 | 41.22 | 1 / 1 |
| HNSW ef_search 40 (default) | 0.63 | 0.98 | 1.67 | 0.967 / 0.810 |
| HNSW ef_search 100 | 1.13 | 1.41 | 1.98 | 0.986 / 0.975 |

Table 117.1 MB, HNSW index 68.4 MB, built in 3.35 s. The 150 ms threshold applies to this vector step alone; the
6.6 ms measured earlier was 2,285 chunks, the 173 ms end-to-end search p95 is a different quantity.

| Re-embedding (13 CPUs, batches of 8) | texts | wall | texts/s |
| --- | --- | --- | --- |
| spans (V0) | 9,104 | 1,607.6 s (26.8 min) | 5.66 |
| chunks (today) | 2,247 | 1,125.2 s (18.8 min) | 2.00 |

Query embedding: 111 ms mean per question. 72 spans exceed 1,200 characters (today's `MAX_PASSAGE_CHARS`, so the
embed service's limit must rise for span-level vectors) and 1 exceeds 1,024 bge-m3 tokens (truncated).
Span sizes: mean 223 characters (p50 129, p95 654), about 89 Claude tokens at the mean; bge-m3 mean 54 tokens.

## Decisions for the free arms (B10 rule: keep a step only if its gain is significant, p < 0.05)

1. **`form` filter: not kept.** Net 0, 0 and +1 of 30 (p = 1.0 on every type). It only drops headings and
   uncaptioned-figure spans from exact and fact-check routes, which rarely reach the top 10 anyway.
2. **RRF hybrid on spans: not kept; stays off on every route.** w 5: net −1, −1, 0; w 1: net −1, 0, −1; after the
   form filter up to −2. Same direction as the chunk measurement (24 vs 27 of 40). Full text alone gets 40 of 90.
3. **Vector step: exact scan stays.** p95 31.35 ms ≤ 150 ms at 9,104 spans. HNSW is 30× faster but loses recall
   (top-50 overlap 0.81 at the default ef_search), which the rule does not need to buy yet. At linear growth the
   exact p95 reaches 150 ms near 44,000 spans, about 4–5 books of this size.
4. **V0 spans vs today's chunks: no significant difference** (net −2, −3, 0; p 0.625, 0.375, 1.0), while the top
   10 spans carry 3.8× less text. With the same amount of text, spans hit 83 of 90 against 76 (net +3, +3, +1;
   not significant). This is not a B10 "step" (spans are B1's decision), so the rule neither keeps nor drops it;
   the owner should know that at 10 cards the thematic route sits 3 questions below today's chunks.
5. **What recall can still decide.** V0 misses 5 exact, 13 thematic and 1 fact-check question. A significant gain
   needs a net of at least 6, so by recall@10 a context prefix or an L2 summary can be kept **only on thematic**;
   on exact (5–0 gives p = 0.0625) and fact-check it cannot pass whatever its effect. Sufficiency from the judge is
   the only measure that can keep them there.

## Paid arms: cost projection only (`results/projection.json`)

Prices from `server/src/reader/agent/pricing.yaml` (Haiku 5.5: input 0.10, output 0.50, 1-hour cache write 0.20,
5-minute write 0.125, cache read 0.01 USD per million; Sonnet 5.5 2.00 / 10.00; Opus 5.5 4.00 / 20.00), Decimal,
quantised to micro-dollars with ROUND_HALF_UP as `pricing.micro`, each call priced on its own (the >100k tier is
per request; the largest prefix call is 45,691 tokens, below it).

Inputs: real span and chapter sizes from the artifact; Claude tokens = 0.398 × characters (`spikes/compile-cost`:
L02's 60,034 characters ≈ 23,900 tokens), which puts the book at about 808,000 tokens and a chapter at 20,100–45,200;
410 CLI overhead tokens per call (`spikes/tutor-call`, custom system prompt); instruction sizes are assumptions
(prefix 120, summary 150, judge 600 tokens; judge output 200). Chapters are the 23 "Глава N" bookmarks; 705 spans
outside them are one more group with a mean-chapter context (≈ 35,100 tokens; their own text is 188,492 characters,
228,699 bytes, ≈ 75,000 tokens by the 0.398 ratio, which the runner sends as that group's context: 705 cache reads of ≈ 40,000 more tokens each add
≈ $0.29, so the `prefixes` stage projects ≈ $3.63 against its $4.01 cap). Wall time at 1.82–2.10 s per Haiku call, sequential.

| Arm | Calls | Input tokens | Output tokens | USD | Wall time |
| --- | --- | --- | --- | --- | --- |
| Context prefixes, whole book, chapter context, **no caching** | 9,104 | 305.6 M | 0.46–0.91 M | 30.79–31.02 | 4.60–5.31 h |
| Context prefixes, whole book, chapter cached (1-hour write, as the CLI writes) | 9,104 | 305.6 M (≈ 98% cache reads) | 0.46–0.91 M | **3.50–3.73** | 4.60–5.31 h |
| same, 5-minute cache write | 9,104 | | | 3.45–3.67 | |
| Prefixes, 2 chapters first (6 and 13: most questions, 13 of 90), cached 1 h | 822 | 32.7 M | 0.04–0.08 M | **0.37–0.39** (uncached 3.29–3.31) | 25–29 min |
| L2 summaries, one per outline node + root (379 leaf, 88 inner, 27 level-1) | 495 | 1.20 M | 0.07 M | **0.16** | 15–17 min |
| judge.eval sufficiency, Sonnet 5.5, 6 variants (C, V0, V3, H_w5, V1, V2), identical top-10 sets judged once | 477 | 1.49 M | 0.10 M | **3.94** (Opus 7.87) | not measured for Sonnet |
| Fact-check route vs whole-section baseline: 30 judge calls with the question's chapter, Sonnet 5.5 | 30 | 0.98 M | 0.006 M | **2.02** (Opus 4.04) | not measured |

Prefix output is the B1 range 50–100 tokens. Without caching the prefixes alone exceed what is left of the test
budget, so caching is a condition, not an optimisation: the chapter must be the leading, byte-identical part of
every call's prompt, and the 2-chapter stage checks that the CLI actually reads it from cache across processes
(compile-cost run 2 observed such a cross-process hit, with 1-hour writes).

**Initial `index` caps (B7: cost + 20%), provisional until measured:** prefixes $4.48 per pack (3.73 × 1.2), L2
summaries $0.19 per pack.

## Proposed design and spend request

Budget: `test_budget_usd` $30; spent from it $3.2966 (ledger: tutor-call 0.0383, V.live 1.2587 + 0.90 + 1.0870,
V.freshness 0.012588); left $26.70.

Cheapest order that still answers B10, each stage with a stop rule:

1. **Prefixes for chapters 6 and 13** (822 Haiku calls, ≈ $0.39, ≈ 27 min). Record real input, cache-read and
   output tokens, USD and wall time. **Stop and re-ask** (as `paid.py` enforces it): if 3 consecutive later calls
   of a chapter read under 80% of that chapter's context from cache (the stage stops at once), if the stage's cache
   reads over all its calls are under 80% of expected, if a chapter's first call neither writes nor reads a cache, or
   if the stage would pass its cap of projection + 20% ($0.47).
2. **Prefixes for the rest of the book** (superseded by "Stage 1 measured" below: $4.29, cap $4.72) (8,282 calls,
   ≈ $3.63 with group 0's real context, cap $4.01 =
   projection + 10.5%, ≈ 4.2–4.8 h sequential), re-embed (≈ 27 min or
   more, local, free), recall@10 for V1. Needed because the 90 questions cover all 23 chapters.
3. **L2 summaries** (495 calls, ≈ $0.16), recall@10 for V2.
4. **judge.eval sufficiency** on the six variants, Sonnet 5.5 (477 calls, ≈ $3.94): the only measure that can keep
   a prefix or summary on exact and fact-check (Decision 5).
5. **Fact-check route vs whole-section baseline**, Sonnet 5.5 (30 calls, ≈ $2.02). The baseline is a **proxy**:
   the question's whole chapter as one card stands in for today's whole-section fact-check (the lesson's section
   sent to the fact-check stage); the judge's verdict is compared with `claim_holds`. A claim judged `undecided`, or
   none, counts as not correct, and its question as not sufficient unless the judge said sufficient.

**Spend request: approve $12.00 from `test_budget_usd`** for stages 1–5 (projection $9.85 + 20%), leaving $14.70.
Stage 1 alone is $0.50 with margin if the owner prefers to approve in two steps (stage 1 now; stages 2–5 after its
measured numbers). Every stage's spend goes to `budget.ledger`.

## Stage 1 measured (owner's run, 2026-11-26; `results/paid/stage1/`)

| Measure | Projected | Measured |
| --- | --- | --- |
| Calls, chapters 6 and 13 | 822 | 822 (0 failed, 0 empty, full coverage) |
| USD | 0.37–0.39 | **0.4493** (SDK 0.44929147; recomputed from tokens with pricing.yaml 0.449298) |
| USD per call | 0.00045–0.00048 | 0.000547 |
| Cache reads / expected | ≥ 80% | 31,080,627 / 31,397,244 = **0.9899** |
| Cache writes | ≈ 80,000 (2 chapters) | 463,399 |
| Output tokens | 41,100–82,200 | 91,282 (111 per call) |
| Uncached input tokens | ≈ 73,000 | 1,644 |
| Chapter context, tokens per character | 0.398 (L02) | 0.392 (ch. 6), 0.382 (ch. 13) |
| Wall per call, p50 / p95 | 1.82–2.10 | 1.71 / 2.31 s |
| Run wall, concurrency 4 | 25–29 min sequential | 367 s (0.447 s per call) |
| HOME left per call | — | 40 bytes (0.36 MB over 9,104 calls; tmpfs check passed) |

**Why it cost 15% more.** The CLI also writes the span (the user message) to the 1-hour cache, so the span is billed
at the write rate (2× input) instead of as plain input (1,644 uncached input tokens in total), and the prefixes
average 111 output tokens, above B1's 50–100. The cache itself works: 99% of the chapter context was read.

**`prefixes` re-projected from stage 1** (per chapter: one write of the chapter at the measured 0.387 tokens per
character, later calls read it at the cache rate, plus the measured $0.000150 per call of span write and output;
group 0 with its own 228,699-byte context): **$4.29 for 8,282 calls, ≈ 62 min at concurrency 4 (≈ 4.05 h
sequential at the measured 1.76 s mean)**. That was above the stage's $4.01 cap (the stage would have stopped at
about 93% coverage). The whole-book prefix cost becomes $0.45 + $4.29 = **$4.74 per pack**, an initial `index` cap
of **$5.69** (+20%).

**Owner decision (2026-11-27):** the paid-arm total is raised from $12.00 to **$12.51**, the `prefixes` cap from
$4.01 to **$4.72** ($4.29 + 10%), other caps unchanged, because stage 1 measured +15% from the CLI's cache writes
of each span at 2× the input price. Stage 1's $0.4493 + the caps of the four remaining stages = $12.51.

## `prefixes` run 1 (owner's run, 2026-11-27; `results/paid/prefixes/`): stopped, diagnosed, fixed

Exit 3 after 3,992 of 8,282 calls (chapters 0–10 done, 7 calls of chapter 11), 1,929.6 s at concurrency 4 (0.483 s
per call), p50 1.59 s, p95 3.83 s per call.

1. **Cost: $2.1445 is the billed figure** (the SDK's sum 2.14448713, rounded half-up to 4 decimals as the ledger
   rows are; at micro-dollars, ROUND_HALF_UP, 2.144487). Recomputing every row from its tokens at pricing.yaml's
   base Haiku rates gives the same 2.144487. The runner's $2.8368 was a bug in its cross-check: the CLI's usage is
   a sum over all API requests of one call, and 67 group-0 rows, 59 continued to 4 requests (≈ 167,000 cache-read
   tokens = 4 × ≈ 42,000) and 8 to 3 requests (≈ 126,000), passed 100,000 only as sums; the check applied the
   above_100k tier (5×) to them, $0.69 too much. Each request stayed under 100,000. Fixed: a summed usage is priced
   at the base tier, as `pricing.cost(summed=True)` does with `rates(model, 0)`; paid.py separately stops a stage
   whose per-request context estimate passes 100,000.
2. **54 failed calls**, all `ResultError`, all in group 0 (front and back matter; rows 42–681 of the run, spread
   over the group rather than clustered in time), each continued to 4 requests with 1,200 output tokens, and all
   billed ($0.145 together; tokens present). They were not long answers: 50 of the 54 stored no answer of the
   model but the same 155-character text, the other 4 short texts; their spans are 1 to 112 characters (one
   12,847), 34 text and 20 heading spans. Where the ≥ 1,200 output tokens went is **not measured** (no answer text
   was kept and the CLI reports no per-request detail). The old code stored those texts as prefixes. Now a span
   whose latest call failed is not done; on resume such spans run **last**, after every span never tried, so they
   cannot hold up chapters 11–23; a second failure records `prefix: none` (the span keeps its titles-only context,
   the ADR-0039 B7 caps rule) and does not count towards the stop after 3 consecutive errors. The output cap stays
   300, as in run 1: a higher cap has no measured basis.
3. **Chapter 11's "cache misses" were false.** Its first call was continued once (374 output tokens): request 1
   wrote the context (20,425), request 2 read it (20,060), and the summed usage made the expected context 40,485.
   The next six calls read 19,669 each, which is the whole context, but under 80% of the doubled number. Not a TTL
   expiry, eviction, concurrency or a changed context. Fixed: the context is never a sum. A chapter with earlier
   successful rows reuses their modal cache read (group 0: 41,839–42,231; chapter 11: 19,669); otherwise a cold
   first call (one that wrote at least half the chapter's estimated tokens) gives its write, whatever its number of
   requests, and a warm first call gives the modal cache read of the next 3 calls. The 100,000 stop applies to that
   value. A read counts at most once per call in the stage ratio (whose 1.0655 was inflated the same way).
   `dry_run.sh` covers cold first calls continued to 2, 3 and 4 requests and a warm one continued to 3.
4. **Remaining work at the measured cost:** 4,290 spans of chapters 11, 12 and 14–23 (12 chapter-first cache
   writes included; per call the chapter read at the measured 0.4005 tokens per character plus $0.000145 of span
   write and output) ≈ **$2.18**, then the 54 retries with group 0's cache write: ≈ $0.04 if they succeed,
   ≈ $0.15 if each is continued to 4 requests again (run 1's premium, $0.0027 per call). **≈ $2.22–2.33, ≈ 35 min**
   at concurrency 4. The stage cap leaves $4.72 − $2.1445 = $2.58, a margin of ≥ 10%; spent so far $2.5938, and
   with the other caps the total stays at $12.51. Checked without spend: the fixed `paid.py` resumed a copy of this
   run's real `calls.jsonl` and prefixes against the stub CLI (`--network none`): 4,344 calls in the order
   chapters 11, 12, 14–23, then group 0, the 54 retries as the last 54 calls; all 9,104 indexed spans done, cache
   ratio 0.9952, no stop, exit 0. `dry_run.sh` (38 of 38) also makes run 1's 54 spans fail every time (the stub
   gets their sha256 prefixes, not their text): the stage completes in one run, each is retried once after every
   other span and ends as `prefix: none`. To keep such clusters from stopping a stage, it now stops after 10
   consecutive failed calls instead of 3 (at most ≈ $0.03 on a systemic failure); calls without a reported cost
   still stop it after 3.

## `prefixes` run 2 (owner's run, 2026-11-27): stage complete

| Measure | Value |
| --- | --- |
| Calls this run | 4,344: 4,290 never tried (chapters 11, 12, 14–23, then group 0) + 54 retries of run 1's failures, last |
| Stage coverage | 8,282 of 8,282 stage spans; the book's 9,104 indexed spans all done (stage 1 + prefixes) |
| `prefix: none` | **30** spans, all in group 0: retries that failed again (titles-only context); 24 of the 54 retries succeeded |
| Failed calls, stage | 84 = run 1's 54 + run 2's 30 retries (all `ResultError`, group 0); no failure in chapters 1–23 |
| USD | run 2 **$2.19591864** (projected $2.22–2.33); stage total $4.34040577, recomputed from tokens $4.340415 |
| Cache reads / expected, stage | 271,921,823 / 275,073,322 = **0.9885** |
| Wall | run 2 2,000.4 s at concurrency 4 (0.46 s per call); per call p50 1.63 s, p95 2.45 s |

**Whole-book context prefixes (one pack): $4.7897** (stage 1 $0.4493 + prefixes $4.3404) for 9,104 spans and
9,158 calls (822 + 8,336, of which 84 failed), about 1 h 12 min of runs at concurrency 4 (367 + 1,930 + 2,000 s);
sequential at the measured p50 that is about 4.2 h. Initial `index` cap per pack for prefixes (B7, cost + 20%):
**$5.75**. Paid so far $4.7897 of the $12.51 total ($7.72 left); caps left: summaries $0.19, judge $4.73, factcheck $2.42.

**Next, in order:** the owner runs `paid.sh summaries`; the agent then runs `v12.sh` itself (free: local
embedding in the embed image with `--network none`, no token, no model call); then the owner runs `paid.sh judge`
and `paid.sh factcheck`.

## `summaries` run 1 (owner's run, 2026-11-27; `results/paid/summaries/`): stopped, diagnosed, fixed

Exit 3, "10 consecutive failed calls", after 23 calls, all leaves (level 4 runs first): 5 succeeded, 18 failed,
$0.02656115 (recompute agrees), output 15,568 tokens, per call p50 8.73 s, p95 18.37 s.

- **What failed:** every failure is `ResultError` with exactly 800 output tokens = 4 × the 200-token output cap
  (`TOKENS["leaf"] × 2`). The answers ran past the cap and the CLI continued each call to 4 requests, then failed it;
  the long wall times are those 4 sequential generations (thinking is off), not thinking. The successes used 158–195
  output tokens (one 476, continued and finished). The text stored for a failure is the CLI's 155-character error
  message (19 words, ASCII, not an answer in the book's language), identical up to its digits (the cap) to the text
  stored for the 54 prefix failures of `prefixes` run 1 (compared by hash, digits masked), whose 1,200 output tokens
  are 4 × that stage's 300 cap: those were the same output-cap continuation, which settles the cause item 2 above
  left unmeasured; the code no longer stores any text of a call whose result is
  not a success.
- **Cause:** the prompt asked for 70 words; this model writes about 3 tokens per Russian word (57 words = 171
  tokens), so a leaf answer of ≈ 210 tokens needed more than the 200-token cap and more than B1's leaf budget of
  100. The runner's caps did not match B1: 200 / 600 / 600 / 1,000 output tokens against budgets of
  100 / 300 / 300 / 500 for leaf / inner / chapter / root, with prompts asking for ≈ 2× the budget.
- **Fix:** the prompt asks for 30 / 90 / 90 / 150 words (≈ 90 / 270 / 270 / 450 tokens, inside the budgets); the
  output cap is 4× the budget (400 / 1,200 / 1,200 / 2,000), so an answer that overruns the asked length still ends
  in one request (the budget is enforced at read time, B1); a node's first failure is retried once after the rest
  of its level (children still before parents), a second failure records no summary (the node is not indexed in
  V2); an empty answer counts as a failed call. `dry_run.sh` reproduces the shape (stub answers longer than the
  cap are continued to 4 requests and fail): 210-token answers fail under the old 200 cap and finish under the new
  caps; answers over every leaf cap stop the stage after 10 in a row.
- **Re-projection:** the original $0.16 priced the input as plain input; the CLI writes it to the 1-hour cache at
  2× (as stage 1 showed), and the measured prompt is ≈ 0.38 tokens per character of a node's text + ≈ 500 tokens of
  overhead. For the 490 remaining calls (1.22 M prompt tokens with the children's summaries, ≈ 72,000 output
  tokens at the budgets): **≈ $0.28**, about 15 min at concurrency 4. The stage cap of $0.19 leaves $0.163, which
  does not fit. **Needed: a summaries cap of $0.36** ($0.28 + 20% + the $0.0266 spent). It fits the $12.51 total:
  spent $4.8163 + summaries $0.36 + judge $4.73 + factcheck $2.42 = $12.33 (prefixes finished $0.38 under its cap).
  Checked without spend: the fixed `paid.py` resumed a copy of run 1's rows against the stub (171-token answers,
  `--network none`): 490 calls (472 new + run 1's 18 failures retried), all 495 nodes summarised, exit 0;
  `dry_run.sh` 40 of 40.
- **Owner decision (2026-11-27):** the summaries cap is raised from $0.19 to **$0.36**; the total stays $12.51.

## `summaries` run 2 (owner's run, 2026-11-27): stopped at the $0.36 cap

| Measure | Value |
| --- | --- |
| Calls this run | 427 (372 leaf, 55 inner at level 3), 465.4 s at concurrency 4; per call p50 1.97 s, p95 15.32 s |
| Nodes done | 405 of 495; 11 with no summary (leaf retries that failed again); 90 left (29 leaf and 33 inner at level 2, 27 level-1, the root) |
| Failed calls | 38 this run, all leaves (answers past the 400-token cap, continued to 4 requests); 56 in the stage; 45 retries (run 1's 18 + 27 new) |
| Output tokens | leaf mean 251 (asked: 30 words, ≈ 90), inner mean 848 (cap 1,200): the model does not keep to the asked length |
| USD | run 2 **$0.32889036**; stage $0.35545151 (recompute 0.355473); mean per successful call: leaf $0.00061, inner $0.00084; a failed leaf $0.0021 |

The re-projection ($0.28) assumed answers at the budgets; the answers are 2.5–3× longer, and 10% of leaves fail at
4× cost. **Projection for the 90 remaining calls** (own text at 0.38 tokens per character + 500 overhead + the
children's measured output tokens, written to the 1-hour cache; output at the measured inner mean of 848 tokens,
leaves 251, root 1,500; plus ≈ 10% of leaves failing once): **≈ $0.10–0.11**, about 3 min at concurrency 4.
Worst case, every non-leaf continued to 4 requests: ≈ $0.23 (none of run 2's 55 inner calls failed).
**Owner decision (2026-11-27): the summaries cap is raised from $0.36 to $0.50**; it leaves $0.1445, so the
projection fits with a margin of ≥ 30%; the total stays $12.51 (spent $5.1452 + summaries' $0.1445 left + judge
$4.73 + factcheck $2.42 = $12.44). Whole-book L2 summaries then cost ≈ $0.46 per pack, an initial `index` cap of
≈ $0.55.

## `summaries` run 3 (owner's run, 2026-11-27): stage complete

103 calls, $0.09906665 (projected $0.10–0.11), 139.5 s; all 495 nodes done, 5 with no summary (failed twice), exit
0. **Whole-book L2 summaries: $0.45451816 per pack** (recompute 0.454549) over 553 calls in three runs; initial
`index` cap per pack (cost + 20%) **$0.55**. Paid so far for the spike: $5.2442 of the $12.51 total.

## V1 (context prefixes) and V2 (+ L2 summaries): recall measured (`v12.sh`, run by the agent, 2026-11-27)

Free and local: the embed service's image and encoder with `--network none`, no token, no model call. V1 embeds
each span as prefix + newline + span text (9,074 spans with a prefix; the 30 `prefix: none` spans keep their own
text); V2 adds one entry per L2 summary (489 of 495: the root has no page and 5 nodes have no summary), whose pages
are the node's own text range.

| Measure | Value |
| --- | --- |
| Re-embedding V1, 9,104 texts | 1,806.8 s (30.1 min; V0's plain spans took 26.8 min), 13 CPUs, batches of 8 |
| Embedding the 489 summaries | 50.4 s |
| Mean characters in the top 10 | V0 2,750; V1 3,346 (spans + prefixes); V2 3,068 (with summary entries) |
| Summary entries in V2's top-10 lists | 70 over the 90 questions; 47 of 90 top-10 lists equal V1's |

| Variant | exact | thematic | fact-check | all (90) |
| --- | --- | --- | --- | --- |
| C_chunks (today) | 27 | 20 | 29 | 76 |
| V0_spans | 25 | 17 | 29 | 71 |
| **V1_prefix** | **28** | **20** | 29 | **77** |
| **V2_summaries** | 28 | 20 | 29 | 77 |

| Base → new | exact: g/l, p | thematic: g/l, p | fact-check: g/l, p |
| --- | --- | --- | --- |
| V0_spans → V1_prefix | 3/0, 0.25 | 3/0, 0.25 | 1/1, 1.0 |
| V1_prefix → V2_summaries | 0/0, 1.0 | 0/0, 1.0 | 0/0, 1.0 |

**Decisions where recall can decide (B10):**
- **Context prefixes on thematic: not significant by recall** (net +3 of 30, p = 0.25; 6–0 would be needed). On
  exact (net +3, p = 0.25) and fact-check (net 0) recall cannot reach significance anyway (Decision 5). Every
  change points up, and V1 now matches today's chunk baseline (77 vs 76 of 90) with a third of its text; whether
  prefixes are kept is left to judge sufficiency, the only measure that can still show a significant gain.
- **L2 summaries: no gain by recall on any type** (0/0 discordant on each): recall drops them; sufficiency decides
  whether the summary cards help an answer even where the gold page was already in the top 10.

## Judge stage: gates and re-projection

The gates pass (`gates.sh`: stage1, prefixes and summaries complete, every span prefixed or `prefix: none`, every
node summarised or none) and `results/topk.json` now holds the real V1 and V2 card sets. Items, deduplicated as
`paid.py` does (one per question and distinct card set; prefixed variants separate): **430** (C_chunks 90, V0 90,
V1 90, H_w5 65, V3_form 52, V2 43), ≈ 1.37 M input tokens at 0.40 tokens per character + ≈ 900 of question, facts,
instructions and CLI overhead each.

Every Haiku stage of this spike showed the CLI writing the whole prompt to the 1-hour cache at 2× the input price.
For the judge that would be Sonnet's $4 per million instead of $2, ≈ **$6.14**, over the $4.73 cap and over what
the $12.51 total leaves. A judge prompt is used once, so `paid.py` now runs the judge and factcheck calls with
Claude Code's `DISABLE_PROMPT_CACHING=1`, and stops a stage after 3 consecutive judge calls that still write over
1,000 tokens to the cache (`dry_run.sh` covers both). **Projection with caching off: ≈ $3.39** at 150 output
tokens per verdict (≈ $5.33 if every verdict used the 600-token cap, which the $4.73 cap would stop first), about
10 min at concurrency 4. **factcheck:** 30 calls, ≈ 0.98 M input tokens, **≈ $2.02** against its $2.42 cap.
Total: spent $5.2442 + judge cap $4.73 + factcheck cap $2.42 = $12.39 ≤ $12.51.

## `judge` run 1 (owner's run, 2026-11-28; `results/paid/judge/`): 409 of 430 verdicts

430 Sonnet 5.5 calls, caching off (0 cache-write tokens), 0 failed calls, 147.7 s at concurrency 4 (p50 1.16 s,
p95 2.67 s per call), **$2.8528** (projected $3.39; mean output 59 tokens). Exit 3 because 21 items have no
parsed verdict (coverage incomplete; no stop).

- **The 21 unjudged items:** every call succeeded (`subtype` success, no error, billed, $0.1558 together); the
  answer could not be parsed. Their answers were 98–284 output tokens against 59 on average, so they hold prose
  around or instead of the verdict; the first parser read the whole answer as JSON and kept no reason, and the
  answer text was not stored, so the exact reason is not known. Spread: 8 exact, 7 fact-check, 6 thematic; by arm
  C_chunks 3, V0 4, V3_form 4, H_w5 8, V1 3, V2 5 (an item can serve several arms).
- **Why the B10 rules cannot be applied on 409 yet:** the paired comparisons lose up to 2 pairs per type, and the
  decisive one is on the edge. Preliminary, on the pairs present (`judge_report.py`, `results/judge.json`): V0 →
  V1 on fact-check is 7 gains, 0 losses over 29 pairs, p = 0.0156; one more pair judged as a loss would make it
  7–1, p = 0.070, not significant. So the missing items can change a decision and are not balanced across arms.
- **Fix and resume:** the parser now takes the first JSON object with a `sufficient` key anywhere in the answer
  (prose or a code fence around it no longer fails), records a `parse_reason` enum for every verdict (no_json_verdict,
  sufficient_not_bool, claim_not_enum, facts_not_ints, ok), and keeps the answer of an unparsed verdict only in the
  gitignored text directory for diagnosis. A resumed `paid.sh judge` judges only items without a parsed verdict
  (the 409 are skipped). Projection: 21 calls, **≈ $0.16** (run 1 spent $0.1558 on them), against $1.88 left in
  the stage cap and $4.41 left of the $12.51 total ($8.0970 spent). `dry_run.sh` 45 of 45 checks, including a
  verdict inside prose and a resume that judges only the unparsed items.
- **Factcheck** is ready (no gate beyond the caps): 30 calls, caching off, ≈ $2.02 against its $2.42 cap; total
  after both: ≈ $10.28 of $12.51.

## `judge` run 2 and `factcheck` (owner's runs, 2026-11-28): complete

- **judge run 2:** the 21 items only, all parsed (`parse_reason` ok for 21 of 21 with the tolerant parser), $0.1493;
  stage $3.002066 (recompute agrees) for 451 calls; 430 of 430 verdicts.
- **factcheck:** 30 Sonnet 5.5 calls, caching off, 0 failures, 14.0 s, **$1.895478** (projected $2.02); 30 of 30
  parsed; every whole-chapter card set judged sufficient, every claim verdict correct (14 holds, 16 fails).

Sufficient answers out of 30 per type (`results/judge.json`):

| Variant | exact | thematic | fact-check | claim verdict correct (fact-check) |
| --- | --- | --- | --- | --- |
| C_chunks (today, 10 chunks) | 23 | 4 | 28 | 29 |
| V0_spans | 17 | 1 | 19 | 25 |
| V3_form | 18 | 1 | 22 | — |
| H_w5 (RRF) | 17 | 1 | 21 | — |
| **V1_prefix** | 18 | 1 | **27** | 29 |
| V2_summaries | 19 | 2 | 27 | — |
| Whole chapter (fact-check proxy) | — | — | 30 | 30 |

Exact McNemar, sufficiency (gains/losses, p): C → V0 1/7 0.0703 · 1/4 0.375 · 0/9 **0.0039**; V0 → V1 2/1 1.0 ·
1/1 1.0 · 8/0 **0.0078**; V1 → V2 1/0 · 1/0 · 0/0 (p 1.0); V0 → V3 1/0 · 0/0 · 3/0 0.25; V0 → H 1/1 · 0/0 · 3/1
0.625; C → V1 1/6 0.125 · 0/3 0.25 · 1/2 1.0; fact-check route (V1) → whole chapter 0/3, p 0.25. Decisions: see the
top of this file.

## Paid runner (approved by the owner 2026-11-26, $12.00 staged; raised to $12.51 on 2026-11-27; the owner runs it)

`paid.sh <stage> [concurrency]` follows `spikes/tutor-call/run.sh`: the Keychain item is piped on stdin into a
hardened container of the compile-cost image (read-only root, cap-drop ALL, no-new-privileges, tmpfs home, 4 GiB,
`timeout -s KILL`), exported only inside its process tree, never printed or written. `paid.py` makes one CLI call
per item with no tools and thinking off. Stages and caps (projection + 20%, except `prefixes`, whose $4.72 is stage 1's measured re-projection $4.29 + 10%):
`stage1` $0.47, `prefixes` $4.72
(refused unless stage1 passed), `summaries` $0.19, then the free `v12.sh` (V1/V2 embedding, recall, `topk.json`),
`judge` $4.73, `factcheck` $2.42; stage 1's spend plus the other caps = $12.51, the owner's total. Gates (`gates.sh`): `prefixes` needs stage1 passed
(not stopped, every stage span prefixed, cache rule met); `judge` and `v12.sh` need stage1, prefixes and summaries
passed, every indexed span prefixed and every outline node summarised; a rerun of a passed stage makes no calls and
stays passed. Inside each concurrency slot, before a call starts, the runner reserves its estimated cost and starts
it only if recorded spend + reservations in flight + the estimate fit the stage cap and what is left of the owner's total, so
a stage makes at most cap / price + concurrency calls. A prefix stage stops after 3 consecutive later calls of a
chapter that read under 80% of its context from cache (calls in flight finish: at most concurrency − 1 more) and
fails if its cache reads over all its calls, all runs, are under 80% of expected (`ctx_expected` per row). A stage
also stops after 3 consecutive failed calls or calls without a reported cost; `summary.json` is written in a
`finally` and recomputes the cost from the tokens with `pricing.yaml` as a cross-check. The system prompt (for
prefixes the whole chapter, up to 194,793 bytes, 228,699 for group 0, over Linux's 131,072-byte single-argument limit) goes to the tmpfs and
reaches the CLI as `--system-prompt-file`, so it is the cached prefix and the span the only uncached input; stage1
prints the tmpfs usage at the end. Committed outputs: `results/paid/<stage>/calls.jsonl` and `summary.json` (ids,
tokens, USD, wall time, cache ratio; judge verdicts only as booleans, fact indices and the claim enum, anything
else is a parse failure); the prefixes and summaries stay in the gitignored `data/spikes/retrieval-ablation/paid/text`.
The last line is the `budget.ledger` row to add.

Checked without spend: `bash spikes/retrieval-ablation/dry_run.sh <scratch dir>` runs every stage in the real image
and SDK with `--network none`, no token, against a stub CLI (`stub/claude`: speaks the SDK's stream-json protocol,
refuses any argument of 131,072 bytes or more, a missing `--system-prompt-file` and a missing
`--no-session-persistence`, simulates the cache and, on request, files left in HOME). It never builds the image (that
needs the network) and refuses to run without it. 32 of 32 checks pass: 822 / 495 / 477 / 30 calls with full
coverage; a rerun of stage1 keeps its pass with 0 calls; every stage stops at a low cap within cap / price +
concurrency; with no cache hits stage1 stops (exit 3) after 4–7 calls; stage1 fails when HOME grows by 100 kB per
call (extrapolated past the 512 MB tmpfs over 9,104 calls); empty answers fail coverage; the gates refuse
incomplete, capped or HOME-failed stages; no committed row holds free text.

Without `--no-session-persistence` the real CLI writes a session transcript per call into the home tmpfs (about
2× the system prompt), which would fill 512 MB after about 1,500 prefix calls; paid.py passes the flag, stage1
records the home bytes per call and fails if they extrapolate past the tmpfs. Every call's row is written in a
`finally`, so a spend is recorded even if parsing fails; a chapter-first prefix call that reports over 100,000
prompt tokens (Haiku's higher tier) stops the stage.

## Limits

- recall@10 on gold pages is page-granular: a span on a gold page counts even if it lacks the fact; sufficiency
  (paid) closes that gap.
- Token counts for Claude are estimated from one measured ratio; stage 1 replaces them with measured numbers.
- Latency is measured in a fresh container with only the spike's tables; the live database has other tables and
  load, and its exact-scan p95 will be somewhat higher.
- Instruction sizes of prefix, summary and judge prompts are assumptions; they move the totals by under 1%
  (prefix, summary) and about 15% (judge).
- A context prefix is written from the whole chapter, so a prefixed card can state a fact that its span does not;
  the fact-check sufficiency gain (8/0) counts that as the prefix's value, which is what Contextual Retrieval
  intends, but a citation still has to point at a span that holds the fact (claim support, ADR-0009).
- The whole-section baseline is a proxy (the question's whole chapter as one card); today's pipeline sends the
  lesson's section, which is usually smaller than the chapter.
- One judge (Sonnet 5.5) and one run per item; no second judge and no owner labels yet (B7 labels).
- Thematic sufficiency is near zero for every arm (1–4 of 30): ten cards do not hold a section-wide explanation,
  so B10 can say nothing about steps for the thematic route at this card count; the L2 → L3 route of B6 is the
  intended path for it.
