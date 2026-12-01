# Spike rerank-local: a local cross-encoder over find's top 100–200 candidates (free screen, owner-run)

**Question.** spikes/tutor-retrieval found gold spans past find's `candidates_max` 50 (v38 at dense rank 62, v05
at 84), and raising `candidates_max` alone lost recall: find's ratio greedy fills the budget with cheap, weakly
relevant cards. A reranker could reach deeper without that loss. Does a local multilingual cross-encoder,
re-ordering find's top 100 or 200 candidates, raise (1) gold-page recall at the MCP/owner 2,000-token budget on
the 90 brain-eval-v1 questions and (2) the tutor's `gold_in_sources` and gold-page bytes on the 40
VEC-TUTOR-7 questions? At what latency on this machine?

**Model.** `BAAI/bge-reranker-v2-m3` (Apache-2.0; XLM-RoBERTa large, the bge-m3 backbone; 2.27 GB safetensors),
revision `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`. It is downloaded once from Hugging Face, a public model
download. No book text leaves the machine, and the scripts load the model with `local_files_only`.

**Cost: 0 USD, 0 model credit.** There are no Anthropic calls. Every shipped `find` call runs under the shipped
`never_judge` gate with no judge wired. The run is invalid unless the `agent_spend` ledger has the same row count
and sum before and after.

## Where it runs, and why there is an owner step

- **Candidates: the live stack, one owner command.** The local copies that tutor-retrieval used (the spans and
  bge-m3 vectors in gitignored `data/` of earlier worktrees) no longer exist on this machine. On 2026-12-01 none
  of the 12 worktrees under `.claude/worktrees/` has a `data/`. The main checkout's `data/spikes/` holds only
  docling markdown and compile-cost pages. The current index also matters: it holds prefixed vectors
  (prefix-find arm E, overlay `b6090156ce63`), and only the stack has them.
- **The reranker: the host.** It runs on the Mac (Apple M5 Max, MPS, fp16) through sentence-transformers 6.3.0
  `CrossEncoder` with torch 2.15.0 on Python 3.13 (`uv run --no-project --with ...`; nothing is added to the
  server environment). A CPU sample with 4 torch threads stands in for the Docker VM's 4 CPUs. That is where
  shipped models run today (ADR-0028's embed service; spikes/embeddings-local).

`run.sh` (the owner runs it against `reader up` from this checkout):
1. It refuses unless policy.json's gate is `never_judge`. It runs `score.py --self-test` and fetches the
   pinned model if it is not cached.
2. It records the ledger, then runs `dump_driver.py` inside `worker` (`docker compose exec`, as
   prefix-find's drivers do), then records the ledger again. Per question the driver writes:
   - the shipped `StoreCorpus` candidates widened to 200 spans (an in-memory policy copy with
     `candidates_max` 400 windows and owner `card_context` off; policy.json is not changed), each with its
     dense score and its shipped `cards.cost` on the run's channel;
   - the shipped `find` itself: arm E (owner, 2,000) for the 90 and channel tutor (21,000) for the 40;
   - once, the active pack's rows and their embedded context prefixes (book text).

   All of it goes to `OUT/private/dump.jsonl`: mode 0600 in a 0700 directory outside the repository, deleted by
   an EXIT trap.
3. It runs `rerank.py` on MPS for all 130 questions, then on CPU (4 threads) for the first 3, for latency
   only.
4. `score.py` writes `OUT/summary.json`: ids, counts, bytes, seconds and p-values only.

Owner command (about 25 minutes, most of it on the reranker):

```bash
bash spikes/rerank-local/run.sh --out ~/reader-live/rerank-local-$(date +%H%M)
```

## Method

- **Inputs to the reranker.**
  - `plain`: the span's stored text.
  - `prefixed`: the embedded prefix (the stored prefix cut to 600 characters, `search.jobs.embed_prefix`), a
    newline, then the span text. This is the bge-m3 vectors' input.

  Pairs are cut at 512 tokens (`max_length`), batch 32. Each (question, input, depth) is one timed `predict`
  call after one warm-up call. The time includes tokenization.
- **Selection (the simulation).** The candidates are taken in the variant's order: dense order cut at
  `candidates_max` 50 for the control, or the reranker's scores over the top 100 or 200. They are filled
  greedily into find's own card budget (budget minus the envelope estimate, as in find step 7) at find's own
  card costs. A card that does not fit is skipped, and the fill goes on.
  - This is not find's objective greedy, which weighs lexeme coverage against relevance.
  - The **dense control** puts a number on that gap: the simulator's dense order against the shipped arm E.
- **The 90.** Owner channel without context at 2,000 tokens. A question is a hit when a selected card lies on
  one of its gold pages.
- **The 40.** Channel tutor at 21,000 tokens. The selected cards go through the shipped rule (e)
  `reader.tutor.jobs.passages` over the pack's rows, under the shipped 21,000-byte sources rule
  (`sources_bytes`). The script reports `gold_in_sources` and gold-page bytes against P2 (34 of 40,
  tutor-retrieval) and against the prefixed run (37 of 40, prefix-find-1530).
- **References.**
  - The pre-registered reference is prefix-find's recorded arm E (59 of 90,
    `~/reader-live/prefix-find-e-1602/e.jsonl`), paired on the same ids.
  - The run also re-runs the shipped arm E. A difference between the two shows index drift.

## Pre-registration (written before any real candidate was reranked)

The four variants are fixed: input `plain` or `prefixed`, times depth 100 or 200. Nothing is tuned on these
questions, so there is no train/holdout split.

A variant is **worth a spec change** only if all of these hold on the 90 against arm E (59 of 90):
1. gains > losses, with an exact two-sided McNemar p < **0.05**;
2. that p also survives **Holm** over the 4 variants (family-wise α 0.05), because four variants are tested on
   one question set;
3. no question type (exact, fact_check, thematic; 30 each) loses a net **2** or more;
4. the **p95** rerank latency at that variant's depth on MPS is ≤ **1.0 s**, so MCP stays under 2.5 s.

If more than one variant passes, the pick is the one with the lowest MPS p95. The run must also be valid:
- the ledger is unchanged;
- the gate is `never_judge`, and no judge ran;
- no owner card carries a context;
- all 130 questions are dumped and scored.

Reported, gating nothing:
- the tutor 40, with tutor-retrieval's criteria for reference (≥ 37 of 40, at most 2 of P2's 34 with less
  gold text, caps held);
- the CPU latency;
- the dense control;
- the fresh arm E.

**Deployment rule (also fixed now).** A pass on MPS alone is not a spec change on its own. Shipped models run
in Docker on CPU (ADR-0028), and Docker on macOS has no MPS. A reranker that passes only on MPS needs a
host-native service. ADR-0028 rejected that option, (d): query-time containers have no route to the host, and a
host listener reverses ADR-0027. ADR-0018's MLX/GX10 path is that ADR's revisit trigger. Such a pass is
therefore a **proposed ADR for the owner**. Only a pass where the CPU p95 is also ≤ 1.0 s would fit the current
stack.

## Smoke test (synthetic text, functional only; not a result)

Synthetic data only: random Cyrillic words, 1,000-character spans, 600-character prefixes. Every pair is cut at
512 tokens, so these are worst-case timings. Plain text of that length averages about 690 tokens, prefixed text
about 1,085. Stack plumbing (`score.py`) was checked on a synthetic dump with all 130 ids.

| device | 100 pairs | 200 pairs |
|---|---|---|
| MPS fp16, batch 16–64 | 0.86–1.81 s (median about 1.2–1.4 s) | 1.70–3.01 s (median about 2.4–2.9 s) |
| CPU, 4 threads, fp32 | 25.1–25.3 s | 49.6–52.6 s |

Batch size changes nothing on MPS. Real spans tokenize shorter than random words, so the real numbers should be
lower. Depth 200 already looks over 1.0 s, and the CPU path is about 25 times over at either depth.

## Results

Not run yet: this needs the owner command above.
