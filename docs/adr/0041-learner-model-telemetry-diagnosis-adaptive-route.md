---
id: ADR-0041
title: Learner model — graded cells with concept ids, learner events, concept state and diagnosis by rules, prerequisite edges, route-only adaptation (amends ADR-0004, ADR-0005, ADR-0009, ADR-0010, ADR-0015, ADR-0017, ADR-0039)
status: accepted            # the owner, 2026-12-04 (confirm-all)
date: 2026-12-02
verified_by: "proposed: SRV-LESSON cell-schema vectors (graded kinds, concept ids); SRV-PIPELINE rule tests (graded items name one concept, at most 10 taught concepts, each with at least 2 machine-graded check items); a `prerequisites` test that a cycle-closing edge is dropped and reported at G2; SRV-LEARNER property tests (state = f(log, rules_version, registry_version); replaying a log with duplicate and reordered deliveries gives the same state, statements and route actions); a test that a route action never writes a lesson revision or a study_plans row; the stage-6 spike learner-rules applying the rules in Decision 3; e2e/live/stage-6.sh; trace-check green"
revisit_when: "proposed: learner-rules finds no streak length in {2, 3, 4, 5} that passes its rule on two consecutive runs; more than half of 20 or more disputed statements end with the re-served item answered correctly; or a diagnosis statement is found whose cited events do not satisfy its rule"
supersedes: []
amends: [ADR-0004, ADR-0005, ADR-0009, ADR-0010, ADR-0015, ADR-0017, ADR-0039]
---

## Context

> Amendment proposed by [ADR-0046](0046-learner-goal-profile.md) (2026-12-05): within each state tier of the re-check cap and among a review session's items, goal-relevant concepts come first (a tie-break until the `goal-route-order` spike decides); a read-time suffix with the learner's own words may follow a displayed statement; `session_start` records the goal version; deletion and the Forbidden list cover the goal profile and the tutor's stored closing questions. Tiers, caps and state rules are unchanged. In force once ADR-0046 is accepted; then, where the two disagree, ADR-0046 wins.
> Amendment proposed by [ADR-0047](0047-visual-diagrams-excalidraw.md) (2026-12-05): a machine-graded `graph` answer type kept out of the re-check and dispute pools; graph items in review sessions within the 10-item budget; `diagram_shown` and `diagram_drawn` events read by no rule; diagram roles by concept state as a view, suspended while disputed. In force once ADR-0047 is accepted; then, where the two disagree, ADR-0047 wins.
> Amendment proposed by [ADR-0044](0044-learning-skills-layer.md) (2026-12-04): learning skills as `skills.yaml` rows selected by code; a `principle_pair` kind and faceted check items; runtime moves that serve G2-approved items as a third route-only action; follow-up answers never counted; proposed event extensions E1–E7 on top of ADR-0043's `serve` rows. In force once ADR-0044 is accepted; then, where the two disagree, ADR-0044 wins.
> Amendment proposed by [ADR-0043](0043-learner-rules-criteria-amendment.md) (2026-12-04): learner-rules reports on the pooled log at two checkpoints and no longer changes the streak or the error run (a change needs a new ADR); learner events gain `served_as`, `session_kind` and a server-written `serve` kind, and every session serves its due re-checks first; live values are unchanged. In force once ADR-0043 is accepted; then, where the two disagree, ADR-0043 wins.

The owner's mentor review (2026-12-02) set requirements R1–R18; [docs/research/learning-requirements-2026-12.md](../research/learning-requirements-2026-12.md) checks them against V/wave3 and the literature. Owner, 2026-12-02: "do it all in parallel and initialize". This ADR covers R5–R9, R11, R12 and the prerequisite part of R10 and R14 (note section 3.1), and R4 (section 3.2). The sandbox (R18) is a separate ADR. The hub UI (R1) comes later.

What exists today (note section 1):

- **Question cells.** The only one, `diagnostic`, runs at entry and has no answer key (`spec/fixtures/SRV-LESSON/cell.schema.json`: `questions[{id, text}]`, `routes`). `recall` has `front` and `back`. Nothing is recorded when a learner answers.
- **Concepts.** Cells carry `sectors`, not concept ids. ADR-0039 (accepted) defines L3 concepts (`con:` ids, a registry) and L5 ("state per concept: known, new, gap; recall state; calibration"). The registry is SRV-KB, roadmap stage 7, and L5 has no spec.
- **Learner data** is `lesson_progress.done_at` and the times of `tutor_questions`.
- **Plan and pace.** ADR-0009 stage 2 says "Gate G1: owner approves the plan". SRV-PLAN FR-PLAN-6 re-plans for pace inputs only, and FR-PLAN-21 keeps a manual order (owner, 2026-11-24, WEB-MANAGE D5).
- **The 85% claim.** ADR-0010 cites Wilson et al. 2019 as deriving "an optimal training accuracy of about 85%". That result is for gradient-descent learners on binary tasks, with no human experiment (note section 2).
- **Enqueueing.** ADR-0006's transactional outbox is deferred in SRV-EVENTS. Its reconciling sweep (FR-EVENTS-15) defers any `job_keys` row that has no job.
- **Traces.** There is no trace content mode: ADR-0034 is rejected, and ADR-0032's attribute allow-list governs spans.

The evidence below is from note section 2; the DOIs are under Sources.

- Retrieval practice: g = 0.50–0.61 (Rowland 2014; Adesope et al. 2017).
- Pretests: g = 0.54 for the pretested items against 0.04 for the others (St. Hilaire, Chan & Ahn 2024), if the answer follows (Kornell et al. 2009).
- Spacing: Cepeda et al. 2006.
- Step-based tutoring: d = 0.76 (VanLehn 2011).
- Person-directed feedback does worst (Kluger & DeNisi 1996).
- Mastery: 3 correct in a row; wheel-spinning: no mastery after 10 opportunities (Beck & Gong 2013).

## Options

| Question | Option | Gives | Costs (numbers) |
| --- | --- | --- | --- |
| Mastery and gap | **A1. Rules as data** | Deterministic; replayable; every statement cites events; 0 model calls | Ignores guess and slip. The thresholds are literature conventions, unmeasured here |
| | A2. BKT per concept | Models guess and slip | 4 parameters per concept that one learner's few answers per concept cannot fit (hypothesis) |
| | A3. A model judges mastery | Reads free-form answers | One call per concept per lesson (unmeasured). Not replayable, drifts with model versions, cites nothing checkable |
| Who diagnoses | **B1. A worker job, templates from rules** | R8's separate contour; no tutor context; 0 model calls | Fixed wording |
| | B2. The tutor, in the session | No extra run | Shares the tutor's context, the reason ADR-0009 rejected self-review |
| | B3. A separate run with model phrasing | Fluent text | Learner text in a prompt (injection), a ledger line and the credential path for a template's worth of value. Deferred (Decision 5) |
| Adaptation | **C1. Route only** | Published content stays as G2 approved it; 0 compile cost | Cannot write new explanations for an unforeseen gap |
| | C2. Regenerate lessons per learner | Content fitted to the gap | $1.39 for one pass to about $6.37 with three loops, cap $8 per lesson (ADR-0039), plus one G2 review per variant |
| | C3. No adaptation | Least code | Fails R9 |

## Decision

A1, B1, C1, built in stage 6 as a new spec, SRV-LEARNER. Every number marked *chosen* is an initial policy value (ADR-0039 A5) and a hypothesis until learner-rules measures it.

**1. Graded cells (R7, R11).** A cell-schema change in SRV-LESSON:
- `diagnostic` becomes the lesson's **pretest**. Each question gains `concepts` and an `answer`, and its key is shown after the attempt (Kornell et al. 2009). `routes` stays.
- New kind **`check`** closes the lesson with 1–20 items, each with `concepts` and an `answer`.
- `answer` is one of `{type: choice, options, correct}`, `{type: number, value, tolerance}`, `{type: exact, values}` (machine-graded), or `{type: self}`, where the learner compares their answer with the key. No model grades free text in v1. The UI hides the key until the attempt.
- **Concepts.** Pretest and check items name **exactly one** concept. `recall` gains `concepts` (1–5); its answer is the FSRS rating (again, hard, good, easy), which SRV-RECALL schedules from.
- **`teaches`.** The notebook metadata gains `teaches`, the concepts the lesson introduces, at most 10 (*chosen*). Pipeline `rules` (code) enforce two things:
  - pretest concepts are in `teaches`;
  - every `teaches` concept has at least 2 machine-graded check items (*chosen*), so `gap` is reachable within one session.

  At most 10 concepts × 2 items = 20 items, which equals the check cell's cap.
- **Where the ids come from.** The drafter proposes `teaches` and the item concepts as `con:` ids, matched against the registry by exact id or alias. An unmatched id is new and is flagged for owner review at G2.

**2. Learner events (R5).** `learner_events` is an append-only table:

| Field | Rule |
| --- | --- |
| `id` | Generated by the client; unique per (learner, id); insert-or-ignore, so a retried delivery is a no-op. `session_end` has a deterministic id derived from (learner, session), so the close and the idle sweep write one row |
| `seq` | Assigned by the server (identity); the only order the rules read |
| `recorded_at` | Server time, authoritative. Client start and end times go in `detail` only |
| `learner`, `course`, `lesson`, `revision`, `session`, `cell`, `item`, `concepts` | Copied from the served revision by the server, not from the client |
| `kind` | `answer`, `recall_rating`, `lab_run`, `dispute`, `decline`, `session_start`, `session_end` |
| `outcome` | `correct`, `wrong`, `skipped` or null; graded by the server from the key |
| `attempt` | Assigned by the server: 1-based per (item, session) |
| `detail` | Kind-specific: the answer given, client times, a dispute reason. Never model-written |

How it is written and kept:
- **Session end.** A session ends on close, or through an idle sweep after 4 hours (*chosen*).
- **Enqueueing.** The transaction that inserts `session_end` also inserts the `learner.diagnose` row of `job_keys`, keyed by (learner, session), with ON CONFLICT DO NOTHING. Its args are ids only (learner, session). It defers no procrastinate job: SRV-EVENTS' reconciling sweep (FR-EVENTS-15) defers it, 60–120 s later, so the diagnosis may first appear at the start of the next session. No outbox is needed.
- **Who reads it.** The events, `diagnoses` and `learner_routes` are the learner's data (ADR-0017). Only the learner reads them; every query filters on `learner`. They never enter span attributes, nor structured logs; ADR-0032's allow-list admits ids and counts only.
- **Deletion, a new rule of this ADR.** Deleting a learner's data, on account deletion or on the learner's request, removes their `learner_events`, `diagnoses` and `learner_routes` rows and their `learner.diagnose` job keys. Concept state is derived, so nothing else is stored.

**3. Concept state (R6; ADR-0039 L5).** State = f(events in `seq` order, `rules_version`, `registry_version`). The registry version resolves alias merges. The rules and values are in `server/src/reader/learner/rules.yaml`.

- **What counts.** Only *counted* events change state: machine-graded `answer` events on `check` items, first attempt per (item, session). A skipped item is not counted and does not use up that first attempt.
- **Re-checks.** At the start of a later session, the learner is re-served one item per concept in `learning`, `gap` or `mastered` whose re-check is due: the concept's least recently answered machine-graded check item.
  - A re-check counts only if it is at least 1 calendar day after the concept's last counted event (*chosen*).
  - **Due date.** If the concept has cards, it is the earliest due date among them. Without a card, it is 1 day after the last counted event for `learning` and `gap`, and a doubling interval from 1 day for `mastered` (*chosen*).
  - **The cap.** At most 5 re-checks run per session (*chosen*): `gap`, then `learning`, then `mastered`, oldest due date first.
  - A `disputed` concept gets only its dispute item, which serves as its re-check under the same 1-day rule.
  - Re-checks give the third counted opportunity for `mastered`, and the later item the mastery-precision measure needs.
- **What does not.** Pretest answers move `new` to `learning` and nothing else, so they never produce `gap` or `mastered`. Self-graded answers and recall ratings feed FSRS only.

| State | Counted correct | Counted wrong |
| --- | --- | --- |
| `new` | as `learning` | as `learning` |
| `learning` | streak + 1, error run 0; streak ≥ 3 (*chosen*, Beck & Gong 2013) → `mastered` | streak 0, error run + 1. Error run ≥ 2 (*chosen*, no published source) → `gap`; otherwise counted attempts ≥ 10 without mastery (*chosen*, Beck & Gong 2013) → `gap` |
| `mastered` | stays | → `learning` (revocation), streak 0, error run 1 |
| `gap` | streak + 1, error run 0; streak ≥ 3 → `mastered` (the only way out of `gap`) | streak 0 |

Precedence and counters:
- A correct answer is tested for `mastered` only, a wrong one for the two `gap` rules only, so the rules never conflict.
- Entering `gap` or `mastered` resets the error run and the attempt count.
- The streak and error run carry across sessions.

**Disputes.**
- The learner can dispute a statement. That records a `dispute` event, and the concept becomes `disputed` over its rule state.
- The first session at least 1 calendar day after the concept's last counted event re-serves the concept's least recently answered machine-graded check item. Its counted outcome applies through the table above and clears `disputed`.
- If 2 such sessions (*chosen*) pass without a counted outcome on the concept, it reverts to its rule state.
- While a concept is `disputed`, its route actions are suspended.

**learner-rules** is a $0 replay spike, run no earlier than 4 weeks of the owner's stage-6 events (A6, A7). It uses machine-graded outcomes only.
- **Mastery precision.** It is the share of `mastered` decisions whose next counted item on that concept, at least 1 day later, is correct. Decisions with no such later item are censored and excluded; re-checks keep that share small.
- **The streak rule.** Of the streak lengths 2, 3, 4 and 5, it keeps the smallest whose precision has a 95% Wilson lower bound ≥ 0.80 over n ≥ 30 decisions. At n = 30 that needs 29 of 30 (lower bound 0.83, against 0.79 for 28 of 30), which is intended. If no length passes, or none has 30 decisions, it keeps 3 and reports.
- **The gap rule.** Over the 4-week window and n ≥ 20 flags (*chosen*), a flag is a false alarm when two counted correct answers on the concept follow it with no review session in between. Flags followed by fewer than 2 later sessions are excluded. If more than half are false alarms, the error run moves to 3. Below n it keeps 2 and reports.
- **Time** is reported and used by no rule.

**4. Prerequisite edges (R10, R14).**
- L3 concepts gain `requires` edges, a DAG between concepts. It is not a topic level: the topic tree stays shallow (ADR-0039 owner decision 11). It is also not ADR-0015's `depends_on`, which links findings or sectors.
- A new compile stage, `prerequisites`, runs once per compile: on the final draft, after adversarial review passes and before G2, so it is outside the loops. It only adds `requires` edges from the lesson's `teaches` to the concepts it rests on. An edge records its source when the model names one; G2 shows that source labelled "unverified, model-named".
- In v1 the edges are not fact-checked, because a learning dependency rarely has a span in the course corpus to check against. The owner approves them at G2, as one review-queue batch with the lesson's new concepts.
- **Cycles.** The `prerequisites` stage's own code validation drops an edge that would close a cycle and reports it at G2. It triggers no loop. An edge that contradicts the G1 default order, where a lesson requires a concept taught in a later lesson, is reported at G2, and the order is unchanged.

**5. Diagnosis (R8).**
- **The job.** `learner.diagnose` runs after each lesson session. It applies the rules to the session's events and the concept state; it never reads the tutor transcript, notes or notebook prose. It makes no model call.
- **Statements.** Each statement is a row in `diagnoses`: `id`, `rule`, `concept`, `events` (ids), `rules_version`, `route_action` and `text`. The `id` is sha256(rule, concept, sorted event ids, rules_version), written with insert-or-ignore.
- **Wording.** `text` is a template from `rules.yaml` in the course's language. It names the task and the observations, never the person (Kluger & DeNisi 1996).
- **Deferred: model phrasing (B3).** It would need a phrasing prompt that receives no learner text, code checking that rule, concept and events are unchanged, a ledger task with a cap, and a measured cost.

**6. Route adaptation (R9).**
- **Two actions in v1.**
  - (a) Insert a review session made of the `gap` concepts' check and recall items: at most 10 items (*chosen*), counted at 1 minute each (*chosen*). It takes time from an existing study day and moves no dates. The session never exceeds the `minutes_per_day` of the course's `study_plans` row: it is shortened to the minutes left, with at least 1 item. If no minute is free on 2 consecutive study days (*chosen*), it is offered as an optional over-budget session the learner may decline.
  - (b) Schedule recall through SRV-RECALL.
- **Records.** Each action is a row in `learner_routes`, kept apart from `study_plans`. Its id is the hash of (statement id, action), written with insert-or-ignore, and it carries the statement id and `rules_version`. The learner sees the reason and can decline, which records a `decline` event.
- **What does not change.** The G1 plan, its lesson set, page ranges, order and dates. SRV-PLAN is unchanged, including FR-PLAN-6 and FR-PLAN-21.
- **Deferred:** reordering lessons along `requires`, and optional depth cells.
- **R4.** A lesson session pins the revision it started on; the UI serves it until `session_end`. The owner's edits create a new revision (FR-LESSON-4) that applies from the next session. State is keyed by concept id, so it survives revisions.

**7. Placement for professionals (R10; Kalyuga 2007): deferred.** A placement pretest over the base concepts needs both placement and reordering to show benefit, and both wait for learner-rules (open question 2).

**8. ADR-0010's 85% wording.** Wilson et al. 2019 is a model-only result. The 80–90% band is a heuristic to calibrate: learner-rules reports weekly check accuracy against later outcomes.

**9. The lesson workflow (R3), data only.** One fixed workflow, with no interpreter in v1. SRV-LEARNER declares it as a constant that the UI and tests read:

| Step | Kinds |
| --- | --- |
| start | `diagnostic` |
| explain | `route`, `explain`, `changed`, `erratum`, `tradeoff` |
| practice | `lab` |
| check | `check` |
| review | the diagnosis, then recall scheduling |

## Rejected options — why (numbers)

- **A2.** It needs 4 parameters per concept and has no data to fit them. learner-rules replays the log, so BKT can be compared later at $0 without running it in shadow.
- **A3.** Each verdict is an unmeasured model call, cannot be replayed from the log, and cannot cite events it did not choose.
- **B2.** ADR-0009 rejected self-review because the pilot's one measured numeric error (63.4% against 62.8%) survived a single context; the tutor judging its own session repeats that.
- **B3 now.** It adds a model call, a prompt-injection surface and a ledger line for wording a template already gives.
- **C2.** It costs $1.39 to about $6.37 per regenerated lesson (cap $8) plus one G2 review per variant, at 60 minutes a day (ADR-0010).
- **C3.** It fails R9, against mastery learning ES ≈ 0.52 (Kulik et al. 1990) and step-based tutoring d = 0.76 (VanLehn 2011).

## Consequences

- **Lessons.** Every compiled lesson carries concept ids, a pretest with keys and a check cell. Recompiling adds the `prerequisites` stage, whose cost is unmeasured. A pre-registered spike, `prerequisites-cost`, runs before the SRV-PIPELINE revision is approved. It makes two runs on L02 of the new drafter prompt plus `prerequisites`, and the stage's floor is the larger measured cost. It passes if and only if three costs sum to ≤ $8:
  - the measured first pass (all stages of one pass);
  - three loops at the per-loop cost: the measured loop cost; when no loop occurred, ADR-0039's $1.66 floor sum;
  - one measured `prerequisites` run.

  It also reports L02's `teaches` count. On a fail the stage is not added, and a new ADR is needed.
- **Re-checks measure delayed retrieval.** A re-served item measures delayed retrieval of a keyed item the learner has seen before, so learner-rules reports precision separately for re-served and first-exposure items.
- **Concept ids before SRV-KB.** Stage 6 needs `con:` ids, so a minimal registry slice (ids, aliases, `requires`, G2 approval, the cycle check) moves before stage 6 (open question 1).
- **Forbidden:**
  - a route action that writes a lesson revision or a `study_plans` row;
  - a statement without event ids;
  - a learner event in a span attribute;
  - a model deciding mastery;
  - a client-supplied order, time or attempt number read by a rule.
- **Export.** The archive (ADR-0017) gains `learner/events.jsonl` and `learner/diagnoses.md`, and export → import reproduces the concept state.
- **Little data.** One learner gives little data, so learner-rules may end with "kept, too few decisions" and say so.

## Amends

| ADR | Section | Was | Becomes | Why |
| --- | --- | --- | --- | --- |
| ADR-0004 | Cell kinds table | `diagnostic` decides the reading route; `recall` has `front`, `back` | `diagnostic` is a graded pretest that keeps `routes`; new kind `check`; graded items name one concept and `recall` 1–5; the notebook has `teaches` | R7, R11; St. Hilaire et al. 2024 |
| ADR-0009 | Decision, stage 2, stage list | "Gate G1: owner approves the plan"; seven stages | G1's plan is unchanged; a per-learner route adds review sessions and recall beside it (Decision 6). A `prerequisites` stage runs once, after the checks pass and before G2, and its edges are approved at G2 | R9, R14 |
| ADR-0005, ADR-0039 | ADR-0005 compile budget; ADR-0039 Consequences, compile cost | $1.39 one pass to about $6.37 with three loops at the floors; $8 cap | Plus `prerequisites`, unmeasured until `prerequisites-cost`; the $8 cap is unchanged | A new model stage |
| ADR-0010 | Decision: engagement level | "derives an optimal training accuracy of about 85%" | 80–90% is a heuristic to calibrate; Wilson et al. 2019 is model-only | Note section 2 |
| ADR-0015 | Knowledge model, links | `depends_on` links findings or sectors | Concepts also have `requires`, a separate relation; `depends_on` is unchanged | R10, R14 |
| ADR-0017 | Ownership and export | Materials, lessons, findings, sectors, notes, recall history, transcripts | Also learner events and diagnoses, with the deletion rule of Decision 2 | R5, R6 |
| ADR-0039 | Part B, L3 and L5; B4 approval; owner decision 11 | L3 a shallow topic tree; concepts approved in the review queue; L5 lists its state | L3 concepts gain `requires` edges, not a topic level, so decision 11 stands. G2 approves a lesson's new concepts and edges as one review-queue batch. L5 is Decision 3's function; calibration is dropped from v1 | R6, R10 |

Whatever the table does not name stays in force (A2).

## Rework (A8)

| Order | Spec | Change | ~Lines (estimate) | Approved ids that change with their tests (H2) |
| --- | --- | --- | --- | --- |
| 1 | SRV-EVENTS | A published insert of a `job_keys` row (ON CONFLICT DO NOTHING) on the caller's transaction, deferred by FR-EVENTS-15's sweep | 30–80 | a new requirement id in that spec |
| 2 | SRV-KB (minimal slice, new spec) | Registry: `con:` ids, aliases, `requires`, G2 batch approval, cycle check | 300–500 | none |
| 3 | SRV-LESSON | `cell.schema.json`: `check`, `answer`, `concepts`, `teaches`; session revision pinning | 150–300 | VEC-LESSON-1 |
| 4 | SRV-PIPELINE | The `prerequisites` stage, its prompt and rules; the drafter asks for keys and concepts; the `prerequisites-cost` spike first | 200–400 | VEC-PIPELINE-1; FR-PIPELINE-24 (rules); FR-PIPELINE-5 (stage order: `prerequisites` after the checks pass); FR-PIPELINE-13 (task budgets) |
| 5 | SRV-LEARNER (new) | `learner_events`, `rules.yaml`, concept state, `learner.diagnose`, `diagnoses`, disputes, `learner_routes`, the idle sweep, the workflow constant | 700–1,100 | none |
| 6 | SRV-RECALL (stage 6, unwritten) | Ratings from `recall_rating` events | in that spec | none |
| 7 | SRV-TUTOR | The 80–90% wording becomes a heuristic band | 1–5 | a new requirement id in that spec (today the band is only in its `defers` and the roadmap) |
| 8 | SRV-EXPORT, WEB-NOTEBOOK, WEB-SESSION | Archive files; the answer and dispute UI; the route view | in those specs | WEB-NOTEBOOK cell renderers for the new kinds |

This ADR also adds one pointer line each to ADR-0004, ADR-0005, ADR-0009, ADR-0010, ADR-0015, ADR-0017 and ADR-0039 (A3), and roadmap sentences (A4). The coordinator owns the `docs/progress.yaml` tasks.

## Open questions

1. Move a minimal SRV-KB registry slice before stage 6, or key concepts per lesson until stage 7 and migrate them then?
2. After learner-rules: add reordering along `requires`, optional depth cells and the placement pretest (Kalyuga 2007), and if so, which first?
3. Is a 4-hour idle end of a session right for the owner's 60-minute days?

## Sources

- Adesope, Trevisan & Sundararajan 2017, doi:10.3102/0034654316689306. Rowland 2014, doi:10.1037/a0037559. Pan & Rickard 2018, doi:10.1037/bul0000151.
- St. Hilaire, Chan & Ahn 2024, doi:10.3758/s13423-023-02353-8. Kornell, Hays & Bjork 2009, doi:10.1037/a0015729.
- Cepeda et al. 2006, doi:10.1037/0033-2909.132.3.354.
- Kalyuga 2007, doi:10.1007/s10648-007-9054-3.
- Kluger & DeNisi 1996, doi:10.1037/0033-2909.119.2.254. Hattie & Timperley 2007, doi:10.3102/003465430298487.
- Wilson, Shenhav, Straccia & Cohen 2019, doi:10.1038/s41467-019-12552-4.
- Corbett & Anderson 1995, doi:10.1007/BF01099821. Beck & Gong 2013, AIED 2013, LNCS 7926, doi:10.1007/978-3-642-39112-5_44.
- VanLehn 2011, doi:10.1080/00461520.2011.611369. Kulik, Kulik & Bangert-Drowns 1990, doi:10.3102/00346543060002265.
