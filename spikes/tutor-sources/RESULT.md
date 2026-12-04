# Spike tutor-sources — how the tutor's 21,000-byte sources budget is filled (free screen, owner-run)

**Question.** With the prefixes overlay active (spikes/prefix-find, owner run 2026-12-01 15:30), the shipped tutor
retrieval puts a gold page into the sources for 37 of 40 VEC-TUTOR-7 questions (P2: 34). But 13 of P2's 34 found
questions get 0.1–3.6 KB less gold-page text, so prefix-find's T1 failed on criterion 2 (limit 2). The new ranking
changes which spans fill the byte cap. Can a different fill of the same cards, within the same caps, keep the 37
without taking gold text from P2's found questions?

**Cost: 0 USD, 0 model calls.** The tutor's `find` runs under the shipped `never_judge` gate with no judge wired;
no model is called. The run is invalid unless the `agent_spend` ledger has the same row count and sum before and
after, and every find says `judge_ran: false`.

## Measured input (prefix-find `tutor.jsonl`, ids and sizes only)

- Rule (e) step 1 ends at the byte cap on every question: 35–49 L1 cards, 19–35 pages, 22–40 sources, sources JSON
  19,383–20,980 B. Step 2 (whole pages) adds nothing because no page fits after step 1, as under P2.
- So rule (e) sends a card's own span per card down the rank order. Gold-page text is the sum of the gold-page
  cards that rank above the cut. When the ranking spreads the cards over more pages, the gold page keeps fewer of
  its spans.

## Variants (in-process, the same cards and rows per question)

For each question, `driver.py` runs the tutor job's retrieval once: `find` on channel `tutor` over the material,
then `views.active_page_rows` on the L1 cards' pages. It then fills the sources four ways. Every variant uses
rule (e)'s fit test unchanged: the sources' JSON ≤ 21,000 B and ≤ 88 passages, through `jobs._runs` and
`answer.sources_bytes`. Every variant goes through the shipped `build_prompt` (prompt ≤ 29,000 B). "Page rank" is
the rank of a page's best L1 card.

| id | fill | change from shipped |
|---|---|---|
| `e` | rule (e) as shipped. Asserted equal to `jobs.passages` on every question. | none |
| `g` | rule (e) with the own spans taken page by page: pages in page-rank order, each page's card spans in rank order, then step 2 unchanged | the order of step 1 |
| `w3` | the top 3 pages by page rank whole (a page that does not fit is skipped), then rule (e) on the rest | a whole-page step before (e) |
| `W` | whole pages in page-rank order until the first that does not fit, then rule (e) on the rest | a whole-page step before (e) |

## Pre-registration (written before any run of this spike)

**Criteria (T1, the same three as spikes/tutor-retrieval and prefix-find).** A variant passes only if, on the 40
questions, all of these hold:

1. `gold_in_sources` ≥ **37 of 40** (P2: 34);
2. at most **2** of P2's 34 found questions get less gold-page text than under P2. The baseline is
   spikes/tutor-retrieval/results.json, P2 rule e, per question. Bytes are counted on the raw span text, as in
   prefix-find's driver;
3. within the shipped caps: sources JSON ≤ 21,000 B and prompt ≤ 29,000 B on every question.

**Pick rule.** Among the variants that meet all three, pick the one with the fewest changes from shipped, in this
order: `e` (0), `g` (1), `w3` and `W` (2 each). A tie goes to more gold-page bytes summed over the 40. If none
passes, there is no pick. Variant `e` is the control. It should reproduce prefix-find (37, 13 less). If it passes,
the stack has drifted since prefix-find, and the summary says so.

**Validity** (checks in `summary.json`): the gate is `never_judge`; `judge_ran` is false on all 40; the ledger is
unchanged; all 40 questions are answered; `e` equals the shipped `jobs.passages` on every question.

## What a pass leads to

- **A pick other than `e`:** a SRV-TUTOR spec change to FR-TUTOR-5 / VEC-TUTOR-9's fill rule. Because it is a spec
  approval, `deep-reviewer` must approve it first. Then Red/Green, then a **paid P3 tutor bench** on the 40
  (≈ $1.1), which re-checks criterion 2 and measures grounding (NFR-TUTOR-3).
- **No pick:** no spec change and no paid bench from this screen. The levers stay where prefix-find left them:
  the in-find rate, or the owner's call on `sources_bytes_max`.

## Method

Owner command, against `reader up` from this checkout (bashir-2025 imported, prefixes overlay active):

```bash
bash spikes/tutor-sources/run.sh --out ~/reader-live/tutor-sources-$(date +%H%M)          # --dry-run: checks only
```

`run.sh` takes these steps:

1. It refuses unless the checkout's gate is `never_judge`, then runs `analyze.py --self-test`.
2. It records the ledger before the run (prefix-find's `http_find.py --ledger`).
3. It pipes `http_find.py --questions-json` into `driver.py`, which runs inside `worker` (`docker compose exec`).
4. It records the ledger after the run.
5. `analyze.py OUT` writes `OUT/summary.json` with each variant's criteria and the pick.

The outputs hold ids, pages, counts and byte sizes only. They hold no question, card or span text. OUT must be
outside the repository.

## Results

Owner run 2026-12-01 15:57 local (`~/reader-live/tutor-sources-1557`), valid: 0 model calls, the ledger unchanged
(22,718 rows), gate `never_judge`, 40 of 40 answered, `e` equal to the shipped `jobs.passages` on every question.

| variant | gold_in_sources (P2 34) | less gold text than P2 (limit 2) | gold bytes over the 40 | pages sent (mean) | T1 |
|---|---|---|---|---|---|
| `e` (shipped) | **37** (4 / 1) | 13 | 87,823 | 27.1 | fails (criterion 2) |
| `g` page-grouped | 36 (4 / 2) | 14 | 88,409 | 26.4 | fails |
| `w3` top 3 pages whole | 29 (1 / 6) | 11 | 123,096 | 17.9 | fails |
| `W` whole pages | 26 (1 / 9, p 0.02) | 17 | 125,321 | 8.1 | fails |

All within the caps (sources ≤ 20,994 B, prompt ≤ 21,296 B).

- **Decision (pre-registered): no variant meets T1. No spec change, no paid bench.**
- The fills trade breadth against depth inside the fixed 21,000 bytes. Whole pages carry about 40% more gold-page
  text in total but lose the gold page on 6 to 9 questions. The shipped fill keeps the most questions covered but
  thins the text per page. No fill gets both, so the binding constraint is the byte budget itself.
- `sources_bytes_max` (21,000) equals `prompt_bytes_max` (29,000) minus `question_cell_bytes_max` (8,000)
  (SRV-TUTOR bounds). A larger budget is therefore a prompt-size and cost decision for the owner, not a fill rule.

## Budget screen (second free screen, same harness)

**Question.** Does a larger sources budget let the shipped fill `e` meet T1 (or, failing that, `w3`)? If so, what
is the smallest budget that does?

**Method.** `run.sh --budgets 27000,35000` runs everything above. For each question it also runs `e` and `w3` at
each listed budget on the same cards and rows, under the names `e@B` and `w3@B`. The driver raises
`params.SOURCES_BYTES_MAX` to B and `params.PROMPT_BYTES_MAX` to B + 8,000 **in-process only** (question/cell
stays `question_cell_bytes_max` 8,000; 21,000 + 8,000 is the shipped 29,000). The values are restored after each
budget. Nothing on disk changes. The shipped `jobs.passages` and `build_prompt` read both values at call time, and
`e@B` is asserted equal to `jobs.passages` under the raised caps. `find` itself is unchanged: its tutor-channel
card budget is untouched, so it returns the same 35–49 L1 cards. The extra bytes go to lower-ranked card spans and
to rule (e)'s step 2, the whole pages of the kept cards.

### Pre-registration (written before any budget run)

- **Criteria:** the same three as T1, for each `e@B` and `w3@B`: `gold_in_sources` ≥ **37 of 40**; at most **2** of
  P2's 34 found questions with less gold-page text than P2; caps at the new budget, so sources JSON ≤ B and prompt
  ≤ B + 8,000 on every question.
- **Pick:** the smallest screened budget whose `e` meets all three. If no `e` does, the smallest whose `w3` does.
  Otherwise there is no pick. Validity is as above, and covers every budget.

### Cost of a larger budget (a note; it gates nothing)

- **Model.** The tutor is bound to `sonnet` (deploy/reader.example.yaml `tutor: { model: sonnet }`). That name
  resolves to `claude-sonnet-5-5` (reader.agent.pricing). Its rates (pricing.yaml, as of 2026-11-03) are input
  $2.00, cache write 1 h $4.00 and output $10.00 per million tokens.
- **Input per answer.** It grows by about the budget delta: +6,000 B at 27,000 and +14,000 B at 35,000.
- **Worst case.** This is the reserve rule `answer.floor_usd`: one token per byte at the 1-hour cache-write rate.
  - The delta is +$0.024 per attempt at 27,000 and +$0.056 per attempt at 35,000.
  - The 2-attempt reserve becomes $0.344 at 27,000 and $0.408 at 35,000, against $0.296 today.
  - Both are above `question_cap_usd` $0.30. That is the reason `prompt_bytes_max` is 29,000 (REF-TUTOR-9).
- **Estimate (an assumption, not measured here).** Russian text is about 2 UTF-8 bytes per character. At reader's
  floor of 2 characters per token, that is about 4 bytes per token.
  - At 27,000: about +1,500 tokens, so about +$0.003 (input) to +$0.006 (1-hour cache write) per answer.
  - At 35,000: about +3,500 tokens, so about +$0.007 to +$0.014 per answer.

### What a pass leads to

Shipping a larger budget is an **owner decision**. It changes the SRV-TUTOR bounds `sources_bytes_max` and
`prompt_bytes_max`, which REF-TUTOR-9 derives from the $0.30 two-attempt reserve. Above 29,000 that also means
`question_cap_usd` or `attempts_max`. After the owner's decision comes a **paid P3 tutor bench** on the 40
(≈ $1.1), which re-checks criterion 2 and measures grounding (NFR-TUTOR-3). If there is no pick, this screen
brings no budget change.

Owner command:

```bash
bash spikes/tutor-sources/run.sh --budgets 27000,35000 --out ~/reader-live/tutor-sources-$(date +%H%M)
```

### Budget results

Owner run 2026-12-01 16:02 local (`~/reader-live/tutor-sources-b-1602`), valid: 0 model calls, the ledger
unchanged, `e` equal to `jobs.passages` at every budget, all caps held.

| variant | gold_in_sources | less gold than P2 (limit 2) | gold bytes over the 40 |
|---|---|---|---|
| `e` 21,000 (shipped) | 37 | 13 | 87,823 |
| `e@27000` | 37 | 9 | 106,802 |
| `e@35000` | 37 | 5 (v17 −98 B, v28 −43, v33 −122, v19 −452, v37 −1,194) | 142,974 |
| `w3@27000` | 36 | 7 | 131,819 |
| `w3@35000` | 37 | 5 | 142,974 |

- **Decision (pre-registered): no budget up to 35,000 meets T1. No budget change from this screen.**
- A larger budget recovers gold-page text steadily (13 → 9 → 5 questions short; +63% gold bytes at 35,000), but 5
  questions stay below P2 even at 35,000. For three of them the gap is under 150 bytes.
- The retrieval side of the tutor is now at 37 of 40 found. spikes/tutor-retrieval's other lever stays: the 8
  questions that are found but not grounded, which depend on the tutor and its prompt, not on retrieval.
