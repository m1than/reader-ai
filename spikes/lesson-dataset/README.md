# Spike lesson-dataset

Owner, 2026-12-04: "from our lessons, prepare a dataset". Free only: no paid model call.

The dataset serves three uses:

1. **Diagrams at thinking moments.** An evaluation set for diagram and visualisation generation (the Excalidraw track). The dataset lists the moments of each lesson where the learner has to think, with their text, sources and a slot for a diagram label.
2. **ADR-0041 graded items.** Pretest and check items per concept, in ADR-0041 Decision 1's shape, as far as lesson format 1 already holds them.
3. **Tutor benches.** Lesson-anchored questions: the owner's own tutor history, and the committed retrieval bench `spikes/embeddings-local/questions-v2.yaml` linked to lessons by page.

The dataset is private. It never enters the repository (see [Privacy rules](#privacy-rules)). This README and the generator hold no book text, and the run log below holds counts only.

## How to run

```bash
bash spikes/lesson-dataset/run.sh                 # against `reader up` (compose project `reader`, https://localhost)
bash spikes/lesson-dataset/run.sh --selftest      # the synthetic fixture lesson F01; no stack needed
```

Options, passed through to `build.py`:

- `--project NAME`: the compose project.
- `--course ID`: only this course.
- `--no-tutor`: skip the tutor history.
- `READER_URL`: the stack's address.

Output: `~/reader-live/datasets/lessons-<UTC ts>/`. The directory has mode 0700, and every file in it 0600. stdout prints counts and the directory's path.

## Where the data comes from

ADR-0017's export archive is the preferred source, but it does not exist yet: SRV-EXPORT is stage 7, and the only `export` in `server/src` is unrelated. The generator therefore reads the app's own HTTP API as the owner, with read-only GET routes:

| Route | Used for |
| --- | --- |
| `GET /api/me` | Checks that the session is the owner's |
| `GET /api/lessons` | Lesson rows: ids, course, ordinal, `latest_sha256` |
| `GET /api/lessons/{id}` | The revision list, with the stages of the latest revision |
| `GET /api/lessons/{id}/revisions/{sha256}` | The notebook (`.ipynb`); its bytes are checked against the sha256 |
| `GET /api/lessons/{id}/questions` and `…/questions/{qid}` | The owner's tutor history and the answers (skipped with `--no-tutor`) |

How the session is made. The generator reuses committed live-check code, without new database access:

1. `e2e/live/lib/web_live.py`'s `fetch_root` reads Caddy's public root certificate.
2. `plan_live.py`'s `session_sql` and `passkey_check.py`'s `psql` insert **one** owner session row. The database receives only the sha256 of a fresh random token.
3. The generator deletes exactly that row, by its id hash, in a `finally`.

The generator creates no passkey and never touches the owner's other sessions.

- The `try` opens before the INSERT, so an interrupt or a `docker compose` timeout after Postgres has committed the row still reaches the DELETE. A DELETE that fails or raises makes the run fail, and no dataset is written.
- Only SIGKILL (or a hung Docker during the DELETE) can leave the row behind. It holds no token anyone has, and it expires after 30 minutes.
- The HTTP client sets `trust_env=False`: it reads no proxy variables, no `.netrc` and no `SSL_CERT_FILE`. TLS is pinned to Caddy's root.

The tutor GET routes run `finalize_stale` (SRV-TUTOR). That marks the owner's own stale `queued` questions as failed, exactly as opening the lesson in the web app does. This is the only write the run can cause.

A lesson is **compiled** when the stages of its latest revision include one of `draft`, `rules`, `fact_check`, `lab_verification`, `adversarial_review`, `revise`, `findings` or `revert`. Template-only and fixture lessons are skipped.

Known limits:

- `GET /api/lessons/{id}` lists only the latest 100 revisions. If a revert made an older revision current, its stages may be missing, and the lesson is skipped. stdout shows this as a gap between `lessons_with_revision` and `lessons_compiled`.
- A template revision that was reverted to carries `revert` and counts as compiled.
- `GET …/questions` returns at most 50 questions per lesson (SRV-TUTOR `HISTORY_MAX`), newest first, and leaves out cleared ones. `source tutor_lessons_at_history_max` counts the lessons whose history may be cut.

## Record schema (schema 1)

Each line is one JSON object with sorted keys. Each JSONL file holds one record type.

```
lesson ─┬─ moment (one per thinking cell) ─┬─ item (pretest / recall / open / check)
        │                                  ├─ claim (explain cells)
        │                                  ├─ concepts  (con: id, else loc:<lesson_id>:<sector>)
        │                                  ├─ source.pages / source.refs
        │                                  └─ diagram slot {candidate, hints, kind, wanted, spec, labelled_by, label_version}
        ├─ concept (per lesson: moments, items, pages)
        ├─ tutor (the owner's questions, linked to a moment by cell id)
        └─ bench (questions-v2 → lessons by gold-page overlap)
```

| File | Key | Fields |
| --- | --- | --- |
| `lessons.jsonl` | `lesson_id` | `lesson_key` (`L02` = ordinal), `course_id`, `ordinal`, `revision_sha256`, `revision_stages`, `title_sha256`, `title_chars`, `lesson_format`, `teaches` (`con:` ids, empty in format 1), `cell_count`, `kinds` (cell kind → count), `material_sha256[]`, `pages[]` (every cited page), `moment_ids[]`, `concept_keys[]` |
| `moments.jsonl` | `moment_id` = `<lesson_id>/<cell_id>` | `cell_index`, `cell_type`, `kind`, `moment_type`, `provenance_stage`, `sectors`, `concepts`, `concept_status`, `source {pages, refs[{material_sha256, page, span, quote_sha256}], url_citations}`, `content {text, chars, sha256}`, `reader` (the cell's full `metadata.reader`), `features {claims, options, asserts, questions, routes, routes_unmatched, list_items, chars}`, `item_ids`, `diagram {candidate, hints, kind, wanted, spec, labelled_by, label_version}` |
| `items.jsonl` | `item_id` = `<moment_id>#<question id>` | `role` (`pretest`, `recall`, `open`, `check`), `source_kind`, `prompt`, `answer` (ADR-0041 `answer` object, `{type: self, key}` for recall, or null), `answer_status` (`present`, `self`, `missing`), `concepts`, `concept_status`, `pages`, `routes_to` (diagnostic: answer → cell ids) |
| `claims.jsonl` | `claim_id` = `<moment_id>#<claim id>` | `text`, `credibility`, `pages`, `refs`, `url_citations` |
| `concepts.jsonl` | `concept_key` | `status` (`srv_kb` or `lesson_local`), `con_id`, `sector`, `lesson_id`, `moment_ids`, `item_ids`, `pages` |
| `tutor.jsonl` | `tutor_id` (question id) | `lesson_id`, `lesson_key`, `cell_id`, `moment_id`, `state`, `grounded`, `error_code`, `question`, `answer`, `created_at` |
| `bench.jsonl` | `question_id` | `bench`, `kind`, `chapter`, `gold_pages`, `question`, `lessons[{lesson_id, lesson_key, pages}]`, `link_basis: cited_pages` |
| `manifest.json` | — | `schema`, `generator`, `generator_sha256`, `source` (lesson counts and `lesson_id@revision_sha256` list), `files` (`records`, `bytes`, `sha256` per file), `counts` |

### Derivation rules (deterministic, no model)

- **Thinking moments.** Every cell whose `metadata.reader.kind` asks the learner to think is one moment. The kind sets the `moment_type`:

  | Kind | `moment_type` |
  | --- | --- |
  | `diagnostic` | `pretest` |
  | `explain` | `explanation` |
  | `tradeoff` | `decision` |
  | `lab` | `computation` |
  | `recall` | `retrieval` |
  | `erratum` | `correction` |
  | `changed` | `update` |
  | `open` | `open_question` |
  | `check` (ADR-0041, future) | `check` |

  `route` cells (where to read) and `notes` cells are not moments.
- **Concepts.** When a cell or an item names SRV-KB ids (`con:…`, FR-KB-1 syntax; ADR-0041's future `concepts` and `teaches`), the record uses them, with `concept_status: srv_kb`. Otherwise the keys are lesson-local, `loc:<lesson_id>:<sector>`, one per entry in the cell's `sectors`. The lesson id keeps keys unique across courses.
  - Lesson format 1 has no concept ids, and SRV-KB's registry has no HTTP route. On today's stack every key is therefore lesson-local.
  - A later pass maps lesson-local keys to `con:` ids, by the SRV-KB alias match of ADR-0041 Decision 1, once the registry is readable.
- **Items.** Each item type comes from a different cell kind:
  - Every `diagnostic` question becomes a `pretest` item. Format 1 stores no key, so `answer` is null and `answer_status` is `missing`. `routes_to` keeps the part of the cell's route map that belongs to the question (answer → cell ids).
    - The keys are read as `<question id>-<answer>`. That is F01's convention; the schema allows any slug.
    - Each key goes to the longest question id it starts with.
    - Keys that no question claims are counted in `features.routes_unmatched` and in the manifest's `route_keys_unmatched`.
  - A `recall` card becomes a `recall` item with `answer: {type: self, key: <back>}`.
  - An `open` cell becomes an `open` item without a key.
  - ADR-0041 `check` items, if a lesson has them, are kept with their `answer`.
- **Source page refs.** These come from:
  - route `source_refs`;
  - the citations of the cell and of its claims;
  - an erratum's `source_ref`;
  - a lab's `reference.span`.

  `page` is the explicit field. When it is absent, the page is parsed from a `spn:<sha>:p<page>:…` locator. A legacy `<sha>:<seq>` span gives the material but no page. URL citations are counted, not listed.
- **Diagram hints.** `diagram.hints` are cheap structural signals; `candidate` is true when any hint fires:
  - `options>=2` on a tradeoff;
  - `lab`;
  - `claims>=3` on an explain cell;
  - `routes>=2` on a diagnostic;
  - `list_items>=3` in the markdown.

  The hints are not labels. `kind`, `wanted` and `spec` stay null until labelled.
- **Bench links.** A questions-v2 question links to a lesson when its gold pages and the lesson's cited pages meet, within the same material (`source_sha256`).
- **Determinism.** Records are sorted by course id and ordinal, then cell order. JSON is written with sorted keys and fixed separators. The manifest has no timestamp; the run's time is only in the directory name. Running twice over the same revisions gives byte-identical files (checked with `--selftest`, `diff -r` of two runs).

## Privacy rules

The pilot book is copyrighted. Lesson text, cells, claims, citations, tutor questions and answers derived from it are private data.

1. **Where it lives.** The dataset is written only under `~/reader-live/datasets/lessons-<ts>/`. `build.py` refuses an output directory that:
   - is inside any git checkout (it or an ancestor holds `.git`, or it is this repository);
   - is not owned by the user;
   - has a mode other than 0700;
   - is not empty.

   Files are created 0600 with `O_EXCL`, and `run.sh` sets `umask 077`.
2. **What is printed.** stdout carries counts, fixed step names and the output path. It never carries text, titles or ids.
   - An HTTP failure prints the route template (`/api/lessons/{id}`) and the status code, never the body.
   - Any other exception, an interrupt included, prints its class name only, never a traceback.
3. **What the repository gets.** This README, `build.py`, `run.sh` and the counts in the run log below and in `docs/progress.yaml`. Never committed:
   - JSONL files and sample records;
   - the manifest, which lists ids and revision hashes;
   - any `lesson_id@sha256` or `title_sha256`, since a short title's hash can be guessed.
4. **What an agent may see.** An agent working on this spike looks only at counts, kinds, lengths and this schema. It never opens the JSONL files or the manifest.
   - Today this is enforced only by convention. Suggestion for the owner: add deny rules for `~/reader-live/datasets/**` to `.claude/settings.json`. An agent does not change settings itself.
   - To check the shape, it uses `--selftest`, whose input is the synthetic fixture F01.
   - Any later tool that reads the dataset (a labeller, the diagram evaluation) runs as a script whose output goes back into the private directory, with counts on stdout.
5. **Secrets.** The session token exists only in the generator's memory. The database stores its sha256, and the row is deleted after the run. The generator reads no `.env`, no Keychain item and no `~/.config/reader-ai`.
6. **Sharing.** The dataset stays on the owner's machine. Sending it to a model (the labelling plan below) is a paid, owner-approved step, and nothing in this spike does it.

## What is not derivable for free

| Wanted | Why not free | Way to get it |
| --- | --- | --- |
| Diagram kind (flow, sequence, state machine, comparison table, tree, timeline, data structure, chart, none), whether a diagram helps, and a reference spec | It is a judgement over the moment's meaning; the hints are structure only | Model labelling (plan below) or the owner |
| Answer keys for `pretest` items | Lesson format 1 stores none (ADR-0041 adds `answer`) | Recompile under ADR-0041's schema, or label |
| ADR-0041 `check` items: ≥ 2 machine-graded items per taught concept | They do not exist in format 1 | Generated from `claims.jsonl` by a model, or by the stage-6 drafter |
| `con:` concept ids | No ids in cells; the SRV-KB registry has no read route | SRV-KB alias match once readable (free), else labelling |
| Gold answers for tutor benches | Tutor answers are model output, not gold | Owner review of `tutor.jsonl`, or a judge model |

### Labelling plan (not run)

The steps run in this order:

1. **Owner pilot, free.** The owner labels 30 diagram candidates and 30 non-candidates, taken from `moments.jsonl` in a fixed order (sorted by `content.sha256`). Each label is `wanted` (yes/no) plus `kind` from the closed list above, written back into the private `diagram` slot with `labelled_by: owner`.
   - At about 30 s per moment, this takes about 30 minutes.
   - It gives the gold set and measures how well the hints work as a filter (the precision of `candidate`).
2. **Model labelling, paid, only after the owner approves it.** Claude Haiku 5.5 fills the same three fields, plus a short Excalidraw-ready spec, for every moment.
   - Input per moment: the moment text and `reader` metadata, plus a fixed rubric of about 800 tokens.
   - Output: about 300 tokens.
   - The run is scored against the owner's 60 labels. It is kept only if `kind` agreement is at least 0.8; otherwise the owner labels the rest.
   - Pretest answer keys and two check items per lesson-local concept, generated from `claims.jsonl`, are a second pass at the same price per call.
3. **Concept ids, free.** Map `loc:` keys to `con:` ids with SRV-KB's alias normalisation once stage 7 exposes the registry.

**Cost estimate.** It uses the committed rates in `server/src/reader/agent/pricing.yaml`: Haiku 5.5 at $0.10 per million input tokens and $0.50 per million output tokens; Sonnet 5.5 at $2 and $10.

- **Measured inputs:**
  - Book-derived text runs 0.38–0.40 tokens per character (spikes/retrieval-ablation stage 1, measured on the book).
  - The CLI adds about 410 tokens beside a custom system prompt (spikes/tutor-call).
  - The CLI writes the whole prompt to the 1-hour cache at 2× the input rate (spikes/tutor-call finding 4). The upper bound below prices input at that rate.
- **Assumptions, not measured:**
  - an 800-token rubric;
  - 300 output tokens per moment;
  - 1,500 output tokens per lesson for keys and check items;
  - 30 s of owner time per moment;
  - the 0.8 agreement threshold.

  Measure the token numbers on the first call batch, before the full run.
- **Formula.** With C as the run's `moment_chars_total` and N as its moment count:
  - input ≈ 0.40 · C + (800 + 410) · N tokens;
  - output ≈ 300 · N tokens.
- The numbers for this run are in the run log.

## Run log

Counts only. The ids, revision hashes and the manifest stay in the private directory.

### 2026-12-04, `bash spikes/lesson-dataset/run.sh`, generator commit d4b031c6, stack V/wave3 (`reader`)

- **Session.** PASS: one owner session row was created and deleted by its id hash. Cost: $0, no model call.
- **Source.**
  - `lessons_listed` 128;
  - `lessons_with_revision` 3;
  - `lessons_compiled` 3, in 2 courses. None was skipped for missing stages.
- **Records.**

  | File | Records |
  | --- | --- |
  | `lessons` | 3 |
  | `moments` | 61 |
  | `items` | 38 |
  | `claims` | 129 |
  | `concepts` | 4 |
  | `tutor` | 52 |
  | `bench` | 40 |

- **Moments by type.**

  | Type | Moments |
  | --- | --- |
  | `explanation` | 25 |
  | `open_question` | 17 |
  | `retrieval` | 12 |
  | `pretest` | 3 |
  | `computation` | 3 |
  | `decision` | 1 |

  `moments_with_pages` is 25, and `moment_chars_total` is 34,379.
- **Diagram candidates.** 31 of 61 moments, with 28,706 characters.
- **Items.**
  - By role: 9 `pretest`, 12 `recall`, 17 `open`.
  - By answer status: 12 `self` (the recall cards) and 26 `missing`.
  - `item_prompt_chars_total` is 6,287.
- **Concepts.** 4, all `lesson_local`: no `con:` id exists in the lessons yet.
- **Tutor.** 52 questions, all `answered`. `tutor_lessons_at_history_max` is 1, so one lesson's history may be cut at 50.
- **Bench.** 1 of 40 questions-v2 questions links to a compiled lesson by page.

**Findings.**

1. **Route keys.** `route_keys_unmatched` is 9. The compiled lessons do not key `routes` as `<question id>-<answer>`, which is F01's convention; draft.v1 writes `{route id: [cell ids]}`. So `routes_to` is empty for the compiled pretest items, and a question's route is not derivable without ADR-0041's schema. This is one more reason to recompile under ADR-0041 before building graded items.
2. **Concept grain.** 4 lesson-local concepts across 3 lessons is coarse. Sectors are not concepts; ADR-0041's `teaches` (at most 10 per lesson) is the right grain.
3. **Pages.** 25 of 61 moments carry a page. The rest are open questions, recall cards and pretests, which cite nothing in format 1.
4. **Bench coverage.** Only 1 bench question falls on the pages of the 3 compiled lessons. The bench covers the whole book, the lessons a few pages.

**Cost of the labelling plan for this run.** It is computed from the counts above and the committed rates; nothing was run.

- **Diagram labels, one call per moment (N = 61, C = 34,379).**
  - Input ≈ 0.40 · 34,379 + 1,210 · 61 ≈ 87,600 tokens.
  - Output ≈ 18,300 tokens.

  | Model | Input at plain rate | Input at 1-hour cache write (upper bound) |
  | --- | --- | --- |
  | Haiku 5.5 | ≈ $0.018 | ≈ $0.027 |
  | Sonnet 5.5 | ≈ $0.36 | ≈ $0.53 |

- **Answer keys and check items, one call per lesson (3 calls).**
  - Input ≈ 13,750 + 3 · 1,210 ≈ 17,400 tokens.
  - Output ≈ 4,500 tokens.
  - Upper bound: Sonnet ≈ $0.12, Haiku ≈ $0.006.
- **Both passes.** Upper bound ≈ $0.65 on Sonnet, ≈ $0.03 on Haiku. That is within `budget.live_runs_usd`, but it needs the owner's approval because the dataset holds book text.
- **The owner pilot alone labels the whole set.** 31 candidates plus 30 non-candidates is the whole set of 61 moments: about 30 minutes at the assumed 30 s per moment, at no cost. At this size, model labelling is worth running only once more lessons are compiled.
