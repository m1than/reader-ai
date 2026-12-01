---
id: ADR-0042
title: The author's reasoning from published work only — chapter argument maps, positions over time, comparison of authors, and "what would the author say" as a retrieval act (amends ADR-0041, ADR-0039, ADR-0015, ADR-0017)
status: proposed            # the owner decides (H3)
date: 2026-12-02
verified_by: "proposed: spike argument-maps applying the rule in D2; SRV-KB tests (proposed units reproduce the pilot's 23 chapters, a book with unnumbered titles gets its top-level nodes proposed, not one map; map schema with map-local elements and edges; no map edge changes a road; map keys, re-anchoring, orphaned elements and idempotent proposals; byline bindings and positions set only in review; a two-speaker transcript yields single-speaker positions, never joint; revises needs overlapping attributed_to sets and never sets validity; comparison covers disjoint attributed_to sets only and shows 'not compared' without an owner-confirmed B4 agrees or contradicts link; overlapping attributed_to sets never appear as a contradiction); INV-AUT-1 tests of each of its three layers, with the filter's false-flag and miss rates on its fixture; SRV-TUTOR test of the 'why' rule and of the filter on answers with the author as subject; the map-reader rule in the B8 cross-user test; SRV-MAZE test of the D5 offer rule; SRV-RECALL test of D5 grading and completion; SRV-MCP tests of aut: (B8 invariants, the walk test, one refusal); SRV-EXPORT round trip of authors.json and maps/; trace-check green"
revisit_when: "proposed: the spike's rule fails (D2; owner decision 5 is then narrowed to chapters the owner selects); the INV-AUT-1 filter misses more than 1 in 20 of its fixture cases after a vocabulary change (initial value); any author record field outside the closed schema is found in the store; before open registration (v2), when people other than the owner review maps"
supersedes: []
amends: [ADR-0041, ADR-0039, ADR-0015, ADR-0017]
---

## Context

> In force only if ADR-0041 is accepted: this ADR builds on its `stance` facet, its retrieval acts, `judge.explain` and its source intake.

ADR-0041 (proposed) records owner decision 4: "modelling an author's behaviour from his data on the internet is a deeper task", and decision 8: "the author's thinking gets its own ADR later". Its C6 gives findings a `stance` facet, read only by the tutor's label (decision 12), and gives the L0 profile published author facts only.

The pilot's authors are real, living people:

- Imran Bashir, for the pilot book, which the pilot reads in Russian translation;
- as candidates, Andreas Antonopoulos for *Mastering Bitcoin* editions 1 and 2, and Antonopoulos with David Harding for edition 3.

Anything the system writes about them is about a real person.

Owner decisions, 2026-12-02 (the agent's English rendering of the owner's Russian):

1. This ADR is written now, in the same PR as ADR-0041 (#52), and the work on both lands in that PR too.
2. The author's reasoning is built from the book and the author's other published works: books, papers, BIPs and transcripts of talks. Interviews and social media are not used.
3. The layer gives four things:
   - an argument map per chapter;
   - the author's positions over time;
   - a comparison of authors on the same concept;
   - a "what would the author say" question as a retrieval act.
4. The boundary: the system draws no conclusions about the author's personality, psychology, motives or character. It describes only what the author published and how he argues it, all with citations.
5. Maps are built for every chapter ahead of use, not on demand.
6. The model passes that propose maps, positions and links are paid from the `index` ledger line.

The pilot's outline has 494 entries on three levels, 27 of them at the top level, and 23 chapters (ADR-0008; `docs/progress.yaml`, V.SRV-INGEST-min). The other 4 top-level entries are front and back matter.

## Options

| Option | Gives | Costs (numbers) |
| --- | --- | --- |
| A. Published work only, argument structure and positions (this ADR) | How an author argues and what he holds, each element cited | One model pass per chapter and the owner's review of each map (D2) |
| B. Add interviews and social media | Positions stated outside the works | Remarks out of context; platform terms often forbid storing text; excluded by owner decision 2 |
| C. A model of the author's personality or motives | A story about why he holds a view | A claim about a real person that no citation can support; excluded by owner decision 4 |
| D. Maps for every chapter ahead (chosen, owner decision 5) | Roads never wait for a map; reviewed maps do not enter road determinism | 23 maps for the pilot; at 10 minutes each (initial value, D2) about 4 hours of owner review once |
| E. Maps on demand at road build | Review only where used | Roads wait for review, and the set of reviewed maps becomes an input of road determinism (ADR-0041 C2) |

## Decision

Options A and D. D1–D7 below.

### D1. Authors and their works

- **Author id.** An opaque `aut:` id in an author table next to the concept registry. The id is random, never derived from the name, so traces carry no name.
  - The table is part of the registry view in `brain_version` (ADR-0039 P4).
  - An author is visible only through works in the active manifest (P5).
  - Name variants (Cyrillic and Latin spellings, initials) are aliases. A merge happens only when the owner approves it, and ids resolve through the approved alias set at read time.
- **Works.** Each work is a source pack under ADR-0041 C7: owned or openly licensed, with its licence evidence dated. Its L0 profile (SRV-INGEST, the profile overlay) records:
  - its byline as a set of `aut:` ids;
  - its date of writing or edition;
  - for a translation: the original work's date, `translated: true` and the translator's name as plain text. A translator is not an author of the work's positions.
- **Byline binding.** An exact name match, or the model, only proposes a byline entry. The binding of a name to an `aut:` id is set when the owner confirms it in review (INV-AUT-1 layer 2).
- **Author works.** The owner marks a pack `author_work: true`. Only such packs get maps (D2) and positions (D3). Packs from ADR-0041 C7 `auto` intake are never marked automatically.
- **Finding authors.** A `src:` card carries its work's byline as `aut:` ids, and an `fnd:` card of a position carries `attributed_to`, so an agent reaches `aut:` ids from cards it can already read.
- **Allowed kinds:**
  - books;
  - papers;
  - BIPs;
  - transcripts of talks published by the author or the venue, where the licence allows storing them. Automatic captions are not transcripts.

  Interviews and social media are not ingested as author works (owner decision 2).

### D2. One argument map per chapter

**The unit.**

- For a book, the units are top-level L2 nodes. A versioned vocabulary of chapter titles per language (`Глава N`, `Chapter N`) proposes which of them are chapters; when none match (*Mastering Bitcoin*'s titles are plain, such as "How Bitcoin Works"), every top-level node is proposed.
- The owner confirms or edits the unit list, with its count, when he marks the pack `author_work`. Unconfirmed nodes are front or back matter and get no map.
- A paper, a BIP or a transcript is one unit.
- Tests: the vocabulary proposes exactly the pilot's 23 chapters (the pilot builder already matches `^Глава (\d+)\. `, `pilot/bashir/build_course.py`); a book with unnumbered titles gets its top-level nodes proposed, not one map.

"Chapter" below means a confirmed unit.

A map lives in the SRV-KB store next to findings, outside the packs (ADR-0039 P8). It is made of map-local elements and edges.

| Element role | Meaning | `argument` lens step it fills (ADR-0041 C3) |
| --- | --- | --- |
| `thesis` | What the chapter argues for | claim |
| `reason` | A claim offered in support | evidence |
| `evidence` | A cited fact, number or source the author uses | evidence |
| `assumption` | What the argument needs but does not state. Always `inferred: true`. It cites the spans the argument rests on, marked "inferred from", never as the author's words | assumptions |
| `objection` | A counterargument the author raises or answers | counterexample |
| `conclusion` | What the author concludes | claim |

- An element is at most 3 sentences of paraphrase, with at least one span citation and at most one quotation of at most 15 words (initial value). It may point to an existing L4 finding, but it is not a finding: `find` and `open fnd:` never return map elements, and assumptions never become findings.
- Edges are map-local rows of three kinds: `supports`, `contradicts` and `rests_on`. They are not ADR-0015 finding links, so ADR-0041 C2's road ordering, which reads `depends_on` between findings, never sees them. A test checks that no map edge changes a road.
- **Built ahead (owner decision 5).** After the spike, every chapter of every `author_work` pack gets a proposed map. One `kb.argument` call per chapter returns the map and that chapter's position proposals (D3); the owner's review queue takes them; until then no agent, the tutor included, reads it. A road never waits for a map: D5 is offered only where a reviewed map exists. Map state therefore changes the act, not the road.
- **Cost of an added pack.** Shown when the owner marks the pack, from the spike's measurements:
  - owner time: its chapters × (median minutes per map + positions per chapter × median minutes per position);
  - model spend: its chapters × cost per chapter call, within the per-pack cap of D7.
- **Lifecycle.**
  - A map is keyed by (material sha256, outline path).
  - On a pack rebuild its citations are re-anchored like findings' citations. An element with any citation that cannot be mapped becomes `orphaned`: hidden from the tutor and from D5 until the owner reviews it again. This is stricter than ADR-0039 P8's "every span" rule for findings on purpose: an element is at most 3 sentences, so one lost citation leaves a claim unsupported.
  - A reviewed map is never replaced automatically. A new proposal for a changed chapter enters review beside it.
  - Proposals are idempotent by (chapter input hash, `kb.argument`@version), so a retried job adds nothing. A chapter with a reviewed, non-orphaned map is re-proposed only when its input changes or the owner asks, so a prompt or model bump does not re-queue every chapter for review. An owner request adds its request id to the key, so it is not deduplicated away.
- **Who reads a reviewed map.** One rule for all four readers: the WEB-KB chapter map view, the tutor, the D5 questions compiled for a learner, and `judge.explain` grading them. A map is read for a user only if the user is an entitled caller in the ADR-0039 B8 sense (the pack's owner, or a user who attached his own copy of the same material sha256) or the pack is `shareable` and the user is a member of a course built on it (ADR-0017).
  - Otherwise the view does not show the map, D5 is not offered on that user's roads, and the tutor says the map is unavailable to him. So a course member on the owner's `personal-use` pack gets no map text in questions, answers, notebooks or transcripts. This rule is added to the B8 cross-user test.
  - A map of a pack outside the active manifest is read by no one (P5).
  - The view shows a chapter's map once the learner has no open D5 question on it, so the map does not give away the answer.
  - No `brain/v1` id returns a map. An L2 summary on MCP is a short abstract under the personal-use card rules (ADR-0039 B8 invariant 2); a map lays out a chapter's claims, reasons and evidence in order, close to a restatement of the chapter, so v1 keeps it off MCP (ADR-0002).
- **Spike `argument-maps`, rule written first (A6).**
  - **Instrument.** Spike-local: a review script that stamps opened and decided times and counts elements edited, deleted and added. It depends on neither SRV-KB nor WEB-KB.
  - **Copyright.** Map and position proposals, the owner's edits and the review log are derived from a `personal-use` book, so they live under `data/spikes/argument-maps/`, which git ignores, and are never committed. Only the script, the seed, the chapter numbers, counts, minutes, seconds and cost go into `spikes/argument-maps/` and its RESULT.md.
  - **Selection.** 8 of the pilot's 23 chapters, chosen before any output: chapters sorted by page count ascending, ties by outline order, cut into quartiles of 6, 6, 6 and 5 chapters; each quartile is shuffled by a generator seeded with sha256 of the pack id, and its first 2 are taken. The seed and the list are recorded first.
  - **Measured, per chapter call:** model cost; wall seconds; positions proposed. **Per review:** the owner's minutes per map and per position (opened → decided); the edit share.
  - **Edit share.** Pooled over all 8 maps: (elements edited + deleted + added by the owner) ÷ (elements proposed + added).
  - **Rule.** Maps stay ahead for every chapter if the median review time per map is at most 10 minutes and the pooled edit share is at most 0.5. Otherwise maps are built only for chapters the owner selects, which narrows owner decision 5. Position review time is reported, not gated.
  - **Spend.** `live_runs_usd`, of which about $3.76 was left on 2026-12-02 ($36.24 spent of $40). The spike first projects its cost from 2 chapters; it stops and asks for a top-up if the projection exceeds what is left.

### D3. Positions over time

- A **position** is a reviewed L4 finding with:
  - `attributed_to`: a set of `aut:` ids. It is the work's full byline, except in a transcript with speaker turns, where it is the one byline speaker of the cited turns (a subset of the byline). A transcript position cites turns of one speaker; a claim two speakers both assert gives one position each;
  - a concept;
  - the `as_of` of its work;
  - an ADR-0015 kind among `conclusion`, `tradeoff`, `decision` and `definition`.

  The field is named `attributed_to` because ADR-0015's finding already has `author` (learner or agent).
- **The work's own voice.** A position needs a span where the work asserts the claim in its own voice. Not positions:
  - a view the work reports ("critics argue …");
  - forewords and quoted passages;
  - in a multi-speaker transcript, any turn not by a speaker in the byline. A position from a transcript is attributed to the speaker of its turn, never to the whole panel; a transcript without speaker turns gives no positions. A test: a two-speaker transcript yields positions attributed to one speaker each, never labelled joint.

  The review confirms the span.
- **Attribution only in review.** `attributed_to` is set only when the owner accepts the position in review. Findings written through `propose`, the tutor or the learner cannot carry it (INV-AUT-1).
- **Shown with its whole attribution.** Every position, in D3 lists, D4 comparisons and `aut:` cards, shows its whole `attributed_to` set. A position whose `attributed_to` has more than one author is labelled joint. A position from a translation is labelled "in translation".
- **Order.** An author's positions on a concept are listed by an ordering date derived at read time: the work's `as_of`, or for a translation the original work's date. Ties go to outline order, then to finding id. The pack's own `as_of` facet, which ADR-0039 uses for freshness and `supersedes`, is not changed.
- **Revisions.** When a later work states a different position on the same concept, a model may propose a `revises` link, which the owner reviews.
  - `revises` needs overlapping `attributed_to` sets. Positions with disjoint sets are a comparison (D4), not a revision. Wherever this ADR states a `revises`, comparison or display rule, the set compared or shown is the position's `attributed_to`, never the work's byline.
  - It is a new finding link kind. It never sets validity (`superseded_by`) and is not read by the current-state rule, so both positions stay valid and listed.
  - Where the `attributed_to` sets overlap but differ (*Mastering Bitcoin* editions 2 and 3), the link is shown as "the edition changed", never as "the author changed his mind".
  - A position is never inferred from silence.

### D4. Comparison of authors

For one concept (`con:` id), the reviewed positions whose `attributed_to` sets are disjoint are listed side by side. So A's solo book and B's turn in an {A, B} panel are compared; A's solo book and A's turn in that panel are not.

- Positions with overlapping `attributed_to` sets (*Mastering Bitcoin* editions 2 and 3) never appear in a comparison; they appear only in D3, through `revises` and "the edition changed". So no view shows an author contradicting himself. A test covers the overlapping case.
- A relation is shown only when an ADR-0039 B4 `agrees` or `contradicts` link exists between their cited spans **and** the owner has confirmed it in comparison review. B4 links get no owner review of their own, so this confirmation is the gate here.
- Otherwise the pair is marked "not compared". That includes B4 `refines` and `supersedes` links, which describe material, not a disagreement between authors.
- An unconfirmed relation reaches no agent and no view.
- B4 runs only between packs that share a concept, so two authors inside one pack (an edited volume) are always "not compared".
- No verdict on which author is right is shown. The learner judges, and that judgement can be a retrieval act.
- The author layer reports the share of position pairs on a shared concept that have a B4 link, so the owner sees how much "not compared" there is.

### D5. "What would the author say" (retrieval act)

- **Where.** Only at waypoints with lens `argument` and skill `explain` (ADR-0041 C1, C3). Shown a claim or question from the chapter, the learner predicts the author's reasons, or his position, before the reveal.
- **Templates.** The `argument` lens has four `explain`-level templates, one per step. D5 fills the `claim`, `evidence` and `counterexample` templates from the reviewed chapter map instead of the span text. The `assumptions` step is excluded: assumptions are inferred, not the author's. No template is added, so the lens keeps its 95.
- **Which pack and chapter.**
  - The pack is the active `author_work` pack holding most of the waypoint concept's evidence spans; ties go to the earlier `as_of`, then to outline order.
  - The chapter is the one in that pack holding most of those spans; ties go to the earlier chapter in outline order.
  - The act is offered only if that chapter has a reviewed map and the learner may read it (D2, "Who reads a reviewed map").
- **Owners.** SRV-MAZE owns the offer rule and fills the templates at road build; SRV-RECALL owns completion and grading.
- **When.** Questions are compiled when the road is built (ADR-0041 C3). A map reviewed later enables D5 on that road only at its next rebuild.
- **Grading.** By `judge.explain` against the reviewed map or position, never against the model's own idea of the author. It records a prediction signal and completes a waypoint like any act (ADR-0041 C4, C5).

### D6. The boundary (INV-AUT-1, owner decision 4)

Three layers, each with its own test.

1. **Closed schema.** The author record holds only:
   - ids and aliases;
   - works with dates, bylines and translation fields;
   - affiliation as stated in a work, with its span and the work's `as_of`;
   - positions with their spans;
   - maps with their elements, edges and citations.

   There are no fields for personality, psychology, motives, character, health, beliefs outside the works or private life. A schema test rejects any other field.
2. **Owner review is the gate.** Nothing about an author reaches an agent, the tutor included, before review: no map, position, byline binding, `revises` link or comparison relation. The review form carries a reject reason `attributes_motive_or_trait`. Only review sets `attributed_to` (D3) and binds a byline (D1).
3. **A filter, not a guarantee.**
   - A versioned ru/en vocabulary of motive and trait markers, applied only to statements whose subject is the author (his name, an alias, "the author" or a pronoun for him).
   - A match does not drop the proposal: it enters the review queue flagged.
   - A fixture of at least 20 cases per language, including domain terms that must not be flagged ("selfish mining", "эгоистичный майнинг", a BIP's "Motivation" section). Every proposal the owner rejects with `attributes_motive_or_trait` is added to the fixture, so the miss rate is measured on cases the vocabulary's author did not write.
   - The false-flag and miss rates on the fixture are reported with each vocabulary version; the revisit condition watches the miss rate.

**The tutor.** It answers "why does the author think so?" only from a reviewed map's `reason` and `evidence` elements and reviewed positions, with citations; otherwise it says the work does not state it. `assumption` elements are shown as inferred structure of the argument, never as the author's belief. Enforcement:

- the rule is in the tutor's registered prompt;
- every tutor answer with a statement whose subject is an author passes the layer-3 filter, whether or not it cites a map, before it is shown. SRV-TUTOR validates the whole answer before display today. On a match the answer is replaced by the cited map elements or positions themselves, with their citations, or, when it cites none, by "the work does not state it"; the event is logged for review;
- when the tutor streams answers (SSE, deferred), the change that adds streaming keeps this check ahead of display, holding back each sentence with an author subject until it passes.

### D7. Cost and `brain/v1`

- **Slot `kb.argument`** proposes maps, positions, byline bindings and `revises` links.
  - It runs on the pack owner's credentials, as `ingest.context_prefix` does. Its prompts are registered, it has an empty tool set, and the chapter text is passed as data, never as instructions (ADR-0039 B7).
  - Initial model: a strong Claude model, the one the spike measures (it reads a whole chapter). The binding is set in SRV-AGENT like every B7 slot.
  - **Lane.** Offline, on the `worker`, one chapter per job, each job re-enqueuing the next, as `ingest.context_prefix` does (ADR-0039 B7). The worker serves jobs in order at concurrency 1, so while maps are built a tutor answer can wait for at most one chapter call. The spike measures its wall seconds; the bound (wait + NFR-TUTOR-1's 30 s) is stated to the owner when he marks a pack, as B7 does for prefixing.
  - It spends on the `index` ledger line (owner decision 6). ADR-0039's amendment of ADR-0005 puts pack overlays (context prefixes, L2 summaries, link judging) on the `index` line; maps and position proposals are per-pack derivations in the same sense (derived per pack, rebuilt with it, outside the material), so they join that line. Per-pack cap: chapters × the spike's median cost per chapter call × 1.2 (the 20% margin is an initial value, as in ADR-0039 B7), covering everything one call returns. When the cap is reached the job stops and the owner tops up.
  - SRV-AGENT binds the slot; SRV-CONFIG declares it in `reader.yaml`; SRV-OBS adds the prompts to its list.
- **`open` accepts `aut:<id>`.** It returns the author's works and his reviewed positions per concept, each with its whole `attributed_to` set, under ADR-0039 B8 invariants 1–4 (role filtering, the personal-use card rules, the token budget, no unreviewed findings).
  - When the answer exceeds the budget, works come first, then positions by concept and ordering date (D3), with `more: true` and a continuation cursor.
  - The B1 walk test also starts from `aut:` ids.
  - An author with no work visible to the caller gets the same refusal as a missing id.
- **Export.** Only the owner's export carries `authors.json` and `maps/`; a course member's export carries neither (ADR-0017), and positions are the owner's reviewed findings, so it carries no finding with `attributed_to` either. An import that meets an `attributed_to` id missing from its `authors.json` refuses the archive, like any other dangling reference. Importing the owner's own archive keeps its review state; anything else imported re-enters review.

## Rejected options — why (numbers)

- **B, interviews and social media.** Excluded by owner decision 2. Remarks outside a work carry no edition or `as_of` a reader can check, and storing their text is often against the platform's terms.
- **C, a personality model.** Excluded by owner decision 4. No citation can support a claim about a real person's motives, and INV-AUT-1 gates every author statement through review.
- **E, maps on demand.** Roads would wait for owner review, and the set of reviewed maps would become an input of road determinism. Built ahead, 23 maps cost about 4 hours of review once at the 10-minute threshold (owner decision 5).

## Amends

| ADR | Section | Was | Becomes | Why |
| --- | --- | --- | --- | --- |
| ADR-0041 | Context, decisions 4 and 8 | Author behaviour modelling is a deeper task; the author's thinking gets its own ADR later | Settled by this ADR: published works only, D2–D5, the INV-AUT-1 boundary | The owner asked for the ADR now |
| ADR-0041 | C6, author profile | Published, cited facts only | Byline as owner-bound `aut:` ids and translation fields (D1); positions as reviewed findings with `attributed_to` (D3); INV-AUT-1 | Positions need an author identity across works |
| ADR-0041 | C4, retrieval acts | Answer, prediction, explanation, computed value, found error | Plus "what would the author say" at `argument` × `explain` waypoints (D5) | Owner decision 3 |
| ADR-0041 | C3, `argument` lens | Templates filled from span text | Its `claim`, `evidence` and `counterexample` templates at `explain` may also be filled from a reviewed chapter map (D5); still 95 templates | No new template |
| ADR-0041 | C5, `judge.explain` uses | Note checks, explain-backs, the day-7 test | Plus the D5 act | One grader for all acts |
| ADR-0039 | B1, L0 row | Source profile fields | Plus the byline as `aut:` ids, the translation fields and `author_work` (SRV-INGEST); the L4 row's builders gain `kb.argument`, whose position proposals become findings only through owner review | Positions across works |
| ADR-0039 | P4, registry view | Concepts and aliases | Plus the author table and its aliases | `brain_version` covers authors |
| ADR-0039 | P5, manifest visibility | Packs and their overlays | Plus authors, visible only through a work in the active manifest, and maps, read only for packs in the active manifest | No author or map without a visible work |
| ADR-0039 | B7, judge slots | … plus ADR-0041's `judge.explain` | Plus `kb.argument` on the pack owner's credentials, empty tool set, offline on the `worker` one chapter per job; maps and position proposals join the pack overlays on the `index` line (its ADR-0005 row), with a per-pack cap of chapters × measured cost per chapter call × 1.2 | Model passes need a slot and a payer |
| ADR-0039 | B8, `open` typed ids | `src:`, `sec:`, `con:`, `fnd:`, `spn:`, `les:` (plus ADR-0041's `lns:` and `rd:`) | Plus `aut:` under the D7 rules | Agents can read works and reviewed positions |
| ADR-0039 | B11, ownership | — | SRV-KB: authors, maps, positions, `revises`, comparison, the map-reader rule, INV-AUT-1. SRV-INGEST: bylines, translation fields and `author_work` in the profile overlay. SRV-TUTOR: the "why" rule and its filter. SRV-MAZE: the D5 offer rule, the pack and chapter rule and filling the templates from a map at road build. SRV-RECALL: D5 completion and grading. SRV-AGENT, SRV-CONFIG, SRV-OBS: `kb.argument`. SRV-MCP: `aut:`. SRV-EXPORT: `authors.json` and `maps/`. WEB-KB: map review, comparison review and view, the chapter map view | Each new part has one owner spec |
| ADR-0015 | Knowledge model, finding and link | Finding fields incl. `author` (learner or agent); links `supports`, `contradicts`, `supersedes`, `depends_on` | Plus `attributed_to` (set of `aut:` ids: the work's byline, or the speaker of a transcript turn; review only) and link kind `revises` (overlapping `attributed_to` sets, never sets validity) | Positions and their revisions |
| ADR-0017 | Archive layout | … plus ADR-0041's `learner/` and `tasks/` | Plus `authors.json` (ids, aliases, works) and `maps/<pack>/<chapter>.json` (elements, edges, citations), in the owner's export only; positions travel as findings with `attributed_to`; covered by the import invariant | The owner's reviewed work is his data |

## Rework (A8)

| Item | Count or size |
| --- | --- |
| This ADR | 1 |
| Pointer lines: ADR-0041, ADR-0039, ADR-0015, ADR-0017 | 4 |
| `docs/roadmap.md`: sentences in the SRV-KB, SRV-TUTOR, SRV-RECALL, SRV-MAZE, SRV-MCP, SRV-INGEST, SRV-EXPORT and WEB-KB rows | 8 |
| `AGENTS.md`: loop steps 2 and 6 follow a task's `lands_in:` (an owner rule of 2026-12-02, in force now; see below) | 2 lines |
| `docs/progress.yaml`: tasks added (owner acceptance, spike `argument-maps`, the author store, the author acts, `aut:` in `brain/v1`, export, WEB-KB); `lands_in:` on the 7 ADR-0041 work tasks; the rejection comments | 7 added, 7 edited |
| Existing code, estimates | `ingest` (10,087 lines): bylines, translation fields, `author_work` and unit confirmation in the profile overlay, +80–140. `tutor` (1,521): the "why" rule, the filter on author-subject answers and its fallback, after the ADR-0041 tutor revision, +60–100. `agent` and `config`: the `kb.argument` slot and cap, +30–60. `obs` (7,917 lines, as ADR-0041 counts them): the slot's prompts in its list, +10–20. New in `kb` (not built): authors, maps, positions, `revises`, comparison, filter, map-reader rule, 700–1,000. `maze` and `recall` (not built in this form): the D5 offer, template filling and grading, +80–150. `mcp` (not built): `aut:`, +60–120. `export` (not built): `authors.json`, `maps/`, the import check, +40–80. `web` (WEB-KB not built): map, byline, position and comparison review, the comparison view, the chapter map view, 600–1,000 |
| Approved specs that change, each with its tests (H2), only once this ADR is accepted | SRV-INGEST, SRV-TUTOR, SRV-AGENT, SRV-CONFIG, SRV-OBS, and SRV-RECALL (approved in stage 6; revised with SRV-MAZE, as ADR-0041 does) |

**The `lands_in:` rule.** Owner decision 1 says where this work lands and who merges it. The agent wrote it in `AGENTS.md` as a general rule keyed on a new task field, `lands_in:`, which no task outside ADR-0041 and this ADR carries; the existing `branch:` field (on 59 lines of `docs/progress.yaml` on the base branch, including in-progress tasks such as V.onboarding) keeps its meaning and its self-merge. The rule is an owner rule, in force now rather than with this ADR. It narrows ADR-0019's self-merge for those tasks only, as A9 does for ADR PRs, and grants the agent nothing, so it needs no ADR-0019 Amends row. If ADR-0041 or this ADR is rejected, the removal PR deletes the tasks and no task carries `lands_in:`. The owner confirms the general wording (Decided by the agent, item 12).

## Consequences

- **Easier:**
  - the learner sees how each chapter argues, what each author holds on a concept and how that moved across works, all with citations;
  - "what would the author say" gives the retrieval loop a new act.
- **Harder:**
  - every map, position, byline binding, `revises` link and comparison relation passes the owner's review before use: about 4 hours for the pilot's maps once at the 10-minute threshold, plus the positions, whose count and minutes the spike measures;
  - each added author work costs its chapters × the measured review minutes for maps and positions;
  - while maps are built, a tutor answer can wait one chapter call on the worker;
  - a course member on a `personal-use` pack gets no maps and no D5 act;
  - authors need alias approval like concepts;
  - PR #52 stays open until the stage 6 and 7 modules these tasks need exist (S7.SRV-KB, S7.SRV-MCP, S7.WEB-KB, S6.SRV-RECALL), as owner decision 1 asks.
- **Forbidden:**
  - personality, motives or character of an author in any field, prompt output or tutor answer;
  - interviews and social media as author works;
  - an unreviewed map, position or relation reaching any agent;
  - showing a position without its whole `attributed_to` set, attributing a co-authored or translated work's position to one person, or attributing one speaker's turn to a whole panel.

## Decided by the agent, for the owner to confirm

1. **The six roles of a map** are as in D2; `assumption` is allowed but always marked inferred, and never becomes a finding.
2. **The spike's instrument, selection and thresholds:** a review script, with proposals kept uncommitted under `data/`; 8 chapters, 2 per page-count quartile of 6/6/6/5 by a seeded shuffle; median review at most 10 minutes per chapter map; pooled edit share at most 0.5 (initial values). A failed rule narrows owner decision 5 to chapters the owner selects.
3. **The chapter unit:** a versioned vocabulary of chapter-title patterns proposes units, all top-level nodes when none match; the owner confirms them; a paper, BIP or transcript is one unit.
4. **`author_work`:** maps and positions only for packs the owner marks, never for `auto` intake.
5. **Talks** count as works only as transcripts published by the author or the venue, under a licence that allows storing them, attributed by speaker turn.
6. **Opaque `aut:` ids**, random, so no author name reaches a trace; byline bindings confirmed by the owner.
7. **`revises`** as a new link kind rather than `supersedes`, so an author's earlier position stays valid; only between overlapping `attributed_to` sets.
8. **The filter flags, never drops**; it checks every tutor answer with an author as subject, and the tutor falls back to the cited elements on a match.
9. **D5 at `argument` × `explain` only**, from three of the lens's four existing templates, with the pack and chapter rule of D5.
10. **The chapter map view waits** until the learner has no open D5 question on that chapter.
11. **Maps stay off MCP in v1**, and one map-reader rule (entitled caller, or a `shareable` pack) covers the view, the tutor, D5 and grading.
12. **The `lands_in:` rule** in `AGENTS.md` as the general form of owner decision 1, on a new task field rather than the existing `branch:`.
13. **One `kb.argument` call per chapter** returns the map and the position proposals, on the `worker`, with a strong Claude model; the cap covers both.
14. **Disjoint `attributed_to` sets only in D4**; overlapping sets appear only through `revises`; a transcript position is attributed to the speaker of its turn.

## Open questions

None. The six decisions of 2026-12-02 settle the scope.

## Sources

- ADR-0041: Context decisions 4, 8, 12 and 13–17; C1, C2, C3, C4, C5, C6, C7.
- ADR-0039: B1, B4 (pair link runs, `agrees`, `contradicts`, `refines`, `supersedes`), B7, B8, B11, P4, P5, P8.
- ADR-0015 (proposed; its links are relied on through ADR-0039's amendment of it).
- ADR-0002 for licence classes and what may leave the owner's machine; ADR-0017 for course roles and the archive.
- ADR-0019 for self-merge, narrowed by the owner's `lands_in:` rule.
- `pilot/bashir/build_course.py` for the existing chapter-title match on the pilot.
- ADR-0008 and `docs/progress.yaml` (V.SRV-INGEST-min) for the pilot outline counts.
