# Spike prefix-find — what the context-prefix index changed for retrieval (free screen, owner-run)

**Question.** The prefixes overlay `b6090156ce63` (SRV-INGEST FR-INGEST-47, ADR-0039 B1) is active since
2026-12-01 10:36Z on pack `92d0cc88d37f` of bashir-2025. Every L1 span is now embedded with its context prefix,
and on `card_context` channels (owner, mcp) each card also carries the prefix (SRV-SEARCH FR-SEARCH-35), which
counts against the card budget. What did that change, at zero model credit, for (1) the tutor's sources on the 40
VEC-TUTOR-7 questions and (2) gold-page presence on the 90 brain-eval-v1 questions at MCP's budget (2,000 tokens)
and the tutor's (21,000)?

**Cost: 0 USD, 0 model calls.** Every find runs under the shipped `never_judge` gate with no judge wired. The run
is invalid unless the `agent_spend` ledger has the same row count and sum before and after, and every response
says `judge_ran: false`.

## Thresholds (pre-registered, written before any post-prefix number was read)

T1, tutor (the same three criteria as spikes/tutor-retrieval). On the 40 questions, through the shipped tutor
retrieval (channel tutor, rule (e)), all of these must hold:
1. `gold_in_sources` ≥ **37 of 40** (P2: 34);
2. at most **2** of P2's 34 found questions get less gold-page text than under P2;
3. within the shipped caps: sources JSON ≤ 21,000 bytes and prompt ≤ 29,000 bytes.

T2, MCP. Gold-page recall at budget 2,000 on the 90 questions is a **significant gain** when gains > losses
against the pre-prefix run on the same questions and the exact two-sided McNemar p < **0.05**, and no question type
(exact, thematic, fact_check; 30 each) loses a net 2 or more (ADR-0039 B10's type rule).

T3, owner at budget 21,000 (90 questions), the tutor channel on the 90, and `gold_in_find` on the 40 are reported
alongside. They gate nothing.

MCP lever rule (also fixed now). Take the questions where MCP at 2,000 still has no gold page. If at least **half**
of them have a gold card in the 21,000-token response, and the median cumulative card-token estimate up to that
first gold card is ≤ **4,000** (2× MCP's budget), the pick is **budget**. Otherwise the pick is
**judge-before-selection**.

## Baselines (pre-prefix, already measured; `analyze.py --baseline-only`)

| set | source | value |
|---|---|---|
| tutor 40, `gold_in_sources` | spikes/tutor-retrieval/results.json, P2 rule e (the shipped tutor code on P2's policy; equals the live P2 bench, e2e/live/results/2026-11-29-tutor-bench-p2.json, 34 of 40 `gold_in_find`) | **34 / 40**; misses v05 v22 v29 v31 v38 v40; mean gold-page bytes on the 34 = 2,467 |
| brain-eval 90 at 2,000 (MCP) | spikes/judge-gate results/20261130T113510Z rows.jsonl, phase score (owner channel, never_judge, material scope); policy_version 34388197… | **45 / 90** gold-page recall (exact 13, fact_check 23, thematic 9); 4.41 cards, 1,667 tokens on average |
| brain-eval 90 at 21,000 | same run, channel tutor | **85 / 90** (exact 30, fact_check 30, thematic 25); 44.2 cards |

## Method

- `run.sh` (owner, against `reader up` from this checkout; `--dry-run` prints the baselines and touches nothing):
  1. refuses unless the checkout's policy.json gate is `never_judge`;
  2. records the ledger count and sum before the run (`http_find.py --ledger`, the live library's psql);
  3. `http_find.py` opens one owner session the way e2e/live/lib/kl_live.py does (plan_live.session_sql, Caddy
     root from web_live.fetch_root, deleted afterwards). It sends `POST /api/find` for the 90 questions at budgets
     2,000 and 21,000, and for the 40 at 21,000 (the P2 bench's `gold_in_find` predictor);
  4. `tutor_driver.py` runs inside `worker` (`docker compose exec`, as spikes/judge-gate does). `/api/find` always
     runs on the owner channel (reader.search.routes), so the driver runs the tutor job's own retrieval: `find` on
     channel `tutor` scoped to the material, `active_page_rows`, rule (e) `passages`, `build_prompt`. It covers
     the 40 and the 90 questions, and it also records the prefixes overlay status (ids and counts);
  5. records the ledger after the run, then `analyze.py` writes `OUT/summary.json` and prints it.
- Outputs hold ids, pages, counts and byte or token sizes only. They hold no question, card, span or prefix text.
  OUT must be outside the repository.
- Pairing: the same question ids, before and after. McNemar is exact and two-sided, as in spikes/judge-gate.
- Known differences from the baselines:
  - The tutor baseline is the screen's reproduction on policy 6ef2fd15…, not the live P2 per-question records,
    which were never written. The count is the same, 34.
  - HTTP owner-channel finds are not scoped to the material. `notes.one_material` flags a second material.
  - The policy_version differs from both baselines. The summary prints both.

Owner command:

```bash
bash spikes/prefix-find/run.sh --out ~/reader-live/prefix-find-$(date +%H%M)
```

## Results

Owner run 2026-12-01 15:30 local (`~/reader-live/prefix-find-1530`), valid: 0 model calls, the ledger unchanged
(20,950 rows before and after), gate `never_judge`, 220 HTTP finds all 200, no judge ran, 130 tutor-channel
finds answered, one material, prefixes overlay b6090156ce63 active, all 90 MCP responses with context.
policy_version 4aa19e03… (before: 34388197…).

| set | before | now | paired | threshold |
|---|---|---|---|---|
| MCP 2,000, gold-page recall (90) | 45 | **56** | 14 gains / 3 losses, p 0.0127; exact 13→16, fact_check 23→27, thematic 9→13 | **T2 met** |
| owner 21,000 (90) | 85 | 84 | 1 / 2, p 1.0 | reported |
| tutor channel on the 90, `gold_in_sources` | — | 87 | — | reported |
| tutor 40, `gold_in_sources` | 34 | **37** | 4 gains (v05 v22 v29 v38) / 1 loss (v28), p 0.375 | criterion 1 met |
| tutor 40, less gold text than P2 | — | **13** of P2's 34 | t01 −3,635 B, v33 −2,070, v34 −2,030, v30 −1,982, v23 −1,882, v35 −1,833, v18 −1,528, v25 −1,432, v37 −1,194, v08 −1,107, v19 −452, v17 −98, v28 −43 | criterion 2 (≤ 2) **failed** |
| tutor caps | — | sources 20,980 B, prompt 21,255 B max | — | criterion 3 met |

- **T1 fails** on criterion 2: the prefixed vectors bring the gold page into the tutor's sources for 3 more
  questions, but 13 of the 34 already-found questions now get about 0.1–3.6 KB less gold-page text (mean on the
  34 is unchanged, 2,459 against 2,467 B: other pages and other questions gained). So, by the rule fixed before
  the run, open point 5 gets no paid bench from this screen.
- **T2 met.** The prefixes raise MCP gold-page recall at 2,000 tokens from 45 to 56 of 90 although fewer cards fit
  (3.02 against 4.41; context about 350 tokens per response). No type loses.
- **MCP lever: budget.** Of the 34 questions still without a gold page at 2,000, 28 (82%) have one in the 21,000
  response; the median card tokens up to the first gold card is 2,200, and 19 are within 4,000. spikes/mcp-judge's
  V2 (no judge at 4,000) measures what that does to sufficiency.

## What the number decides next

- (a) If **T1 holds** (≥ 37/40, ≤ 2 regressions, caps held): the prefixed vectors alone already get the gold page
  to the tutor. The SRV-TUTOR change that shows the tutor its cards' context (`card_context` for the tutor channel,
  SRV-INGEST kl_prefixes_revision open point 5) is then worth a **paid tutor bench (P3)**. Context bytes come out
  of the 21,000-byte sources budget, so that bench must re-check criterion 2. If T1 fails, prefixes do not lift
  tutor retrieval enough, open point 5 gets no bench from this screen, and the levers stay where tutor-retrieval
  left them: the in-find rate, or the owner's call on `sources_bytes_max`.
- (b) **MCP.** Before prefixes, 45 of 90 had a gold page at 2,000 tokens and 85 of 90 at 21,000. The gold page is
  usually retrievable, but it falls outside the 2,000-token selection. The prefixes now ride on every MCP card, so
  each card costs more and fewer cards fit (`cards_mean` against 4.41).
  - If the lever rule picks **budget**, the next step is a larger MCP card budget: a spec change to `channels.mcp`
    in policy.json and ADR-0039 B9's 2,000-token target. That target is ADR-bound, so the change is a proposed ADR
    for the owner, or MCP serves cards without their context.
  - If it picks **judge-before-selection**, the gold card ranks too low for a modest budget increase to reach it.
    The lever is then the judge reading the preselection first. judge-gate measured that reference order at 20 vs
    11 of 90 (p 0.035), but it does not fit the lane's 3,000-token input cap, so it needs its own funded spike.

## Arm E: prefixed vectors, cards without the context (free, owner-run)

**Why.** The ADR review found a confound in the 45 → 56 MCP gain: the run changed two things at once. The vectors
are prefixed, and the cards carry the context, which costs budget (3.02 cards against 4.41). Arm E keeps the
prefixed vectors and serves the cards without `context`, so no context tokens count against the budget.

**Pre-registered rule (written before arm E was run).** Arm E is preferred for real MCP only if both hold against
the prefixed-with-context run (56 of 90, `~/reader-live/prefix-find-1530/http.jsonl`, channel mcp, paired on the
same 90 ids):
1. it is **not significantly worse**: "worse" means losses > gains with exact two-sided McNemar p < 0.05;
2. **no question type** (exact, fact_check, thematic) loses a net **2 or more**.

Why that bar is enough: arm E keeps ADR-0039 B9's 2,000 tokens and puts no model-written text on MCP cards. The
comparison against the pre-prefix run (45 of 90, judge-gate score phase) is reported alongside and gates nothing.

**Method.** `e_driver.py` runs inside `worker` (`docker compose exec`, as tutor_driver.py does). It calls the
shipped `find` on the owner channel at budget 2,000 over the material, with an in-memory copy of the shipped policy
where `channels.owner.card_context` is false. policy.json is not changed. Judge None, `never_judge`, zero spend.
The run is valid only if:
- the ledger count and sum are unchanged;
- no card carries a context;
- no judge ran;
- all 90 questions are answered.

`analyze.py --arm-e` reports, per type:
- gold-page recall;
- cards and tokens per answer;
- the exact McNemar pairing against both the 45 and the 56 runs.

Owner command:

```bash
bash spikes/prefix-find/run_e.sh --out ~/reader-live/prefix-find-e-$(date -u +%Y%m%dT%H%M%SZ)
```

(`--dry-run` checks the inputs and touches nothing; `--with-context` overrides the 56 run's http.jsonl.)

### Arm E results

Owner run 2026-12-01 16:02 local (`~/reader-live/prefix-find-e-1602`), valid: 0 model calls, the ledger unchanged,
gate `never_judge`, no judge, no card carries a context, 90 of 90 answered.

| arm (owner channel, 2,000) | gold-page recall of 90 | cards per answer | tokens per answer |
|---|---|---|---|
| before prefixes | 45 | 4.41 | 1,667 |
| prefixed vectors + context on cards (the 56 run) | 56 | 3.02 | — |
| **E: prefixed vectors, cards without context** | **59** (exact 16, fact_check 27, thematic 16) | 4.11 | 1,610 |

- E against before: 16 gains / 2 losses, p 0.0013.
- E against the 56 run: 5 gains / 2 losses, p 0.453, no type loses (exact 16 = 16, fact_check 27 = 27, thematic
  13 → 16).
- **Decision (pre-registered): E is preferred.** It is not significantly worse than 56, and no type loses a net 2.
  The gain from the prefixes is in the index. Putting the context on the cards costs budget at 2,000 tokens and
  buys no recall. E keeps ADR-0039's 2,000 tokens and sends no model text to the client.
- Limit: this measures gold-page recall, not sufficiency. Whether the context helps a reader of the card answer is
  not measured here. That is the open question for a grader run.
