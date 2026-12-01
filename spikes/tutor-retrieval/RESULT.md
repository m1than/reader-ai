# Spike tutor-retrieval — the free retrieval screen (V.tutor-retrieval, 2026-11-30)

**Question.** P2 (rule (e), tutor find budget 21,000; `e2e/live/results/2026-11-29-tutor-bench-p2.json`) grounded
28 of 40 (0.70): 26 of the 34 questions with a gold page in find, 2 of the 6 without. Which retrieval variant gets
more gold pages to the tutor without a model, inside today's caps (sources 21,000 bytes, prompt 29,000 bytes)?
**Model calls: 0. USD: 0.** Local CPU only. The owner's stack and database were not touched (no `docker exec`); the
database is a throwaway pgvector container started by testcontainers, as in spikes/tutor-find-m1.

## Threshold (fixed before the shipped-code screen's numbers were read)

A variant moves on to a spec change and a paid bench only if, on the 40 VEC-TUTOR-7 questions, all hold:

1. `gold_in_sources` ≥ **37 of 40** (P2: 34; +3, the smallest gain that is not one question's noise);
2. at most **2** of P2's 34 found questions get less gold-page text than under P2 (P2's in-find grounding, 0.765,
   rests on that text);
3. within the shipped caps: sources JSON ≤ 21,000 bytes, prompt ≤ 29,000 bytes (no cap or cost number changes).

Why recall alone cannot reach 0.8: at P2's conditional rates (0.765 found, 0.333 not found) the expected grounded
count is 0.765·f + 0.333·(40 − f); 32 of 40 needs f ≈ 43 > 40. Each extra found question is worth about +0.43
grounded answers; f = 40 gives about 30.6 (0.765). NFR-TUTOR-3's 0.8 also needs the in-find rate to rise (the 8
found-but-ungrounded questions: tutor and prompt, not retrieval).

## Method

- **Data**: the pilot PDF (sha256 `61e8d4c3…c9e2b2`) as converted by the stack's pinned converter (docling
  2.151.1+r2; 9,463 spans, 494 outline entries, `spans_sha256 8b1b3db9…`) and the bge-m3 vectors of every production
  window and question from spikes/tutor-find-m1 (`embed_m1.py`), both in gitignored `data/` of earlier worktrees.
  Never committed. `results.json` holds question ids, counts, bytes and flags only.
- **explore.py** (numpy, no database): dense rank of the first gold span; gold-page recall in the top N spans for
  query/score variants without a model; dense order filled to a byte cap. Approximates find's candidate list only.
- **screen.py** (shipped code): the SRV-SEARCH tests' helpers seed the artifact as a sealed active r2 pack; the real
  `search.embed` handler indexes it through the real embed service (encoder = lookup of the precomputed vectors by
  sha256). Per question and configuration it calls the shipped `find` (channel tutor, `StoreCorpus` scoped to the
  material, judge None, the shipped never_judge gate) with an in-memory copy of the shipped policy, then a passage
  rule; every result goes through the shipped `build_prompt`. Rule `e` is asserted equal to the shipped
  `reader.tutor.jobs.passages` on every question and configuration (it was, 40 × 16). P2's configuration
  reproduces P2's dry-run predictor: `gold_in_find` 34, the same as P2 and as M1 at 21,000.
- Run: `cd server && uv run python ../spikes/tutor-retrieval/screen.py --art <artifact> --work <m1 work> --out
  ../spikes/tutor-retrieval/results.json` (about 2 min) and `… explore.py --art <artifact> --work <m1 work>`.

## Results: exploratory pass (explore.py; dense approximation)

- Dense rank of the first gold span for P2's 6 misses: v22 4 (in the candidate list; find's ratio greedy drops it),
  v38 62, v05 84, v31 136, v40 143, v29 616. The last five are outside `candidates_max` 50. The nearest page in the
  dense top 50 is 1 page away for v38, 2–6 pages for the others.
- Gold-page recall in the top 45 spans (find returns about 45 L1 cards at 21,000): dense 34; PRF (Rocchio, m 3–20,
  a 0.3–1.0) 30–34; a section-title prior (each span's last heading's similarity, g 0.2–1.0) 23–30; neighbour
  smoothing 29–33; a page top-3 mean prior 31–33. **No query-side variant without a model beats dense.** In the
  top 100: dense 37, the best PRF 38.
- Dense order filled to 21,000 bytes: whole spans 34; one span per page 35; spans cut to 600 bytes 36; cut to 300
  bytes with one per page 38 (about 90 snippets, no room for any page).

## Results: shipped-code screen (screen.py, `results.json`)

`find`: gold page among the L1 cards. Rules: `e` shipped; `e1` at most one primary per page; `ec0_600` every
primary cut to 600 bytes; `ec20_400` primaries after rank 20 cut to 400; `ew` e, then the pages before and after
each kept primary's page; `e1c0_300` one primary per page, each cut to 300 bytes. "less" = P2-found questions with
less gold-page text than P2 (criterion 2); "gold B" = mean gold-page bytes over P2's 34 found questions (P2 2,467).
Largest prompt 21,195–21,339 bytes in every cell; the prompt's drop rule never fired.

| configuration (budget / candidates_max / objective / query) | find | e: sent, less, gold B | best other rule: sent, less, gold B |
|---|---|---|---|
| **P2**: 21,000 / 50 / lexemes + relevance / dense | 34 | 34, 0, 2,467 | ew 34, 0, 2,467 (no page fits after e) |
| 21,000 / **100** / shipped / dense | 31 | 31, 17, 2,063 | — (all rules 31) |
| 21,000 / **200** / shipped / dense | 27 | 27, 23, 1,603 | — (all rules 27) |
| 21,000 / 50 / **relevance only** (lexeme_weight 0) / dense | 35 | **35, 0, 2,467** (+v22) | ew 35, 0 |
| 21,000 / 50 / relevance_weight 5 / dense | 35 | 35, 0, 2,467 (+v22) | — |
| 21,000 / 100 / relevance only / dense | 30 | 30, 18, 1,893 | — |
| **15,000** / 50 / shipped / dense | 31 | 31, 12, 2,284 | — |
| **42,000** / 50 / shipped / dense | 35 | 34, 11, 2,215 (+v22 −v09) | ec0_600 35, 12, 2,532 |
| 42,000 / 50 / relevance only / dense | 35 | 34, 11, 2,215 | ec0_600 35, 12 |
| 42,000 / 75 / relevance only / dense | 36 | 34, 15, 1,882 | ec0_600 36, 19, 1,622 |
| 42,000 / 100 / shipped or relevance only / dense | 37 | 36, 13, 1,669 (+v22 +v38) | e1c0_300 37, 25, 1,446 |
| 150,000 / 200 / relevance only / dense | 39 | 34, 15, 1,893 | e1c0_300 **38**, 29, **586** |
| 21,000 / 50 / shipped / PRF m5 a0.3 | 35 | 35, 5, 2,460 | — |
| 21,000 / 50 / relevance only / PRF m5 a0.3 | 35 | 35, 5, 2,460 | — |
| 21,000 / 50 / shipped / PRF m20 a1.0 | 34 | 32, 16, 2,156 | ec 34, 15 |

Not measured here: **context prefixes** (FR-INGEST-47; being built as V.kl-prefixes on V/kl-factcheck-route; the
prefixed windows need a re-embedding of the pack, then `screen.py` runs unchanged with the prefixed vectors: the
only variant left that changes the vectors themselves); **a local reranker** (a cross-encoder is a model download
and a new service; out of scope for a free screen); **L2 titles** as cards (the summaries overlay was dropped by
spikes/retrieval-ablation; the title prior above, its free stand-in, loses 4–17 questions).

## Verdict

**No variant meets the threshold.** The only variants reaching 37–38 gold pages in the sources (more candidates
with a larger budget, or snippets) take the gold text from 13–29 of P2's found questions (gold bytes 2,467 →
1,446–586): the 21,000-byte sources budget is the binding constraint, and every gold page they add is paid for with
gold text elsewhere. Raising `candidates_max` at 21,000 is harmful (31 and 27): find's ratio greedy fills the
budget with cheap, weakly relevant cards. Widening to neighbour pages adds nothing (no page fits after rule (e)).
Query-side variants without a model (PRF, title prior, neighbour smoothing, page prior) do not beat dense.

- **No spec change, no Red/Green, no paid bench (P3) from this screen.** Nothing is spent.
- The one clean gain: **relevance-only objective** (policy `objective.lexeme_weight` 0, or relevance_weight 5) at
  21,000: 35 of 40 (+v22), 0 regressions, the same bytes. Worth +0.43 expected grounded answers; not worth a bench
  of its own (a 1-question difference, McNemar p = 1.0), but a candidate to ride along with the next tutor change.
  It changes `policy_version` and every channel's selection (the objective is global), so it needs its own
  SRV-SEARCH review and a check of the other channels' recall.
- **Next levers:** context prefixes (re-run screen.py once V.kl-prefixes' vectors exist); the in-find rate (8 of 34
  found questions not grounded at P2: the tutor's prompt or answer, `investigator` on those 8 records); or the
  owner's call on the sources budget (a larger `sources_bytes_max` changes the $0.30 reserve math, REF-TUTOR-9).
