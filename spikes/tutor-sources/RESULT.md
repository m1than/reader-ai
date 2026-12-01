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
