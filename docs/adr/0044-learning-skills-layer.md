---
id: ADR-0044
title: Learning skills layer — skills as rows of `skills.yaml` selected by code, compile-time skill content approved at G2 and runtime moves over approved items, a scoped citation exemption for constructed exercise text, and the behaviour signals skills need mapped onto learner events (amends ADR-0004, ADR-0005, ADR-0009, ADR-0039, ADR-0041; proposes extensions of ADR-0043's event model)
status: accepted            # the owner, 2026-12-04 (confirm round 3)
date: 2026-12-04
verified_by: "proposed: SRV-SKILLS vectors (VEC-SKILLS-1 catalogue loads and validates; VEC-SKILLS-2 select cases; VEC-SKILLS-3 arm assignment; VEC-SKILLS-4 follow-up cases; VEC-SKILLS-5 principle-pair slot rules and the control-arm removal); property tests that select is pure, never returns a content skill for a learner state, never returns a move without one, returns nothing for a disputed concept, and never returns two conflicting skills; a property test that replaying a log with and without follow-up answers gives the same concept state; a test that reader.skills imports no model client; the spike principle-pair-cost passing its rule before skill A1 is enabled; trace-check green"
revisit_when: "proposed: principle-pair-cost fails its rule on either run; the pre-registered A1 estimate (research note section 6) has an upper 95% bound below 0; more than 1 in 5 (chosen) constructed cases are found at G2 to contain an uncited factual claim about the material, counted by the owner over the first 3 lessons; or a runtime move is found whose served item was not in a G2-approved revision"
supersedes: []
amends: [ADR-0004, ADR-0005, ADR-0009, ADR-0039, ADR-0041]
---

## Context

> Amendment proposed by [ADR-0046](0046-learner-goal-profile.md) (2026-12-05): A11 mission far cases move from `deferred` to `proposed`, their mission read at compile time from the owner's current goal under compile consent; `skills_plan` carries A11's per-lesson far-case surface (A1's arm stays out of the plan); A1's analysis is stratified by that surface; `select` gains no goal dimension. In force once ADR-0046 is accepted; then, where the two disagree, ADR-0046 wins.

The owner (2026-12-04, paraphrased from Russian): the hub is largely a composition of skills; take the existing tutoring skills and point them at one goal, a learner who is made to think more abstractly; and track the learner's behaviour so that the next iteration of learning is formed by data, not by ad-hoc prompts. The same day the owner placed the skills in the lesson pipeline (coordinator message, 2026-12-04): a code-only `skills_plan` stage before `draft`, the draft filling planned slots, code rules checking them, runtime moves chosen by code from concept state, and a skill id on every serve event feeding a pre-registered keep-or-drop rule.

Inputs:

- [docs/research/learning-skills-abstraction-2026-12.md](../research/learning-skills-abstraction-2026-12.md) (the *skills note*): the catalogue A1–A11 (section 4.2), packaging as `skills.yaml` rows selected by code (4.3), the conflicts list (4.4), the first slice A1 `principle-pair` with A9 (5) and a pre-registered within-learner estimate (6).
- [docs/research/course-structure-graph-2026-12.md](../research/course-structure-graph-2026-12.md) (the *graph note*): objectives with a level, alignment edges, rules G-1..G-11, the lesson rhythm, and the same constructed-text conflict (8). Its section 8 says objectives and cell `concepts` need their own proposed ADR.
- [docs/research/visual-learning-excalidraw-2026-12.md](../research/visual-learning-excalidraw-2026-12.md) (the *visual note*): diagram roles by concept state, and the events `diagram_shown` and `diagram_drawn` they would need (5.4).
- ADR-0041 (accepted 2026-12-04): rules decide, only the route adapts (C1), no model decides mastery (A3 rejected), only machine-graded first-attempt `check` answers count, graded items name exactly one concept, ≤ 10 taught concepts with ≥ 2 machine-graded check items each, ≤ 20 check items.
- ADR-0043 (proposed, branch V/learner-model-spec, under review) and the SRV-LEARNER draft that encodes its Decision 4: server-written `serve` rows at session start; `served_as` ∈ {`in_lesson`, `recheck`, `review`, `dispute`}; an answer takes the `served_as` of its session's `serve` row for that item, else `in_lesson`; `session_kind`. Its Decision 7 freezes learner-rules Decisions 2–3 once any counted item carries a `facet`, and keeps A7 off until a facet measurement. This ADR builds on that event model and does not edit it. What it needs beyond it is listed as proposed extensions (Decision 6).
- SRV-TUTOR (approved): one tool-less model call per question (FR-TUTOR-7); the focused cell's text is sent with the question (FR-TUTOR-5, FR-TUTOR-6); blocks grounded by code (INV-TUTOR-2).
- SRV-PIPELINE's declared stages (`server/src/reader/pipeline/stages.yaml`): `first: [draft]`, `checks: [rules, lab_verification, fact_check, adversarial_review]`, `loop: [revise]`, `final: [findings]`; rules check `explain` claims and `changed`/`erratum` cells only (`rules.py`), so check-item stems are not claims under any rule today; `max_output_tokens` 32,000 for notebook stages against measured maxima on L02 of 17,591 (draft) and 25,825 (revise), both measured before ADR-0041's keyed items existed. The G2 report requires the final revision to equal a deterministic function of the last model-written one (FR-PIPELINE-8 (d)).

What the repository has today: no skill is named anywhere; each "skill" is implicit in a prompt or a cell kind (skills note 4.1). Nothing asks the learner for the shared structure or the principle. Learner events do not exist yet.

## Options

| Question | Option | Gives | Costs (numbers) |
| --- | --- | --- | --- |
| What a skill is | **K1. A row of `skills.yaml` (data), selected by a pure function** | Replayable; reviewable in a diff; one place for triggers, grading and cost | A schema and a selector to maintain |
| | K2. Model-invoked Agent SDK skills (`SKILL.md`) inside the tutor | Reuses the SDK format | Needs the Skill tool and extra turns in a call that is one tool-less call by design (FR-TUTOR-7); the model chooses, so the choice is not replayable |
| | K3. Prompt paragraphs per stage, no catalogue | Least code | No trigger, grader or signal is declared; iterations stay ad hoc |
| Who selects | **W1. Code: `select(moment, concept_state, objective_level, rules)`** | Deterministic; auditable from the log | Coarse triggers |
| | W2. The model picks a move per turn | Fine-grained | A per-learner model judgement (ADR-0041 A3 rejected); a model call per learner action whose cost no spike has measured |
| Where skill content comes from | **P1. Compile-time content in planned slots, approved at G2; runtime moves only select approved items** | Inside ADR-0041 C1; verified by the compile checks | Unforeseen gaps get no new text |
| | P2. Runtime generation per learner | Fitted text | C2's cost ($1.39–6.37 per regenerated lesson) and no G2 |
| Constructed exercise text | **X1. A new cell kind `principle_pair` whose case texts are declared constructed, with a scoped exemption** | The exemption is one schema location; the principle stays a cited claim | An ADR-0004 kind; renderer and workflow updates |
| | X2. A `constructed` flag on any field of `explain` | No new kind | Any claim cell could become uncited by setting a field |
| | X3. No exemption: cite each case | No rule change | Cases would have to be the book's own examples, which share surface features with the explanation |
| Behaviour signals | **S1. Map each signal onto ADR-0041/0043 events; list every gap as a proposed extension** | No silent schema growth; one review | Signals wait on the owner |
| | S2. A separate skills telemetry table | Free to evolve | A second log outside ADR-0041's replay, export and deletion rules |

## Decision

K1, W1, P1, X1, S1. Every number marked *chosen* is an initial policy value (ADR-0039 A5) and a hypothesis.

**1. A skill is a row of `skills.yaml`.** The catalogue lives at `server/src/reader/skills/skills.yaml`, byte-identical to `spec/fixtures/SRV-SKILLS/skills.yaml` (SRV-SKILLS, `status: draft`, in the same change as this ADR). It carries a `catalogue_version`. A row has:

| Field | Meaning |
| --- | --- |
| `id`, `name` | `A1`…`A11` and a slug (`principle-pair`) |
| `purpose` | One sentence: the learning effect, with its source |
| `class` | `content` (cells or items written at compile time, approved at G2) or `move` (a runtime selection among approved items) |
| `layer` | `plan` (G1), `compile`, `cell`, `route`, `tutor` |
| `trigger` | `moments` × `concept_states` × `objective_levels` × `knowledge_types`; a row fires when all four match |
| `move`, `abstraction_push` | What is shown or asked, and why it moves the learner from the instance to the structure |
| `slots` | For `content` skills: the parts the drafter must emit, which the rules stage checks |
| `grading` | `machine`, `self`, `fsrs`, `rule` or `none`, and `counted` (whether ADR-0041's counting rule can apply) |
| `cost_class` | `c0` code only, $0; `c1` compile-time model tokens, measured by a spike before the row is enabled; `c2` a runtime model call per learner action, never enabled in v1 |
| `conflicts`, `rank` | Ids that may not fire together at one moment (symmetric); precedence (lower wins, ties by id) |
| `signals` | The behaviour signals of Decision 6 the skill needs |
| `needs` | ADR decisions, spikes or specs that must land before the row is enabled |
| `status` | `enabled`, `proposed` or `deferred` |

The trigger dimensions are closed lists:
- `moments`: `plan` (G1), `compile` (the `skills_plan` stage), and the runtime moments of ADR-0041's workflow, `entry` (session start, re-checks), `start` (pretest), `explain`, `practice`, `check`, `review` (a review session), plus `tutor_answer`.
- `concept_states`: `none` (no learner: G1 and compile time) and ADR-0041's `new`, `learning`, `gap`, `mastered`, `disputed`.
- `objective_levels`: the graph note's `remember`, `understand`, `apply`, `analyze`, and `unspecified`.
- `knowledge_types`: `fact`, `pattern`, `principle`, and `unspecified` (*chosen*: a three-way simplification of the knowledge-component kinds of the KLI framework, Koedinger, Corbett & Perfetti 2012, not re-read for this ADR).

**In v1 the last two dimensions are always `unspecified`.** Neither has a schema home: objectives and their levels need the graph note's own proposed ADR, and no source assigns knowledge types. Until an accepted ADR adopts owner-approved labels, every caller passes `unspecified`, and no value written by the drafter is ever passed to `select`. Otherwise a drafter labelling a concept `remember` would switch a skill off, which is a model selecting a skill. A1 therefore fires on every `teaches` concept, as the skills note proposes.

Three rules of the schema encode ADR-0041 and are checked when the file loads:
- a `content` row's states are exactly `[none]` (C1: content never depends on a learner);
- a `move` row lists neither `none` nor `disputed` (route actions are suspended while a concept is disputed);
- no `enabled` row has `cost_class: c2` (no runtime model call; ADR-0041 A3, B3).

**2. Selection is code.** `select(moment, concept_state, objective_level, rules, *, knowledge_type="unspecified") -> tuple[skill id, ...]` is a pure function in SRV-SKILLS: the `enabled` rows whose trigger matches all four values, in (`rank`, id) order; a row is dropped when a row already kept conflicts with it; at most `policy.max_moves_per_moment` moves are kept (*chosen*: 1, the one-scaffold-per-turn rule the skills note found in `learn` and `fintech-highload-tutor`). An unknown value raises. The model writes content inside slots that code chose; it never chooses a skill. The concept state a runtime move reads is replayed from the live log at the moment of the call.

**3. Where skills apply (the owner's placement, 2026-12-04).** Status is per row of the catalogue: only A1 and A9 are the first slice; every other row is `proposed` or `deferred` and is listed here only to fix its place.

| # | Pipeline point | What happens | Skills (status) |
| --- | --- | --- | --- |
| 1 | Course plan, G1 (SRV-PLAN) | Course-level content approved at G1 | A11 mission far cases (`deferred`); a course project (graph note, not catalogued). ADR-0041's `prerequisites` stage stays where ADR-0041 put it |
| 2 | **New stage `skills_plan`** (code, task none, $0), `order.first: [skills_plan, draft]` | `plan(concepts, rules) -> skill plan` (data): per known concept, `select(compile, none, unspecified, rules)` with each skill's slots; for a first compile, whose concepts the drafter proposes, the same selection as one lesson-wide table. The plan carries no arm and no salt, so the drafter never knows a concept's arm. The stage's input hash covers the bytes of `skills.yaml` and the concepts | A1 (`enabled`); A2, A3, A4, A5, A8, diagram slots (`proposed`) |
| 3 | `draft`, `revise` | The prompt receives the plan as required output slots | as planned |
| 4 | `rules` | The plan is recomputed by code on the drafted `teaches` (with `unspecified` levels and types). New code rules: `skill_incomplete`, `skill_unplanned`, `facet_unplanned`, `case_too_long`, `principle_uncited`, `facet_items_missing`, `options_unbalanced` (SRV-SKILLS FR-SKILLS-5), plus ADR-0041's own G-4 and G-7 of the graph note. Every other G rule waits for the objectives ADR | A1 |
| 5 | `lab_verification` | Runs A3's faded labs (fail without the learner's step, pass with the reference) and A5's predictions | A3, A5 (`proposed`) |
| 6 | `fact_check`, `adversarial_review` | The principle is a claim with a verdict key, cited and fact-checked; constructed text is exempt from citation but reviewed (Decision 5) | A1 |
| 7 | `findings`, G2 | `findings` removes control-arm `principle_pair` cells and stamps every concept's arm (Decision 7); G2 shows the A1 slots per taught concept (an alignment matrix by concept; the per-objective matrix waits for the objectives ADR) | A1 |
| 8 | Runtime (SRV-LEARNER session open; a tutor answer) | `select(moment, state, unspecified, rules)` picks moves among G2-approved items; nothing is generated; the tutor stays one tool-less call | A9 (`enabled`); A6, A7 (`proposed`); A10 (`deferred`); diagram role by state (not catalogued: needs the visual note's ADR and its `diagram_shown`, `diagram_drawn` events) |
| 9 | Diagnose and analytics | Every `serve` row and answer carries the serving move and the catalogue version (E2); content skills are read from the served revision; a pre-registered keep-or-drop rule per skill (Decision 8) | all enabled |

`skills_plan`, the new rules, the `findings` change, the alias expansion and verdict key for the principle claim, and the rubric questions are changes to SRV-PIPELINE, a complex area (compile verification stages). They are listed in Amends and Rework and are specced in SRV-PIPELINE's own revision, with deep-reviewer approval; SRV-SKILLS owns only the pure functions they call.

**4. Content skills versus runtime moves.**
- **Content** (`class: content`): cells, items and facets the drafter writes into planned slots. They pass every compile check and the owner approves them at G2. They are the same for every learner (C1). A1's two check items are the concept's 2 required machine-graded items, so ADR-0041's caps hold (10 concepts × 2 = 20). At 10 concepts A1 fills all 20 check slots, so no other counted skill item (A2 as a check item, A6) fits in such a lesson.
- **Moves** (`class: move`): a runtime choice, by code, of an item that is already in a G2-approved revision. A move never writes a revision, never calls a model, never changes a state rule, and is suspended while the concept is `disputed`. This is a third kind of route-only adaptation beside ADR-0041 Decision 6's two actions (an amendment of Decision 6). ADR-0041's Records rule for route actions (a `learner_routes` row, a shown reason, `decline`) applies to scheduled actions; a move is immediate, so it writes no `learner_routes` row: its record is its `serve` row (E1, E2), its reason is shown with it (the skill's name in the UI), and dismissing it leaves the item unanswered. A6 and A7 change ADR-0041's item choice and stay `proposed` behind their own amendments (A7 is ADR-0043 Decision 7's hypothesis H-far).

**5. Constructed exercise text: a scoped exemption from "every claim cites a span" (ADR-0009).**

The baseline: today's rules check `explain` claims and `changed`/`erratum` cells; check-item stems and options are not claims under any rule. This ADR keeps that baseline and adds:

- A new cell kind `principle_pair` (amends ADR-0004) with `concepts` (exactly 1) and `skill: A1`:
  - `cases`: exactly 2, each `{id, text, surface}`, `text` ≤ 120 words (*chosen*, skills note 5), constructed;
  - `prompt`: the comparison question, constructed;
  - `compare`: one item with `answer: {type: self}` and a `key` (the expected shared structure), constructed, never counted;
  - `principle_item`: the id of the concept's `facet: principle` check item, whose `principle` the UI reveals after the compare attempt. Only the pair arm sees the principle text; the control arm sees, after its check attempt, the item's key as ADR-0041 shows every key, and no principle (skills note 6: "no cases, no reveal").
- The **principle is a claim on the principle item**: `check` items with `facet: principle` carry `principle: {text, citations}`, cited, alias-expanded, credibility-stamped and fact-checked with its own verdict key, like an `explain` claim. It sits on the item, not on the pair cell, so the control arm (whose pair cell is removed) keeps a cited principle behind its items.
- `check` items with a `facet` (`principle` or `far_case`, with `far_label` ∈ {`domain`, `context`, `representation`}, Barnett & Ceci 2002) have constructed stems and options.

**Scope of the exemption, exactly:** `principle_pair.cases[].text`, `principle_pair.prompt`, `principle_pair.compare` (text and key), and the stems and options of faceted check items. Nothing else; `explain` cells can never be constructed. Inside the scope:
- `facet_unplanned` (code) allows facets only on the items of concepts whose plan has A1, exactly one `principle` and one `far_case` each;
- constructed text must not state a fact about the material beyond the cited principle. The adversarial review gets three rubric questions: is the far case answerable from the principle alone; can the principle item be answered by surface matching; does each keyed option follow from the cited principle. The third question applies to every keyed pretest and check item of the lesson, faceted or not, which also gives ADR-0041's unfaceted keys a reviewer. A numeric key is checked by a lab where one exists. One more rubric line: no pretest key in a lesson with a `principle_pair` cell states the principle before the comparison;
- the UI labels constructed text "constructed example, not from the book";
- constructed text is never a source: it enters no retrieval index, no L1 card, no fact-check evidence and no tutor source list;
- the tutor path (SRV-TUTOR FR-TUTOR-5): for a focused `principle_pair` cell the cell text sent is the two cases and the prompt only, never the compare key nor the principle; for a focused `check` cell, no key and no principle.

**6. Behaviour signals, mapped onto ADR-0041 and ADR-0043.** "ADR-0043" means its Decision 4 as proposed; if the owner rejects ADR-0043, every row that depends on it waits, and A9 stays `proposed`.

| Signal | Needed by | ADR-0041 (accepted) | ADR-0043 (proposed) | This ADR (proposed extensions) |
| --- | --- | --- | --- | --- |
| **served** | all moves; exposure in the A1 analysis | not recorded | `serve` rows at session start (`recheck`, `dispute`, `review`); in-lesson exposure only on the answer (`in_lesson`) | **E1**: a `serve` row may also be written during an open session for a move, by an idempotent POST, with `served_as = followup`; id from (learner, session, item) as in ADR-0043, so at most once per item per session; by ADR-0043's rule every later answer to that item in that session takes `followup` |
| **which skill** | the keep-or-drop rule | — | — | **E2**: columns `skill` (the serving **move**'s id; null when no move served the item) and `skills_version` (the catalogue version in force when the row was written) on `serve`, `answer` and `recall_rating`. The **content** skill of an item is not a column: it is the item's own `skill` field in the served revision (A1 items carry `skill: A1`) |
| **answered**, **outcome** | all | `answer`; `outcome` graded by the server from the key | `served_as` on the answer | **E6**: `served_as = followup` answers never count, and do not enter the least-recently-answered rotation of re-checks |
| **facet** | A1, ADR-0043 Decision 7 | — | Decision 7 reads `facet` from the served revision | **E3**: copy `facet` and `far_label` into the event, as `answer_type` is copied |
| **hint used** | A1, A9, keep-or-drop | none; `tutor_questions` is never read by the diagnosis | — | A1: a skipped `compare` item means "revealed without an attempt", no new field. **E4**: a server-written kind `assist` when the learner asks the tutor about a cell while a learner session on that lesson is open, carrying the cell id and the tutor question id only; read by no rule. The question id stays in the append-only log after the learner clears the question (FR-TUTOR-20); that is intended, since it holds no text |
| **time to first answer** | keep-or-drop reports | client times in `detail`; time used by no rule | `recorded_at` of `serve` and `answer` | none: report only, from server times where a `serve` row exists, client times otherwise |
| **revisions** | A1 `compare`, A5 | `attempt` numbers later attempts | — | **E5**: `detail.client.revisions`, a client-reported count of answer changes before submit; report only |
| **self-explanation chosen** | A1, A10 | `answer` with `answer_type: self`, never counted | — | **E7**: items of a `principle_pair` cell produce `answer` events with `cell_kind = principle_pair`; a non-null response means "chosen". The text stays the learner's data, read by no rule and sent to no model |
| **arm** | A1 estimate | — | — | none: `findings` stamps each concept's arm into the notebook metadata (Decision 7), read from the served revision |

E1–E7 are proposals. None is added to SRV-LEARNER by this ADR; once accepted they go into SRV-LEARNER's revision with ADR-0043's. Added to ADR-0041's Forbidden list: a client-supplied `skill`, `skills_version`, `facet` or `far_label`.

**7. The first slice: A1 `principle-pair`, with A9 as a zero-cost follow-up.**

- **A1** is `content`, `c1`, at `compile` for `none`. For the within-learner estimate (skills note 6), `arm(concept id, salt)` splits taught concepts by SHA-256 into `pair` and `control` (salt in `skills.yaml`, committed before the first session).
  - **Both arms are drafted.** The drafter writes the pair cell and the two items for every taught concept, and `findings` removes the control concepts' pair cells. The reason is item quality: the drafter writes the principle and far-case items of both arms in the same context, so the two arms' items differ only by what the learner sees, not by how they were written. Assigning arms in `skills_plan` would save about half of A1's cell output but is impossible on a first compile, whose concept ids the drafter proposes. The drafter is blind to the arm: the plan and the prompts carry no arm and no salt. The control cells are checked, fact-checked and reviewed like the pair cells and may cause loops; a blocking finding on a control cell can use up the 3 loops, and the run then ends `loop_limit` with open findings on content that F does not contain. That cost is in the spike.
  - **The arm is code's.** SRV-PIPELINE drops any model-written `metadata.reader.arms` from a draft or revise, as FR-PIPELINE-3 drops model-written provenance. `strip_arms(M′, prior_arms)` takes `prior_arms` from code: the stamp of the lesson's previous `findings` output, if any; an arm already stamped is kept, a new concept's arm is computed by `arm(concept, salt)`. An owner edit does not run `findings`, so its stamp persists in the metadata.
  - **G2 coherence.** `findings` computes F = `append_findings(S, reports′)`, where (S, removed) = `strip_arms(M′, prior_arms)`, M′ is M with model-written arms dropped, and reports′ are the reports without the findings whose target cell is in `removed`. The strip applies to the stamped notebook (after `stamp_labs` and `stamp_credibility`, as FR-PIPELINE-8 (d) composes them). FR-PIPELINE-8 (d) recomputes the same function from the same stored inputs, so a stripped lesson is not a delta; its check (a) computes the labs binding on the stripped notebook on both sides, because removing a pair cell before a lab shifts the cell indexes the binding hashes. A1's rules run on M′ (before removal), where both arms have cells; on F the invariant is that no control concept has a pair cell and every taught concept has an arm stamp.
  - **Analysis** is intent-to-treat by stamped arm; exposure is known only when `compare` is answered and is reported.
- **A9** is a `move`, `c0`, at `tutor_answer` for {`learning`, `mastered`}. After a grounded answer about a cell that names exactly one concept, code attaches that concept's `facet: principle` item under the answer, outside the model's blocks. It is eligible only if all hold:
  - the learner has a **non-skipped** answer to that item in some session;
  - no machine-graded check item **of that concept** in this session's pinned lesson is still unattempted: if the session's pinned lesson has any such item, every one of them needs a non-skipped answer in this session. Lessons, not revisions, are compared, because `serve` ids and attempts are keyed by (lesson, cell, item). So A9 never re-serves the principle item just before the first attempt on the same concept's far-case item, and never takes an end-of-lesson first attempt (which E1 would turn into a `followup` answer);
  - the concept has no `serve` row in this session that is still unanswered (a pending re-check, dispute item or review item), so A9 never shows a key just before a counted delayed answer;
  - the item has no `serve` row in this session;
  - when two lessons teach the concept and both have a principle item, the earlier lesson in the course order wins, then the smaller item id;
  - the concept is not `new`, `gap` or `disputed` (by the trigger). `gap` is excluded so that a follow-up never precedes ADR-0043's re-check probe.

  Cells name concepts only on graded items today (cell `concepts` on `explain`, `lab` and `tradeoff` exists only in the graph note). A9 therefore needs cell `concepts` (1–5) on those kinds (Amends ADR-0004); before that, it can fire only on `principle_pair` cells, which exist only in the pair arm. **Pre-registered for A1's analysis:** A9 exposure is reported per arm, and the delayed secondary outcome is also reported excluding concepts with any A9 exposure before their first delayed re-check. A1's primary outcome (first attempt at the end-of-lesson check) cannot be touched by A9 under the eligibility above.
- **Gates.** A1 is enabled only after: the owner accepts this ADR; SRV-LESSON's graded cells (ADR-0041 Rework row 3) and this ADR's schema additions land; SRV-PIPELINE's revision is approved; the notebook-stage output cap question is settled (Decision 8); and `principle-pair-cost` passes. A9 is enabled only after SRV-LEARNER is built with ADR-0043 and E1, E2, E6, and cell `concepts` exist. What holds them back: `status: enabled` in the catalogue fixture marks the first slice, but no runtime copy of `skills.yaml` and no code reading it may exist until SRV-SKILLS is approved (H1), and its approval is gated on these conditions; a row whose gates have not all landed when SRV-SKILLS is approved ships as `proposed`.
- **ADR-0043 Decision 7 applies.** Once A1's faceted items are counted, learner-rules Decisions 2–3 decide nothing until a per-facet fit is pre-registered, so enabling A1 freezes the streak and gap values at ADR-0041's until then.

**8. The spike and the keep-or-drop rule.**

**Output size, derived (a hypothesis).** Per concept, A1's pair cell holds about 2 × 120 words of cases, about 60 words of prompt and compare key, and per item about 40 words of stem, 4 options of about 10 words and, on the principle item, a one-sentence principle of about 30 words. At 2.0–2.5 tokens per Russian word (*chosen* assumption, unmeasured) plus about 150 tokens of JSON per cell and per item:
- the pair cell: about 300 words, 600–750 tokens, + 150 ≈ **750–900 tokens**, which is A1's addition;
- the two items: about 190 words, 380–475 tokens, + 300 ≈ **680–780 tokens**, which ADR-0041 already requires (its `prerequisites-cost` measures them).

**The output cap is the binding constraint, not dollars.** Revise reached 25,825 of 32,000 tokens on L02 before ADR-0041's items: 6,175 tokens of headroom. ADR-0041's items alone use it up at about 8–9 concepts; items plus A1 (1,430–1,680 tokens a concept) at about 4 concepts. **Truncation is the expected outcome** for most lessons unless the cap rises or revise emits patches (`docs/research/cost-per-page.md` lever 4). That choice is the owner's (open question 8), and A1 waits for it.

**Dollars.** A1's addition, 750–900 tokens × 4–10 concepts = 3,000–9,000 tokens: on Opus output ($20 per million, `pricing.yaml`) +$0.06–0.18 per draft or revise, plus fact-check (Sonnet, $2 per million input) and review (Opus, $4) reading it, +$0.02–0.05 per pass: **+$0.08–0.23 per pass and per loop**. ADR-0041's formula at its floors is about $6.37 with three loops; A1 at the upper end adds 4 × $0.23 = $0.92, giving $7.29 and leaving $0.71 for `prerequisites`, which is unmeasured. The margin is thin.

**`principle-pair-cost`** (paid; not run here). Two L02 compiles with `skills_plan`, ADR-0041's keyed items, the `prerequisites` stage and A1 slots, under the cap the owner chooses. It runs after `prerequisites-cost` or jointly with it (open question 7); it does not pass without a measured `prerequisites` run. Pass iff, on both runs:
- ADR-0041's formula (measured first pass, three loops at the measured per-loop cost, one measured `prerequisites` run) is ≤ $8;
- no notebook stage stops at `max_output_tokens`;
- an extrapolation to 10 concepts holds: the measured revise output minus L02's measured A1 and item tokens, plus 10 × the measured A1-and-item tokens per concept, is ≤ the cap;
- A1's rules pass on M′ and F's arm invariant holds.

It reports L02's `teaches` count, A1 tokens per concept, and the constructed cases the owner flags at G2.

**Spend.** Each run is bounded by the existing per-lesson cap of $8 (`budget.compile_cap_usd`); the formula above is the only dollar pass criterion. The formula is applied to the measured values however a run stopped (FR-PIPELINE-23 may refuse a loop on worst-case reserves below $8 of actual spend); a run stopped for a reason outside the compile (a transient provider failure, the kernel) is void and is re-run once. Two runs cost at most $16, within the $23.50 left of `budget.live_runs_usd`. The expected spend is L02's measured $2.42–2.97 per run, plus A1's +$0.16–0.46 for one loop, plus three unmeasured components: ADR-0041's keyed items, the `prerequisites` run, and any further loops. So $5.2–6.9 for two runs is a lower bound, not an estimate.

**Ten concepts, in dollars.** At 10 concepts ADR-0041's items add about 680–780 tokens × 10 × $20 per million ≈ $0.14–0.16 per emit, about $0.6 over the four emits of a three-loop run, plus their reading by fact-check and review. On top of A1's $0.92 that puts ADR-0041's formula at about $8 before `prerequisites`. "10 × 2 = 20 items" is therefore not shown to be affordable at three loops; the run cap stops such a compile safely, and the spike's extrapolation reports it.

**Per-skill keep-or-drop.** Each enabled skill gets a pre-registered rule before its data exists, in the form the skills note uses for A1: an interval on the skill's primary outcome, with "keep", "drop" and "extend" thresholds fixed in advance. A1's is the skills note's section 6, with Decision 7's additions, its delayed outcome read from `served_as = recheck` answers, and every count split by `skills_version`. A changed `status` in `skills.yaml` is a new `catalogue_version`, proposed to the owner with the numbers; it is never changed by a model or an automatic job, and one decision never mixes two catalogue versions.

## Rejected options — why (numbers)

- **K2.** The tutor is one call with thinking off and a 2,000-token output cap (SRV-TUTOR design notes); a Skill tool needs at least one more turn and an offered tool, which agent-proxy refuses for task `tutor` (FR-TUTOR-7). The model's choice of skill could not be replayed from the log.
- **K3.** No trigger, grader or signal would be declared for any move, so the owner's "formed by data" has nothing to read.
- **W2.** A per-turn model choice is cost class `c2`: one model call per learner action, unmeasured because no spike exists for it (none is proposed), and the judgement ADR-0041 A3 rejected.
- **P2.** ADR-0041's C2: $1.39 to about $6.37 per regenerated lesson against the $8 cap, plus one G2 review per variant.
- **X2.** Any claim cell could become uncited by setting a field; the exemption could not be audited as one schema location.
- **X3.** Cases cited to spans would be the book's own examples, which share surface features with the explanation; the comparison effect rests on cases that differ in surface (Gick & Holyoak 1983; Alfieri et al. 2013, d ≈ 0.50, a value the skills note took from secondary copies).
- **S2.** A second log is outside ADR-0041's replay, export and deletion rules; each would need a duplicate.

## Consequences

- **Easier:** a new move is a row plus its slot rules and signals; the owner sees every skill, its trigger and its status in one file; every iteration is a diff of `skills.yaml` with numbers behind it.
- **Harder:** `skills_plan` and the rules lengthen the compile pipeline (code only, $0); a new cell kind needs a renderer and a workflow entry; A1 needs a decision on the notebook-stage output cap.
- **Learner-rules.** Faceted items freeze ADR-0043's Decisions 2–3 (its Decision 7) until a per-facet fit is pre-registered.
- **Two experiments on one learner.** A1's arms and the graph note's ladder arms both randomise within lessons; they run one after the other, or factorially with independent salts and main effects only (graph note, open question 4).
- **Forbidden:**
  - a skill selected by a model, or a drafter-written label passed to `select`;
  - an `enabled` row of cost class `c2`;
  - a `content` row whose trigger lists a learner state;
  - a move that serves an item outside a G2-approved revision, writes a revision, or takes a first attempt of an in-lesson item;
  - constructed text outside Decision 5's fields, or constructed text used as a source or sent to the tutor with a key;
  - a decision on a `followup` answer, an `assist` event or `detail.client.revisions`;
  - a client-supplied `skill`, `skills_version`, `facet` or `far_label`.
- **Export.** `skills.yaml` is code, not learner data. The new event columns and kinds follow ADR-0041's export and deletion rules unchanged.

## Amends

| ADR | Section | Was | Becomes | Why |
| --- | --- | --- | --- | --- |
| ADR-0004 | Cell kinds table | Kinds as ADR-0041 left them; only graded items, `recall` and `teaches` name concepts | New kind `principle_pair` (Decision 5); `check` items may carry `facet`, `far_label`, `skill`, and the principle item a cited `principle`; `explain`, `lab` and `tradeoff` cells may carry `concepts` (1–5); notebook metadata gains the arm stamp; the provenance stage enum gains `skills_plan` | A1, A9, E2, E3 |
| ADR-0009 | "Every claim cites a span"; the stage list; lab verification; G2 | Every claim cites a span; stages from `draft`; G2 report of FR-PIPELINE-8 | Constructed text in exactly Decision 5's fields is exempt, and the principle is a cited claim on the principle item. A code stage `skills_plan` runs before `draft`; `rules` gains the skill rules; `lab_verification` runs A3/A5 labs once enabled; `findings` removes control-arm pair cells and stamps arms; the review rubric gains Decision 5's questions; G2 shows A1's slots per concept | X1; Decision 3 |
| ADR-0041 | Decision 1, graded items | Pretest and `check` items with `concepts` and `answer` | Plus optional `facet`, `far_label`, `skill`, `principle`; the `compare` item of a `principle_pair` cell is a self-graded item naming that cell's one concept, never counted | A1 |
| ADR-0041 | Decision 3, what counts; re-check rotation | Machine-graded first-attempt `check` answers count; the re-check item is the least recently answered | Unchanged, except that `served_as = followup` answers never count and do not enter the rotation (E6) | A9 |
| ADR-0041 | Decision 6, route adaptation; Records | Two actions; each a `learner_routes` row with a reason and `decline` | Plus runtime moves (Decision 4): code selects an approved item; no revision, no model call, suspended while `disputed`; recorded by its `serve` row, not by `learner_routes` | Decision 4 |
| ADR-0041 | Decision 9, workflow constant | explain: `route`, `explain`, `changed`, `erratum`, `tradeoff` | explain gains `principle_pair` | A1 |
| ADR-0041 | Decision 2, event table (with ADR-0043 Decision 4, proposed); Forbidden | Kinds and columns of ADR-0041, plus ADR-0043's `serve`, `served_as`, `session_kind` | Proposed E1–E7 (Decision 6); four more client-supplied fields forbidden | Signals |
| ADR-0005, ADR-0039 | Compile cost; notebook-stage output cap | Plus `prerequisites`, unmeasured; $8 cap; 32,000 output tokens | Plus A1 slots, unmeasured until `principle-pair-cost`; the $8 cap is unchanged; the output cap needs the owner's decision before A1 | Decision 8 |

ADR-0043 is proposed and is not amended here: E1, E2 and E6 extend its Decision 4 and are offered to the owner together with it. This ADR adds one pointer line each to ADR-0004, ADR-0005, ADR-0009, ADR-0039 and ADR-0041 (ADR-0039 A3) and one sentence to the roadmap rows of SRV-PIPELINE, SRV-LESSON, SRV-TUTOR and SRV-LEARNER plus an SRV-SKILLS row (A4). Whatever the table does not name stays in force.

## Rework (A8)

| Order | Artifact | Change | ~Lines (estimate) | Approved ids that change with their tests (H2) |
| --- | --- | --- | --- | --- |
| 1 | SRV-SKILLS (new, `status: draft` in this change) | `skills.yaml`, `load`, `select`, `plan`, `arm`, `strip_arms`, A1's slot rules as pure functions, A9's `followup` and its route, the signals report | 400–700 | none |
| 2 | SRV-LESSON | `cell.schema.json`: kind `principle_pair`; `facet`, `far_label`, `skill`, `principle` on items; `concepts` on `explain`, `lab`, `tradeoff`; arm stamp; `skills_plan` in the provenance stage enum. Rides on ADR-0041 Rework row 3 (V.lesson-graded-cells) | 80–180 | VEC-LESSON-1 |
| 3 | SRV-PIPELINE (complex area; deep-reviewer approval) | `skills_plan` first; the plan (no arm, no salt) in the prompts; model-written `arms` dropped; the skill rules on M′; the principle claim's alias expansion, credibility stamp and verdict key; A3/A5 lab modes when enabled; `findings` F = append_findings(strip_arms(M′, prior_arms), reports without findings on removed cells); the G2 recomputation and A1's matrix; budgets; rubric questions; `principle-pair-cost` first | 250–450 | VEC-PIPELINE-1 (stages.yaml); FR-PIPELINE-3 (prompt inputs, input hash, model-written `arms` dropped); FR-PIPELINE-4 (fact-report keys gain the principle claim); FR-PIPELINE-5 (stage order); FR-PIPELINE-7 (alias expansion of `principle.citations`); FR-PIPELINE-8 (the deterministic F and the G2 report); FR-PIPELINE-9 (A3/A5 labs, when enabled); FR-PIPELINE-10 (findings dropped for stripped cells); FR-PIPELINE-13 (task budgets); FR-PIPELINE-24 (rules and their input hash); FR-PIPELINE-27 (credibility on the principle claim); VEC-PIPELINE-7 (rule cases) |
| 4 | SRV-LEARNER (draft, with ADR-0043) | E1–E7 once accepted; FR-LEARNER-19's workflow gains `principle_pair`; a published `serve_followup` | 80–180 | none (draft) |
| 5 | SRV-TUTOR, WEB-NOTEBOOK | FR-TUTOR-5: the cell text sent for `principle_pair` and `check` cells (no key, no principle); E4's `assist` from the ask route; the Ask panel shows A9's item; the `principle_pair` renderer with the "constructed example" label | in those specs | FR-TUTOR-5, FR-TUTOR-1 (E4), FR-TUTOR-11 (panel) |
| 6 | Skill pack export (`SKILL.md` per row, roadmap "Bring your own agent") | A committed generator from `skills.yaml` | later | none |

## Open questions

1. Accept skills as `skills.yaml` rows selected by code, and the placement of Decision 3 (a `skills_plan` stage before `draft`)?
2. Accept the scoped exemption of Decision 5 and the new kind `principle_pair` (rather than a flag on `explain`)?
3. Which of E1–E7 do you accept? E4 (`assist`) could instead be derived at report time from `tutor_questions`.
4. A1's control arm gives half of each lesson's concepts no cases during the pilot (skills note, question 2). Acceptable on your own course, or on a second, lower-stakes course?
5. Enabling A1 freezes learner-rules' streak and gap changes (ADR-0043 Decision 7) until a per-facet fit is pre-registered. Accept that, or delay A1 until learner-rules part 2 has decided once?
6. A9 excludes `gap` concepts to keep ADR-0043's probe clean. Keep that, or allow A9 on `gap` once the concept's probe is answered?
7. Run `principle-pair-cost` jointly with `prerequisites-cost` (two L02 runs with both drafter changes) or after it (its own two runs, about $5.2–6.9, cap $8)?
8. The notebook-stage output cap (32,000) is expected to truncate revise at about 4 taught concepts once ADR-0041's items and A1 are in. Raise the cap (more spend per loop), adopt a patch-based revise first, or cap A1 at a number of concepts per lesson?

## Sources

- docs/research/learning-skills-abstraction-2026-12.md (2026-12-04): catalogue, packaging, conflicts, first slice, pre-registration, and the sources it cites (Gentner, Loewenstein & Thompson 2003; Alfieri, Nokes-Malach & Schunn 2013, its d from secondary copies; Gick & Holyoak 1983; Bisra et al. 2018; Barnett & Ceci 2002).
- docs/research/course-structure-graph-2026-12.md (2026-12-04): objectives and levels, rules G-1..G-11, section 8. Koedinger, Corbett & Perfetti 2012, Cognitive Science 36(5), doi:10.1111/j.1551-6709.2012.01245.x (KLI knowledge components), not re-read for this ADR.
- docs/research/visual-learning-excalidraw-2026-12.md (2026-12-04): diagram roles and their events.
- docs/research/cost-per-page.md (2026-11-22): lever 4, patch-based revise.
- ADR-0041; ADR-0043 and SRV-LEARNER (drafts, branch V/learner-model-spec, read 2026-12-04); SRV-TUTOR; SRV-LESSON; SRV-KB; SRV-PIPELINE (FR-PIPELINE-8, -10); `server/src/reader/pipeline/stages.yaml` and `rules.py`; `spec/fixtures/SRV-AGENT/pricing.yaml`; `deploy/reader.example.yaml` (draft and review on Opus, fact-check on Sonnet).
