---
id: ADR-0041
title: Learner model — graded cells with concept ids, learner events through the outbox, concept state and diagnosis by rules, prerequisite edges, route-only adaptation (amends ADR-0004, ADR-0009, ADR-0010, ADR-0017, ADR-0039)
status: proposed            # the owner decides (H3)
date: 2026-12-02
verified_by: "proposed: SRV-LESSON cell-schema vectors (graded kinds, concept ids); SRV-PIPELINE rule tests (every question names concepts, every taught concept has a check item); SRV-LEARNER property test (concept state is a pure function of the event log; replaying the log gives the same state and the same diagnosis statements); SRV-LEARNER test that a route change never writes a lesson revision; the stage-6 spike learner-rules applying the rules in Decision 3; e2e/live/stage-6.sh; trace-check green"
revisit_when: "proposed: learner-rules finds mastery precision (Decision 3) with a 95% Wilson lower bound below 0.70 at every streak length in {2, 3, 4, 5}; more than half of the gap statements of 4 weeks are disputed and the targeted check item is then answered correctly; or a diagnosis statement is found whose cited events do not support its rule"
supersedes: []
amends: [ADR-0004, ADR-0009, ADR-0010, ADR-0017, ADR-0039]
---

## Context

The owner's mentor review (2026-12-02) set requirements R1–R18; [docs/research/learning-requirements-2026-12.md](../research/learning-requirements-2026-12.md) checks them against V/wave3 and the literature. Owner, 2026-12-02: "do it all in parallel and initialize". This ADR covers R5–R12 and R14, plus the workflow part of R3 and R4 (note sections 3.1, 3.2). The sandbox (R18) is a separate ADR; the hub UI (R1) is later.

What exists today (note section 1):

- The only question cell, `diagnostic`, runs at entry and has no answer key (`spec/fixtures/SRV-LESSON/cell.schema.json`, kind `diagnostic`: `questions[{id, text}]`, `routes`). `recall` has `front` and `back`; nothing is recorded when a learner answers.
- Cells carry `sectors`, not concept ids. ADR-0039 L3 (accepted) defines concepts (`con:` ids, a registry, topic tree ≤ 3 levels) and L5 ("state per concept: known, new, gap; recall state; calibration"; producer: sessions). The registry is SRV-KB, roadmap stage 7; L5 has no spec.
- Learner data is `lesson_progress.done_at` and `tutor_questions` times. OTel covers agents, HTTP and jobs, not learning.
- ADR-0009 stage 2: "Gate G1: owner approves the plan". SRV-PLAN FR-PLAN-6 re-plans only for pace inputs (weeks, minutes, rate, today); FR-PLAN-21 keeps a manual order (owner, 2026-11-24, WEB-MANAGE D5: "a re-plan changes weeks and dates only").
- ADR-0010 cites Wilson et al. 2019 as deriving "an optimal training accuracy of about 85%". That result is for gradient-descent learners on binary tasks; there is no human experiment (note section 2).
- The transactional outbox of ADR-0006 is deferred to SRV-EVENTS' event half; only the job half is built.

Evidence used below (note section 2; DOIs in Sources): retrieval practice g = 0.50–0.61 (Rowland 2014; Adesope et al. 2017). Pretests help the pretested items, g = 0.54, against 0.04 for untested items (St. Hilaire, Chan & Ahn 2024), if the answer follows (Kornell et al. 2009). Spacing (Cepeda et al. 2006). Expertise reversal (Kalyuga 2007). Step-based tutoring d = 0.76 (VanLehn 2011). Person-directed feedback does worst (Kluger & DeNisi 1996). Mastery as 3 correct in a row, and wheel-spinning as no mastery after 10 opportunities (Beck & Gong 2013). BKT mastery at P(learned) ≥ 0.95 (Corbett & Anderson 1995).

## Options

| Question | Option | Gives | Costs (numbers) |
| --- | --- | --- | --- |
| Mastery and gap | **A1. Rules as data** (streak, error run, attempt cap) | Deterministic and replayable; explainable by citing events; 0 model calls | Ignores guess and slip; thresholds are literature conventions, unmeasured here |
| | A2. BKT per concept | Models guess and slip; P(learned) ≥ 0.95 is the published convention | 4 parameters per concept; one learner gives a few dozen answers per concept, too few to fit them (hypothesis, measured by learner-rules), so the parameters would be guesses |
| | A3. A model judges mastery from the transcript | Reads free-form answers | One call per concept per lesson (cost unmeasured); not reproducible; drifts with model versions; cites nothing checkable |
| Who diagnoses | **B1. A worker job: a separate agent run; rules decide, the model only phrases** | R8's separate contour; no tutor context; every statement cites event ids | One phrasing call per lesson (Haiku class, cost unmeasured, hypothesis); a template fallback when it fails |
| | B2. The tutor, in the session | No extra run | Shares the tutor's context and blind spots (ADR-0009's argument against self-review); the transcript leaks into the verdict |
| | B3. A separate run in which the model decides | Can weigh free-form evidence | Same reproducibility problem as A3 |
| Adaptation | **C1. Route only**: insert review sessions, open optional depth cells, reorder where `requires` allows, schedule recall | Published content stays as G2 approved it; 0 compile cost; reversible | Cannot write new explanations for an unforeseen gap; needs depth cells and question banks authored at compile |
| | C2. Regenerate lessons per learner | Content fitted to each gap | A full compile per variant, about $6.37 per lesson and capped at $8 (ADR-0039 estimate); every variant needs G2 review, or unreviewed content reaches the learner |
| | C3. No adaptation | Least code | Fails R9 |

## Decision

A1, B1, C1, built in stage 6 as a new spec, SRV-LEARNER. Every number below is an initial policy value (ADR-0039 A5), a hypothesis until the stage-6 spike `learner-rules` measures it.

**1. Graded cells (R7, R11).** A cell-schema change (SRV-LESSON):
- `diagnostic` becomes the lesson's **pretest**. Each question gains `concepts` (1–5 `con:` ids, all in the lesson's `teaches`) and an `answer`. After the attempt the correct answer is shown (Kornell et al. 2009). `routes` stays as ADR-0004 defines it.
- New kind **`check`** (markdown) closes the lesson: 1–20 items with `concepts` and an `answer`. Every concept in `teaches` has at least one check item.
- `answer` is machine-gradable or self-graded: `{type: choice, options, correct}`, `{type: number, value, tolerance}`, `{type: exact, values}` or `{type: self}` (the learner compares their answer with the key and marks it). A model grading free text is excluded in v1 (A3's costs). The key is in the published notebook and is hidden by the UI until the attempt: this is study, not an exam.
- `recall` gains `concepts`; its answer is the FSRS rating (again, hard, good, easy). SRV-RECALL schedules from it; `again` counts as wrong, the others as correct.
- The notebook's metadata gains `teaches` (the concepts the lesson introduces). `explain` and `lab` gain an optional `depth: optional`: authored and verified like any cell, hidden on the default route.
- Pipeline `rules` (code) refuse a question without concepts, a pretest concept outside `teaches`, and a taught concept without a check item.

**2. Learner events (R5).** One append-only table, `learner_events`: `id`, `learner`, `course`, `lesson`, `revision` (sha256), `session`, `cell`, `item`, `concepts`, `kind` (`answer`, `recall_rating`, `hint`, `lab_run`, `dispute`, `route_action`, `session_start`, `session_end`), `started_at`, `ended_at`, `outcome` (`correct`, `wrong`, `skipped`, or null), `attempt` (1-based per item and session), `hint_used`, and `detail` (kind-specific; never free text a model wrote). Rules:
- Each write commits in the same transaction as its outbox event (ADR-0006). The `session_end` of a lesson session enqueues `learner.diagnose` keyed by (learner, session), idempotent under SRV-EVENTS.
- The events are learner data, owned by the learner (ADR-0017): exported, deleted with the account, never edited. They are separate from OTel. Spans carry event ids and counts only, never answers or the learner's text (ADR-0034's content mode stays opt-in).

**3. Concept state (R6; ADR-0039 L5).** It is a pure function of the event log, computed by code and keyed by (learner, concept id). States: `new`, `learning`, `mastered`, `gap`, `disputed`, plus the FSRS state SRV-RECALL owns. Calibration is the agreement between a learner's `self` and `recall_rating` marks and the next graded outcome on the same concept. The rules live in `server/src/reader/learner/rules.yaml`, with these initial values:

| Rule | Initial value | Source | Status |
| --- | --- | --- | --- |
| `mastered` | 3 correct in a row on the concept, across sessions, without a hint | Beck & Gong 2013 | hypothesis |
| `mastered` (alternative) | BKT P(learned) ≥ 0.95 | Corbett & Anderson 1995 | computed in shadow, decides nothing until learner-rules switches it on |
| `gap` | 2 consecutive wrong answers on the concept | the research note's proposal; no published source | hypothesis |
| `gap` (wheel-spinning) | 10 attempts without `mastered` | Beck & Gong 2013 | hypothesis |
| time | recorded and reported, used by no rule | — | until per-cell time distributions exist |

**How learner-rules measures them** (A6, A7). It runs no earlier than 4 weeks of the owner's stage-6 events and replays the log at $0:
- **Mastery precision**: the share of `mastered` decisions whose next graded item on that concept, at least 1 day later, is correct.
- **The streak rule**: it picks the smallest streak length in {2, 3, 4, 5} whose precision has a 95% Wilson lower bound ≥ 0.80, over at least 30 decisions. If no length has 30 decisions, the result is reported and the value is kept.
- **The gap rule**: it moves to 3 errors if more than half of its flags are followed by two correct answers without a review.
- **BKT**: it replaces the streak only if its next-answer log loss on the last week is lower and its mastery precision is no lower.

**4. Prerequisite edges (R10, R14).**
- L3 concepts gain `requires` edges, a directed acyclic relation beside ADR-0039's topic tree. An edge carries its citations and a credibility (ADR-0039 owner decision 12).
- A new compile stage, `prerequisites`, runs after `draft` and before the checks. For each lesson it proposes `teaches` and the edges the lesson rests on, with sources: published reviews, the material itself or practitioner material.
- The edges go through `fact_check` like claims. An edge without a supported citation is shown at G2 as `unsupported`, and only the owner can keep it.
- Approving a lesson at G2 approves its proposed concepts and edges as one batch of ADR-0039's review queue.
- The rules check refuses a cycle.

**5. Diagnosis (R8).**
- **The job.** `learner.diagnose` is a worker job after each lesson session and a separate agent run. Its input is the session's events, the concept state and the `requires` subgraph of the lesson's concepts. It never sees the tutor transcript, the learner's notes or the notebook prose.
- **Rules decide.** The rules of Decision 3 produce the statements. Each has `id`, `rule`, `concept`, `events` (ids) and a `route_action`.
- **The model only phrases.** It writes `text`, one sentence per statement in the course's language, about the task and the observations (in English for illustration: "two hardened-derivation items in a row were answered with the wrong index"), never about the person (Kluger & DeNisi 1996).
- **Code checks the output.** `rule`, `concept`, `events` and `route_action` must equal the rule output exactly. A missing or failing phrasing falls back to a template from `rules.yaml`, so a diagnosis never waits on a model.
- **Disputes.** The learner can dispute a statement (a "disagree" control, optional reason). That records a `dispute` event and sets the concept to `disputed`. The next session then serves one targeted item on the concept from the published question banks (pretest, check, recall) that the learner has not yet seen, and its outcome settles the state. If no unseen item exists, the concept stays `disputed` until its next scheduled recall. No item is generated at runtime.

**6. Route adaptation (R9).**
- **What may change.** The diagnosis changes the learner's route, never published content. Four actions:
  - (a) insert a review session of the gap concepts' recall and check items;
  - (b) open a lesson's `depth: optional` cells;
  - (c) move an unstarted lesson later or earlier only if every concept it `requires` stays taught before it, and never on a course with a manual order (FR-PLAN-21, owner decision D5);
  - (d) schedule recall through SRV-RECALL.
- **Records.** Each action is a `route_action` event that cites its diagnosis statement. The learner sees the reason and can decline the action, which records an event.
- **ADR-0009 and SRV-PLAN.** The G1 plan stays the approved lesson set, its page ranges and the default order. The route is a per-learner view over it. Review sessions spend minutes from the day's budget, so SRV-PLAN gains one input, the route's review minutes. A re-plan keeps its deadline rule. This amends ADR-0009 stage 2 and SRV-PLAN FR-PLAN-6 (Amends).
- **R4.** A lesson session pins the lesson revision it started on. The UI serves that revision until `session_end`, or until 4 hours idle (initial value). The owner's edits create a new revision through FR-LESSON-4, which applies from the next session. Events stay comparable across revisions because state is keyed by concept id, not by cell id.

**7. Placement for professionals (R10; Kalyuga 2007).** At course start the learner may take a placement pretest: items from the pretest and check banks of the course's base concepts (concepts with no `requires` inside the course), most foundational first, stopping after each concept is decided. A concept that meets `mastered` there is marked mastered. A lesson whose `teaches` are all mastered is routed in review mode, with recall and check shown and explanations collapsed but available. Placement never deletes or hides content permanently.

**8. ADR-0010's 85% wording.** Wilson et al. 2019 is a model-only result. The 80–90% accuracy band is a heuristic to calibrate on stage-6 data: weekly check accuracy is reported against later recall. The route chooses among published items (optional depth cells, review items); the tutor no longer claims a derived optimum.

**9. The lesson workflow as data (R3).** `server/src/reader/learner/workflow.yaml` declares the steps:

| Step | Kinds | Events | Exit |
| --- | --- | --- | --- |
| start | `diagnostic` | `answer` | every pretest item answered or skipped |
| explain | `route`, `explain`, `changed`, `erratum`, `tradeoff` | — | — |
| practice | `lab` | `lab_run` | the learner moves on |
| check | `check` | `answer` | every item answered or skipped |
| review | — | `session_end`, then `learner.diagnose` | the diagnosis is shown |

The interpreter is SRV-LEARNER's. The hub, profile and journal UI are out of scope.

## Rejected options — why (numbers)

- **A2 as the deciding rule.** BKT needs 4 parameters per concept. Fitting them is a hypothesis this ADR cannot test before data exists, so BKT runs in shadow and learner-rules' rule decides.
- **A3, B3.** Each verdict is a model call (cost unmeasured), is not replayable from the log, and cannot cite an event it did not choose. That breaks the citation rule fact-check already enforces.
- **B2.** ADR-0009 rejected self-review because the reviewer shares the drafter's context. The pilot's one measured numeric error (63.4% against 62.8%) survived it. The tutor judging its own session repeats that.
- **C2.** About $6.37 per regenerated lesson (ADR-0039 estimate, $8 cap) and one G2 review per variant. At 60 minutes a day (ADR-0010), the owner's review time is the binding cost.
- **C3.** Fails R9; the evidence for adapting is mastery learning ES ≈ 0.52 (Kulik et al. 1990) and step-based tutoring d = 0.76 (VanLehn 2011).

## Consequences

- Questions become data: every compiled lesson carries concept ids, a pretest with keys and a check cell. Re-compiling the stage-V lessons adds the `prerequisites` stage, a model stage whose cost is unmeasured; its floor reserve is set from the first measured run, as for the other stages.
- **Concept ids exist before SRV-KB.** Stage 6 needs `con:` ids and `requires` edges, so a minimal registry slice (ids, aliases, `requires`, evidence spans, G2 approval) moves before stage 6. The rest of SRV-KB stays at stage 7 (open question 1).
- **SRV-EVENTS' event half (the outbox) becomes a stage-6 prerequisite.**
- Forbidden: a route action that writes a lesson revision; a diagnosis statement without event ids; a learner event in an OTel attribute; a model deciding mastery.
- The export archive (ADR-0017) gains `learner/events.jsonl`, `learner/concepts.json` and `learner/diagnoses.md`; export → import reproduces the concept state.
- One learner gives little data. learner-rules may end with "kept, too few decisions"; the numbers then stay hypotheses, and the report says so.

## Amends

| ADR | Section | Was | Becomes | Why |
| --- | --- | --- | --- | --- |
| ADR-0004 | Cell kinds table | `diagnostic`: entry questions that decide the reading route; `recall`: `front`, `back`; ten kinds | `diagnostic` is a graded pretest on the lesson's own concepts (keeps `routes`); new kind `check`; question items and `recall` name `concepts`; `explain`/`lab` may be `depth: optional`; the notebook has `teaches` | R7, R11; St. Hilaire et al. 2024 |
| ADR-0009 | Decision, stage 2, and stage list | "Gate G1: owner approves the plan"; seven stages | G1 approves the lesson set, page ranges and default order. A per-learner route may insert review sessions, open depth cells and reorder under Decision 6. A `prerequisites` stage follows `draft`, and its edges are fact-checked and approved at G2 | R9, R14 |
| ADR-0010 | Decision: engagement level | "derives an optimal training accuracy of about 85%" | 80–90% is a heuristic to calibrate on stage-6 data; Wilson et al. 2019 is a model-only result | Note section 2 |
| ADR-0017 | Ownership and export | Lists materials, lessons, findings, sectors, notes, recall history, transcripts | Also learner events, concept state and diagnoses, with the archive files above | They are the learner's data (R5, R6) |
| ADR-0039 | Part B, layers L3 and L5; B4 approval | L3 is a topic tree; concepts are approved in the review queue; L5 lists its state only | L3 concepts gain `requires` edges (a DAG with citations); G2 approval of a lesson approves its concepts and edges as one review-queue batch; L5 is the pure function of `learner_events` defined in Decision 3 | R6, R10, R14 |

SRV-PLAN (approved spec): FR-PLAN-6's inputs gain the route's review minutes; FR-PLAN-21 (manual order) is unchanged and binds Decision 6 (c). This changes with its tests once this ADR is accepted (A4, H2). Whatever the table does not name stays in force (A2).

## Rework (A8)

| Order | Spec | Change | ~Lines (estimate) | Approved ids that change with their tests (H2) |
| --- | --- | --- | --- | --- |
| 1 | SRV-EVENTS | Event half: `events` table, typed registry, transactional outbox (already deferred there) | 300–500 | none (new FRs) |
| 2 | SRV-KB (minimal slice, new spec) | Registry: `con:` ids, aliases, `requires`, evidence, G2 batch approval, cycle check | 300–500 | none |
| 3 | SRV-LESSON | `cell.schema.json`: `check`, `answer`, `concepts`, `teaches`, `depth`; session revision pinning | 150–300 | VEC-LESSON-1 |
| 4 | SRV-PIPELINE | `prerequisites` stage in `stages.yaml`, its prompt, the three question rules and the cycle rule; drafter prompt asks for keys and concepts | 250–450 | VEC-PIPELINE-1; the `rules` list and stage order requirements |
| 5 | SRV-LEARNER (new) | `learner_events`, `rules.yaml`, concept state, `learner.diagnose`, disputes, route actions, placement, `workflow.yaml` | 900–1,500 | none |
| 6 | SRV-RECALL (stage 6, unwritten) | Ratings from `recall_rating` events | in that spec | none |
| 7 | SRV-PLAN | Review minutes as a re-plan input | 50–120 | FR-PLAN-6 |
| 8 | SRV-EXPORT, WEB-NOTEBOOK, WEB-SESSION | Archive files; answer and dispute UI; route view | in those specs | WEB-NOTEBOOK cell renderers for the new kinds |

Changed with this ADR: this file; one pointer line each in ADR-0004, ADR-0009, ADR-0010, ADR-0017 and ADR-0039 (A3); one sentence in the SRV-LESSON, SRV-PIPELINE, SRV-TUTOR, SRV-RECALL and SRV-EXPORT roadmap rows (A4). The `docs/progress.yaml` tasks (an owner task to accept this ADR, the follow-ups gated on it) are left to the coordinator.

## Open questions

1. Move a minimal SRV-KB registry slice before stage 6, or key concepts per lesson until stage 7 and migrate them then?
2. Route reorder (Decision 6 (c)): allow it on courses in plan order only, as written, or switch it off until learner-rules has run?
3. Is the 4-hour idle end of a pinned session right for the owner's 60-minute days?
4. Placement: offered on every course, or only when the learner declares prior experience?

## Sources

DOIs marked * are not in the research note and were not re-fetched; check them before they enter a spec.

- Adesope, Trevisan & Sundararajan 2017, doi:10.3102/0034654316689306. Rowland 2014, doi:10.1037/a0037559. Pan & Rickard 2018, doi:10.1037/bul0000151.
- St. Hilaire, Chan & Ahn 2024, doi:10.3758/s13423-023-02353-8. Kornell, Hays & Bjork 2009, doi:10.1037/a0015729 *.
- Cepeda et al. 2006, doi:10.1037/0033-2909.132.3.354.
- Kalyuga 2007, doi:10.1007/s10648-007-9054-3.
- Kluger & DeNisi 1996, doi:10.1037/0033-2909.119.2.254. Hattie & Timperley 2007, doi:10.3102/003465430298487 *.
- Wilson, Shenhav, Straccia & Cohen 2019, doi:10.1038/s41467-019-12552-4.
- Corbett & Anderson 1995, doi:10.1007/BF01099821 *. Beck & Gong 2013, AIED 2013, LNCS 7926, doi:10.1007/978-3-642-39112-5_44 *.
- VanLehn 2011, doi:10.1080/00461520.2011.611369 *. Kulik, Kulik & Bangert-Drowns 1990, doi:10.3102/00346543060002265 *.
