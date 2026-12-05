---
id: ADR-0043
title: Learner-rules as reporting, not deciding — pooled replay with two checkpoints, `served_as` and the session kind in learner events, re-checks before review; the re-check cap and far-case items as hypotheses (amends ADR-0041)
status: accepted            # the owner, 2026-12-04 (confirm round 3)
date: 2026-12-04
verified_by: "proposed: SRV-LEARNER tests that `served_as` is assigned by the server from the session's `serve` rows, that a retried session start writes no second schedule, that no item is served twice in one session, that every session serves its due re-checks before any review item, and that export then import reproduces `serve` rows and `served_as`; spikes/learner-rules part 1b (pre-registered, $0) reporting the serving model and H-cap; trace-check green"
revisit_when: "proposed: at both checkpoints of Decision 1: (1) of 30 or more `mastered` decisions at the live streak that have a later counted re-check, more than half are revoked at that re-check; or (2) over 20 or more probed gap flags, the 95% Wilson lower bound of the share of probes answered correctly is above 0.5 (chosen); or (3) part 1b, at baseline and at course end, shows a probe before the review for fewer than 90% of simulated gap flags"
supersedes: []
amends: [ADR-0041]
---

## Context

> Amendment proposed by [ADR-0046](0046-learner-goal-profile.md) (2026-12-05): the reports of Decision 1 are also split by goal relevance at serve time and by far-case surface, and Decision 2 gains two confounds: goal-first ordering censors other concepts more, and mission far cases may be easier. No live value changes. In force once ADR-0046 is accepted; then, where the two disagree, ADR-0046 wins.

ADR-0041 (accepted by the owner, 2026-12-04; open questions answered the same day: Q1 a minimal SRV-KB registry slice before stage 6, built; Q2 reorder, depth and placement decided after learner-rules; Q3 a 4-hour idle end of a session) fixes the learner model and pre-registers a $0 replay, learner-rules, that may change two values after 4 weeks of the owner's stage-6 events: the mastery streak (3) and the gap error run (2).

Part 1 of that spike ([spikes/learner-rules/RESULT.md](../../spikes/learner-rules/RESULT.md), 2026-12-04; pre-registration and result each approved by deep-reviewer) ran ADR-0041's own schedule with simulated learners: 15 configurations × 1,000 seeds, $0. **No number in it is a measurement of the owner.** It found that the criteria, as written, cannot do their job:

| Criterion | Finding (baseline unless noted) | Why |
| --- | --- | --- |
| D: can a 4-week replay decide? | **Fail, robust (12 of 12).** Week 4: median 8 uncensored mastery decisions against n ≥ 30, and 10 included gap flags against n ≥ 20. At course end (week 12) still 12 decisions; flags reach 20 in weeks 7–10 | The re-check cap of 5 is hit on 96% of study days (4.81 a day); `mastered` is served last, so 92% of streak-3 decisions are censored (no later item) |
| M, S: the streak rule | M pass, **not robust (8 of 12)**. Streak 3 is selected in ≤ 0.5% of runs in any configuration while its known share is ≥ 0.969. At baseline the rule selects 2 in 62% of runs | Precision counts a slip or forgetting after mastery as a wrong mastery decision: at streak 3, known share 0.989 against precision 0.791. RESULT.md calls the selection of 2 "no evidence for moving the streak to 2" |
| G: the false-alarm measure | **Fail.** Wherever every review is taken (the baseline and 11 of the 12 sensitivity configurations) it classifies no flag and reads 0, against a simulated truth of 13–28% at slip ≥ 0.10; with no review taken it reads 0.346 against 0.150 | ADR-0041's own review session follows nearly every flag, and "no review in between" is the measure's condition |
| The event log | — | `rules.py` needs `served_as` (re-check, in-lesson, review, dispute) and whether a session is a review session; ADR-0041's event table records neither |

Two more facts:
- **A smaller n does not help under the same bar.** The Wilson 95% lower bound (z = 1.96) of x out of n reaches 0.80 only at n ≥ 16, and for 16 ≤ n ≤ 24 only with every decision correct (16/16: 0.806; 20/20: 0.839; 19/20: 0.764; 23/24: 0.798); at n = 30 it needs 29 (computed, this ADR).
- **A model fit was tried on paper and dropped.** A first draft of this ADR selected the streak by a pooled 4-parameter BKT fit (Corbett & Anderson 1995), as ADR-0041's Rejected options allow at $0. In an unrecorded 30-seed reviewer pilot (deep-reviewer round 2, not a pre-registered run) on part 1's simulated logs, the fit was valid in 16 of 30 baseline runs against the draft's own ≥ 90% criterion, and recovered guess and slip within 0.10 in 8 of 30. It was dropped as likely to fail that criterion, and for simplicity.

Two research notes of 2026-12-04 bear on the items learner-rules reads:
- [docs/research/learning-skills-abstraction-2026-12.md](../research/learning-skills-abstraction-2026-12.md): far-case check items (its rows A1 and A7);
- [docs/research/course-structure-graph-2026-12.md](../research/course-structure-graph-2026-12.md): items tagged to the objective and concept they assess.

Decision 5 takes them up as hypotheses only.

## Options

| Question | Option | Gives | Costs (numbers) |
| --- | --- | --- | --- |
| What learner-rules does | **R1. Report only: pooled replay, two checkpoints, no automatic change** | No value moves on a measure that slip or the route itself confounds; the owner sees the numbers | Streak 3 and error run 2 stay unmeasured as values, as ADR-0041 already allows ("kept, too few decisions") |
| | R2. Keep ADR-0041's selection rules | No change | Not robust; selects 2 through slip; the gap measure reads 0 by construction |
| | R3. Select by a pooled BKT fit | Separates slip from mastery in principle | Likely to fail its own validity criterion in simulation: valid in 16 of 30 baseline runs against ≥ 90% (unrecorded deep-reviewer round-2 pilot) |
| The log | **L1. A server-written `serve` row per scheduled item; `served_as` and `session_kind` assigned by the server** | The replay reads them from the log alone; export → import keeps them; served but unanswered items are visible | One event kind and two columns |
| | L2. Record them in `detail` | No schema change | `detail` is kind-specific free data; nothing makes the server, not the client, the source |
| Re-check cap and order | **H1. A hypothesis with a measurement plan** | No live change before evidence | Censoring stays as simulated until measured |
| | H2. Change the cap or reserve slots for `mastered` now | More uncensored decisions | Unmeasured: minutes a day and gap-flag delay unknown |
| Far-case items, objectives | **T1. Hypotheses with measurement plans; no rule or schema change here** | Nothing changes before evidence; the notes' own ADRs and spikes decide | Delayed transfer and alignment unmeasured |
| | T2. Far-case re-checks (note A7) now | Every re-check tests transfer | Harder items read as slips or forgetting; unmeasured rise in revocations and gap flags |

## Decision

R1, L1, H1, T1. Every number marked *chosen* is an initial policy value (ADR-0039 A5). **No live value changes:** streak 3, error run 2, 10 attempts, the 1-day rule, the re-check cap of 5 and its order stay as ADR-0041 set them.

**1. learner-rules reports; it does not change values.** Part 2 replays, at $0, every counted event (ADR-0041 Decision 3's definition, unchanged) since the learner's first stage-6 event, across all of the learner's courses. Concepts are keyed by canonical `con:` id at the run's `registry_version`. It runs weekly from 4 weeks after that first event.
- **Checkpoint A** of a measure is the first weekly run at which its n is met: 30 mastery decisions at the live streak that have a later counted re-check, 20 probed gap flags (ADR-0041's n).
- **Checkpoint B** is the first later run that adds at least that n of new units since A. B is judged on the whole log, so its data overlap A's; the n new units are the fresh part.
- **What it reports at A and B**, deciding nothing:
  - ADR-0041's mastery precision with its Wilson bound, by streak length 2–5, separately for re-served and first-exposure items and by `served_as`;
  - the revocation share: the share of those decisions whose next counted re-check is wrong;
  - for each gap flag, its **probe**: the concept's first counted answer with `served_as = recheck` after the flag, served before any `review` item on that concept. It reports the share of probes answered correctly, with the share of flags that have no probe, by reason (no re-check yet, review first, disputed first);
  - ADR-0041's false-alarm measure (two correct with no review in between).
- **What changes a value.** A value changes only through a new ADR the owner accepts, with these reports as its evidence. The `revisit_when` of this ADR names the reports that call for one.
- **ADR-0041 open question 2** (reorder, depth, placement) is taken up once both measures have reached checkpoint B, or at the end of the first course, whichever is first.

**2. Known confounds, stated so the reports are read correctly.**
- **Precision** counts a slip or forgetting after mastery as a wrong decision (part 1: 0.791 against a known share of 0.989 at streak 3).
- **The probe** is one answer. A correct probe can be a guess (0.2 simulated) or learning from the key shown after the flagging answer, so its share over-reads false alarms.
- **The revocation share** mixes forgetting over the wait with wrong mastery.

**3. Sessions record how each item was served (amends ADR-0041 Decisions 2, 3 and 6).**
- **Opening a session.** The server writes `session_start`. A retried start with the same session id inserts nothing and writes nothing else.
- **Session kind.** A review session is a session of its own, opened from a `learner_routes` review action (ADR-0041 Decision 6 a); its `session_kind` is `review`. Every other session is `lesson`. The server sets `session_kind` on the `session_start` row, from how the session was opened, never from the client.
- **The `serve` kind.** In the transaction that inserts `session_start`, and only if that row was inserted, the server writes one `serve` row per item it schedules into the session:
  - first the due re-checks (ADR-0041's cap and order), `served_as = recheck`;
  - a `disputed` concept's dispute item, `served_as = dispute`;
  - in a review session, then the review items, `served_as = review`, skipping any item already scheduled in this session.

  A `serve` row's id is derived from (learner, session, item), so no item is served twice in one session.
- **Order.** Every session, lesson or review, schedules its due re-checks and dispute items before anything else. A concept's probe therefore precedes any review of it, whichever session the learner opens first. A re-check answered earlier that day is no longer due, because of the 1-day rule.
- **`served_as`** (`in_lesson`, `recheck`, `review`, `dispute`) is set by the server on `serve`, `answer` and `recall_rating` rows, and is null on every other kind:
  - an answer takes the `served_as` of its session's `serve` row for that item;
  - with no such row, it is `in_lesson`, and only if the session is a lesson session and the item is in its pinned revision;
  - otherwise the server refuses the answer.

  The `serve` rows are authoritative, and they show the items served and never answered.
- **Deletion and export.** The deletion rule and the export of ADR-0041 cover the new kind and columns unchanged.

**4. The re-check cap and order: a hypothesis, not a decision.** Hypothesis H-cap: censoring comes from the cap and the order. The cap of 5 is hit on 96% of simulated study days, and `mastered` is served last. A larger cap, or slots reserved for `mastered`, would give the precision report its later items.
- **Measurement plan.** Part 1b is a $0 simulation, run once, pre-registered in the spike's README and reviewed before it runs. It reuses part 1's harness and seeds and adds Decision 3's serving model, with `served_as` and `session_kind` read from the events. It runs the five configurations of cap ∈ {5, 8} × slots reserved for `mastered` ∈ {0, 1, 2} other than the baseline (5, 0), and reports:
  - uncensored decisions at course end;
  - re-check minutes per study day, at ADR-0041's 1 minute an item, against the 60-minute day;
  - days from a gap flag to its probe;
  - the share of gap flags with a probe before the review.
- **Recommendation rule** (written now): recommend the smallest cap, then the fewest reserved slots, whose median uncensored decisions at course end are ≥ 30 and whose median re-check minutes are ≤ 10 a study day (*chosen*). If none qualifies, recommend no change.
- **Who decides.** The cap and the order are policy values in `rules.yaml` (ADR-0039 A5). A change is a new `rules_version`, proposed to the owner with part 1b's numbers; it applies only after the owner agrees.

**5. Far-case items and objectives: hypotheses, not decisions.** None of this changes a rule, a schema or the notebook format; each part needs its own spec, spike or proposed ADR. ADR-0041's limits hold throughout: adaptation stays route-only, and no model decides mastery or grades an item.
- **A1, principle-pair** (learning-skills note, sections 4.2, 5, 6). For each `teaches` concept the lesson's check gets a principle item and a far-case item, both machine-graded and naming that concept. They are ADR-0041's 2 required items, so the cap of 20 holds, and they are compile-time content approved at G2, the same for every learner, not per-learner adaptation. Its cost spike and its within-learner experiment are pre-registered in the note.
  - **Effect on learner-rules, stated.** ADR-0041's "least recently answered" re-check rotates between a concept's two items, so about every second re-check would be a far-case item. If far-case items are harder, the precision and revocation reports read that difficulty as slips.
  - **Plan.** Once items carry a facet, every report of Decision 1 is split by facet.
- **A7, far-case re-checks** (the same note, row A7). A due re-check would always serve the far-case item. That changes ADR-0041 Decision 3's item choice and would need its own amendment.
  - **Hypothesis H-far:** a far-case re-check measures delayed transfer of the concept, not recall of a seen item.
  - **Plan.** A7 is proposed to the owner only if the 95% Newcombe interval of (principle accuracy − far-case accuracy), on first-attempt answers on concepts in `mastered`, has an upper bound ≤ 0.10 (*chosen*). That needs about 100 answers per facet: at accuracy 0.85 the half-width is 0.099.
- **Objectives** (course-structure note, sections 4.2–4.3). The note proposes objective nodes and `assesses` edges from each item to its objective. Today every graded item already names exactly one concept (ADR-0041), which is the note's `assesses` edge at concept level, and `lab_run` events are recorded but never counted, which matches the note's `practises` edge.
  - **Plan.** If a later proposed ADR adds objectives to the notebook, the events copy the item's objective as they copy its concepts, and the reports of Decision 1 are split by objective.

## Rejected options — why (numbers)

- **R2.** It is not robust: 8 of 12 configurations agree. Where it passes, it selects 2 through slip (62% of baseline runs). Where it fails, `revisit_when` would probably fire, with a single-run probability of 0.88–0.93, although streak 3 is ≥ 96.9% known. The gap measure classifies no flag whenever every review is taken.
- **R3.** In an unrecorded 30-seed reviewer pilot (deep-reviewer round 2, not a pre-registered run) on part 1's simulated logs, the fit was valid in 16 of 30 baseline runs against the draft's own ≥ 90% criterion, and recovered guess and slip within 0.10 in 8 of 30. It would probably fail that criterion, and reporting only is simpler.
- **L2.** A rule would read `detail`, which ADR-0041 keeps free-form and kind-specific.
- **H2.** Its cost in minutes a day and its effect on gap-flag delay are unmeasured; part 1b measures both first (ADR-0039 rule A7).
- **T2.** Far-case accuracy relative to principle items is unmeasured. Switching re-checks to far cases first could move revocations and gap flags through item difficulty alone.

## Consequences

- **Live values are unchanged**, and learner-rules can no longer change them on its own. The only live behaviour that changes is the serving order of Decision 3.
- **The replay is a series** of weekly reports with two checkpoints per measure, and may report "too few decisions" for the whole pilot course.
- **The log grows** by one `serve` row per scheduled item: up to 5 re-checks and 10 review items a session (ADR-0041's caps).
- **Forbidden, added to ADR-0041's list:**
  - a client-supplied `served_as` or `session_kind`;
  - a decision rule that decides on `detail`. Reporting may read it: client times live there.

## Amends

| ADR | Section | Was | Becomes | Why |
| --- | --- | --- | --- | --- |
| ADR-0041 | Decision 2, the event table | Kinds `answer`, `recall_rating`, `lab_run`, `dispute`, `decline`, `session_start`, `session_end` | Kind `serve` added (server-written at session start, id from learner, session and item); `served_as` on `serve`, `answer` and `recall_rating`; `session_kind` on `session_start`; an answer with no `serve` row outside the pinned revision is refused | Part 1: the replay cannot tell a re-check from a review answer |
| ADR-0041 | Decision 3, re-checks; Decision 6 (a), review sessions | Re-checks at the start of a later session; a review session inserted into a study day | A review session is its own session; every session schedules due re-checks and dispute items first, and no item twice | The probe precedes any review |
| ADR-0041 | Decision 3, learner-rules | One run after 4 weeks that may change the streak (Wilson bound on precision) and the error run (two correct with no review in between) | Weekly pooled reports with two checkpoints that change no value; a change needs a new ADR | Part 1: D fail, M not robust, G fail |
| ADR-0041 | Consequences, Forbidden | Five items | Two more: a client-supplied `served_as` or `session_kind`; a decision on `detail` | Decision 3 |
| ADR-0041 | `verified_by`, the learner-rules clause | "the stage-6 spike learner-rules applying the rules in Decision 3" | "… reporting as ADR-0043 Decision 1 sets out" | Decision 1 |
| ADR-0041 | `revisit_when`, first clause | "learner-rules finds no streak length in {2, 3, 4, 5} that passes its rule on two consecutive runs" | This ADR's `revisit_when` | The old clause would fire through slip, not through the rule |
| ADR-0041 | Open question 2 (answered: after learner-rules) | "after learner-rules" | After both measures reach checkpoint B, or at the end of the first course, whichever is first | Decision 1 makes learner-rules a series |

Whatever the table does not name stays in force (A2).

## Rework (A8)

| Order | Artifact | Change | ~Lines (estimate) | Approved ids that change with their tests (H2) |
| --- | --- | --- | --- | --- |
| 1 | SRV-LEARNER (new spec, drafted in this change as `status: draft`) | Encodes ADR-0041 and, conditional on this ADR, the `serve` kind, `served_as`, `session_kind` and the serving order | in that spec | none (not yet approved) |
| 2 | spikes/learner-rules | Part 1b README section, reviewed before the run; `sim.py` simulates Decision 3's serving model; `rules.py` reads `served_as` and `session_kind` from the events; the reports of Decision 1 | 200–400 | none (a spike) |
| 3 | docs/roadmap.md, docs/progress.yaml | One sentence in the SRV-LEARNER row (A4); an owner task to accept this ADR; part 1b gated on it | 1 + tasks | none |

This ADR adds one pointer line to ADR-0041 (A3).

## Open questions

1. Accept learner-rules as reporting only (Decision 1) and the session and event-log changes (Decision 3)?
2. After part 1b reports H-cap's numbers, which cap and order should stage 6 use? The answer is a policy value; this ADR only measures and recommends.
3. The calendar day of the 1-day rule needs a time zone that the server, not the client, supplies. The spike's operationalisation 1 uses the learner's local day. SRV-LEARNER puts the zone in `rules.yaml`, with the initial value `UTC` (chosen), which may put your day boundary in the evening or at night. Which zone do you study in?
4. Far-case items and objectives (Decision 5): build A1 through its own spec and cost spike, and leave A7 and objectives to their measurements and their own ADRs? This ADR recommends that.

## Sources

- Corbett & Anderson 1995, doi:10.1007/BF01099821 (BKT, the dropped option R3).
- Wilson 1927, doi:10.1080/01621459.1927.10502953 (the score interval of ADR-0041's bound). Newcombe 1998, Statistics in Medicine 17(8), doi:10.1002/(SICI)1097-0258(19980430)17:8<873::AID-SIM779>3.0.CO;2-I (the interval of a difference of proportions).
- spikes/learner-rules/README.md and RESULT.md (part 1, 2026-12-04): every simulated number above.
- docs/research/learning-skills-abstraction-2026-12.md (2026-12-04): A1 and A7, sections 4.2, 4.4, 5–7.
- docs/research/course-structure-graph-2026-12.md (2026-12-04): objectives and `assesses` edges, sections 4.2–4.3. This ADR does not cite ADR-0041's mastery-learning effect size, which that note found only in secondary copies.
