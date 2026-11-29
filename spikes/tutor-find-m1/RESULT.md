# Spike tutor-find-m1 — which sources the tutor would send through find (2026-11-28)

**Question (SRV-TUTOR kl_revision measurement_plan.free, M1):** over the 40 VEC-TUTOR-7 questions, how often does
a gold page reach the tutor's sources, after FR-TUTOR-6's 29,000-byte drop rule, for (a) today's merged path
`search(k=8)` with single spans, (b) find's L1 primaries, (c) primaries + each card's next span (the revision),
(d) primaries + next + previous? And what does an L1 card cost in the find budget?
**Model calls: 0. USD: 0.** The owner's stack and database were not touched.

## Method

- **Data.** The pilot PDF (sha256 `61e8d4c3…c9e2b2`) as converted by the stack's pinned converter (docling
  2.151.1+r2) for spikes/retrieval-ablation, in the gitignored `data/` of that worktree: 9,463 spans, 494 outline
  entries, `spans_sha256 8b1b3db9…` (the same as V.live's stack). Never committed.
- **Vectors.** `embed_m1.py` in `reader-embed:local` (`--network none`; the embed service's own encoder,
  BAAI/bge-m3@5617a9f6): every production window (FR-SEARCH-3, 1,200/200/80, no prefix; 9,316 windows,
  8,962 distinct texts) and the 40 questions. A window that is a whole span reused that span's vector from the
  retrieval-ablation spike (8,678, same image, encoder and text); 284 windows and the questions were encoded here.
- **Shipped code, throwaway database.** `m1.py` starts the search tests' pinned pgvector image through
  testcontainers and uses the SRV-SEARCH tests' own helpers: `world` (migrations), `add_material` (spans, kinds,
  outline; sealed active r2 pack, profile language ru), `embed_material` (the real `search.embed` handler). The
  embed service is the real `reader.search.embed_service` server whose encoder returns the precomputed vector by
  the text's sha256 (a missing text fails; no stand-in vectors). Then per question:
  (a) `store.search(k=8)` → `candidate_span_ids`; (b–d) `find(channel tutor, budget 10,500)` with `StoreCorpus`,
  judge None, the shipped policy (gate never_judge), L1 card ids in response order, then (c) each card's first
  `spn:` next id, then (d) each card's previous span in reading order, no repeats. Every variant goes through
  `views.active_span_texts` and `reader.tutor.answer.build_prompt` (no cell, the bench's case).
- **Measures.** `gold_in_sources`: a gold page among the sent sources' pages; gold spans and their bytes as sent;
  `gold_in_find`: a gold page among the L1 card pages (NFR-TUTOR-3's revised predictor); the L1 card cost
  `estimate(text_of(card, judged false)) + 0.5`, as `cards.cost`.
- Run: `bash spikes/tutor-find-m1/run.sh <artifact dir> [<retrieval-ablation work dir with spans.npy>]`.
  `results.json` holds question ids, counts, bytes and flags only.

## Results (`results.json`, n = 40)

The recorded numbers below come from commit 1dc2990 (before the tutor's Green). Since SRV-TUTOR's code review
round 1, m1.py runs at HEAD: variant (a) keeps the pre-revision rule inlined as recorded (search k = 8, primaries then
chunk spans), and variant (c) is the shipped `reader.tutor.jobs.candidate_ids`, asserted equal to the recorded rule.

**Re-run against the Green function (2026-11-28, P1 preparation, on 3c01bd2 + unit 4; `m1.py measure` over the
same work dir, own pgvector container, 0 model calls):** every count, byte figure and flag of every question equals
`results.json` (all four variants, `gold_in_find` 28, L1 cards 25.4, card cost 400.6); only timings and
`policy_version` differ (the shipped policy.json changed after 1dc2990: the tutor channel's 10,500 budget,
unit 2; find was called with budget 10,500 in both runs). `results.json` is kept as recorded.

| Variant | gold in sources | sources (mean) | source bytes (mean) | gold spans (mean) | gold bytes (mean) | prompt bytes (max) |
|---|---|---|---|---|---|---|
| (a) search(k=8), single spans (today) | 21 | 8.0 | 3,214 | 1.15 | 567 | 8,517 |
| (b) find primaries | 28 | 25.4 | 3,723 | 1.65 | 385 | 9,816 |
| (c) primaries + next (revision) | **28** | 49.2 | 12,804 | 2.92 | 922 | 21,306 |
| (d) primaries + previous + next | 28 | 71.7 | 20,564 | 4.05 | 1,263 | 28,836 |

- `gold_in_find` 28 of 40 (equals (b): the drop rule never cut a primary). L1 cards per response: mean 25.4.
- **Mean L1 card cost: 400.6 estimator tokens** (the spec's estimate was about 437), so 10,500 tokens hold about
  25 cards. The drop rule never bound for (c) (0 of 40 questions lost a candidate); it bound for (d) in 4.
- (c) against (a) per question: 10 questions only (c) hits (v01, v09, v11, v13, v16, v17, v20, v24, v28, v36),
  3 only (a) hits (v22, v30, v32); exact two-sided McNemar p ≈ 0.09. (c) misses 12: v05, v12, v15, v21, v22, v26,
  v29, v30, v31, v32, v38, v40.
- Neighbours add gold-page text (gold bytes 385 → 922 → 1,263) but no new question: every question with a gold
  page in (c) or (d) already had one among the primaries.
- find wall time here (p50 47 ms) excludes a real query embedding; it is not a latency measurement.

## Verdict

- **Build threshold met:** (c) 28 ≥ (a) 21 and ≥ the chunk baseline's 26 of 40. The revision is promoted and built.
- **P1 threshold not met:** (c) reaches 28, not 40 of 40. By the baseline's conditional rates
  (21/26 · 28 + 4/14 · 12 ≈ 26.0 grounded, 0.65) the 0.8 gate would likely fail; P1 (paid, about $1.07–1.84)
  waits for the owner's explicit go or a change (a larger budget, variant (d), the judge, or the gate).
- Variant (d) adds nothing to `gold_in_sources` here, so "previous span" stays deferred.

## Wider context (2026-11-29, after P1)

**Why.** P1 (the owner's paid bench, 2026-11-29, `e2e/live/results/2026-11-29-tutor-bench.json`) grounded 20 of 40
(0.50): 20 of 28 with a gold page in find, 0 of 12 without. The owner chose "wider context": keep find for
choosing pages and spans, send a wider passage around each found span, within the 21,000-byte sources budget and
the 29,000-byte prompt cap. This run asks how much of the gold page each widening rule gets into the sources.
**Model calls: 0. USD: 0.** Same work dir, artifact and code path as above (own pgvector container); the a–d
numbers re-ran identical to `results.json`. Output: `results-wide.json` (ids, counts, bytes, flags; the P1 join
reads only each record's id and `grounded` flag from the owner's run file, `--p1`).

**Variants** (passage = consecutive spans on one page, each cut to 2,000 bytes, joined by `\n`, one source per
passage, ordered by the rank of the card that brought it in; budget = the sources array's JSON ≤ 21,000 bytes and
the whole prompt ≤ 29,000): (e0) each card's whole page in card order, lowest passage dropped first; (e) every
primary, then each card's whole page in rank order if it still fits; (f) every primary, then each card's
2026-11-23 chunk (the removed `chunk_spans`, frozen in m1.py) if it fits; (g) every primary, then rounds of ±k
spans around each card (crossing pages) while they fit; (h) every primary, then each card's next span (c's
rule), then each card's whole page in rank order if it still fits.

**Measures.** `gold page coverage`: over questions with a gold page in the sources, the sent bytes on gold pages ÷
the full bytes of the gold pages touched. `density`: sent bytes on gold pages ÷ all sent bytes (same questions).
`8 missed`: the 8 questions P1 found but did not ground (v07, v11, v16, v19, v23, v36, v39, t01).

| Variant | gold in sources | primaries kept | sources | source bytes | gold bytes | gold page coverage | density | 8 missed: gold bytes / coverage | gold page sent whole (of 28) | gold bytes below (c) (of 28) |
|---|---|---|---|---|---|---|---|---|---|---|
| (c) shipped | 28 | 25.4 | 49.2 | 12,804 | 922 | 0.260 | 0.109 | 750 / 0.170 | 0 | — |
| (d) +previous | 28 | 25.4 | 71.7 | 20,564 | 1,263 | 0.333 | 0.093 | 972 / 0.232 | — | — |
| (e0) pages, drop rule | **16** | 7.2 | 4.9 | 18,174 | 1,841 | 1.000 | 0.255 | 1,980 / 0.500 | — | — |
| (e) primaries, then pages | 28 | 25.4 | 22.6 | 19,268 | **1,876** | **0.553** | **0.139** | **2,113 / 0.537** | **13** | 13 |
| (f) primaries, then chunks | 28 | 25.4 | 23.4 | 19,496 | 1,555 | 0.463 | 0.113 | 1,700 / 0.426 | 5 | 12 |
| (g) primaries, then ±k | 28 | 25.4 | 26.7 | 19,824 | 1,286 | 0.332 | 0.092 | 866 / 0.234 | 1 | 1 |
| (h) primaries, next, then pages | 28 | 25.4 | 23.8 | 19,307 | 1,753 | 0.503 | 0.131 | 1,870 / 0.452 | 9 | **0** |

Largest sources array: 20,953–21,000 bytes; largest prompt 21,186–21,330 bytes (all within the caps).

- **No widening adds a gold page** (28 of 40 in every fill variant): pages and chunks are page-local, and ±k
  reaches no new gold page. Widening addresses only the in-find misses; the 12 retrieval misses stay.
- **(e0) is ruled out:** whole pages in card order drop 18 of 25 primaries on average and lose 12 gold pages.
- **(e)** sends the most gold text (13 gold pages whole) but on 13 questions sends less gold text than (c): the
  top cards' pages use the budget before a low-ranked card's next span (4 of the 8 missed questions lose bytes).
- **(h)** never sends less gold text than (c) on any question (it keeps (c)'s set first) and sends more on 13,
  9 gold pages whole; 3 of the 8 missed questions (v19, v23, t01) get their whole gold page (from 0.19–0.30).
- (f), the old chunk window, is between (e) and (g); (g) spreads the budget thinly (density 0.092).
- Bytes: (h) sends about 6,500 more source bytes than (c) at the mean (12,804 → 19,307). At P1's measured cost
  (mean $0.0221 at (c)'s 12.8 KB) and the 1-hour cache-write price ($4/Mtok, ≤ 1 token per byte), the upper
  bound is about +$0.026 per question, about $0.048; within NFR-TUTOR-2's $0.06. Re-measured by the paid run.

**Verdict.** (h) is the recommended rule: never worse than the shipped (c) per question on gold text, about twice
its gold-page coverage, within both caps. (e) is the alternative if whole pages matter more than low-ranked
neighbours. Whether the extra gold text raises grounding is only measured by a paid bench.
**Ceiling:** every fill variant keeps `gold_in_sources` at 28 of 40. If the 12 questions without a gold page stay
at P1's 0 of 12, grounding tops out at 28 of 40 = 0.70 even with all 28 found questions grounded; NFR-TUTOR-3's
32 of 40 then needs at least 4 more found gold pages (retrieval: option (a), a larger find budget) or grounded
answers from non-gold pages (the 2026-11-23 chunk tutor had 4 of 14). Wider context alone cannot meet 0.8 on
this set.

## Option (a): larger tutor find budgets, with rules (c), (e), (h) (2026-11-29)

**Model calls: 0. USD: 0.** Same run (`results-wide.json`, `summary.budgets`, per question `budgets`). find is
called with the tutor channel's budget_default and budget_max raised in memory to 10,500 (shipped), 15,000,
21,000, 42,000 and 150,000 (the largest channel max, pipeline); the shipped policy file is unchanged. (c) goes
through the shipped `build_prompt` (29,000-byte drop rule only); (e) and (h) through the 21,000-byte sources
budget, with primaries taken in rank order until one does not fit (at 10,500 every primary fits, so the earlier
numbers are unchanged). Ceiling = gold_found / 40; point estimate = P1's in-find rate 0.714 × gold_found / 40
(assumes 0 grounded without a gold page, as in P1).

| find budget | L1 cards | gold found | ceiling | point est. | (c) gold sent / bytes / Q dropped (mean) | (e) gold sent / bytes / Q primaries dropped (mean) | (h) gold sent / bytes / Q primaries dropped (mean) |
|---|---|---|---|---|---|---|---|
| 10,500 | 25.4 | 28 | 0.700 | 0.500 | 28 / 12,804 / 0 (0) | 28 / 19,268 / 0 (0) | 28 / 19,307 / 0 (0) |
| 15,000 | 34.7 | 31 | 0.775 | 0.553 | 31 / 19,885 / 4 (0.3) | 31 / 19,090 / 0 (0) | 31 / 19,309 / 0 (0) |
| 21,000 | 44.8 | 34 | 0.850 | 0.607 | 34 / 24,624 / 37 (15.7) | 34 / 18,938 / 9 (0.9) | 34 / 19,334 / 9 (0.9) |
| 42,000 | 49.8 | 35 | 0.875 | 0.625 | 34 / 25,210 / 40 (34.2) | 34 / 18,988 / 25 (8.5) | 34 / 19,464 / 25 (8.4) |
| 150,000 | 49.8 | 35 | 0.875 | 0.625 | as 42,000 | as 42,000 | as 42,000 |

"bytes" is the mean source text sent; "Q dropped" counts questions where the cap dropped at least one source
((c)) or primary ((e), (h)). Largest prompt at 21,000: (c) 28,963 bytes, (e) 21,280, (h) 21,322 (at 42,000:
(e) 21,322, (h) 21,335). Mean gold bytes sent at 21,000 (over all 40): (c) 1,778, (e) 2,097, (h) 1,559.

- Above 42,000 nothing changes: find's `k_max` 50 caps the cards (49.8 mean).
- **21,000 tokens is the knee:** 34 gold pages found (+6), all still sent by every rule; the cap drops
  primaries on 9 questions under (e)/(h) (0.9 mean) without losing a gold page. At 42,000 one more gold page is
  found but the cap loses it (34 sent).
- Only from 21,000 does the ceiling (0.85) clear 0.8. At P1's in-find rate the point estimate is 0.61 at best,
  so 0.8 also needs the in-find rate to rise from 0.714 to at least 0.94 (32 / 34): that is what the wider
  context has to deliver, and only a paid run measures it.
- At 21,000 (h) sends less gold text than (e) (1,559 against 2,097): with more cards the next spans use the budget
  before pages. Rule and budget interact; `kl_revision_wide` open question 1 should be decided at the chosen
  budget.

## Against the shipped tutor, per question (2026-11-29, deep-reviewer round 1 blocker 1)

**Correction.** The "never below (c)" and "coverage 0.26 → 0.50" claims for (h) hold at the 10,500 find budget
only. At larger budgets the primaries fill much of the 21,000 bytes and the pages fit less often. Baseline: the
shipped (c) at 10,500 on its 28 in-find questions. (p) = primaries only under the same 21,000-byte budget, for reference. Same run,
`summary.budgets.<b>.<v>.vs_c10500`; 0 model calls.

| find budget | rule | gold found | mean gold bytes (the 28) | in-find Qs below (c)@10,500 (P1-grounded) | coverage | mean source bytes | Qs dropping primaries (mean) |
|---|---|---|---|---|---|---|---|
| 10,500 | (p) | 28 | 550 | 27 (20) | 0.121 | 3,723 | 0 (0) |
| 10,500 | (e) | 28 | 2,681 | 13 (9) | 0.553 | 19,268 | 0 (0) |
| 10,500 | (h) | 28 | 2,504 | 0 (0) | 0.503 | 19,307 | 0 (0) |
| 15,000 | (p) | 31 | 937 | 23 (19) | 0.165 | 7,488 | 0 (0) |
| 15,000 | (e) | 31 | 2,602 | 11 (9) | 0.472 | 19,090 | 0 (0) |
| 15,000 | (h) | 31 | 2,041 | 5 (4) | 0.306 | 19,309 | 0 (0) |
| 21,000 | (p) | 34 | 1,527 | 13 (10) | 0.215 | 14,747 | 9 (0.9) |
| 21,000 | (e) | 34 | 2,678 | 9 (7) | 0.381 | 18,938 | 9 (0.9) |
| 21,000 | (h) | 34 | 2,005 | 8 (7) | 0.261 | 19,334 | 9 (0.9) |

"mean gold bytes (the 28)": gold-page bytes sent, averaged over the 28 questions (c)@10,500 found ((c)@10,500
itself: 1,318 over those 28, coverage 0.260); "coverage": over every
question with a gold page sent at that budget. Regressions by id: (h)@21,000 v01, v02, v09, v13, v17, v20, v28,
v39; (h)@15,000 v01, v09, v17, v24, v39; (e)@21,000 v01, v09, v11, v13, v17, v20, v27, v28, v39; (e)@15,000
v01, v08, v09, v11, v13, v17, v20, v24, v25, v28, v39.

- No (rule, budget) both maximises gold text and minimises regressions: (e)@21,000 sends the most gold text
  (2,678) and finds the most gold pages (34) with 9 regressions (7 P1-grounded); (h)@15,000 has the fewest
  regressions (5, 4 P1-grounded) with 2,041 bytes and 31 found. (e)@15,000 and (h)@21,000 are each dominated
  (by (e)@21,000 and (h)@15,000 respectively).

**Quote windows over span boundaries** (the citation cap, FR-TUTOR-8): over every page of the book, windows of n
consecutive normalised words covering more than 3 spans: n = 5: 43 of 230,560 (0.02 %); n = 15: 4,082 of
221,239 (1.85 %); n = 30: 18,176 of 207,282 (8.77 %). Real quotes are not uniform windows; this bounds how often
a quote crossing more than 3 spans could arise.

## Re-run against the Green function (2026-11-29, kl_revision_wide built)

`m1.py measure` at 8905875 (the wide unit's Green: `reader.tutor.jobs.passages` over `views.active_page_rows`,
the shipped policy with tutor and owner budgets 21,000; own pgvector container, same work dir, 0 model calls,
$0). Variant (c) now runs the pre-wide rule frozen in m1.py (the shipped `candidate_ids` was removed). For every
budget, each question's (e) passages from the shipped `passages(cards, active_page_rows(...))` equal the spike's
variant (e), in order: `equals_shipped` 40 of 40 at 10,500, 15,000, 21,000, 42,000 and 150,000. Every other count,
byte figure and flag equals `results-wide.json` (all variants, all budgets, the quote windows); only the find
timing (p50 60 ms against 53 ms) and `policy_version` differ (the shipped policy changed). `results-wide.json` is
kept as recorded; the re-run's own JSON (with `equals_shipped`) is not committed: it was written to a scratch path,
and `m1.py measure` at this commit reproduces it. At 21,000 rule (e): 34 of 40 gold pages sent, mean source bytes 18,938, largest prompt 21,280
bytes, primaries dropped on 9 questions.
