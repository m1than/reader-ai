# Spike lesson-dataset

Owner, 2026-12-04: "from our lessons, prepare a dataset". Free only: no paid model call. The one exception is the owner-approved [Labelling pass](#labelling-pass) (Haiku 5.5, hard cap $0.10), a separate script.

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
3. **What the repository gets.** This README, `build.py`, `run.sh`, `label.py`, `label.sh` and the counts in the run log below and in `docs/progress.yaml`. Never committed:
   - JSONL files and sample records, labels and model replies included;
   - the manifest, which lists ids and revision hashes;
   - any `lesson_id@sha256` or `title_sha256`, since a short title's hash can be guessed.
4. **What an agent may see.** An agent working on this spike looks only at counts, kinds, lengths and this schema. It never opens the JSONL files or the manifest.
   - `.claude/settings.json` denies agents `Read(~/reader-live/datasets/**)` and any Bash command naming `reader-live/datasets` (owner, 2026-12-04, decision item 4).
   - To check the shape, it uses `--selftest`, whose input is the synthetic fixture F01.
   - Any later tool that reads the dataset (the labeller below, the diagram evaluation) runs as a script whose output goes back into the private directory, with counts on stdout.
5. **Secrets.** The session token exists only in the generator's memory. The database stores its sha256, and the row is deleted after the run. The generator reads no `.env`, no Keychain item and no `~/.config/reader-ai`.
6. **Sharing.** The dataset stays on the owner's machine. Sending it to a model is a paid, owner-approved step. The owner approved one pass, Haiku 5.5 on the thinking moments (docs/decisions/2026-12-04-owner-confirm.md, item 3); only `label.sh` does it ([Labelling pass](#labelling-pass)). `build.py` and `run.sh` call no model.

## What is not derivable for free

| Wanted | Why not free | Way to get it |
| --- | --- | --- |
| Diagram kind (flow, sequence, state machine, comparison table, tree, timeline, data structure, chart, none), whether a diagram helps, and a reference spec | It is a judgement over the moment's meaning; the hints are structure only | Model labelling (plan below) or the owner |
| Answer keys for `pretest` items | Lesson format 1 stores none (ADR-0041 adds `answer`) | Recompile under ADR-0041's schema, or label |
| ADR-0041 `check` items: ≥ 2 machine-graded items per taught concept | They do not exist in format 1 | Generated from `claims.jsonl` by a model, or by the stage-6 drafter |
| `con:` concept ids | No ids in cells; the SRV-KB registry has no read route | SRV-KB alias match once readable (free), else labelling |
| Gold answers for tutor benches | Tutor answers are model output, not gold | Owner review of `tutor.jsonl`, or a judge model |

### Labelling plan

The owner approved step 2 for Haiku 5.5 on 2026-12-04 (decision item 3), without the owner pilot first. [Labelling pass](#labelling-pass) implements it; it has not run yet. The steps of the original plan:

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

## Labelling pass

`label.py` (prompt version `label-v1`) and `label.sh`. One Claude Haiku 5.5 call per thinking moment of the newest dataset. Status: built, dry run passed, **not run**.

### How to run

```bash
bash spikes/lesson-dataset/label.sh --dry-run      # free: build.py --selftest (fixture F01) in a temp dir, a fake model, no network, no secret
bash spikes/lesson-dataset/label.sh                # paid: the newest ~/reader-live/datasets/lessons-*/, cap $0.10
bash spikes/lesson-dataset/label.sh --cap 0.05     # a lower cap; a cap above $0.10 is refused
python3 spikes/lesson-dataset/label.py self-test   # the validator, the cost math and the cap loop
```

- **Who runs it.** The paid run reads the Keychain item `reader-ai/claude-oauth-token`, like `spikes/tutor-call/run.sh`. The owner runs it, or the agent once the owner grants that, as `budget.tutor_spike_by_agent` does for tutor-call (a `budget.*_by_agent` line and an allow rule in `.claude/settings.json`).
- **Needs.** Docker (the `reader-spike-compile` image is built from `spikes/compile-cost/`, as tutor-call does), `jq`, `uv`. No `reader up`.

### What it does

1. `label.py self-test` must pass.
2. **Pick the dataset.** The newest `lessons-<ts>/` under `~/reader-live/datasets/` that holds `manifest.json` and `moments.jsonl`. It must be owned by the user, mode 0700, outside any git checkout, and not labelled yet (no `labels.jsonl`).
3. **`prepare`** (host) builds one request per moment, in dataset order, and checks the cap (below). It writes `labels-work-<ts>/requests.jsonl` and `budget.json`.
   - Input per moment: `kind`, `moment_type`, the cell text (cut at 8,000 characters) and the cell metadata fields a labeller needs (`questions`, `options`, `rejected_because`, claim texts, `front`, `back`, `finding`, `correction`, `asserts`, `items`, `as_of`). The metadata goes in as a JSON object; over 4,000 characters it is sent as its cut JSON text. Citations, provenance, routes and verification are left out.
   - Items to key: the moment's `pretest`, `open` and `check` items whose `answer_status` is `missing`, each prompt cut at 1,000 characters. Recall cards already carry a `self` key.
   - For a moment with items to key, the claim texts of the same lesson (`claims.jsonl`, at most 4,000 characters) are added as `lesson_claims`. The rubric allows a key only when the moment or these claims state it.
   - Cuts are counted (`cut text / meta / claims` on stdout), never silent.
4. **The calls.** `label.sh` pipes the token and then the requests into the container: `{ security … -w && cat requests.jsonl; } | docker run -i …`, with the hardened flags of tutor-call.
   - The container's shell reads the first line into `CLAUDE_CODE_OAUTH_TOKEN` and runs `label.py call`.
   - When the Keychain read fails, `&&` sends nothing. An empty first line, or one that starts with `{` (a request), stops the container before any call. A request can therefore never be taken for the token.
   - The dry run sends a placeholder line and the requests through the same shell snippet.
   - Each call goes through the Agent SDK as `spikes/tutor-call/call.py`: the rubric as the system prompt, no tools, no setting sources, one turn, `model claude-haiku-5-5`.
   - The CLI environment adds `CLAUDE_CODE_MAX_OUTPUT_TOKENS=1200` and the thinking-off pair of SRV-AGENT FR-AGENT-13 (a): `MAX_THINKING_TOKENS=0` and `CLAUDE_CODE_MODEL_CAPABILITIES=claude-haiku-5-5*=-rejects_disabled_thinking`.
   - Calls run one at a time, each with a 180 s timeout. The container is killed after 1,800 s.
   - The container prints protocol lines on stdout, piped straight into `label.py collect`: `start` (before each call, with its reserve), `call`, `skip` and `end`. Its stderr goes to `labels-work-<ts>/call.stderr`; stdout shows only that file's size.
5. **`collect`** (host) appends to `spend.jsonl` as each line arrives: `start`, `call` (index, USD, error class), `skip` and `end` rows. The replies go to `responses.jsonl`. When the stream ends, it writes an `eof` row.
   - It ignores Ctrl-C and reads until the container stops (`docker run` forwards the signal), so every started call is recorded.
   - Then it validates every reply and writes `labels.jsonl` and `labels-manifest.json` into the dataset directory.
   - A run without one valid label (a bad token, every call failed) writes both files into the work directory instead. The dataset stays unlabelled and can be run again.
6. `label.sh` prints the run's spend (`label.py spent`: settled and counted USD) and the `budget.ledger` row, at the counted amount.

One labelling run at a time: `label.sh` holds `~/reader-live/datasets/.label-lock` (a directory) while it runs. A `kill -9` leaves it behind; the owner removes it.

### Prompt `label-v1` and the closed lists

The rubric is the `RUBRIC` constant in `label.py`. Its sha256 is in `labels-manifest.json` as `rubric_sha256`. A change to the rubric or the lists needs a new `PROMPT_VERSION`.

The model returns one JSON object:

```
{"diagram": {"wanted": bool, "kind": <kind>, "spec": str | null, "confidence": "low" | "medium" | "high"},
 "keys": [{"item": <item suffix from the input>, "derivable": bool, "key": str | null}]}
```

- `kind` is one of `flow`, `sequence`, `state_machine`, `comparison_table`, `tree`, `timeline`, `data_structure`, `chart` or `none`. These are the kinds of [What is not derivable for free](#what-is-not-derivable-for-free), written as identifiers.
- `spec` is a plan an Excalidraw drawing can follow, in the language of the moment, at most 600 characters.
- `key` is at most 300 characters, in the language of the item. A self-assessment or open research question gets `derivable: false`.

**Validator** (`validate`; each broken rule has a code, counted in `invalid_by_rule`):

| Code | Rule |
| --- | --- |
| `json_parse`, `not_object` | The reply is one JSON object (one surrounding code fence is tolerated) |
| `keys_not_list` | `keys` is a list |
| `top_keys`, `diagram_shape`, `key_shape` | Exactly the keys above |
| `wanted_type`, `derivable_type` | Booleans are booleans |
| `kind_closed`, `confidence_closed` | Values from the closed lists |
| `wanted_kind_mismatch` | `wanted` false exactly when `kind` is `none` |
| `spec_required`, `spec_null_required`, `spec_too_long` | A non-empty spec of at most 600 characters when wanted, null otherwise |
| `key_item_unknown`, `key_item_duplicate`, `key_item_missing` | One key entry per requested item, no other |
| `key_required`, `key_null_required`, `key_too_long` | A non-empty key of at most 300 characters when derivable, null otherwise |

An invalid reply is kept as `status: invalid` with its codes. It is not retried.

### Outputs (private, in the dataset directory)

| File | Content |
| --- | --- |
| `labels.jsonl` | One row per moment: `moment_id`, `status` (`ok`, `invalid`, `call_error`, `skipped_cap`, `skipped_errors`, `not_called`), `errors`, `diagram`, `keys` (with `item_id`), `usd`, `usage`, `labelled_by: model:claude-haiku-5-5`, `label_version`/`prompt_version: label-v1` |
| `labels-manifest.json` | `rubric_sha256`, `labeller_sha256`, `dataset_manifest_sha256`, the counts printed on stdout, `spend`, `written_to` |
| `labels-work-<ts>/` | `requests.jsonl`, `budget.json`, `responses.jsonl` (the replies), `spend.jsonl`, `call.stderr` (the CLI's stderr, which may hold text) |

`moments.jsonl` is not rewritten: its sha256 stays the one in `manifest.json`. A consumer joins `labels.jsonl` by `moment_id`.

**stdout** carries the dataset directory's basename (a timestamp), counts, rule codes, token totals and USD only. Never text, ids or a reply. An exception prints its class name only. `candidate_vs_wanted` counts how often `build.py`'s structural hints agree with the model's `wanted`.

### The cap

The hard cap is **$0.10** (`HARD_CAP_USD`), about 3× the owner-approved estimate of $0.03. It is funded from `budget.live_runs_usd`.

- **It is a lifetime cap.** It covers every labelling run under `~/reader-live/datasets/`, for any dataset. Labelling a second dataset needs a new owner approval and a new `HARD_CAP_USD`.
- **Before any call**, `prepare` refuses when:
  - the cap exceeds $0.10, or the live budget left (`live_runs_usd − spent_usd` in docs/progress.yaml);
  - the sum of the requests' reserves exceeds what is left of the cap after every earlier labelling run;
  - the dataset is already labelled.
- **What an earlier run counts** (`work_spend`, per `labels-work-*/`):
  - its settled calls;
  - plus the reserve of every call that started but never settled;
  - plus, when its `spend.jsonl` has no `eof` row (the collector was killed or crashed), the reserve of every request that was neither settled nor skipped.
- **A call's reserve** is an estimated upper bound of its cost:
  - every input token at the 1-hour cache-write rate, $0.20 per million. Input tokens = (prompt + rubric characters) · 0.40 + 410;
  - plus 1,200 output tokens at $0.50 per million (thinking counts inside that cap).
  - 0.40 tokens per character is the top of the range measured on book prose. JSON punctuation, code cells and ids can tokenise denser, so the input part is an estimate, not a bound. The run-time rules below are the guard.
- **During the run:**
  - A call starts only when what is left covers its reserve. Otherwise it and every later moment are `skipped_cap`.
  - Each call passes `max_budget_usd = min(left, 2 × reserve)` to the SDK.
  - A call is charged max(SDK-reported cost, cost recomputed from its usage at the committed rates). A failed call is charged at least its reserve, and an error raised after the result keeps that result's cost.
  - Three failed calls in a row end the run (`skipped_errors`), so a bad token cannot use up the reserves.
- **Limit.** The total can pass the cap only if a single call costs more than its reserve: an input denser than estimated, or the CLI retrying a request inside one call (the `multiple_2xx` case seen in V.kl-prefixes). The overshoot is bounded by that one call.

**Estimate for the 2026-12-04 dataset** (61 moments, 34,379 text characters, 26 items to key, 3 lessons; computed, not run):

- Input: about 64,000 characters of moment text and metadata (the metadata size is assumed: claim texts repeat part of the cell text), up to 20 × 4,000 characters of lesson claims (the 20 moments with items to key), and 61 × (2,395 rubric characters · 0.40 + 410). That is ≈ 141,000 tokens, ≈ $0.028 at the 1-hour write rate.
- Output reserve 61 × 1,200 tokens ≈ $0.037.
- Upper bound ≈ **$0.065**, under the cap. Expected ≈ $0.03–0.04: about 300 output tokens per call, and the rubric is read from the cache after the first call.
- `prepare` prints the exact upper bound before any spend.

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

### 2026-12-05, `bash spikes/lesson-dataset/label.sh`, label.py at 04f0a1d7 (prompt label-v1), run by the agent (budget `dataset_label_by_agent`)

- **Calls.** 61 requests, 61 calls, Haiku 5.5. Status: 57 `ok`, 4 `invalid` (3 `json_parse`, 1 `spec_too_long`). No noise lines on stdout; call stderr 0 bytes.
- **Spend.** $0.021452 settled and counted ($0.000352 per call) against an upper estimate of $0.0647 and the $0.10 lifetime cap. Tokens: 83,741 cache-write, 49,500 cache-read, 122 plain input, 8,393 output.
- **Diagrams (57 valid labels).** `diagram_wanted` true 22, false 35; kind: none 35, comparison_table 9, tree 7, flow 3, timeline 2, chart 1; confidence: high 44, medium 13.
- **Against the generator's candidate flag.** candidate and wanted 21; candidate, not wanted 7; not candidate, wanted 1; neither 28. Agreement 49 of 57 (86%).
- **Answer keys.** 26 items to key; 18 got a verdict: 1 key derivable from the moment or the lesson's claims, 17 not. The other 8 have no verdict among the valid labels (the counts do not say which calls they were in).

**Findings.**

1. **Keys are mostly not derivable.** 17 of 18 open and pretest items have no key stated in the moment or the claims, so graded items need a key written at compile time (ADR-0041's `check` kind with answer types), not one inferred afterwards.
2. **The candidate heuristic is usable as a pre-filter.** It misses 1 of 22 wanted diagrams and over-selects 7.
3. **Invalid output.** 3 of 61 replies were not JSON: a retry or a JSON-mode prompt is the fix if the pass is run again on a larger set.
