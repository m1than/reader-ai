# Learning requirements from the mentor review (2026-12-02): fit, evidence, next steps

Input: the owner's summary of a mentor conversation on 2026-12-02, requirements R1–R18, two items marked as
the mentor's opinion and four open questions. This note checks each requirement against the repository
(V/wave3 at f76a9665), checks the cited science, and proposes what to change. It decides nothing: ADRs and
priorities are the owner's.

Sources: a codebase sweep of docs/adr, spec/modules, server/src and web/src; two web research passes
(learning science; microVM isolation on macOS). Some figures marked "not re-fetched" are well-known values the
research pass did not open again; re-check them before they enter a spec.

## 1. Where each requirement stands

| Req | Status | Evidence | Gap |
|---|---|---|---|
| R1 hub | absent | Courses come from import + plan confirmation (SRV-PLAN, `web/src/import`); ADR-0004's "template" is a list of cell kinds | No templates, skills library, journal or learner profile as a product surface |
| R2 one project = one course; no lesson outside a course | have | `lessons.course_id NOT NULL` (`server/src/reader/lessons/migrations/0001_lessons.py:37`) | none |
| R3 workflow on skills; roles only to isolate context | partial | Pipeline stages are data (`server/src/reader/pipeline/stages.yaml`); the reviewer gets the notebook and the source, not the author's reasoning (`prompts/adversarial_review.v1.md`) | The learner's lesson has no declared workflow (start, practice, check, review) |
| R4 the system drives the lesson | partial | The pipeline is not learner-editable; the owner can reorder, skip and delete lessons (SRV-LESSON FR-LESSON-27) | No rule that a running session is pinned and edits land as a new revision after it |
| R5 learner telemetry per action | absent | Only `lesson_progress.done_at` and `tutor_questions` times; OTel covers agents, HTTP and jobs (SRV-OBS) | No attempts, correctness, hints or per-action start/end |
| R6 per-topic history | planned | ADR-0039 layer L5 "state per concept: known, new, gap; recall state; calibration" | No table; cells carry no concept ids |
| R7 assessment after each lesson | absent | The only question cell, `diagnostic`, runs at entry and has no answer key (`spec/fixtures/SRV-LESSON/cell.schema.json:35-48`) | No graded check cell |
| R8 diagnosis by a separate contour, data-grounded | absent | Not specified anywhere | — |
| R9 diagnosis changes the next lessons | absent; pulls against ADR-0009 | G1 fixes the plan (`course_plans.g1_at`); SRV-PLAN re-plans only for pace inputs (weeks, minutes, rate, today) | Needs an amending ADR |
| R10 fundamentals first | absent | The planner packs the book outline in order (SRV-PLAN "Packing"); ADR-0039 L3 concepts are a tree without prerequisite edges | No prerequisite graph |
| R11 retrieval before and after | partial | Before: `diagnostic` (ungraded). After: `recall` cards, show-answer only, nothing recorded | Answers not recorded; pretests not tied to the concepts taught |
| R12 spaced repetition from results | planned | SRV-RECALL with py-fsrs, stage 6 (roadmap); FSRS state per learner outside the notebook (ADR-0004) | Not built |
| R13 understanding, then consolidation | have (by format) | ADR-0004 cell order: explanation, lab, recall | none |
| R14 explicit prerequisite / tacit-knowledge step | absent | Not among the stages (draft, rules, lab_verification, fact_check, adversarial_review, revise, findings) | New compile stage |
| R15 explicit bounds per step | partial | Per-stage prompts, output caps, rule checks | No per-lesson learning objective in the cell schema |
| R16 generate and verify per unit | have | Per-lesson staged runs, ≤ 3 loops; one fact-check verdict per claim (SRV-PIPELINE) | none |
| R17 source consistency; author errors logged | have (single source) | Verdicts supported / unsupported / contradicted; `erratum` and `open` cells (SRV-PIPELINE; `pipeline/findings.py`) | Cross-source contradiction checks are ADR-0039 work, not built |
| R18 microVM-class sandbox, no `--privileged` | partial; pulls against ADR-0014 | Hardened runc container: non-root, read-only, `cap_drop: [ALL]`, `no-new-privileges`, default seccomp, no `privileged` (`deploy/compose.yaml:17-31`). gVisor is only a Linux switch; Firecracker rejected (ADR-0014) | It shares one Linux kernel with Postgres and the api inside Docker Desktop's VM |
| R19 the learner's goal first (owner, 2026-12-04) | absent | Onboarding asks pace inputs only (weeks, minutes per day; SRV-PLAN, `web/src/import`); ADR-0044 catalogue A11 "mission" (far cases from the learner's goals) is deferred; SRV-HABIT plans an implementation intention, not a goal | No first step that draws out, as fully as possible, what benefit the learner wants and needs from the material (outcome, why, where they will use it, current level, constraints), records it, and steers help, hints and questions toward it throughout the system |

In short: the authoring half (R2, R15–R17) is largely in place; the learner model (R5–R12, R14) is not built;
R9 and R18 need amending ADRs; R1 and R3 are a product surface on top of the rest.

## 2. The evidence behind the note

| Claim | Verdict | Numbers and source | What it means for the product |
|---|---|---|---|
| R11 retrieval practice | supported | Rowland 2014 g = 0.50 (doi:10.1037/a0037559); Adesope et al. 2017 g = 0.61 (doi:10.3102/0034654316689306); transfer smaller, d ≈ 0.40 (Pan & Rickard 2018, doi:10.1037/bul0000151) | Keep; record every answer (R5) |
| Pretests before explanation | partly | Pretested items g = 0.54, untested items g = 0.04 (St. Hilaire, Chan & Ahn 2024, doi:10.3758/s13423-023-02353-8); wrong guesses help if the answer follows (Kornell et al. 2009; Richland et al. 2009) | Pretest exactly the concepts the lesson teaches, show the answer afterwards; a pretest does not prime the whole topic |
| R12 spacing; FSRS | supported | Cepeda et al. 2006 (doi:10.1037/0033-2909.132.3.354); srs-benchmark: FSRS-6 beats SM-2 on log loss in 99.6% of ~10k collections (not peer-reviewed; predicts recall, not learning) | ADR-0010's FSRS choice stands |
| Mentor: "don't train memory, it takes resources from thinking" | not supported | WM–g ρ = .48 (Ackerman et al. 2005, doi:10.1037/0033-2909.131.1.30); latent r ≈ .72 (Kane et al. 2005). WM *training* does not transfer to Gf (Melby-Lervåg et al. 2016, doi:10.1177/1745691616635612) | Agrees with the note's own verdict. Recall of domain knowledge is not WM training; nothing changes |
| Mentor: prerequisites known to "one in 100 million" | not supported | Lauersen et al. 2014: strength training RR 0.315, stretching RR 0.963 n.s. (doi:10.1136/bjsports-2013-092538); 2018 update RR 0.338 (wide CI, 4 trials) | Many prerequisites are in the literature, so R14 can draw on published reviews, not only practitioners |
| R10 fundamentals first, for professionals | partly | Expertise reversal (Kalyuga 2007, doi:10.1007/s10648-007-9054-3): support that helps novices hurts experts | For professionals, *place* first: test the fundamentals and skip the ones they know, rather than one fixed sequence for all |
| R7–R9 diagnosis and adaptation | supported | Mastery learning ES ≈ 0.52 (Kulik et al. 1990); ITS: step-based d = 0.76 (VanLehn 2011), median 0.66 SD (Kulik & Fletcher 2016), g = 0.41 (Ma et al. 2014) | The mechanism has evidence; Bloom's 2 sigma has not replicated at that size, so no target is set from it |
| R8 "a diagnosis is not a scolding" | partly | Over a third of feedback interventions lowered performance; person-directed feedback worst (Kluger & DeNisi 1996, doi:10.1037/0033-2909.119.2.254); task and process feedback works best (Hattie & Timperley 2007) | Each diagnosis statement names the task and the observations, never the person |
| ADR-0010's 85% rule | weaker than stated | Wilson et al. 2019 (doi:10.1038/s41467-019-12552-4) derive ≈ 85% for gradient-descent learners on binary tasks; no human experiment | ADR-0010 should call 80–90% a heuristic to calibrate, not a derived optimum |

Not re-fetched in this pass: Rowland and Adesope's exact values, Kane 2005, Melby-Lervåg 2013/2016, VanLehn
2011, Kulik 1990, Hattie 2007, Kluger & DeNisi 1996.

## 3. Proposed design

### 3.1 Learner model (R5–R12, R14): one ADR, built in stage 6

1. **Graded cells (R7, R11).** `diagnostic` gets an answer key and becomes a pretest on the lesson's own
   concepts; a new `check` kind closes the lesson; `recall` records the FSRS grade (again, hard, good, easy).
   Every question cell names the concept ids it tests.
2. **Learner events (R5).** One append-only table, written through the outbox (ADR-0006): learner, course,
   lesson revision, cell, concept ids, kind, started_at, ended_at, outcome (correct, wrong, skipped), attempt,
   hint used. This is learner data, separate from OTel traces, and owned by the learner (ADR-0017).
3. **Concept state (R6).** ADR-0039's L5 per concept: known / new / gap, recall state, calibration, derived
   from the events by code, not by a model.
4. **Prerequisite graph (R10, R14).** ADR-0039's L3 concepts gain `requires` edges. A new compile stage,
   `prerequisites`, proposes for each lesson what it rests on, with sources (published reviews or practitioner
   material) and the usual fact-check; the owner reviews it at G2.
5. **Diagnosis (R8).** A worker job after each lesson, a separate agent run with no tutor transcript: its
   input is the events, the concept state and the graph; rules decide (mastery, gap), the model only phrases.
   Every statement cites the event ids it rests on, the same rule as fact-check's citations, and addresses
   the task, not the person.
6. **Route adaptation (R9).** The diagnosis changes the route, not the content: insert a review session, open
   optional depth cells, reorder lessons only where the graph allows, schedule recall. Published lesson
   revisions stay as G2 approved them. This needs an ADR amending ADR-0009 (G1 fixes the plan) and SRV-PLAN
   (re-plan for pace only).
7. **Placement for professionals (R10 with expertise reversal).** A course starts with a pretest over the base
   concepts; known ones are marked known and their lessons shortened to recall.

### 3.2 Workflow and the hub (R1, R3, R4)

- Lesson workflow as data, like `stages.yaml`: steps start (pretest), explain, practice (lab), check,
  review (diagnosis). These are the "skills" of R3 inside the app; the v2 epic "Bring your own agent"
  already plans to expose them as Claude Code skills.
- A learning session pins its lesson revision; owner edits create a new revision that applies from the next
  session (R4).
- The hub is the home screen over things that will exist: course templates (cell kinds plus workflow plus
  stages), the learner profile (concept state across courses), the journal (events and diagnoses). It is a
  later UI task, not a new backend.

### 3.3 Sandbox (R18): one ADR amending ADR-0014

ADR-0014 rejected Firecracker because it ran on one of three operating systems. v1 runs only on the owner's
Mac (ADR-0012), an Apple M5 Max on macOS 27.2, and two options now give each kernel its own VM:

| Option | Isolation | Cost | Status |
|---|---|---|---|
| Apple `container` (1.0 June 2026, now 1.7.1) | one lightweight VM per container | A second container tool in `reader up`; kernels reached through a loopback port with a token; young project; guest memory not returned until restart | Requires macOS 26+ and Apple Silicon: met |
| Lima VM (vz) dedicated to kernels | its own Linux kernel; nested KVM on M3+ and macOS 15+ allows Kata or gVisor-KVM inside | Heavier VM, same cross-VM link, more setup | Mature |
| gVisor in Docker Desktop | user-space kernel, still in the shared VM | Unsupported by Docker Desktop; config can reset on restart | Fragile; arguably not "microVM class" |

Not viable: Kata or Firecracker in Docker Desktop (no `/dev/kvm`), Docker Sandboxes (one agent session, not
a service), OrbStack (no nested KVM). On a Linux VPS later: gVisor (systrap) works anywhere, Kata where KVM
exists.

First step: a zero-credit spike that measures Kernel Gateway start, `import pandas` and a cell round-trip
under Apple `container` and under Lima, against today's runc baseline. Installing either tool on the Mac is
the owner's call.

## 4. Open questions from the note, with a recommendation each

| Question | Recommendation |
|---|---|
| Diagnosis thresholds | Start with published conventions and measure: mastery at BKT P(learned) ≥ 0.95 or 3 correct in a row; a gap at 2 consecutive errors on a concept or no mastery after about 10 attempts ("wheel-spinning", Beck & Gong 2013). Time is a secondary signal until per-cell time distributions are measured in stage 6 |
| Who diagnoses | A worker job inside the app, as a separate agent run with its own context. That satisfies R8's separation without a second project |
| How the learner disputes a diagnosis | Per statement: "не согласен" plus an optional reason, recorded as an event; the system answers with a targeted check question on that concept, so data settles it |
| Profile format and transfer | Concept state keyed by concept id (ADR-0039 L3/L5), owned by the learner, exported with SRV-EXPORT; transfer between courses through shared concept ids |

## 5. Suggested order

1. ADR (proposed): learner model — graded cells, learner events, concept state, diagnosis, route adaptation;
   amends ADR-0009 and ADR-0010 (the 85% wording). It feeds stage 6, which already holds SRV-RECALL and
   SRV-HABIT.
2. ADR (proposed): kernel isolation by microVM on the Mac, amending ADR-0014; the zero-credit spike first.
3. The `prerequisites` compile stage (R14) after the learner model, since it needs concept ids.
4. The hub UI last, over the data the first three produce.
