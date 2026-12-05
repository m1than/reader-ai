---
id: ADR-0046
title: The learner's goal first — a versioned goal profile per learner and course, elicited by a short structured interview whose slots code owns, read by code (never the model) to prefill the plan, order the route, add a closing question to tutor answers, supply A11 mission far cases and suffix diagnosis text (amends ADR-0005, ADR-0009, ADR-0010, ADR-0017, ADR-0041, ADR-0043, ADR-0044)
status: proposed            # proposed -> accepted | rejected; accepted -> superseded. Only the owner raises status (hook H3)
date: 2026-12-05
verified_by: "proposed: SRV-GOAL tests that only the latest `approved` version is current; that a model output can never write an `approved` version nor a code-read field; that every code-read field is an enum or an id, and that lesson ids are validated at read time (a dangling id is dropped and never read); that no goal text reaches a model without the matching consent flag; that the intake stops at its turn and time caps and falls back to the scripted probe on an invalid or late output; that a pre-course draft keyed by material expires; and that deletion removes every version, intake turn and stored closing question; an SRV-OBS canary (INV-OBS-2) with goal text in the intake, the tutor prompt and answer, a compile stage prompt and the goal routes; SRV-LEARNER property tests that the goal key changes only the order within a state tier and never a state, a count, the cap or an eligibility; spikes intake-cost, goal-route-order and mission-cost applying the rules in Decision 9; trace-check green"
revisit_when: "proposed: the tutor's goal framing is dropped (Decision 9, M3) and A11 is dropped by its rule, so no steering use keeps its place; the median intake time stays above 6 minutes after the shortened script of M1; or an ADR lets a person other than a course's owner study that course (A11 then loses its single-learner premise)"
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

- **Onboarding** asks pace inputs only: weeks or a target date, and minutes a day (SRV-PLAN, approved; WEB-PLAN FR-IMPORT-4..6). The course is created at WEB-PLAN FR-IMPORT-6 ("Create the course"). Nothing asks what the learner wants.
- **Lesson ids are not stable across re-plans.** SRV-PLAN FR-PLAN-6 gives a shifted unstarted lesson a new id and a new SRV-LESSON lesson.
- **The learner model** is decided: ADR-0041, ADR-0043 and ADR-0044 are accepted (2026-12-04). SRV-LEARNER and SRV-SKILLS are drafts. Rules decide state. Only the route adapts (ADR-0041 C1). No model decides mastery or selects a skill.
- **A11 "mission far cases"** is in the skills catalogue as `deferred`, needing "a per-course mission field (a proposed ADR)" and "single-learner courses only" (`spec/fixtures/SRV-SKILLS/skills.yaml`). ADR-0044 Decision 3 row 1 fixes its place.
- **Every course has one learner.** Under ADR-0045 (accepted 2026-12-04), a non-owner account holds no course in v1 (its Decision 3).
- **The tutor** is one tool-less call (SRV-TUTOR FR-TUTOR-7).
  - FR-TUTOR-6 fixes the user prompt's exact JSON shape. FR-TUTOR-8 fixes the answer's: `blocks` and `insufficient`, with no other keys at any level (plus `gaps` under the v2 prompt).
  - The prompt in force is `answer-v2.md` (1,868 bytes against `system_bytes_max` 2,000; `server/src/reader/tutor/answer.py`). `answer-v3` was rejected by its P5 rule on 2026-12-02.
  - The last bench of v2 (P4, 2026-12-01) cost $1.05.
- **SRV-HABIT** (unwritten) plans the implementation intention (time, place, habit stack). ADR-0010 (proposed) plans an "identity line" on the course page.

## Options

| Question | Option | Gives | Costs (numbers) |
| --- | --- | --- | --- |
| How the goal is elicited | I1. A fixed script: fixed questions and probes, a summary assembled by a template | $0. Deterministic. No learner text goes to a model | Probes cannot react to the answer, so a clear answer still gets "what would that give you?" |
| | **I2. Slots, order, caps and the stop rule owned by code; the model phrases one probe per turn and drafts the summary statement; the learner approves** | Probes follow the answer. One reflection per slot (motivational interviewing). Model-led elicitation matched or beat user-written prompts (Li et al., ICLR 2025) | One model call per turn: at most 6 probes and 1 summary under the caps of Decision 2, plus one per redone slot. Cost unmeasured (spike `intake-cost`). The learner's answers go to the provider, so consent is needed |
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
- **Before the course exists.** The intake starts during import, before FR-IMPORT-6 creates the course. Until then its draft and turns are keyed (`owner_id`, `material_id`). Creating the course attaches them to the new `course_id`. A draft that is never attached is deleted after 7 days (*chosen*).
- **States.** A version is `draft`, `approved` or `withdrawn`. Only the latest `approved` version is current. Only the learner's action approves or withdraws a version; a model output can only fill a draft's phrasing fields. With no current version, everything downstream behaves as it does today.
- **What code reads.** Only these fields. Each is an enum or an id that the learner picked; the model never pre-selects them.

| Field | Type | Read by code for |
| --- | --- | --- |
| `goal_kind` | enum `apply_at_work`, `own_project`, `exam`, `career_change`, `teach_others`, `curiosity`, `other` | reports only |
| `self_level` | enum `new`, `some`, `practiced` | only to *offer* the placement pretest once one exists (ADR-0041 Decision 7). Never a state rule |
| `focus_lessons`, `skip_lessons` | lesson ids, at most 5 focus lessons (*chosen*) | flags, route order, the diagnosis suffix, drift |
| `consent` | `{intake, tutor, compile}`, booleans | gating every model use of goal text (Decision 6) |
| `version`, `supersedes`, `state`, `source` (`intake`, `edit`, `recheck`), `created_at`, `approved_at` | server-written | currency, drift, reports |

- **Lesson ids are validated at read time.** A re-plan can replace a lesson's id (FR-PLAN-6). Every read keeps only ids that are lessons of the course at that moment. A dropped id is never read. When a re-plan drops a focus id, the next re-ask (Decision 3) offers Q6 again. A `recheck` version copies only the ids that still exist.
- **Phrasing only.** No rule reads these fields:
  - `outcome`, `why`, `evidence`, `experience`, `obstacle`, `if_then` and `statement`, each ≤ 500 characters;
  - `use_contexts`: ≤ 3 × {`where` ≤ 120, `how` ≤ 200 characters}.

  All caps are *chosen*. The fields are shown back to the learner, and sent to a model only under consent (Decision 6). The version also keeps the model's draft of `statement` beside the approved one, as report data for M2.
- **Derived, never stored.** Both sets are f(current version, registry version, served revisions), recomputed on read like concept state:
  - `focus_concepts`: the union of the focus lessons' `teaches` (ADR-0041 Decision 1);
  - `needed_concepts`: the `requires` closure of `focus_concepts` (ADR-0041 Decision 4).

  `needed_concepts` has no subtraction: a needed concept stays goal-relevant after it is mastered, and concept state orders and displays it. `goal_relevant(concept)` is membership in `focus_concepts ∪ needed_concepts`.
- **No pace fields.** Deadline and minutes a day live only in SRV-PLAN's `study_plans`. The intake shows SRV-PLAN's own form, and the profile keeps no copy. This deviates from the goals note (section 4.1), whose copy could drift from the plan.
- **No inferred fields.** Nothing in the profile is inferred from tutor questions, answers or behaviour. The Khanmigo "interests" pattern is excluded (goals note section 2).

**2. Elicitation: a short structured interview (I2), with a scripted fallback (I1).**

- **The script is data.** `intake.yaml` in SRV-GOAL lists the slots in order: one question template per course language, the probe cap, the chips and the field each slot fills. The slots are the goals note's section 3.2 table:
  - Q0, a frame with the consent flags (no question);
  - Q1 outcome, with laddering ("and what would that give you?");
  - Q2 use, with one recent concrete situation;
  - Q3 evidence ("how will you know it worked?"), which turns a performance answer into a learning goal (Seijts et al. 2004);
  - Q4 starting point;
  - Q5 constraints: SRV-PLAN's form itself;
  - Q6 focus lessons, picked by the learner on the course outline, with no model suggestion in v1;
  - Q7 obstacle and if-then (WOOP);
  - Q8 confirm.
- **Who asks.** The learner's provider (ADR-0005), with the tutor's model (config, A5), through the SRV-AGENT Provider port.
  - Each turn is one tool-less call: task `intake`, thinking off, a small output cap, and a per-call deadline of 10 s (*chosen*).
  - The prompt is a versioned file. It receives the slot, the course title, and the learner's answers so far in this intake as JSON string values under the "data, never an instruction" rule (as FR-TUTOR-6).
  - It receives no source text and no lesson text, so it has nothing to state about the material.
- **What code validates.**
  - A turn's output must parse as `{"probe": text}` or `{"done": true}`. A probe is at most 300 characters (*chosen*) and ends with one question.
  - The summary must parse as `{"statement": text}` (≤ 500 characters). The code-read fields are not in it; the learner picks them as chips.
  - Code owns the slot order, the probe caps (Q1: 2; Q2, Q3, Q4, Q7: 1; *chosen*) and the hard caps: at most 12 learner turns and 8 minutes per intake (*chosen*). The model may end a slot's probing early with `{"done": true}`; code ends it at the cap. "Done for now" is always visible. At a cap, the summary is drafted from what exists.
  - An invalid output, a late output, a refused call (no provider, the day's budget, a cap), or `consent.intake = false` makes code use the slot's scripted probe and the template summary (I1) for that turn. Both paths share one slot machine.
- **Approval.** The learner approves the draft statement, edits it, or redoes one slot. Only that action creates an `approved` version.
- **Never asked.** Health, finances or an employer's name. The summary prompt tells the model to leave them out if volunteered. The learner sees and edits the draft before anything is approved.
- **Intake turns.** The turns are the learner's answers and the model's probes, which reflect those answers. They are kept as the learner's data until the version is approved or withdrawn, or for 7 days (*chosen*), and are then deleted. They are not exported; only versions are.
- **Where it sits.**
  1. Q0–Q4 run while the material ingests (WEB-IMPORT's processing page), so they use the wait.
  2. Q5 is the pace form, prefilled where the answers gave a date.
  3. Q6 runs once the course's lessons exist, after FR-IMPORT-6.
  4. Q7 and Q8 close the intake.

  An existing course (the owner's Bashir course) offers the same intake once, from its course page.
- **Against over-asking.** Q1–Q3 and Q8 are asked; Q4, Q6 and Q7 can be skipped. Time and place wait for SRV-HABIT; the level waits for pretests.

**3. Re-asking for drift.** Code, never the model, triggers a one-interaction re-ask: «Цель всё ещё такая: «…»? [да / поправить / убрать часть]». "Yes" writes a `recheck` version with the same content (lesson ids filtered as Decision 1 says).

- **Triggers in slice 1** (data that exists today): 50% of the plan's lessons done; the learner changes the plan's weeks or minutes; the plan's end date has passed.
- **Later triggers** (*proposed*, each enabled by a policy change once M1 shows the burden is acceptable): 25% and 75% of lessons; 2 `decline` events within 7 days (ADR-0041 Decision 6, once SRV-LEARNER is built); 90 days since the last approval.
- **Rate.** At most one re-ask per 7 days (*chosen*). The re-ask offers "adjust" and "drop part", not only "recommit" (Wrosch et al. 2003).

**4. How code uses the goal to select moves.** In every row, code decides from the fields of Decision 1. The model at most phrases text inside a slot that code chose.

| Area | What code does | What the model may phrase | Slice |
| --- | --- | --- | --- |
| **Plan and pace** | Prefills SRV-PLAN's form. Flags focus and "not needed" lessons in the plan view. Offers, never performs, the deletion of a "not needed" unstarted lesson through SRV-LESSON's existing delete. Reordering stays the learner's manual order (FR-PLAN-21). SRV-PLAN and the G1 plan are unchanged | nothing | 1 |
| **Route order** | Inside each state tier of the re-check cap (ADR-0041 Decision 3), and among a review session's items (Decision 6 a), goal-relevant concepts come first. How strongly is a fork that the spike `goal-route-order` decides (Decision 9): **O1**, a tie-break among concepts due on the same calendar day; or **O2**, a second key before the due date. O1 holds until then. The tier order, the cap of 5, the 10-item cap, the 1-day rule and every state rule are unchanged | nothing | 2 |
| **Skill selection** (ADR-0044) | `select` gains no goal dimension, and ADR-0044 Decision 2's closed lists are unchanged. A goal-relevant concept's moves come earlier only through the route order | nothing | — |
| **A11 mission far cases** | Decision 5 | the far-case text inside A1's far-case slot, at compile time, G2-approved | 2 |
| **Examples and labs** | Only through A11, per course. Labs are unchanged in v1. A goal change never starts a compile; a recompile is only offered, because it spends credit | through A11 only | 2 |
| **Tutor: help, hints, questions** | Sends `"goal": {"statement", "use"}` in the user prompt only when `consent.tutor` holds and the question's M3 arm says so (Decision 9). The goal has no source alias, so no block can cite it. The answer gains an optional key `closing_question` (≤ 300 characters, *chosen*). It is not a block, so it is outside `grounded` and INV-TUTOR-2 is unchanged. The prompt rule says the goal's words appear only in `closing_question`, never in `blocks[].text`. Code cannot fully enforce that rule, so Q0 states the residual beside `consent.tutor`: an answer's text may still echo the goal, and it is stored as answers are. No `closing_question` is attached when the focused cell is a graded cell (`diagnostic`, `check`) or a `principle_pair` cell, so M3 never touches an item A1 counts. The panel shows it under the answer, marked as a question to the learner | which covered part to emphasise, and the `closing_question`. An application to the learner's context is asked as a question ("how would this show up in …?"), never asserted (Canning & Harackiewicz 2015) | 1 |
| **Diagnosis text** | When a statement's concept is goal-relevant, the display appends one fixed suffix with the learner's own `use_contexts[0].where`, verbatim: «… Это нужно для: «{use}».» It is filled at read time from the current version. The stored `diagnoses.text`, its id and its rule are unchanged, so no goal text is stored in a statement | nothing | 2 |
| **Progress** (WEB-SESSION) | "Toward your goal": focus and needed concepts by state, and the `evidence` the learner wrote (Harkin et al. 2016: visible progress against the goal) | nothing | 2 |
| **Habit** (SRV-HABIT) | `obstacle` and `if_then` prefill the implementation intention form. The goal statement takes the place of ADR-0010's identity line | nothing | with SRV-HABIT |
| **Utility reflection** (candidate A12) | Not in this ADR. It would need either a G2-approved content cell or an amendment of ADR-0044's move definition (open question 7) | — | — |

**5. A11 mission far cases: `deferred` → `proposed`.**

- **The mission is a compile input, not learner state, and not a copy.** At compile time, code reads {`outcome`, `use_contexts`} of the course's current approved goal into the drafter's input, only when all hold:
  - `consent.compile` is true;
  - A11 is enabled;
  - the course's only learner is its owner.

  Both `draft` and `revise` receive it, and every stage prompt that carries it is covered by the canary (Decision 6). The stage's input hash covers the goal content read (`outcome`, `use_contexts`), not the version number, so a `recheck` version with the same content does not defeat `input_sha256` reuse. The version read is recorded beside the hash, in the stage's provenance. With the flag off, the goal withdrawn or deleted, nothing is read, and later compiles have no mission. The owner's act of turning `consent.compile` on is the approval. A11's states stay `[none]`, so ADR-0044 Decision 1's schema rule holds.
- **Single learner.** Every v1 course has only its owner as learner (ADR-0045 Decision 3). ADR-0041 C2 stays rejected: no content varies by learner. If a later ADR lets another person study a course, code reads no mission for that course.
- **Where it acts.** A1's far-case slot (ADR-0044 Decision 5) takes its surface from the mission, with `far_label: context`. Everything in ADR-0044 Decision 5 applies unchanged: the scoped exemption, the rubric questions, the "constructed example" label, and the rule that constructed text states no fact about the material beyond the cited principle. A use context the material does not cover becomes the case's surface, never a claim.
- **What it changes, stated.** The far-case item is one of each concept's two counted check items (ADR-0044 Decision 4). A11 changes its surface in mission lessons, and a personalized item may be easier (Walkington & Bernacki 2019). So in mission lessons it can move streaks, gap flags, ADR-0043's reports and A1's primary outcome. No rule, count, cap or eligibility changes. The reports and A1's analysis are therefore split by surface (Amends, ADR-0043 and ADR-0044 rows).
- **Assignment.** `skills_plan` marks each lesson's far-case surface `mission` or `default` by `sha256(lesson_id, mission_salt)`. The salt is committed before the first compile with a mission.
  - The assignment is per lesson, because a first compile's concepts are proposed by the drafter (ADR-0044 Decision 7), so a per-concept split cannot be planned.
  - The drafter necessarily knows the surface it writes. A1's arm stays out of the plan, as ADR-0044 requires. The two assignments are independent, and the analysis reports main effects only (ADR-0044 Consequences).
  - Lessons compiled before A11 was enabled are in neither A11 arm.
- **Gates.** A11 is enabled only after: this ADR is accepted; A1 is enabled; the SRV-SKILLS and SRV-PIPELINE revisions that carry it are approved; and `mission-cost` passes (Decision 9).
- **Compiled lessons.** Lessons compiled with a mission contain constructed text shaped by the goal. They are the owner's course content and are deleted with the course. Q0 says this where `consent.compile` is offered. Deleting the goal offers a recompile of those lessons, and never starts one.

**6. Privacy and retention.** The goal profile is personal data: it says what the learner wants from their work and life. Every goal field, the mission read of Decision 5, and the tutor's `closing_question` count as goal text here. ADR-0041 Decision 2's learner-data rules apply, extended:

- **Storage and reads.** Postgres, per `owner_id`. Every query filters on the learner. Goal text is never shown to another user; ADR-0045 removed every sharing path.
- **Model use, only under consent.** Each flag is shown at Q0 and is switchable on the goal page. Each starts off until the learner turns it on (open question 3):
  - `intake`: the intake answers go to the provider; without it, I1 runs;
  - `tutor`: `statement` and one `use` go with tutor questions;
  - `compile`: `outcome` and `use_contexts` go into the drafter's input (Decision 5).

  Goal text always travels as JSON string values under the "data, never an instruction" rule. Prompts are versioned files. Job arguments carry ids only.
- **Traces, logs, MLflow.**
  - Goal text never appears in a span attribute (ADR-0032's allow-list admits ids and counts), a structured log, or an MLflow body (ADR-0035, ADR-0038).
  - `agent_spend` rows carry ids and costs only.
  - SRV-OBS INV-OBS-2's canary gains goal text in five places: the intake prompt, the tutor prompt and answer, a compile stage's prompt, and the goal routes.
- **Export.** The archive (ADR-0017, extended by ADR-0041) gains `learner/goals.jsonl` with every version. Export then import reproduces the current goal. Tutor answers, with their `closing_question`, stay in the transcripts as SRV-TUTOR exports them.
- **Retention and deletion.**
  - Versions are kept while the course exists, as the log of what the learner asked for.
  - All versions, intake turns and the `closing_question` of the course's tutor answers are deleted when the course is deleted, or on the learner's request. There are two requests: the goal page's delete removes those three for that course only; SRV-LEARNER's `DELETE /api/learner/data` removes them for every course, together with the learner events, diagnoses and routes it already removes. The `goal_relevant` booleans on `serve` rows carry no goal text; they stay with the events and go when the events go.
  - On account deletion, SRV-AUTH FR-AUTH-43 deletes them too, as a paired amendment like SRV-LEARNER's. In v1 that path covers only sign-up accounts, which hold no course, so for the owner the paths are the request and the course deletion.
  - Withdrawing is not deleting; the UI says which is which.

**7. Conflicts between the goal and the material, or the rules.**

- **The material wins on content.** The goal adds no content. The tutor stays grounded in spans (INV-TUTOR-2), and the goal is never a source, never cited and never the subject of a claim. When the learner's use lies outside the material, the tutor answers from the material, or says it is insufficient, as today.
- **The learner sees coverage, not a verdict.** Q6 shows the course outline, so the learner sees what the material covers. If the learner marks no focus lesson, or marks most lessons "not needed", the goal page says so from those picks alone. No model judges whether the material serves the goal.
- **Deadline against pace.** SRV-PLAN's preview already computes the finish date. When it does not meet the date the learner gave, the page shows SRV-PLAN's result and the learner's levers: more minutes or more weeks at Q5; once Q6 has run (after FR-IMPORT-6, when lesson ids exist), also lessons marked "not needed", offered again on the plan view. Code changes nothing by itself.
- **The learning rules win over the goal.** The goal changes no state rule, count, cap or re-check eligibility, no G1 plan and no G2-approved revision. A "not needed" mark never removes a lesson by itself. A11's effect on the far-case item's surface is stated in Decision 5.

**8. The first slice.**

- **Slice 1** needs no SRV-LEARNER:
  - SRV-GOAL: the intake (I2 with I1), `learner_goals` with versions, the goal page, consent, export and deletion;
  - the pace prefill, and focus and "not needed" flags in the plan view;
  - the drift triggers of Decision 3's slice 1;
  - the tutor's `goal` key and `closing_question` behind M3.
- **Slice 2** comes after SRV-LEARNER is built and A1 is enabled: the route order, the diagnosis suffix, "toward your goal" progress, A11 with `mission-cost`, and the later drift triggers.

**9. Measurements.** The decision rules are written now, before any data exists (ADR-0039 A6, A7). One learner gives little data. Each rule says what happens below its n, and where one learner cannot resolve a question, the measure is a report and the owner decides.

- **`intake-cost`** (paid; before SRV-GOAL is approved; follows the spike skill).
  - **Run.** Three scripted personas, whose fixed answers per slot and per probe are committed before the run, each run once through I2. It reads the Keychain token, so it is owner-run unless the owner adds a `budget.*_by_agent` line for its script (open question 11).
  - **Measured:** cost, turns, wall time per turn, and the share of turns that fell back to I1.
  - **Pass** iff the mean cost per completed intake is ≤ $0.15 and ≤ 20% of turns fell back (both *chosen*). Wall time per turn is reported; turns past the 10 s deadline count as fallbacks.
  - **Fail:** v1 ships I1 only, at $0. The spike's cap is $1 (*chosen*), from `budget.live_runs_usd`.
  - It measures mechanics and cost, not elicitation quality: scripted answers cannot react to probes.
- **M1 burden** (report, then one rule). Over the owner's intakes, n = 1 or 2: the median time, and the share of slots answered or deliberately skipped (not abandoned). If the median is above 6 minutes (*chosen*), Q4 and Q7 move to just-in-time. If it is still above 6 minutes after that, `revisit_when` fires.
- **M2 elicitation quality** (report only). The owner's edit share of the drafted statement (characters changed / length), the number of concrete `use_contexts`, and the number of `evidence` answers with a verb. One learner cannot resolve I1 against I2 (A6 asks for units the data can resolve). So the choice is made by `intake-cost` and the owner (open question 2), not by M2.
- **M3 tutor goal framing** (within-learner, randomized).
  - **Assignment.** Each question's arm is the parity of `sha256(question_id)`: goal sent or not. Code assigns it. The learner is told that an experiment runs, not each answer's arm.
  - **Exposure, pre-registered for A1's analysis** (as ADR-0044 Decision 7 does for A9). M3 exposure (goal-arm answers about a concept's cells) is reported per A1 arm. A1's delayed secondary outcome is also reported excluding concepts with any M3 goal-arm exposure before their first delayed re-check.
  - **Outcome B, a precondition** (paid, the owner's go).
    - NFR-TUTOR-3's 40-question bench runs twice on two UTC days: once with a synthetic goal committed with the pre-registration, once without. SRV-TUTOR allows one bench run per UTC day, and each run stays under the tutor's $3.00 daily cap: the last v2 bench cost $1.05, and a projection for larger prompts is about $1.9.
    - **Rule** (paired per question, as P5's rule was): lost = grounded without the goal and not with it; gained = the reverse. The framing ships iff lost − gained ≤ 2 (*chosen*).
    - With no same-configuration repeat, this guards against a large regression only. It cannot show equivalence.
  - **Outcome A, report only.** The one-tap answer feedback that the roadmap plans for SRV-TUTOR (useful / wrong / unclear). The useful share is useful over all three values. It is reported per arm with its 95% Newcombe interval after ≥ 40 rated answers per arm, or after 6 weeks (*chosen*), whichever is first.
  - **Decision.** At 40 per arm the interval's half-width is about 0.2, too wide to decide. So the owner keeps or drops the framing with A's report in hand; no automatic rule reads A.
- **`goal-route-order`** ($0 simulation, slice 2). It reuses the learner-rules harness and seeds after ADR-0043 part 1b, at the cap and order the owner chooses from it. The focus concepts are random shares of each simulated course: 10%, 30% and 60%, with `requires` closures, where the harness has them.
  - **Compared:** O1 against O2 (Decision 4).
  - **Measured:**
    - the median re-check delay of goal-relevant and of other concepts;
    - its 90th percentile;
    - the median uncensored mastery decisions at course end;
    - the days from a gap flag to its probe.
  - **Recommend O2** iff, at every focus share, both hold:
    - the benefit: the median delay of goal-relevant concepts falls by ≥ 1 day;
    - the harm: the median delay of the other concepts grows by ≤ 1 day, its 90th percentile by ≤ 7 days, and the median uncensored decisions fall by ≤ 10% (all *chosen*).

    Otherwise recommend O1. As ADR-0043 Decision 4 has it, an order change is a new `rules_version` that applies only after the owner agrees.
- **`mission-cost`** (paid; slice 2; separate from `principle-pair-cost`, so a failure stays attributable).
  - **When.** It runs only after `principle-pair-cost` has passed, as one L02 compile with the owner's mission in the drafter's input, at the configuration that spike passed. The spike forces L02's far-case surface to `mission`, whatever `sha256(lesson_id, mission_salt)` gives, and that compile is excluded from A11's estimate. The pre-registration describes the mission by its length and field counts only: the owner's goal text and the drafted mission far cases stay out of the repository, as learner data. The cap is `budget.compile_cap_usd` ($8). A run stopped for a reason outside the compile is void and is re-run once, as in ADR-0044 Decision 8.
  - **Pass iff all hold:**
    - ADR-0041's formula (measured first pass, three loops at the measured per-loop cost, one measured `prerequisites` run) is ≤ $8;
    - no notebook stage stops at `max_output_tokens`;
    - the owner flags at most 1 of the run's mission far cases at G2 as stating an uncited fact about the material (*chosen*).
  - **Budget.** `budget.live_runs_usd` has $23.34 left ($66 − $42.66). `principle-pair-cost` may take up to $16, `intake-cost` $1 and `mission-cost` $8: $25 in caps, above what is left. The two benches add about $2–3.8 if they draw on it. `mission-cost` therefore needs the owner to raise the budget (open question 11).
- **A11 keep-or-drop** (pre-registered, slice 2).
  - **Primary outcome.** First-attempt accuracy on `facet: principle` items answered with `served_as = recheck`, in mission lessons against default lessons. It is the same item type in both arms and is not personalized; far-case accuracy is secondary. The interval is a 95% cluster bootstrap over lessons, because lessons are the unit of assignment.
  - **Rule.** At ≥ 100 answers per arm:
    - **keep** if the lower bound of (mission − default) is ≥ −0.10 (*chosen*, non-inferiority);
    - **drop** if the upper bound is < 0;
    - **extend** otherwise: A11 stays as it is, and the rule is applied once more at the next 100 answers per arm. That second look is the last one that decides (*chosen*); every later look is descriptive, and the owner decides with it.
  - **Below n.** Before A11 is enabled, the learner-rules harness computes the expected number of such answers per arm in the first course, under the 4-concept cap and A11's start. Part 1's 4.81 re-checks a day over 79 days give about 380 re-checks in all, about 95 principle items per arm at best. If the expectation is below 100, the rule is report-only for that course: the report gives the interval, and the owner decides.
- **M4 goal-relative progress** (report only). The share of goal-relevant concepts in `mastered` over time, against the rest. Goal-relevant concepts get priority, so M4 is confounded and is never used to claim an effect.

## Rejected options — why (numbers)

- **I1 alone.** It is the fallback and costs $0, but it asks a clear answer the same fixed probe. The one comparison this project can run, M2 on one learner, cannot resolve I1 against I2, so cost and validity decide (`intake-cost`).
- **I3.** The model would decide what to record and when to stop. That is the judgement ADR-0041 A3 and ADR-0044 W2 rejected, and no test could pin it.
- **I4.** Closed options cannot reach the need behind a stated want. MCII delivered interactively had g = 0.465 against 0.277 for document-based delivery (Wang et al. 2021, with publication bias).
- **G2.** Slice 1 would wait for SRV-LEARNER (stage 6), although none of slice 1 reads learner events.
- **G3.** `study_plans` belongs to SRV-PLAN, which is approved and needs no goal. It has no versions, and goal text would sit beside pace inputs that code reads.
- **R2.** It needs one model call per relevance decision, unmeasured, and it is a per-learner model judgement that cannot be replayed from the log.

## Consequences

- **Easier:** every later steering use reads one current version through one function, `goal_relevant`. A withdrawn goal restores today's behaviour.
- **Harder:**
  - a new spec and table, one more ledger task and a consent model;
  - an intake step before the first lesson, with about 3 minutes for the required slots (hypothesis, M1);
  - a new answer key in an approved spec (SRV-TUTOR), changed with its tests (H2), and two bench runs.
- **Learner-rules reports gain two confounds.** First, goal-relevant concepts are re-checked earlier, so other concepts are censored more. Second, mission far-case items may be easier. The reports of ADR-0043 Decision 1 are split by goal relevance at serve time and by far-case surface.
- **Forbidden, added to ADR-0041's list:**
  - a model writing an `approved` goal version or a code-read goal field;
  - a goal field read by a state rule (mastery, gap, dispute) or by `select`;
  - a goal inferred from tutor questions, answers or behaviour;
  - goal text in a span attribute, a log line, an MLflow body, job arguments or a stored diagnosis;
  - goal text sent to a model without the matching consent flag;
  - a goal change that starts a compile.

## Amends

| ADR | Section | Was | Becomes | Why |
| --- | --- | --- | --- | --- |
| ADR-0005 (proposed) | Budgets and cost ledger: the tasks on the learner's credentials | Compile, tutor and freshness tasks | Plus task `intake` on the `tutor` ledger line, with a per-call cap, a per-intake cap set from `intake-cost`, and the daily scope. I1 needs no call | Decision 2 |
| ADR-0009 (proposed) | Decision, the drafter's inputs | The material, the plan and the stage's prompt | Plus, once A11 is enabled, the course's current approved goal (`outcome`, `use_contexts`) under `consent.compile`, for `draft` and `revise`; its content in the input hash and its version in the provenance; the owner's consent is its approval | Decision 5 |
| ADR-0010 (proposed) | The four laws, Attractive: the identity line; Resolved question 1, the implementation intention | An identity line on the course page; the intention set "when a course starts" | The learner's approved goal statement takes the identity line's place. SRV-HABIT's intention form is prefilled from `obstacle` and `if_then` | Decision 4 |
| ADR-0017 (proposed) | Ownership and export (v1) | Materials, lessons, findings, notes, recall history, transcripts, plus ADR-0041's learner events and diagnoses | Plus `learner/goals.jsonl` (every version), with Decision 6's deletion rule | Decision 6 |
| ADR-0041 (accepted) | Decision 2, the event table; the deletion rule | Kinds and columns as ADR-0043 and ADR-0044 left them; deletion removes events, diagnoses and routes | `session_start` gains a server-written `goal_version` (null when none), and `serve` rows a server-written boolean `goal_relevant` (computed at serve time), both read by reports only, so the split survives a re-plan's id replacement and the goal's deletion. SRV-LEARNER's `DELETE /api/learner/data` (all the learner's learner data) also removes goal versions, intake turns and stored closing questions; the goal page's own delete request removes only those three for one course | Decisions 1, 6 |
| ADR-0041 | Decision 3, the re-check cap's order | "`gap`, then `learning`, then `mastered`, oldest due date first" | Within each tier, goal-relevant concepts first: O1 (a tie-break on the same due day) until `goal-route-order` and the owner choose O2 (a second key). Tier order, cap and the 1-day rule unchanged | Decision 4 |
| ADR-0041 | Decision 6 (a), review session items | At most 10 items over the `gap` concepts; no order stated | The same key orders the items; the cap and the minutes rule unchanged | Decision 4 |
| ADR-0041 | Decision 5, wording | `text` is a template from `rules.yaml` | Unchanged as stored. The display may append one fixed suffix with the learner's own words when the concept is goal-relevant, filled at read time | Decision 4 |
| ADR-0041 | Consequences, Forbidden | ADR-0041's items, plus ADR-0043's and ADR-0044's | Plus this ADR's six items | Consequences |
| ADR-0043 (accepted) | Decision 1, the reports; Decision 2, the known confounds | Reports by streak, by re-served and first-exposure items, and by `served_as` | Also split by goal relevance at serve time (the `serve` row's server-written `goal_relevant`) and by far-case surface. Two new confounds: goal-first order censors other concepts more, and mission far cases may be easier | Decisions 4, 5 |
| ADR-0044 (accepted) | Decision 3, row 1; the catalogue row A11 | Row 1 places A11 at the course plan, G1 (SRV-PLAN), as course-level content approved at G1. The catalogue row (`spec/fixtures/SRV-SKILLS/skills.yaml`, A11) has `layer: plan`, `moments: [plan]`, slots `[course.mission, check.item.facet.far_case]`, move "a per-course mission approved at G1", `status: deferred`, and needs "a per-course mission field (a proposed ADR)" | A11 `proposed`, gated as Decision 5 says. It acts at `compile` (`layer: compile`, `moments: [compile]`), through `skills_plan` and A1's far-case slot; its slots are the goal read and `check.item.facet.far_case`; no `course.mission` field exists; the approval is the owner's `consent.compile`, not G1 | Decision 5 |
| ADR-0044 | Decision 3, row 2 (`skills_plan`) | "The plan carries no arm and no salt" | Unchanged for A1's arm. The plan carries A11's per-lesson far-case surface (`mission` or `default`), computed by code from `mission_salt` | Decision 5 |
| ADR-0044 | Decision 7, A1's analysis | Intent-to-treat by stamped arm | Also stratified by A11's lesson surface. Lessons compiled before A11 was enabled form their own stratum | Decision 5 |

Whatever the table does not name stays in force (ADR-0039 A2). ADR-0044 Decision 8's spike `principle-pair-cost` is not changed: `mission-cost` runs separately, after it. This ADR adds one pointer line to each ADR in the table (A3). SRV-PLAN (approved) is not amended: the goal only prefills its inputs.

**Records (A4).** This change adds one roadmap sentence, under the stage-6 table, naming every affected spec. That is the scope the coordinator gave this task. The per-row sentences and the `docs/progress.yaml` tasks below (`V.goal-spec`, an owner task to accept this ADR, and the three spikes) are added by the coordinator in the same merge (A4: same PR or same merge into the integration branch).

## Rework (A8)

Nothing changes until the owner accepts this ADR. Approved specs change only with their tests (H2).

| Order | Artifact | Change | ~Lines (estimate) | Approved ids that change with their tests (H2) |
| --- | --- | --- | --- | --- |
| 1 | SRV-GOAL (new; next task `V.goal-spec`, drafted after acceptance; deep-reviewer approval) | `learner_goals` with pre-course keys and expiry, `intake.yaml`, the slot machine, the intake prompt and output schemas, I1 templates, consent, read-time id validation, the goal page routes, drift triggers, export and deletion hooks, `goal_relevant`; `web/src/goal/**` | 700–1,100 | none (new) |
| 2 | `spikes/intake-cost` | Personas and pre-registration committed before the run (spike skill) | 100–200 | none |
| 3 | WEB-IMPORT, WEB-PLAN, WEB-MANAGE | Q0–Q4 on the processing page; the prefilled pace form; Q6 after "Create the course"; focus and "not needed" flags; the deadline-against-pace message; the course page's intake offer and goal link | 120–250 | FR-IMPORT-3 (WEB-IMPORT); FR-IMPORT-4, FR-IMPORT-5, FR-IMPORT-6 (WEB-PLAN); the WEB-MANAGE course-page ids, named in its revision |
| 4 | SRV-AGENT, SRV-CONFIG | Task `intake` → line `tutor` in `TASK_LINES`; SRV-GOAL as a caller of the Provider port, with a `StageCall` that has no lesson; the task's model in `reader.yaml` | 15–40 | FR-AGENT-6, FR-AGENT-19; the SRV-CONFIG task list |
| 5 | SRV-TUTOR | The `goal` key in the user prompt (sized inside `question_cell_bytes_max`, cut before the question); `answer-v4.md`, derived from `answer-v2.md` (the prompt in force), with the emphasis and closing-question rule; `system_bytes_max` raised and the reserve recomputed; the `closing_question` answer key, its storage, panel display and deletion; the M3 arm; the bench with and without the goal | 100–220 | FR-TUTOR-6, FR-TUTOR-8, FR-TUTOR-9, FR-TUTOR-11; VEC-TUTOR-1; the bounds and VEC-TUTOR-3 (cost.yaml reserve); NFR-TUTOR-3 |
| 6 | SRV-OBS | INV-OBS-2's canary gains goal text in the intake, the tutor prompt and answer, a compile stage prompt and the goal routes | 10–30 | INV-OBS-2 |
| 7 | SRV-AUTH | FR-AUTH-43's account delete also removes goals, intake turns and stored closing questions (paired, as SRV-LEARNER's) | 10–30 | FR-AUTH-43 |
| 8 | SRV-LEARNER (draft) | The goal key in the re-check and review order; `goal_version` on `session_start`; reports split by goal relevance and far-case surface; deletion | 40–100 | none (draft) |
| 9 | SRV-SKILLS (draft) and its catalogue fixture | A11 → `proposed` with its `needs`, `layer: compile`, `moments: [compile]`, slots without `course.mission`, the move text without "approved at G1"; the per-lesson far-case surface in `plan`; A1's report stratified by surface | 30–80 | none (draft) |
| 10 | SRV-PIPELINE (complex area; deep-reviewer approval) | The goal read into the `draft` and `revise` inputs under Decision 5's conditions; its content in the input hash, its version in the provenance | 30–80 | FR-PIPELINE-3 |
| 11 | WEB-SESSION, SRV-HABIT, SRV-EXPORT (unwritten or stage 6–7) | Progress toward the goal and the diagnosis suffix; the intention prefill; `learner/goals.jsonl` | in those specs | none |
| 12 | `spikes/goal-route-order`, `spikes/mission-cost` | Pre-registered from Decision 9 before each runs | 100–300 | none |

## Open questions

The goals note's nine questions, consolidated, plus the two this ADR raises. Each has a recommended answer.

1. **Accept this ADR?** Recommended: accept. Slice 1 then waits only for SRV-GOAL's approval and `intake-cost`.
2. **Intake mode** (note Q1). Model-phrased probes and summary (I2), or a fixed script at $0 (I1)? Recommended: I2 with I1 as the fallback, if `intake-cost` passes; otherwise I1.
3. **Consent defaults** (note Q3). Recommended: all three flags start off until you turn them on.
   - `intake` is one tap at Q0.
   - `tutor` and `compile` can be turned on at Q8 or later, on the goal page.
   - With "on" by default, the first goal text would reach the provider before the learner chose.
4. **Where the profile lives** (note Q2). Recommended: SRV-GOAL (option G1), with deletion and export hooked into SRV-AUTH and the archive.
5. **Mission content** (note Q4). The mission is read from your current goal at compile time, only for courses where you are the only learner, and only with your `compile` consent. A goal change only *offers* a paid recompile. Recommended: yes, with per-lesson assignment for A11's estimate (Decision 5).
6. **Re-ask cadence** (note Q5). Recommended: start with 50% of lessons, a re-plan and a passed end date, at most one re-ask a week. Add 25%, 75% and 90 days only if M1 shows the intake and re-asks are not a burden.
7. **A12 utility reflection** (note Q6). A drafted content cell, or an amendment allowing template moves? Recommended: neither now; decide after M3. If the goal-framed closing question does not keep its place in the tutor, a reflection prompt built on the same goal is unlikely to.
8. **Bashir** (note Q7). Run the intake on the existing Bashir course as soon as slice 1 is built? Recommended: yes. It is the only course, and M1–M3 need your real goal.
9. **A cross-course "about me"** (note Q8). Recommended: not in v1. Revisit when you have a second course; until then it would be one more personal record with no reader.
10. **M3** (note Q9). Is it acceptable that, during the test, half of the tutor's answers ignore your goal? Recommended: yes, for at most 6 weeks or until 40 rated answers per arm, whichever is first. The paired bench guards grounding first (outcome B).
11. **Money and who runs the paid spikes.** Two decisions:
    - `intake-cost` ($1 cap) reads the Keychain token. Allow the agent to run its script, as for `spikes/lesson-dataset/label.sh`, or run it yourself?
    - `mission-cost` ($8 cap) does not fit the $23.34 left in `budget.live_runs_usd` beside `principle-pair-cost` ($16) and `intake-cost`.

    Recommended: allow the agent `intake-cost` with a $1 lifetime cap. Decide the raise for `mission-cost` when `principle-pair-cost` has passed, since A11 waits for it anyway. The two benches of M3 run on your go, as before.

## Sources

- docs/research/learner-goals-2026-12.md (2026-12-04): evidence (section 2), the interview (3), the profile (4), where it steers (5), code versus model (6), privacy (7), conflicts (8), first slice and measures (9), open questions (10), and the sources it cites. Figures marked secondary there are not re-checked here.
- docs/research/learning-requirements-2026-12.md: R19.
- ADR-0041, ADR-0043, ADR-0044, ADR-0045 (accepted 2026-12-04); ADR-0005, ADR-0009, ADR-0010, ADR-0017 (proposed); ADR-0032, ADR-0035, ADR-0038 (accepted).
- SRV-PLAN FR-PLAN-6, FR-PLAN-20, FR-PLAN-21; WEB-PLAN FR-IMPORT-4..6; WEB-IMPORT FR-IMPORT-3.
- SRV-TUTOR FR-TUTOR-6..9, FR-TUTOR-11, NFR-TUTOR-3, `spec/fixtures/SRV-TUTOR/cost.yaml`.
- `server/src/reader/tutor/answer.py` (the prompt in force: `answer-v2.md`, 1,868 bytes, measured with `wc -c`, 2026-12-05).
- SRV-AGENT FR-AGENT-6, FR-AGENT-19; SRV-OBS INV-OBS-2; SRV-AUTH FR-AUTH-43.
- SRV-LEARNER and SRV-SKILLS (drafts); `spec/fixtures/SRV-SKILLS/skills.yaml` row A11.
- docs/progress.yaml:
  - the ledger rows "V.tutor-grounding P4 bench 1.050638, 2026-12-01" and "P5 bench 1.023805, 2026-12-02";
  - `p5_result` (v3 rejected);
  - the bench projection of about $1.9 for 40 questions;
  - `budget.live_runs_usd` 66 and `spent_usd` 42.66.
- spikes/learner-rules/RESULT.md (part 1, simulated): 4.81 re-checks per study day.
- Newcombe 1998, Statistics in Medicine 17(8), doi:10.1002/(SICI)1097-0258(19980430)17:8<873::AID-SIM779>3.0.CO;2-I.
