---
id: ADR-0044
title: Learning skills layer — skills as rows of `skills.yaml` selected by code, compile-time skill content approved at G2 and runtime moves over approved items, a scoped citation exemption for constructed exercise text, and the behaviour signals skills need mapped onto learner events (amends ADR-0004, ADR-0009, ADR-0041; proposes amendments to ADR-0043's event model)
status: proposed            # the owner decides (H3)
date: 2026-12-04
verified_by: "proposed: SRV-SKILLS vectors (VEC-SKILLS-1 catalogue loads and validates; VEC-SKILLS-2 select cases; VEC-SKILLS-3 arm assignment; VEC-SKILLS-4 follow-up cases; VEC-SKILLS-5 principle-pair cell rules); property tests that select is pure, never returns a content skill for a learner state, never returns a move for compile time, returns nothing for a disputed concept, and never returns two conflicting skills; a test that reader.skills imports no model client; the spike principle-pair-cost passing its rule before skill A1 is enabled; trace-check green"
revisit_when: "proposed: principle-pair-cost fails its rule on either run; the pre-registered A1 estimate (research note section 6) has an upper 95% bound below 0; more than 1 in 5 constructed cases are found at G2 to contain an uncited factual claim about the material (owner count over the first 3 lessons); or a runtime move is found whose served item was not in a G2-approved revision"
supersedes: []
amends: [ADR-0004, ADR-0009, ADR-0041]
---

## Context

The owner (2026-12-04, paraphrased from Russian): the hub is largely a composition of skills; take the existing tutoring skills and point them at one goal, a learner who is made to think more abstractly; and track the learner's behaviour so that the next iteration of learning is formed by data, not by ad-hoc prompts. The same day the owner placed the skills in the lesson pipeline (coordinator message, 2026-12-04): a code-only `skills_plan` stage before `draft`, the draft filling planned slots, code rules checking them, runtime moves chosen by code from concept state, and a `skill_id` on every serve event feeding a pre-registered keep-or-drop rule.

Inputs:

- [docs/research/learning-skills-abstraction-2026-12.md](../research/learning-skills-abstraction-2026-12.md) (the *skills note*): the catalogue A1–A11 (section 4.2), packaging as `skills.yaml` rows selected by code (4.3), the conflicts list (4.4), the first slice A1 `principle-pair` with A9 (5) and a pre-registered within-learner estimate (6).
- [docs/research/course-structure-graph-2026-12.md](../research/course-structure-graph-2026-12.md) (the *graph note*): objectives with a level (`remember`, `understand`, `apply`, `analyze`), alignment edges, the rules G-1..G-11, the lesson rhythm (5.1), and the same constructed-text conflict (8).
- [docs/research/visual-learning-excalidraw-2026-12.md](../research/visual-learning-excalidraw-2026-12.md) (the *visual note*): diagram roles by concept state (worked, completion, draw, none) as views of one G2-approved diagram (5.4).
- ADR-0041 (accepted 2026-12-04): rules decide, only the route adapts (C1), no model decides mastery (A3 rejected), only machine-graded first-attempt `check` answers count, graded items name exactly one concept, ≤ 10 taught concepts with ≥ 2 machine-graded check items each, ≤ 20 check items.
- ADR-0043 (proposed, branch V/learner-model-spec, under review) and the SRV-LEARNER draft that encodes its Decision 4: server-written `serve` rows at session start, `served_as` ∈ {`in_lesson`, `recheck`, `review`, `dispute`}, `session_kind` ∈ {`lesson`, `review`}; its Decision 7 freezes learner-rules Decisions 2–3 once any counted item carries a `facet`. This ADR builds on that event model and does not edit it; what it needs beyond it is listed as proposed amendments (Decision 6).
- SRV-TUTOR (approved): one tool-less model call per question (FR-TUTOR-7), blocks grounded by code (INV-TUTOR-2), prompt answer-v3 ("do not write a block that does not answer the question").
- SRV-PIPELINE's declared stages (`server/src/reader/pipeline/stages.yaml`): order `first: [draft]`, `checks: [rules, lab_verification, fact_check, adversarial_review]`, `loop: [revise]`, `final: [findings]`; rules `explain_without_claims`, `claim_uncited`, `cell_uncited` and others; `max_output_tokens` 32,000 for notebook stages, against measured maxima on L02 of 17,591 (draft) and 25,825 (revise).

What the repository has today: no skill is named anywhere; each "skill" is implicit in a prompt or a cell kind (skills note 4.1). Nothing asks the learner for the shared structure or the principle. Learner events do not exist yet (SRV-LEARNER is a draft).

## Options

| Question | Option | Gives | Costs (numbers) |
| --- | --- | --- | --- |
| What a skill is | **K1. A row of `skills.yaml` (data), selected by a pure function** | Replayable; reviewable in a diff; one place for triggers, grading and cost | A schema and a selector to maintain |
| | K2. Model-invoked Agent SDK skills (`SKILL.md`) inside the tutor | Reuses the SDK format | Needs the Skill tool and extra turns in a call that is one tool-less call by design (FR-TUTOR-7); the model chooses, so the choice is not replayable |
| | K3. Prompt paragraphs per stage, no catalogue | Least code | No trigger, grader or signal is declared; iterations stay ad hoc, which is what the owner asked to end |
| Who selects | **W1. Code: `select(moment, concept_state, objective_level, rules)`** | Deterministic; the same inputs give the same skills; auditable from the log | Triggers are coarse (three or four dimensions) |
| | W2. The model picks a move per turn | Fine-grained | A model deciding pedagogy per learner is the judgement ADR-0041 A3 rejected; not replayable |
| Where skill content comes from | **P1. Compile-time content in planned slots, approved at G2; runtime moves only select approved items** | Inside ADR-0041 C1; verified by the compile checks | Unforeseen gaps get no new text |
| | P2. Runtime generation per learner | Fitted text | C2's cost ($1.39–6.37 per regenerated lesson) and no G2 |
| Constructed exercise text | **X1. A new cell kind `principle_pair` whose case texts are declared constructed, with a scoped exemption** | The exemption is one schema location; every other field keeps the rule | An ADR-0004 kind; renderer and workflow updates |
| | X2. A `constructed` flag on any field of `explain` | No new kind | Mixes cited and uncited text in the one kind whose rule is "states claims"; the exemption could spread by flag |
| | X3. No exemption: cite each case | No rule change | A constructed case has no span; cases would have to be lifted from the book, which defeats "different surface features" |
| Behaviour signals | **S1. Map each signal onto ADR-0041/0043 events; list every gap as a proposed amendment** | No silent schema growth; one review | Signals wait on the owner's decisions |
| | S2. A separate skills telemetry table | Free to evolve | A second log the replay does not read; doubles export and deletion |

## Decision

K1, W1, P1, X1, S1. Every number marked *chosen* is an initial policy value (ADR-0039 A5) and a hypothesis.

**1. A skill is a row of `skills.yaml`.** The catalogue lives at `server/src/reader/skills/skills.yaml`, byte-identical to `spec/fixtures/SRV-SKILLS/skills.yaml` (SRV-SKILLS, draft). A row has:

| Field | Meaning |
| --- | --- |
| `id`, `name` | `A1`…`A11` and a slug (`principle-pair`) |
| `purpose` | One sentence: the learning effect, with its source |
| `class` | `content` (cells or items written at compile time and approved at G2) or `move` (a runtime selection among approved items) |
| `layer` | `plan` (G1, course level), `compile`, `cell`, `route`, `tutor` |
| `trigger` | `moments` × `concept_states` × `objective_levels` × `knowledge_types` (below); a row fires when all four match |
| `move` | What is shown or asked |
| `abstraction_push` | Why it moves the learner from the instance to the structure |
| `slots` | For `content` skills: the parts the drafter must emit, which the rules stage checks |
| `grading` | `machine`, `self`, `fsrs`, `rule` or `none`, and `counted` (whether ADR-0041's counting rule can apply) |
| `cost_class` | `c0` code only, $0; `c1` compile-time model tokens, measured by a spike before the row is enabled; `c2` a runtime model call per learner action, never enabled in v1 |
| `conflicts` | Skill ids that may not fire together at the same moment; symmetric |
| `rank` | Precedence when two rows conflict (lower wins) |
| `signals` | The behaviour signals of Decision 6 the skill needs |
| `needs` | ADR decisions, spikes or specs that must land before the row is enabled |
| `status` | `enabled`, `proposed` or `deferred` |

The trigger dimensions are closed lists:
- `moments`: `plan` (G1), `compile` (the `skills_plan` stage), and the runtime moments of ADR-0041's workflow, `entry` (session start, re-checks), `start` (pretest), `explain`, `practice`, `check`, `review` (a review session), plus `tutor_answer` (after a grounded tutor answer).
- `concept_states`: `none` (no learner: G1 and compile time) and ADR-0041's `new`, `learning`, `gap`, `mastered`, `disputed`.
- `objective_levels`: the graph note's `remember`, `understand`, `apply`, `analyze`, and `unspecified` while notebooks carry no objectives.
- `knowledge_types`: `fact`, `pattern`, `principle` (KLI's knowledge-component kinds, Koedinger, Corbett & Perfetti 2012, as the graph note cites them), and `unspecified`.

Three rules of the schema encode ADR-0041 and are checked when the file loads:
- a `content` row's states are exactly `[none]`, so content never depends on a learner (C1);
- a `move` row never lists `none` or `disputed` (ADR-0041 suspends route actions while a concept is disputed);
- no `enabled` row has `cost_class: c2` (no runtime model call; ADR-0041 A3, B3).

**2. Selection is code.** `select(moment, concept_state, objective_level, rules, *, knowledge_type="unspecified") -> tuple[skill id, ...]` is a pure function in SRV-SKILLS: the `enabled` rows whose trigger matches all four values, in `rank` order then id; a row is dropped when a row already kept conflicts with it; at most `policy.max_moves_per_moment` moves are kept (*chosen*: 1, the one-scaffold-per-turn rule the skills note found in `learn` and `fintech-highload-tutor`). An unknown value raises; it never selects nothing silently. The model writes content inside slots the code chose; it never chooses a skill.

**3. Where skills apply (the owner's placement, 2026-12-04).**

| # | Pipeline point | What happens | Skills |
| --- | --- | --- | --- |
| 1 | Course plan, G1 (SRV-PLAN) | Course-level content, approved at G1 | A11 mission far cases, a course project (graph note 5.2); ADR-0041's `prerequisites` stage stays where ADR-0041 put it (after the checks, before G2) |
| 2 | **New stage `skills_plan`** (code, task none, $0), `order.first: [skills_plan, draft]` | `plan(lesson concepts × objective level × knowledge type, rules) -> skill plan` (data): for each concept, `select(compile, none, level, knowledge_type)`; for a lesson whose concepts are not yet known (a first compile: the drafter proposes `teaches`), the plan is the same table keyed by level and type, which the drafter applies to each concept it teaches | A1, A2, A3, A4, A5, A8 and, once adopted, `diagram/v1` slots |
| 3 | `draft`, `revise` | The prompt receives the plan as required output slots; the model fills them | as planned |
| 4 | `rules` | New code rules: `skill_incomplete` (a planned slot is missing or malformed), `skill_unplanned` (a skill cell for a concept the plan does not select), `principle_uncited`, `facet_items_missing`, `options_unbalanced`; and the graph note's G-1..G-7 and G-9..G-10 as that note classes them (blocking or report). After the draft, the plan is recomputed on the drafted `teaches` and the rules check against it | all `content` skills |
| 5 | `lab_verification` | Runs A3's faded labs (fail without the learner's step, pass with the reference step) and A5's labs (the predicted output equals the run's) | A3, A5 |
| 6 | `fact_check`, `adversarial_review` | The principle is a claim and cites the book; constructed text is exempt from citation (Decision 5) but the review rubric checks shared structure, item validity and surface-matchability; diagram edges are claims (visual note) | A1, A2, A8 |
| 7 | `findings`, G2 | `findings` removes control-arm A1 cells (Decision 7) and nothing else of a skill; G2 shows the graph note's alignment matrix with a column of planned and present skills per objective | all |
| 8 | Runtime (SRV-LEARNER session open; the tutor's answer read) | `select(moment, state, level, rules)` picks moves among G2-approved items; nothing is generated; the tutor stays one tool-less call | A6 interleaving in review sessions, A7 far-case re-checks, A9 follow-up under a tutor answer, A10 explain-back (never counted), diagram role by state |
| 9 | Diagnose and analytics | Every `serve` row and every answer carries `skill` (Decision 6, E2). Per skill: outcome at the first delayed re-check, hint use, time to first answer, reported; a pre-registered keep-or-drop rule per skill decides its status for the next iteration (Decision 8) | all |

`skills_plan`, the new rules, the `findings` removal and the rubric questions are changes to SRV-PIPELINE, a complex area (compile verification stages). They are listed in Amends and Rework and are specced in SRV-PIPELINE's own revision, with deep-reviewer approval; SRV-SKILLS owns only the pure functions they call.

**4. Content skills versus runtime moves.**
- **Content** (`class: content`; A1, A2, A3, A4, A5, A8, A11): cells, items and facets the drafter writes into planned slots. They pass every compile check and the owner approves them at G2 with the lesson. They are the same for every learner (C1). A1's two check items are the concept's 2 required machine-graded items, so ADR-0041's caps hold (10 concepts × 2 = 20).
- **Moves** (`class: move`; A6, A7, A9, A10): a runtime choice, by code, of an item that is already in a G2-approved revision. A move never writes a revision, never calls a model, never changes a state rule, and is suspended while the concept is `disputed`. This is a third kind of route-only adaptation beside ADR-0041 Decision 6's two actions (review session, recall): an amendment to Decision 6 (Amends). A6 and A7 change ADR-0041's item choice and stay `proposed` behind their own amendments (A7 is ADR-0043 Decision 7's hypothesis H-far).

**5. Constructed exercise text: a scoped exemption from "every claim cites a span" (ADR-0009).** A new cell kind `principle_pair` (amends ADR-0004) holds, for one concept:
- `cases`: exactly 2, each `{id, text, surface}`, `text` ≤ 120 words (*chosen*, skills note 5), constructed;
- `prompt`: the comparison question ("what do both cases share?"), constructed;
- `compare`: one item with `answer: {type: self}` and a `key` (the expected shared structure), constructed, never counted;
- `principle`: one claim `{text, citations}` that cites ≥ 1 span and is fact-checked like an `explain` claim.

Its two graded items are ordinary `check` items with `facet: principle` and `facet: far_case` (and `far_label` ∈ {`domain`, `context`, `representation`}, Barnett & Ceci 2002); their stems and options are constructed.

**Scope of the exemption, exactly:** `principle_pair.cases[].text`, `principle_pair.prompt`, `principle_pair.compare` (its text and key), and the stem and options of `check` items that carry a `facet`. Nothing else. In particular:
- `explain` cells can never be constructed, and `explain_without_claims` and `claim_uncited` are unchanged;
- the `principle` is a claim and cites the book;
- constructed text must not state a fact about the material beyond the cited principle. The adversarial review checks it with two rubric questions: is the far case answerable from the principle alone, and can the principle item be answered by surface matching. A numeric key is checked by a lab where one exists;
- the UI labels constructed text "constructed example, not from the book";
- constructed text is never a source: it enters no retrieval index, no L1 card, no fact-check evidence and no tutor source list.

**6. Behaviour signals, mapped onto ADR-0041 and ADR-0043.** Each signal a skill needs, where it lives, and what would have to change. "ADR-0043" means its Decision 4 as proposed; if the owner rejects ADR-0043, every row that depends on it waits.

| Signal | Needed by | ADR-0041 (accepted) | ADR-0043 (proposed) | This ADR |
| --- | --- | --- | --- | --- |
| **served** (the item was put in front of the learner) | all moves; A1's control-arm comparison | not recorded | `serve` rows at session start for `recheck`, `dispute`, `review`; in-lesson exposure only implicit (`served_as = in_lesson` on the answer) | **E1**: a `serve` row may also be written during a session for a move, with `served_as = followup` (A9), id from (learner, session, item) as in ADR-0043, so at most once per item per session. **E2**: a `skill` column on `serve`, `answer` and `recall_rating` rows |
| **answered** | all | `answer` kind | `served_as` on the answer | — |
| **outcome** | all graded skills | `outcome`, graded by the server from the key | — | **E6**: `served_as = followup` answers are never counted. They do count as "answered" for the least-recently-answered rotation, so the next re-check serves the concept's other item |
| **facet** | A1, A7, ADR-0043 Decision 7 | — | Decision 7 reads `facet` from the served revision | **E3**: copy `facet` and `far_label` into the event, as `answer_type` is copied (SRV-LEARNER's defers line anticipates it) |
| **hint used** | A1 (principle revealed before the attempt), A9, all keep-or-drop rules | none; tutor questions live in `tutor_questions`, which the diagnosis never reads | — | A1: a skipped `compare` item is "revealed without an attempt"; no new field. **E4**: a server-written kind `assist` when the learner asks the tutor about a cell while a learner session on that lesson is open, carrying the cell id and the tutor question id only, never text; read by no rule |
| **time to first answer** | keep-or-drop reports | client times in `detail`; "time is reported and used by no rule" | `recorded_at` of `serve` and `answer` give a server interval for scheduled items; no rule may decide on `detail` | none: report only, from server times where a `serve` row exists and client times otherwise |
| **revisions** | A1 `compare`, A5 predictions | `attempt` numbers later attempts | — | **E5**: `detail.client.revisions`, a client-reported count of answer changes before submit; report only |
| **self-explanation chosen** | A1 (`compare`), A10 | `answer` with `answer_type: self`, never counted | — | **E7**: items of a `principle_pair` cell produce `answer` events with `cell_kind = principle_pair`; a non-null response means "chosen", a skip means not. The response text stays the learner's data and is read by no rule and sent to no model |
| **arm** (A1 experiment) | A1 estimate | — | — | none: the arm is in the content (the revision has, or lacks, the `principle_pair` cell), so it is derived from the served revision |

E1–E7 are proposals. None is added to SRV-LEARNER by this ADR; once accepted they go into SRV-LEARNER's revision with ADR-0043's.

**7. The first slice: A1 `principle-pair`, with A9 as a zero-cost follow-up.**
- **A1** is `content`, `c1`, triggered at `compile` for `none` × {`understand`, `apply`, `analyze`, `unspecified`} × {`principle`, `pattern`, `unspecified`}. Its slots are Decision 5's cell and the two faceted check items. For the within-learner estimate (skills note 6), `arm(concept id, salt)` splits the taught concepts by sha256 into `pair` and `control` (salt in `skills.yaml`, committed before the first session). The drafter writes A1 for every selected concept; `findings` removes the `principle_pair` cell of a control-arm concept and keeps its two check items, so both arms get the same items. Removal by code, after the checks, keeps the arm a code decision; the control arm's cases are paid for but not shown (part of the spike's measured cost).
- **A9** is a `move`, `c0`, at `tutor_answer` for {`learning`, `mastered`} × any level and type. After a grounded answer about a cell whose concept has a `facet: principle` item, code attaches that item under the answer, outside the model's blocks. It is eligible only if the learner has already answered that item at least once (so A9 never spends a first exposure, which would make the end-of-lesson check answer attempt 2 and spoil A1's primary outcome), the item has no `serve` row in the session, and the concept is not `new`, `gap` or `disputed`. `gap` is excluded so that a follow-up never shows a key before ADR-0043's re-check probe; `new` has no answered item. A9 needs E1, E2 and E6, and so ADR-0043.
- **Gates.** A1 is enabled only after: the owner accepts this ADR; SRV-LESSON's graded cells (ADR-0041 Rework row 3) and this ADR's schema additions land; SRV-PIPELINE's revision (Rework) is approved; and the spike `principle-pair-cost` passes. A9 is enabled only after SRV-LEARNER is built with ADR-0043 and E1, E2, E6.
- **ADR-0043 Decision 7 applies.** Once A1's faceted items are counted, learner-rules Decisions 2–3 decide nothing until a per-facet fit is pre-registered. Enabling A1 therefore freezes the streak and gap values at ADR-0041's until then. This is the main cost of the slice besides money.

**8. The spike and the keep-or-drop rule.**
- **`principle-pair-cost`** (paid; not run here). Two L02 compiles with the `skills_plan` stage and A1 slots. Pass iff, on both runs, ADR-0041's formula (the measured first pass, plus three loops at the measured per-loop cost, plus one `prerequisites` run when that stage exists) is ≤ $8; no notebook stage stops at its `max_output_tokens`; and the A1 rules pass on the final revision. It reports L02's `teaches` count, the A1 output tokens per concept, and the share of constructed cases the owner flags at G2 for an uncited factual claim. Estimate, a hypothesis: about 1,000–1,300 output tokens per concept; at 4–10 concepts, +$0.08–0.26 per draft or revise on Opus ($20 per million output tokens, `pricing.yaml`) and about +$0.03–0.08 of fact-check and review input per pass, so +$0.11–0.34 per pass and per loop. On L02's measured $2.42–2.97 per run, two runs cost about $5.3–7.3; the spike's cap is $8. **Risk found here:** revise already emits up to 25,825 tokens; +13k would exceed the 32,000 cap. If a run truncates, the spike fails and the remedy (a higher cap, or a patch-based revise, `docs/research/cost-per-page.md` lever 4) is the owner's choice.
- **Per-skill keep-or-drop.** Each enabled skill gets a pre-registered rule before its data exists, written in its spike or spec, of the form the skills note uses for A1: an interval on the skill's primary outcome at the first delayed re-check, with "keep", "drop" and "extend" thresholds fixed in advance. A1's is the skills note's section 6, unchanged except that its delayed outcome reads `served_as = recheck` answers (ADR-0043). A changed `status` in `skills.yaml` is a new catalogue version, proposed to the owner with the numbers; it is never changed by the model or by an automatic job.

## Rejected options — why (numbers)

- **K2.** The tutor is one call with thinking off and a 2,000-token output cap (SRV-TUTOR design notes); a Skill tool needs at least one more turn and an offered tool, which agent-proxy refuses for task `tutor` (FR-TUTOR-7). The model's choice of skill could not be replayed from the log.
- **K3.** It is today's state: 0 of the 11 catalogued moves have a declared trigger, grader or signal (skills note 4.1).
- **W2.** A per-turn model choice is an unmeasured model call per learner action (cost class `c2`) and the judgement ADR-0041 A3 rejected.
- **P2.** ADR-0041's C2: $1.39 to about $6.37 per regenerated lesson against the $8 cap, plus one G2 review per variant.
- **X2.** A flag on `explain` would let any claim cell become uncited by setting a field; the exemption could not be audited as one schema location.
- **X3.** Cases cited to spans would be the book's own examples, which share surface features with the explanation; Gick & Holyoak 1983 and Alfieri et al. 2013 (d ≈ 0.50) rest on cases that differ in surface.
- **S2.** A second log is not in ADR-0041's replay, export and deletion rules; every one of them would need a duplicate.

## Consequences

- **Easier:** a new move is a row plus its slot rules and signals; the owner sees every skill, its trigger and its status in one file; every iteration is a diff of `skills.yaml` with numbers behind it.
- **Harder:** `skills_plan` and the rules make the compile pipeline longer (code only, $0); a new cell kind needs a renderer and a workflow entry; A1 adds draft and revise output (unmeasured, the spike).
- **Learner-rules.** Faceted items freeze ADR-0043's Decisions 2–3 (Decision 7 there) until a per-facet fit is pre-registered.
- **Two experiments on one learner.** A1's arms and the graph note's ladder arms both randomise within lessons; they run one after the other, or factorially with independent salts and main effects only (graph note, open question 4). The owner chooses.
- **Forbidden:**
  - a skill selected by a model;
  - an `enabled` row of cost class `c2`;
  - a `content` row whose trigger lists a learner state;
  - a move that serves an item outside the session's pinned or served revisions, or writes a revision;
  - constructed text outside Decision 5's fields, or constructed text used as a source;
  - a decision on a `followup` answer, an `assist` event or `detail.client.revisions`.
- **Export.** `skills.yaml` is code, not learner data. The new event columns and kinds follow ADR-0041's export and deletion rules unchanged.

## Amends

| ADR | Section | Was | Becomes | Why |
| --- | --- | --- | --- | --- |
| ADR-0004 | Cell kinds table | Kinds as ADR-0041 left them | New kind `principle_pair` (Decision 5); `check` items may carry `facet` and `far_label`; cells may carry `skill` (the skill id whose slot they fill) | A1; signals E2, E3 |
| ADR-0009 | Decision: "every claim cites a span"; the stage list | Every claim cites a span; stages from `draft` | Constructed text in exactly Decision 5's fields is exempt; the principle still cites. A code stage `skills_plan` runs before `draft`; `rules` gains the skill rules; `findings` removes control-arm `principle_pair` cells; the review rubric gains Decision 5's two questions | X1; Decision 3 |
| ADR-0041 | Decision 1, graded items | Pretest and `check` items with `concepts` and `answer` | Plus optional `facet`, `far_label`; the `compare` item of a `principle_pair` cell is a self-graded item naming that cell's one concept, never counted | A1 |
| ADR-0041 | Decision 3, what counts; re-check item choice | Machine-graded first-attempt `check` answers count | Unchanged, except that `served_as = followup` answers never count, and do count as "answered" for the least-recently-answered rotation (E6) | A9 |
| ADR-0041 | Decision 6, route adaptation | Two actions: review session, recall | Plus runtime moves: code selects, by `skills.yaml`, an item already in a G2-approved revision; no revision written, no model call, suspended while `disputed` | Decision 4 |
| ADR-0041 | Decision 9, workflow constant | explain: `route`, `explain`, `changed`, `erratum`, `tradeoff` | explain gains `principle_pair` | A1 |
| ADR-0041 | Decision 2, event table (with ADR-0043 Decision 4, proposed) | Kinds and columns of ADR-0041, plus ADR-0043's `serve`, `served_as`, `session_kind` | Proposed E1–E7 of Decision 6: a runtime `serve` row with `served_as = followup`; a `skill` column; `facet` and `far_label` columns; kind `assist`; `detail.client.revisions`; `principle_pair` answers | Signals |
| ADR-0005, ADR-0039 | Compile cost | Plus `prerequisites`, unmeasured; $8 cap | Plus A1 slots, unmeasured until `principle-pair-cost`; the $8 cap is unchanged | A new compile load |

ADR-0043 is proposed and is not amended here: E1, E2 and E6 extend its Decision 4 and are offered to the owner together with it. Whatever the table does not name stays in force.

## Rework (A8)

| Order | Artifact | Change | ~Lines (estimate) | Approved ids that change with their tests (H2) |
| --- | --- | --- | --- | --- |
| 1 | SRV-SKILLS (new, drafted with this ADR as `status: draft`) | `skills.yaml`, `load`, `select`, `plan`, `arm`, A1's slot rules as pure functions, A9's `followup` and its route | 400–700 | none |
| 2 | SRV-LESSON | `cell.schema.json`: kind `principle_pair`; `facet`, `far_label` on items; `skill` on cells. Rides on ADR-0041 Rework row 3 (V.lesson-graded-cells) | 60–150 | VEC-LESSON-1 |
| 3 | SRV-PIPELINE (complex area; deep-reviewer approval) | `skills_plan` stage first in `order.first`; the rules of Decision 3 row 4 registered from SRV-SKILLS; the drafter and reviser prompts receive the plan; `findings` removes control-arm cells; two rubric questions; the `principle-pair-cost` spike first | 200–400 | VEC-PIPELINE-1 (stages.yaml); FR-PIPELINE-5 (stage order); FR-PIPELINE-24 (rules); FR-PIPELINE-10 (findings) |
| 4 | SRV-LEARNER (draft, with ADR-0043) | E1–E7, once accepted; FR-LEARNER-19's workflow gains `principle_pair` | 60–150 | none (draft) |
| 5 | SRV-TUTOR, WEB-NOTEBOOK | The web Ask panel shows A9's item from SRV-SKILLS' route under an answered question; the `principle_pair` renderer with the "constructed example" label; E4's `assist` written by the tutor's ask route | in those specs | FR-TUTOR-11 (panel), FR-TUTOR-1 (E4) |
| 6 | Skill pack export (`SKILL.md` per row, roadmap "Bring your own agent") | A committed generator from `skills.yaml` | later | none |

## Open questions

1. Accept skills as `skills.yaml` rows selected by code, and the placement of Decision 3 (a `skills_plan` stage before `draft`)?
2. Accept the scoped exemption of Decision 5 and the new kind `principle_pair` (rather than a flag on `explain`)?
3. Which of E1–E7 do you accept? E4 (`assist`) could instead be derived at report time from `tutor_questions`, which the learner may clear (FR-TUTOR-20 keeps the cell id and times).
4. A1's control arm gives half of each lesson's concepts no cases during the pilot (skills note, question 2). Acceptable on your own course, or on a second, lower-stakes course?
5. Enabling A1 freezes learner-rules' streak and gap changes (ADR-0043 Decision 7) until a per-facet fit is pre-registered. Accept that, or delay A1 until learner-rules part 2 has decided once?
6. A9 excludes `gap` concepts to keep ADR-0043's probe clean. Keep the exclusion, or allow A9 on `gap` once the concept's probe is answered?
7. Run `principle-pair-cost` on the same two L02 runs as `prerequisites-cost` (cheaper, both fragments together, cost attributed per cell), or as its own two runs (about $5.3–7.3, cap $8)?

## Sources

- docs/research/learning-skills-abstraction-2026-12.md (2026-12-04): catalogue, packaging, conflicts, first slice, pre-registration, and the learning-science sources it cites (Gentner, Loewenstein & Thompson 2003; Alfieri, Nokes-Malach & Schunn 2013; Gick & Holyoak 1983; Bisra et al. 2018; Barnett & Ceci 2002).
- docs/research/course-structure-graph-2026-12.md (2026-12-04): objectives and levels, rules G-1..G-11, lesson rhythm; Koedinger, Corbett & Perfetti 2012, doi:10.1111/j.1551-6709.2012.01245.x (KLI knowledge components).
- docs/research/visual-learning-excalidraw-2026-12.md (2026-12-04): diagram roles by state.
- docs/research/cost-per-page.md (2026-11-22): lever 4, patch-based revise.
- ADR-0041; ADR-0043 and SRV-LEARNER (drafts, branch V/learner-model-spec, read 2026-12-04); SRV-TUTOR; SRV-LESSON; SRV-KB; `server/src/reader/pipeline/stages.yaml` and `rules.py`; `spec/fixtures/SRV-AGENT/pricing.yaml`; `deploy/reader.example.yaml` (draft and review on Opus, fact-check on Sonnet).
