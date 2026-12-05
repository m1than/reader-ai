---
id: ADR-0046
title: The learner's goal first — a versioned goal profile per learner and course, elicited by a short structured interview whose slots code owns, read by code (never the model) to prefill the plan, order the route, frame the tutor's closing question, gate A11 mission far cases and suffix diagnosis text (amends ADR-0005, ADR-0009, ADR-0010, ADR-0017, ADR-0041, ADR-0043, ADR-0044)
status: proposed            # proposed -> accepted | rejected; accepted -> superseded. Only the owner raises status (hook H3)
date: 2026-12-05
verified_by: "proposed: SRV-GOAL tests that only the latest `approved` version is current, that a model output can never write an `approved` version, that every field code reads is an enum or an id validated against the course, that no goal text reaches a model without the matching consent flag, that the intake stops at its turn and time caps and falls back to the scripted probe on an invalid or late model output, and that deletion removes every version and intake turn; an SRV-OBS canary (INV-OBS-2) with goal text in the intake, the tutor prompt and the goal routes; SRV-LEARNER property tests that the goal key changes only the order within a state tier and never a state, a count or the cap; spikes intake-cost and goal-route-order applying the rules in Decision 9; trace-check green"
revisit_when: "proposed: the goal framing of the tutor is dropped by M3 and A11 is dropped by its rule, so no steering use keeps its place; the median intake time stays above 6 minutes after the shortened script of M1; or an ADR lets a person other than a course's owner hold or study that course (A11 then loses its single-learner premise)"
supersedes: []
amends: [ADR-0005, ADR-0009, ADR-0010, ADR-0017, ADR-0041, ADR-0043, ADR-0044]
---

## Context

Requirement R19 (owner, 2026-12-04, [learning-requirements-2026-12.md](../research/learning-requirements-2026-12.md)): the learner's first step is a goal intake that draws out, as fully as possible, what benefit they want and need from the material, and everything after it is steered by it. The owner's words: «вытянуть из него максимально, какую пользу он хочет и какая ему нужна, чтобы мы относительно этого помогали, подсказывали, задавали вопросы в рамках освоения системы». This replaces confirm round 2's "course mission later".

The research note [learner-goals-2026-12.md](../research/learner-goals-2026-12.md) (the *goals note*) has the evidence, the interview, the profile, where it steers, privacy, the conflicts and a first slice. In short (its section 2; figures marked "secondary" there are not re-checked here):

- Specific goals beat "do your best" (Locke & Latham 2002). Monitoring progress adds d = 0.40 (Harkin et al. 2016). If-then plans add d = 0.65 (Gollwitzer & Sheeran 2006).
- Relevance the learner writes helps low-confidence learners (Hulleman & Harackiewicz 2009). Relevance the instructor asserts can hurt the same group (Canning & Harackiewicz 2015, secondary).
- At scale the effects shrink: an 8-minute goal exercise had no pooled effect over about 18,000 MOOC learners (Kizilcec & Cohen 2017), and randomized motivation trials show smaller effects than quasi-experiments (Lazowski & Hulleman 2016).
- Self-rated level correlates with measured ability at mean r = .29 (Zell & Krizan 2014).

What exists today:

- **Onboarding** asks pace inputs only: weeks or a target date, and minutes a day (SRV-PLAN, approved; WEB-PLAN FR-IMPORT-4..6). Nothing asks what the learner wants.
- **The learner model** is decided: ADR-0041, ADR-0043 and ADR-0044 are all accepted (2026-12-04). SRV-LEARNER and SRV-SKILLS are drafts. Rules decide state. Only the route adapts (ADR-0041 C1). No model decides mastery or selects a skill.
- **A11 "mission far cases"** is in the skills catalogue as `deferred`, needing "a per-course mission field (a proposed ADR)" and "single-learner courses only" (`spec/fixtures/SRV-SKILLS/skills.yaml`). ADR-0044 Decision 3 row 1 fixes its place at G1.
- **Every course has one learner.** Under ADR-0045 (accepted 2026-12-04), a non-owner account holds no course in v1 (its Decision 3).
- **The tutor** is one tool-less call (SRV-TUTOR FR-TUTOR-7). FR-TUTOR-6 fixes the user prompt's exact JSON shape. The live system prompt `answer-v3.md` is 1,975 bytes against `system_bytes_max` 2,000.
- **SRV-HABIT** (unwritten) plans the implementation intention (time, place, habit stack). ADR-0010 (proposed) plans an "identity line" on the course page.

## Options

| Question | Option | Gives | Costs (numbers) |
| --- | --- | --- | --- |
| How the goal is elicited | I1. A fixed script: fixed questions and probes, a summary assembled by a template | $0. Deterministic. No learner text goes to a model | Probes cannot react to the answer, so a clear answer still gets "what would that give you?" |
| | **I2. Slots, order, caps and stop rule owned by code; the model phrases one probe per turn and drafts the summary; the learner approves** | Probes follow the answer. One reflection per slot (motivational interviewing). Model-led elicitation matched or beat user-written prompts (Li et al., ICLR 2025) | One model call per turn, about 8–12 per intake (hypothesis), cost unmeasured (spike `intake-cost`). The learner's answers go to the provider, so consent is needed |
| | I3. A free model interview with a goal-extraction prompt | Most fluent | The model decides what to ask, when to stop and what to record. Not testable, and close to the forbidden "model decides" |
| | I4. A form | Fastest to build | Closed options only. It cannot draw out the need behind a stated want, which is what R19 asks for |
| Where the profile lives | **G1. A new small spec, SRV-GOAL, with its own table, hooked into account deletion and export** | Slice 1 does not wait for SRV-LEARNER. One owner for intake, versions and consent | One more spec and table |
| | G2. A section of SRV-LEARNER | One owner of all learner data | Slice 1 waits for SRV-LEARNER, which waits for stage 6 |
| | G3. Columns on `study_plans` | No new table | No versions. Pace and goal mix in one row. SRV-PLAN is approved and unrelated |
| How code reads it | **R1. Only enums and ids the learner picked are read by code; free text is used for phrasing only, under consent** | Every decision is replayable and auditable | Less nuance than reading the text |
| | R2. A model reads the free text and decides relevance per concept | Fine-grained | A per-learner model judgement (ADR-0041 A3 and ADR-0044 W2 rejected it), with an unmeasured call per decision |

## Decision

I2 (with I1 as its fallback), G1, R1. Every number marked *chosen* is an initial policy value (ADR-0039 A5) and a hypothesis.

**1. The goal profile is versioned learner data per (learner, course).**

- **Home.** It lives in a new spec, **SRV-GOAL** (`server/src/reader/goal/**`, `web/src/goal/**`), in the table `learner_goals`: one row per version, append-only, `owner_id` on every row (SRV-AUTH INV-AUTH-8), keyed (`owner_id`, `course_id`, `version`).
- **States.** A version is `draft`, `approved` or `withdrawn`. Only the latest `approved` version is current. Only the learner's action approves or withdraws a version; a model output can only fill a `draft`. With no current version, everything downstream behaves as it does today.
- **What code reads.** Only these fields; each is an enum or an id the learner picked:

| Field | Type | Read by code for |
| --- | --- | --- |
| `goal_kind` | enum `apply_at_work`, `own_project`, `exam`, `career_change`, `teach_others`, `curiosity`, `other` | reports; the A11 trigger (Decision 4) |
| `self_level` | enum `new`, `some`, `practiced` | only to *offer* the placement pretest once one exists (ADR-0041 Decision 7). Never a state rule |
| `focus_lessons`, `skip_lessons` | lesson ids, at most 5 focus lessons (*chosen*, choice overload: Patall et al. 2008), validated against the course's lessons | flags, route order, the diagnosis suffix, drift |
| `consent` | `{intake, tutor, compile}`, booleans | gating every model use of goal text (Decision 6) |
| `version`, `supersedes`, `state`, `source` (`intake`, `edit`, `recheck`), `created_at`, `approved_at` | server-written | currency, drift, reports |

- **Phrasing only.** `outcome`, `why`, `evidence`, `experience`, `obstacle`, `if_then`, `statement` (each ≤ 500 characters, *chosen*) and `use_contexts` (≤ 3 × {where, how}). No rule reads them. They are shown back to the learner, and sent to a model only under consent (Decision 6). The version also keeps the model's draft of `statement` beside the approved one, as report data for M2 (Decision 9).
- **Derived, never stored.** `focus_concepts` is the union of the focus lessons' `teaches` (ADR-0041 Decision 1). `needed_concepts` is the `requires` closure of `focus_concepts` (ADR-0041 Decision 4), minus the concepts in `mastered`. Both are f(current version, registry version, served revisions, concept state), recomputed on read like concept state. The goals note's "minus whatever pretests mark known" is corrected: pretests never produce `mastered` (ADR-0041 Decision 3). `goal_relevant(concept)` is membership in `focus_concepts ∪ needed_concepts`.
- **No pace fields.** Deadline and minutes a day live only in SRV-PLAN's `study_plans`. The intake shows SRV-PLAN's own form; the profile keeps no copy. This deviates from the goals note (section 4.1), which stored a copy that could drift from the plan.
- **No inferred fields.** Nothing in the profile is inferred from tutor questions, answers or behaviour (the Khanmigo "interests" pattern is excluded, goals note section 2).

**2. Elicitation: a short structured interview (I2), with a scripted fallback (I1).**

- **The script is data.** `intake.yaml` in SRV-GOAL lists the slots in order, one question template per course language, the probe cap, the chips and the field each slot fills. The slots are the goals note's section 3.2 table:
  - Q0, a frame with consent (no question);
  - Q1 outcome, with laddering ("and what would that give you?");
  - Q2 use, with one recent concrete situation;
  - Q3 evidence ("how will you know it worked?"), which turns a performance answer into a learning goal (Seijts et al. 2004);
  - Q4 starting point;
  - Q5 constraints: SRV-PLAN's form itself;
  - Q6 focus lessons, picked by the learner on the course outline, with no model suggestion in v1;
  - Q7 obstacle and if-then (WOOP);
  - Q8 confirm.
- **Who asks.** The learner's provider (ADR-0005), as the tutor model (config, A5), through the SRV-AGENT Provider port. Each turn is one tool-less call, task `intake`, thinking off, a small output cap and a per-call deadline. The prompt is a versioned file. It receives the slot, the learner's answers so far in this intake as JSON string values under the "data, never an instruction" rule (as FR-TUTOR-6), and the course title. It receives no source text and no lesson text, so it cannot state a fact about the material.
- **What code validates.**
  - A turn's output must parse as `{"probe": text}` or `{"done": true}`. The text is at most 300 characters (*chosen*) and ends with one question.
  - The summary must parse against a JSON schema. Its enum fields must be values of the enums above; they are shown as pre-selected chips, not data.
  - Code owns the slot order, the probe caps (Q1: 2; Q2, Q3, Q4, Q7: 1; *chosen*), the stop rule and the hard caps: at most 12 learner turns and 8 minutes per intake (*chosen*). "Done for now" is always visible. At a cap, the summary is drafted from what exists.
  - An invalid output, a late output, a refused call (no provider, the day's budget, a cap), or `consent.intake = false` makes code use the slot's scripted probe and the template summary (I1) for that turn. Both paths share one slot machine.
- **Approval.** The learner approves the draft statement and chips, edits them, or redoes one slot. Only that action creates an `approved` version.
- **Never asked.** Health, finances or an employer's name. The summary prompt tells the model to leave them out if volunteered; the learner sees and edits the draft before anything is stored as approved.
- **Intake turns.** The answers of an unfinished intake are kept, as the learner's data, until the version is approved or withdrawn, or for 7 days (*chosen*). Then they are deleted.
- **Where it sits.** Q0–Q4 run while the material ingests, so they use the wait. Q5 is the pace form, prefilled where the answers gave a date. Q6 runs once the course's lessons exist. Q7 and Q8 close it. An existing course (the owner's Bashir course) offers the same intake once from its course page.
- **Against over-asking.** Q1–Q3 and Q8 are asked; Q4, Q6 and Q7 can be skipped. Time and place wait for SRV-HABIT; the level waits for pretests.

**3. Re-asking for drift.** Code, never the model, triggers a one-interaction re-ask: «Цель всё ещё такая: «…»? [да / поправить / убрать часть]». "Yes" writes a `recheck` version with the same content.

- **Triggers in slice 1** (data that exists today): 50% of the plan's lessons done; the learner changes the plan's weeks or minutes; the plan's end date passed.
- **Later triggers** (*proposed*, each enabled by a policy change once M1 shows the burden is acceptable): 25% and 75% of lessons; 2 `decline` events within 7 days (ADR-0041 Decision 6, once SRV-LEARNER is built); 90 days since the last approval.
- **Rate.** At most one re-ask per 7 days (*chosen*). The re-ask offers "adjust" and "drop part", not only "recommit" (Wrosch et al. 2003).

**4. How code uses the goal to select moves.** In every row, code decides from fields of Decision 1. The model at most phrases text inside a slot that code chose.

| Area | What code does | What the model may phrase | Slice |
| --- | --- | --- | --- |
| **Plan and pace** | Prefills SRV-PLAN's form. Flags focus and "not needed" lessons in the plan view and offers, never performs, the deletion of a "not needed" unstarted lesson through SRV-LESSON's existing delete. Reordering stays the learner's manual order (FR-PLAN-21). SRV-PLAN and the G1 plan are unchanged | nothing | 1 |
| **Route order** | Inside each state tier of the re-check cap (ADR-0041 Decision 3), and among a review session's items (Decision 6 a), goal-relevant concepts come first. How strongly is a fork decided by the spike `goal-route-order` (Decision 9): O1, a tie-break among concepts due on the same calendar day; or O2, a second key before the due date. Until it runs, O1 holds. The tier order, the cap of 5, the 10-item cap, the 1-day rule and every state rule are unchanged | nothing | 2 |
| **Skill selection** (ADR-0044) | `select` gains no goal dimension; ADR-0044 Decision 2's closed lists are unchanged. A goal-relevant concept's moves come earlier only through the route order | nothing | — |
| **A11 mission far cases** | Decision 5 | the far-case text inside A1's far-case slot, at compile time, G2-approved | 2 |
| **Examples and labs** | Only through A11, per course. Labs are unchanged in v1. A new goal version *offers* a recompile and never starts one, because a compile spends credit | through A11 only | 2 |
| **Tutor: help, hints, questions** | Sends `"goal": {"statement", "use"}` in the user prompt only when `consent.tutor` holds and the M3 arm of the question says so (Decision 9). The goal has no source alias, so no block can cite it; INV-TUTOR-2's grounding is unchanged | which covered part to emphasise, and the wording of one optional closing question. An application to the learner's context is a question to the learner ("how would this show up in …?"), never an assertion (Canning & Harackiewicz 2015) | 1 |
| **Diagnosis text** | When a statement's concept is goal-relevant, the display appends one fixed suffix with the learner's own `use_contexts[0].where`, verbatim: «… Это нужно для: «{use}».» It is filled at read time from the current version. The stored `diagnoses.text`, its id and its rule are unchanged, so withdrawing or deleting the goal leaves no goal text in a statement | nothing | 2 |
| **Progress** (WEB-SESSION) | "Toward your goal": focus and needed concepts by state, and the `evidence` the learner wrote (Harkin et al. 2016: visible progress against the goal) | nothing | 2 |
| **Habit** (SRV-HABIT) | `obstacle` and `if_then` prefill the implementation intention form. The goal statement takes the place of ADR-0010's identity line | nothing | with SRV-HABIT |
| **Utility reflection** (candidate A12) | Not in this ADR. It would need either a G2-approved content cell or an amendment of ADR-0044's move definition (open question 7) | — | — |

**5. A11 mission far cases: `deferred` → `proposed`.**

- **The mission is course content, not learner state.** `course.mission` = {`outcome`, `use_contexts`}, copied from the current approved goal only when `consent.compile` holds. The owner approves it, on the G1 screen for a new course or on the course page later; both are the owner's acts. It has its own version, and the drafter's input hash covers it. A11's states stay `[none]`, so ADR-0044 Decision 1's schema rule holds.
- **Single learner.** A mission exists only for a course whose only learner is its owner, which is every course in v1 (ADR-0045 Decision 3). ADR-0041 C2 stays rejected: no content varies by learner. If a later ADR lets another person study a course, that course's mission is dropped from new compiles.
- **Where it acts.** A1's far-case slot (ADR-0044 Decision 5) takes its surface from the mission, with `far_label: context`. Everything in ADR-0044 Decision 5 applies unchanged: the scoped exemption, the rubric questions, the "constructed example" label, and the rule that constructed text states no fact about the material beyond the cited principle. A use context the material does not cover becomes the case's surface, never a claim.
- **Assignment, for its estimate.** `skills_plan` marks each lesson's far-case surface `mission` or `default` by `sha256(lesson_id, mission_salt)` (salt committed before the first compile with a mission). It is per lesson, because a first compile's concepts are proposed by the drafter (ADR-0044 Decision 7), so a per-concept split cannot be planned. The drafter necessarily knows the surface it writes; A1's arm stays out of the plan as ADR-0044 requires. A1's and A11's assignments are independent, and the analysis reports main effects only (ADR-0044 Consequences).
- **Gates.** A11 is enabled only after: this ADR is accepted; A1 is enabled; the SRV-SKILLS and SRV-PIPELINE revisions that carry it are approved; and `mission-cost` passes (Decision 9).
- **Deletion.** The mission is course content and goes with the course. Deleting the goal offers to clear the mission too; the UI says which is which. Lessons compiled with a mission stay as compiled until recompiled.

**6. Privacy and retention.** The goal profile is personal data: it says what the learner wants from their work and life. It follows ADR-0041 Decision 2's learner-data rules, extended:

- **Storage and reads.** Postgres, per `owner_id`; every query filters on the learner; never shown to another user. ADR-0045 removed every sharing path.
- **Model use, only under consent**, each flag shown at Q0 and switchable on the goal page. Each flag defaults to off until the learner turns it on (open question 3):
  - `intake`: the intake answers go to the provider; without it, I1 runs;
  - `tutor`: `statement` and one `use` go with tutor questions;
  - `compile`: `outcome` and `use_contexts` go into the course mission (Decision 5).

  Goal text always travels as JSON string values under the "data, never an instruction" rule. Prompts are versioned files.
- **Traces, logs, MLflow.** Never in span attributes (ADR-0032's allow-list admits ids and counts), never in structured logs, never in an MLflow body (ADR-0035, ADR-0038). `agent_spend` rows carry ids and costs only. SRV-OBS INV-OBS-2's canary gains goal text.
- **Export.** The archive (ADR-0017, extended by ADR-0041) gains `learner/goals.jsonl` with every version. Export then import reproduces the current goal.
- **Retention and deletion.** Versions are kept while the course exists, as the log of what the learner asked for. All versions and intake turns are deleted on account deletion (SRV-AUTH FR-AUTH-43, a paired amendment as SRV-LEARNER's), when the course is deleted, or on the learner's request from the goal page. Withdrawing is not deleting; the UI says which is which.

**7. Conflicts between the goal and the material, or the rules.**

- **The material wins on content.** The goal adds no content. The tutor stays grounded in spans (INV-TUTOR-2), and the goal is never a source, never cited and never the subject of a claim. When the learner's use lies outside the material, the tutor answers from the material, or says it is insufficient, as today.
- **The learner sees coverage, not a verdict.** Q6 shows the course outline, so the learner sees what the material covers. If the learner marks no focus lesson, or marks most lessons "not needed", the goal page says so from those picks alone. No model judges whether the material serves the goal.
- **Deadline against pace.** SRV-PLAN's preview already computes the finish date. When it does not meet the date the learner gave, the page shows SRV-PLAN's result and the learner's levers: more minutes, more weeks, or lessons marked "not needed". Code changes nothing by itself.
- **The learning rules win over the goal.** The goal never changes a state rule, a counted item, a re-check's eligibility, the caps, the G1 plan or a G2-approved revision. A "skip" mark never removes a lesson by itself.

**8. The first slice.**

- **Slice 1** needs no SRV-LEARNER:
  - SRV-GOAL: the intake (I2 with I1), `learner_goals` with versions, the goal page, consent, export and deletion;
  - the pace prefill, and focus and "not needed" flags in the plan view (web only; SRV-PLAN unchanged);
  - the drift triggers of Decision 3's slice 1;
  - the tutor's `goal` key behind M3.
- **Slice 2** comes after SRV-LEARNER is built and A1 is enabled: the route order, the diagnosis suffix, "toward your goal" progress, A11 with `mission-cost`, and the later drift triggers.

**9. Measurements.** The decision rules are written now, before any data exists (ADR-0039 A6, A7). One learner gives little data; each rule says what happens below its n.

- **`intake-cost`** (paid; before SRV-GOAL is approved). Three scripted personas, whose fixed answers per slot and per probe are committed before the run, each run once through I2. It measures cost, turns, wall time, and the share of turns that fell back to I1.
  - Pass iff the mean cost per completed intake is ≤ $0.15 (*chosen*) and ≤ 20% of turns fell back (*chosen*).
  - Fail: v1 ships I1 only, at $0. Cap: $1 for the spike (*chosen*), from `budget.live_runs_usd`.
  - It measures mechanics and cost, not elicitation quality: scripted answers cannot react to probes.
- **M1 burden** (report, then one rule). Over the owner's intakes: median time and the share of slots answered or deliberately skipped (not abandoned). If the median is above 6 minutes (*chosen*), Q4 and Q7 move to just-in-time. If it is still above 6 minutes after that, `revisit_when` fires.
- **M2 elicitation quality** (report only). The owner's edit share of the drafted statement (characters changed / length) and the number of concrete `use_contexts` and of `evidence` answers with a verb. One learner cannot resolve I1 against I2 (A6 asks for units the data can resolve), so the I2-or-I1 choice is made by `intake-cost` and the owner (open question 1), not by M2.
- **M3 tutor goal framing** (within-learner, randomized).
  - **Assignment.** Each question's arm is the parity of `sha256(question_id)`: goal sent or not. Code assigns it; the learner is told an experiment runs, not each answer's arm.
  - **Outcome A.** The one-tap answer feedback (useful / not useful) that the roadmap plans for SRV-TUTOR, report-only and read by no rule.
  - **Outcome B.** NFR-TUTOR-3's 40-question bench, run once with the goal and once without, on the owner's go. The last measured bench cost $1.02 (V.tutor-grounding P5, 2026-12-02); a projection for larger prompts is about $1.9 a run (docs/progress.yaml).
  - **Rule.** B is a precondition: the framing ships only if the grounded count with the goal is not lower than without it by more than 2 of 40 (*chosen*). After ≥ 40 rated answers per arm, keep the framing iff the useful share with the goal ≥ the share without it − 0.10 (*chosen*). Otherwise drop it.
  - **Below n.** If fewer than 40 answers per arm are rated in 6 weeks (*chosen*), the framing stays only on B's pass, and the report says so.
- **`goal-route-order`** ($0 simulation, slice 2). It reuses the learner-rules harness and seeds, after ADR-0043 part 1b, at the cap and order the owner chooses from it. Focus concepts are a random 30% (*chosen*) of each simulated course.
  - It compares O1 with O2 (Decision 4) on: re-check delay for non-goal concepts; uncensored mastery decisions at course end; days from a gap flag to its probe.
  - **Rule.** Adopt O2 iff, against O1, the median re-check delay of non-goal concepts grows by ≤ 1 day, its 90th percentile by ≤ 7 days, and median uncensored decisions at course end fall by ≤ 10% (*chosen*). Otherwise O1 stays.
- **`mission-cost`** (paid; slice 2). If this ADR is accepted before `principle-pair-cost` runs, that spike's two L02 runs carry the owner's mission and also count as `mission-cost`. Otherwise it is one L02 compile of its own, capped by `budget.compile_cap_usd` ($8).
  - Pass iff ADR-0044 Decision 8's criteria hold with the mission in the drafter's input, and the owner flags at most 1 in 5 (*chosen*, as ADR-0044's `revisit_when`) mission far cases at G2 as stating an uncited fact about the material.
- **A11 keep-or-drop** (pre-registered, slice 2).
  - **Primary outcome.** Delayed first-attempt accuracy on `facet: principle` items served as `recheck`, in mission lessons against default lessons. It is the same item type in both arms and is not personalized, because personalization can make the far-case item itself easier without more learning (Walkington & Bernacki 2019). Far-case accuracy is reported as secondary.
  - **Rule.** Keep A11 iff the 95% Newcombe interval of (mission − default) has a lower bound ≥ −0.10 (*chosen*, non-inferiority) at ≥ 100 answers per arm (ADR-0043 Decision 5's half-width of 0.099 at accuracy 0.85). Drop it if the upper bound is below 0.
  - **Below n** at the end of the first course: undecided. The report says so, and A11's status stays as the owner set it.
  - Lessons are the unit of assignment, so the interval understates the uncertainty; the report states this.
- **M4 goal-relative progress** (report only). The share of goal-relevant concepts in `mastered` over time, against the rest. Goal-relevant concepts get priority, so M4 is confounded and never used to claim an effect.

## Rejected options — why (numbers)

- **I1 alone.** It is the fallback and costs $0, but it asks a clear answer the same fixed probe. The one comparison this project can run, M2 on one learner, cannot resolve I1 against I2, so cost and validity decide (`intake-cost`).
- **I3.** The model would decide what to record and when to stop. That is the judgement ADR-0041 A3 and ADR-0044 W2 rejected, and no test could pin it.
- **I4.** Closed options cannot reach the need behind a stated want. MCII delivered interactively had g = 0.465 against 0.277 for document-based delivery (Wang et al. 2021, with publication bias).
- **G2.** Slice 1 would wait for SRV-LEARNER (stage 6), although none of slice 1 reads learner events.
- **G3.** `study_plans` belongs to SRV-PLAN, which is approved and needs no goal. It has no versions, and goal text would sit beside pace inputs that code reads.
- **R2.** It needs one model call per relevance decision, unmeasured, and it is a per-learner model judgement that cannot be replayed from the log.

## Consequences

- **Easier:** every later steering use reads one current version through one function, `goal_relevant`. A withdrawn goal restores today's behaviour.
- **Harder:** a new spec and table, one more ledger task, a consent model, and an intake step before the first lesson, kept to about 3 minutes for the required slots (hypothesis, M1).
- **The tutor prompt changes** under an approved spec, with its tests (H2), and its bench runs again.
- **Learner-rules reports** gain a confound. Goal-relevant concepts are re-checked earlier, so non-goal concepts are censored more. The reports of ADR-0043 Decision 1 are split by goal relevance at serve time.
- **Forbidden, added to ADR-0041's list:**
  - a model writing an `approved` goal version;
  - a goal field read by a state rule (mastery, gap, dispute) or by `select`;
  - a goal inferred from tutor questions, answers or behaviour;
  - goal text in a span attribute, a log line, an MLflow body or a stored diagnosis;
  - goal text sent to a model without the matching consent flag;
  - a goal change that starts a compile.

## Amends

| ADR | Section | Was | Becomes | Why |
| --- | --- | --- | --- | --- |
| ADR-0005 (proposed) | Budgets and cost ledger: the tasks on the learner's credentials | Compile, tutor and freshness tasks | Plus task `intake` on the `tutor` ledger line, with a per-call cap, a per-intake cap set from `intake-cost` and the daily scope; I1 needs no call | Decision 2 |
| ADR-0009 (proposed) | Decision, stage 2 (Plan, G1); the drafter's inputs | G1: the owner approves the plan | G1 may also approve the course mission (or the course page later); the mission enters the drafter's input and input hash only when A11 is enabled | Decision 5 |
| ADR-0010 (proposed) | The four laws, Attractive: the identity line; Resolved question 1, the implementation intention | An identity line on the course page; the intention set "when a course starts" | The learner's approved goal statement takes the identity line's place; SRV-HABIT's intention form is prefilled from `obstacle` and `if_then` | Decision 4 |
| ADR-0017 (proposed) | Ownership and export (v1) | Materials, lessons, findings, notes, recall history, transcripts, plus ADR-0041's learner events and diagnoses | Plus `learner/goals.jsonl` (every version), with Decision 6's deletion rule | Decision 6 |
| ADR-0041 (accepted) | Decision 2, the event table; the deletion rule | Kinds and columns as ADR-0043 and ADR-0044 left them; deletion removes events, diagnoses and routes | `session_start` gains a server-written `goal_version` (null when none), read by reports only; deleting a learner's data also removes `learner_goals` and intake turns | Decision 1, Decision 6 |
| ADR-0041 | Decision 3, the re-check cap's order | "`gap`, then `learning`, then `mastered`, oldest due date first" | Within each tier, goal-relevant concepts first: O1 (tie-break on the same due day) until `goal-route-order` decides for O2 (second key). Tier order, cap and the 1-day rule unchanged | Decision 4 |
| ADR-0041 | Decision 6 (a), review session items | At most 10 items over the `gap` concepts, no order stated | The same key orders the items; the cap and the minutes rule unchanged | Decision 4 |
| ADR-0041 | Decision 5, wording | `text` is a template from `rules.yaml` | Unchanged as stored; the display may append one fixed suffix with the learner's own words when the concept is goal-relevant, filled at read time | Decision 4 |
| ADR-0041 | Consequences, Forbidden | ADR-0041's items, plus ADR-0043's and ADR-0044's | Plus this ADR's six items | Consequences |
| ADR-0043 (accepted) | Decision 1, the reports; Decision 2, the known confounds | Reports by streak, by re-served and first-exposure items, by `served_as` | Also split by goal relevance at serve time; a new confound: goal-first order censors non-goal concepts more | Decision 4 |
| ADR-0044 (accepted) | Decision 3, row 1; the catalogue row A11 | A11 `deferred`; needs "a per-course mission field (a proposed ADR)" | A11 `proposed`, gated as Decision 5 says; the mission field is this ADR's | Decision 5 |
| ADR-0044 | Decision 3, row 2 (`skills_plan`) | "The plan carries no arm and no salt" | Unchanged for A1's arm. The plan carries A11's per-lesson far-case surface (`mission` or `default`), computed by code from `mission_salt` | Decision 5 |

Whatever the table does not name stays in force (ADR-0039 A2). This ADR adds one pointer line to each ADR in the table (A3), and one roadmap sentence in the SRV-LEARNER row (A4). SRV-PLAN (approved) is not amended: the goal only prefills its inputs.

## Rework (A8)

Nothing changes until the owner accepts this ADR. Approved specs change only with their tests (H2).

| Order | Artifact | Change | ~Lines (estimate) | Approved ids that change with their tests (H2) |
| --- | --- | --- | --- | --- |
| 1 | SRV-GOAL (new; next task `V.goal-spec`, drafted after acceptance; deep-reviewer approval) | `learner_goals`, `intake.yaml`, the slot machine, the intake prompt and output schema, I1 templates, consent, the goal page routes, drift triggers, export and deletion hooks, `goal_relevant`; `web/src/goal/**` | 700–1,100 | none (new) |
| 2 | `spikes/intake-cost` | Personas and pre-registration committed before the run (spike skill) | 100–200 | none |
| 3 | WEB-PLAN | The intake steps around FR-IMPORT-4's form; the prefill; focus and "not needed" flags; the deadline-against-pace message | 80–160 | FR-IMPORT-4, FR-IMPORT-5 |
| 4 | SRV-AGENT | Task `intake` → line `tutor` in `TASK_LINES` | 5–20 | FR-AGENT-19 |
| 5 | SRV-TUTOR | The `goal` key in the user prompt; `answer-v4.md` with the emphasis and closing-question rule; `system_bytes_max` raised, the reserve recomputed; the M3 arm; the feedback tap if not yet built; the bench run twice | 60–150 | FR-TUTOR-6; the bounds and VEC-TUTOR-3 (cost.yaml reserve); NFR-TUTOR-3 (the bench with and without the goal) |
| 6 | SRV-OBS | INV-OBS-2's canary gains goal text in the intake, the tutor prompt and the goal routes | 10–30 | INV-OBS-2 |
| 7 | SRV-AUTH | FR-AUTH-43's account delete also removes goals and intake turns (paired, as SRV-LEARNER's) | 10–30 | FR-AUTH-43 |
| 8 | SRV-LEARNER (draft) | The goal key in the re-check and review order; `goal_version` on `session_start`; reports split by goal relevance; deletion | 40–100 | none (draft) |
| 9 | SRV-SKILLS (draft) and its catalogue fixture | A11 → `proposed`, its `needs`; the per-lesson far-case surface in `plan` | 30–80 | none (draft) |
| 10 | SRV-PIPELINE | The mission in the drafter's input and input hash, with A11 | 30–80 | FR-PIPELINE-3 |
| 11 | WEB-SESSION, SRV-HABIT, SRV-EXPORT (unwritten or stage 6–7) | Progress toward the goal and the diagnosis suffix; the intention prefill; `learner/goals.jsonl` | in those specs | none |
| 12 | `spikes/goal-route-order`, `spikes/mission-cost` | Pre-registered from Decision 9 before each runs | 100–300 | none |

## Open questions

The goals note's nine questions, consolidated, each with the recommended answer.

1. **Accept this ADR?** Recommended: accept. Slice 1 then waits only for SRV-GOAL's approval and `intake-cost`.
2. **Intake mode** (note Q1). Model-phrased probes and summary (I2), or a fixed script at $0 (I1)? Recommended: I2 with I1 as the fallback, if `intake-cost` passes; otherwise I1.
3. **Consent defaults** (note Q3). Recommended: all three flags off until you turn them on at Q0. Turning on `intake` there is one tap, and `tutor` and `compile` can be turned on at Q8 or later on the goal page. Under a default "on", the first goal text would reach the provider before the learner chose.
4. **Where the profile lives** (note Q2). Recommended: SRV-GOAL (option G1), with deletion and export hooked into SRV-AUTH and the archive.
5. **Mission content** (note Q4). Per course, only where the owner is the only learner, approved by you, with a goal change only *offering* a paid recompile? Recommended: yes. Also accept per-lesson assignment for A11's estimate (Decision 5).
6. **Re-ask cadence** (note Q5). Recommended: start with 50% of lessons, a re-plan and a passed end date, at most one re-ask a week. Add 25%, 75% and 90 days only if M1 shows the intake and re-asks are not a burden.
7. **A12 utility reflection** (note Q6). A drafted content cell, or an amendment allowing template moves? Recommended: neither now. Decide after M3. If the goal framing does not keep its place in the tutor, a reflection prompt built on the same goal is unlikely to.
8. **Bashir** (note Q7). Run the intake on the existing Bashir course as soon as slice 1 is built? Recommended: yes. It is the only course, and M1–M3 need your real goal.
9. **A cross-course "about me"** (note Q8). Recommended: not in v1. Revisit when a second course of yours exists. Until then it would be one more personal record with no reader.
10. **M3** (note Q9). Is it acceptable that, during the test, half of the tutor's answers ignore your goal? Recommended: yes, for at most 6 weeks or until 40 rated answers per arm, whichever is first. Grounding is checked first by the bench (outcome B).

## Sources

- docs/research/learner-goals-2026-12.md (2026-12-04): evidence (section 2), the interview (3), the profile (4), where it steers (5), code versus model (6), privacy (7), conflicts (8), first slice and measures (9), open questions (10), and the sources it cites. Figures marked secondary there are not re-checked here.
- docs/research/learning-requirements-2026-12.md: R19.
- ADR-0041, ADR-0043, ADR-0044, ADR-0045 (accepted 2026-12-04); ADR-0005, ADR-0009, ADR-0010, ADR-0017 (proposed); ADR-0032, ADR-0035, ADR-0038 (accepted).
- SRV-PLAN FR-PLAN-6, FR-PLAN-20, FR-PLAN-21; SRV-TUTOR FR-TUTOR-6, FR-TUTOR-7, NFR-TUTOR-3, `spec/fixtures/SRV-TUTOR/cost.yaml`; `server/src/reader/tutor/prompts/answer-v3.md` (1,975 bytes, measured with `wc -c`, 2026-12-05); SRV-AGENT FR-AGENT-19; SRV-OBS INV-OBS-2; SRV-LEARNER and SRV-SKILLS (drafts); `spec/fixtures/SRV-SKILLS/skills.yaml` row A11.
- docs/progress.yaml: the ledger row "V.tutor-grounding P5 bench 1.023805, 2026-12-02", and the bench projection of about $1.9 for 40 questions.
- Newcombe 1998, Statistics in Medicine 17(8), doi:10.1002/(SICI)1097-0258(19980430)17:8<873::AID-SIM779>3.0.CO;2-I.
