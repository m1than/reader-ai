---
id: ADR-0041
title: Learning slices — depth on three axes, every task as a maze of waypoints, analysis lenses as data, waypoints that end in a retrieval act, learner-only signals, and source intake (amends ADR-0039, ADR-0017)
status: proposed            # the owner decides (H3)
date: 2026-12-01
verified_by: "proposed: spike source-intake applying the rule in C7; the C4 recall measurement applying its rule; SRV-MAZE tests (deterministic road for fixed inputs, work bound, the appendix never writes to a pack or the registry); SRV-RECALL test that a waypoint completes only on a retrieval act; learner-store schema and INV tests; trace-check green"
revisit_when: "proposed: the C4 measurement shows the reading arm significantly better (exact McNemar p < 0.05); one licence error is found in automatic intake; median road length exceeds 40 waypoints on the owner's tasks (initial value); the owner spends more than 10 minutes a day on intake approvals for two weeks, measured by the approval queue's own timestamps (initial value)"
supersedes: []
amends: [ADR-0039, ADR-0017]
---

## Context

ADR-0039 (accepted) builds the knowledge layers L0–L5 and the `find` cascade. Its L5 row names learner state (known, new, gap; recall state; calibration) without saying how that state is produced. Its B3 leaves the facet `knowledge_type` (fact, mechanism, procedure) proposed "if the owner adopts the explain-back proposal". SRV-RECALL (stage 6, roadmap) plans FSRS cards from `recall` cells with target retention 0.90. Nothing yet says how a study task is organised, how deep a topic goes, or how sources come in beyond uploads and URL fetch.

Owner decisions, 2026-12-01 (the agent's English rendering of the owner's Russian):

1. The ways to work with material are slices:
   - the author's thoughts next to the knowledge the book gives;
   - pulling out a book's own sources;
   - source sites, scraped with full or partial automation;
   - other books;
   - a depth cut that depends on the owner's decision;
   - a project as a maze, with the learner as the rat in it;
   - study by walking the user's path;
   - templates for how to analyse a given kind of material.

   Knowledge is to be collected so that it is remembered and useful to any system: a full core with the current task as its appendix.
2. Depth is cut more finely than one scale, along three axes at once: skill, detail and source.
3. Every end task is designed as a maze. The roads through it are defined beforehand or while walking it, as projections along axes in a multi-dimensional space. The axes are: the steps of the user's path, the depth level, the analysis lens, and source and time.
4. Behaviour is tracked only for the learner. Modelling an author's behaviour from his data on the internet is a deeper task and is not part of this ADR.
5. Scraping runs in both modes, the agent proposing with the owner approving and automatic intake, and both are tested. Automatic intake is allowed only with 0 licence errors.
6. This is a new ADR.
7. A step of a maze is not closed by an external signal such as a passing test. Feedback is collected and the learner's notes are what the system goes by. Each note is checked against the step's claims, its gaps insert the missing waypoints into the road, and the learner closes the step.
8. The author's thinking gets its own ADR later.

Owner decisions on the first review, 2026-12-01:

9. SRV-MAZE moves to stage 7, after SRV-KB, because it needs the concept registry (L3) and findings with cited claims (L4).
10. The recall measurement of C4 is a full one, on 100 pairs of concepts.
11. Automatic intake keeps a licence classifier under a stricter rule (C7).
12. The `stance` facet has one consumer, the tutor's label.

**Evidence behind C4.** Roediger and Karpicke (2006, Experiment 2) measured free recall of prose passages, between groups. Students who studied a passage four times (SSSS) recalled 83% of its idea units five minutes later. Students who studied it once and took three recall tests (STTT) recalled 71%. One week later STTT recalled 61% and SSSS 40%. In Experiment 1, one restudy against one test gave 81% against 75% at five minutes and 42% against 56% at one week. Restudying also raised the students' confidence that they would remember (Sources). Within one experiment, reading wins by 12 points after five minutes and loses by 21 points after a week. These are laboratory figures for prose and students, not for this system; C4 measures this system.

## Options

| Option | Gives | Costs (numbers) |
| --- | --- | --- |
| A. One depth scale of 5 levels per concept | Simple targets | 5 targets per concept. It cannot say "apply it at the idea level" as against "recognise it in the spec" |
| B. Three depth axes: skill × detail × source | 5 × 5 × 4 = 100 targets per concept. Skill sets the check (5 kinds); detail and source set what is read | A target is three values; targets the data cannot reach are reported as gaps (C1) |
| C. Slices that end in reading | No questions to write | In Experiment 2, 40% against 61% recall after a week (Context) |
| D. Every waypoint ends in a retrieval act of its skill level | Retention, and a measured signal per waypoint | Question templates: 95 for the four initial lenses (C3) |
| E. Roads by exhaustive search over the maze | The cheapest road | Illustrative: 6 steps × 8 concepts per step × 100 depth targets × 4 lenses = 19,200 waypoints before ordering; forbidden by ADR-0039 B5 |
| F. Roads by deterministic greedy cover | Work bounded; the same inputs give the same road | No quality bound (C2) |
| G. Model the author's behaviour from his internet data | A picture of how the author thinks | Out of scope by owner decisions 4 and 8 |
| H. Automatic intake without a licence gate | No owner time | One site wrongly taken as `shareable` puts someone else's text where ADR-0039's personal-use rule forbids it: the MCP channel and export |

## Decision

Options B, D and F, with C1–C7 below. The `find` cascade, its routes, the judge's place and ADR-0040 do not change.

### C1. Depth on three axes

A depth target is a point (skill, detail, source). The axes and their values are a vocabulary file with a schema (ADR-0039 F4), versioned like policy.

| Axis | Values, shallow to deep | What it sets |
| --- | --- | --- |
| skill | `recognise`, `explain`, `apply`, `debug`, `design` | The check that completes a waypoint: pick or define; explain back in one's own words against the cited claims; compute or do it in a lab cell; find the error in a given artifact; extend or choose with a stated trade-off |
| detail | `idea`, `mechanism`, `format`, `edge_cases`, `spec` | What is read, from data that exists: `idea` from outline titles and a section's opening spans; `mechanism` from prose spans; `format` from spans of kind table, formula and code; `edge_cases` from the conditions in normative sources (`role: normative`); `spec` from code spans and normative text |
| source | `one_source`, `several_sources`, `primary`, `current` | One pack; agreement and disagreement across packs (ADR-0039 B4 links); the primary text, `role: normative`; the current state, `as_of` and `supersedes` |

- **The cut is the owner's.** For each topic branch or concept the owner sets a target. The policy holds a default per course (initial value: `explain` × `mechanism` × `one_source`). Changing a target changes only the road, never the core.
- **Unreachable targets.** A target that the active packs cannot serve, for example `primary` with no normative source in the manifest, is reported as a gap with the reason. It is not a waypoint, and it does not keep a road from ending.
- **`knowledge_type` is withdrawn.** Its consumer, recall cards against explain cells, is the `skill` axis, and its values are covered by `detail`.

### C2. Every task is a maze

- **Task.** A goal plus a path file: data with the ordered steps of the user's path (for a wallet: key → address → transaction → signature → broadcast → confirmation) and, per step, the concepts it needs and their targets.
- **Space and waypoints.** The space has the axes of owner decision 3: step, concept (L3), the three depth axes, lens (C3), and source and time. A waypoint is one point in it. Waypoints are materialised only when a road reaches them.
- **Road.** An ordered list of waypoints from start to goal. It is built greedily:
  1. Collect the requirements: (step, concept, target) from the path file. Drop those that L5 marks as known at the target or above it on all three axes, and those reported as gaps (C1).
  2. Each remaining requirement becomes one waypoint at its target.
  3. Order the waypoints by step, then by concept prerequisites from `depends_on` links between findings (ADR-0015), with ties broken by concept id. A cycle in those links is broken at the edge whose source concept id is largest, and the break is recorded.

  The work is linear in the number of requirements plus the links among their concepts. There is no quality bound; this is a deterministic ordering, not an optimisation. The same path file, policy version, lens versions, active manifest and learner state give the same road.
- **Defined beforehand or while walking.** A planned road is built when the task starts. A stuck event or a gap found in a note (C5) inserts the missing waypoints and rebuilds the rest of the road from the current waypoint. Completed waypoints are kept.
- **A step closes by the learner.** The learner closes a step after its waypoints. The system shows what is still open (owner decision 7); it never closes a step itself.
- **Core and appendix.** A task's maze, road, stuck events and notes are the appendix: rows keyed by task id in the learner store, outside the packs (ADR-0039 P8). Closing a task archives them in one write. The core changes only through what passes review:
  - L4 findings through the review queue;
  - L3 aliases through the owner;
  - L5 through completed retrieval acts.

  An appendix never writes to a pack or to the concept registry.
- **Next step in the app.** While a task is active, WEB-SESSION's "exactly one next step" is the next open waypoint of its road; otherwise it is SRV-PLAN's lesson of the day.

### C3. Analysis lenses as data

A lens is a file with its steps and one question template per skill level for each step. Initial lenses are agent-authored, owner-reviewed, and versioned and registered like prompts (ADR-0039 B7a):

| Lens | Steps |
| --- | --- |
| protocol | problem → threat model → data structures → algorithm → how it fails → test vectors |
| argument | claim → evidence → assumptions → counterexample |
| attack | asset → attacker's capability → attack path → mitigation → residual risk |
| cost | resource → unit cost → who pays → how it scales |

That is (6 + 4 + 5 + 4) × 5 = 95 templates. Questions for a waypoint are filled from a template by the compile pipeline, as `recall` cells for `recognise`, `explain` and `design` and as lab cells for `apply` and `debug`, so they pass the ADR-0009 checks like any lesson cell. They are compiled ahead of the learner when the road is built, never on arrival at a waypoint: a measured L02 compile costs $2.42–$2.97 and takes minutes, against WEB-SESSION's 10 s to the first study action. The cost and time per waypoint are measured before the SRV-MAZE spec is approved (A7). A lens is a facet of the waypoint in the F6 sense: its consumer is this question generator.

### C4. Waypoints end in a retrieval act

- A waypoint is complete only when the learner has done the act of its skill level: an answer, a prediction before the reveal, an explanation in his own words, a computed value or a found error. Reading a span or a tutor answer never completes a waypoint, except in the reading arm of the measurement below.
- A completed waypoint creates or updates an SRV-RECALL card, which FSRS schedules.

**Measurement (owner decision 10).** The rule is written before it runs (A6).

- **Unit and pairs.** The unit is a concept. Before a lesson is studied, its concepts are listed in outline order and paired with their neighbour. Within each pair, a coin seeded by the pair's ids assigns one concept to the retrieval arm and the other to the reading arm. Pairs and seeds are recorded before any outcome exists. The measurement runs for 100 pairs (200 concepts).
- **Arms.**
  - Retrieval arm: the waypoint ends in its retrieval act.
  - Reading arm: the waypoint ends in a restudy of the same spans, for the minutes the paired act took. The retrieval-arm concept of a pair is therefore studied first. Reading-arm waypoints then count as complete, so roads end.
  - A lesson with an odd number of concepts leaves one unpaired; it goes to the retrieval arm and is not counted. A concept that reappears in a later step within 7 days is excluded from the count and reported. The measurement runs on the owner's account only.
  - Neither arm gets an FSRS review before the day-7 test. Minutes are recorded per arm.
- **Day-7 test.** The same for both arms: a free-recall prompt per concept ("explain X"). It is graded pass or fail by `judge.explain` (C5) against the concept's cited claims. The grader's input does not carry the arm. After the test, both concepts enter FSRS normally.
- **Rule.** Exact McNemar test on the pairs, two-sided, p < 0.05.
  - Retrieval arm significantly better: C4 is confirmed.
  - Reading arm significantly better: revisit_when is met and the owner decides.
  - Neither: C4 stays on the evidence in Context and the result is reported.
- **Power.** 0.81 with 100 pairs if the effect equals Experiment 2's 61% against 40% and recall within a pair is independent. Pairs from one lesson can spill over into each other, which lowers the power; the result reports it.
- **Stopping.** The owner may stop the measurement at any time. From then on every concept ends in a retrieval act.

### C5. Learner signals (extends L5)

Only the learner's own behaviour is recorded (owner decision 4). The signal kinds are a closed schema:

| Signal | What is stored | Consumer |
| --- | --- | --- |
| Stuck event | Task, step, waypoint, start, end, what unblocked it (a card id, a tutor answer, a hint). It starts when the learner marks the waypoint stuck or asks the tutor about it | Road rebuild (C2); the minutes estimate per waypoint |
| Confidence | 1–5 before the reveal, mapped to 0.1, 0.3, 0.5, 0.7, 0.9 | Brier score per skill level over a rolling 30 days (initial value) |
| Note check | Which of the step's cited claims the learner's note covers, misses or contradicts | Gaps inserted into the road (C2); shown to the learner, who closes the step (owner decision 7) |
| Explain-back | The same check on an explanation written as a retrieval act | The `explain` skill level; gaps into L5 |
| Recall outcome | FSRS rating per card | SRV-RECALL scheduling; known, new, gap in L5 |

**Judge slot `judge.explain`** grades note checks, explain-backs and the C4 day-7 test:

- It runs as a worker job on the learner's own credentials, as the tutor does. Its spend is recorded in SRV-AGENT's ledger with a new transformation kind, `judge.explain` (ADR-0017, Metering). One call per note or explanation; its cost and its wait behind prefix or compile batches on the worker (up to 45–55 s, ADR-0039 B7) are measured before the SRV-RECALL revision is approved (A7).
- The note or explanation text travels in a request row deleted at the job's end, never in job args (ADR-0039 B7b).
- The learner is graded only against claims he is entitled to read (ADR-0039 B8).
- Recorded outputs belong to the learner they grade and are kept for 30 days (initial value), as `judge_inputs` are. For any learner other than the owner they are kept only with that learner's ADR-0018 evaluation consent.
- SRV-AGENT binds the slot; SRV-RECALL calls it.

Invariants:

- **INV-L5-1.** Learner signals and appendices live in the learner's own store and are never written to a pack, the concept registry or a notebook.
- **INV-L5-2.** Traces carry signal ids only; no learner text enters a trace. This is the same rule as for source text of any licence (ADR-0039 B9).
- **INV-L5-3.** Export includes the learner's signals and archived appendices (amends ADR-0017).
- **INV-L5-4.** The learner store accepts only the signal kinds of the schema above; a schema test enforces it. No personality typing and no mood are stored.

L5 is produced by completed retrieval acts and these signals, or by an import of a review log (ADR-0017).

### C6. Author stance, without an author model

- **Facet `stance`** on L4 findings: `fact`, `interpretation`, `opinion`, `prediction`. It is a model proposal, reviewed by the owner (F5). Its one consumer is the tutor, which labels `opinion` and `prediction` as such when it cites them (owner decision 12). No search route reads it.
- **Author profile.** The L0 profile gains published, cited facts only: affiliation, date of writing, and positions the author states in the source. It holds no inference about the author's personality or behaviour (owner decisions 4 and 8).

### C7. Source intake

- **Bibliography.** References and footnotes found by rule in a pack's spans are stored as a `references` overlay of the citing pack (a new overlay kind, ADR-0039 B2). Each unresolved reference becomes a row in the owner's intake queue, and nothing is fetched before approval. "Cited by" is derived at read time through the active manifest, so no profile depends on which other packs are present.
- **Web sources, two modes:**
  - `propose`: the agent finds a source and records its licence evidence (the page, the fetch date, robots.txt and the terms); the owner approves each.
  - `auto`: sources the classifier labels `shareable` are taken without approval, with the same evidence recorded. `auto` maps only to `shareable`; anything else goes to `propose`. A new daily cap of 200 pages applies (initial value; SRV-INGEST's existing limit is 200 pages per fetch). Packs taken in `auto` spend on the `index` ledger line under its per-pack cap (ADR-0039).
- **Books.** Only books the owner owns (`personal-use`) or books under an open licence.
  - **Licences change; the evidence is dated.** *Mastering Bitcoin*'s third edition was released under CC BY-NC-ND 4.0. On 2026-12-01 the repository's LICENSE lists all three editions under CC BY-SA 4.0 (Sources).
  - **BY-SA obligations.** A `shareable` source under BY-SA keeps its attribution on every card, and derived summaries are exported under the same licence.
- **Spike `source-intake`, rule written first (A6, owner decisions 5 and 11).** The labels are ordered `not allowed` < `personal-use` < `shareable`.
  - **Sample.** The agent classifies candidate sites for the pilot's topics; the owner labels the same sites. Sampling continues until the agent has put at least 30 sites into `shareable`.
  - **Error.** Any site the agent labels more permissively than the owner.
  - **Rule.** `auto` is enabled if and only if there are 0 errors over all labelled sites. With 30 `shareable` sites and 0 errors, the one-sided 95% upper bound on the error rate is 9.5%. The ADR states that residual risk; the kill switch below limits its cost.
  - **Kill switch.** One licence error found later in `auto` disables it (revisit_when).
  - **Also reported, not gating:** the owner's minutes per accepted source in each mode, and the bibliography rule's count and precision on the pilot.
  - **Spend:** `live_runs_usd`.

## Rejected options — why (numbers)

- **A, one scale.** It holds 5 targets per concept against 100, and cannot express the owner's three-axis cut (decision 2).
- **C, slices that end in reading.** 40% against 61% recall after a week in Experiment 2, with higher false confidence (Context).
- **E, exhaustive roads.** About 19,200 waypoints in the illustrative wallet task, before ordering. ADR-0039 B5 forbids enumeration.
- **G, an author model.** Excluded by owner decisions 4 and 8.
- **H, automatic intake without a licence gate.** One misclassified site breaks ADR-0039's personal-use rule. The spike tolerates 0 errors.

## Amends

| ADR | Section | Was | Becomes | Why |
| --- | --- | --- | --- | --- |
| ADR-0039 | B1, L5 row | State per concept: known, new, gap; recall state; calibration; built by "Sessions" | Produced by completed retrieval acts and the C5 signals, or an import of a review log, under INV-L5-1 to -4 | L5 needs named producers and invariants |
| ADR-0039 | B1, L0 row | Source profile: role, nature, reliability, `as_of`, `license`, language, cost | Plus published author facts (C6); "cited by" derived at read time (C7) | Author stance and source intake |
| ADR-0039 | B2, overlay kinds | Profile, tags, vectors, context prefixes, L2 summaries, concept evidence, pair link runs | Plus `references` (C7) | Bibliography of a pack |
| ADR-0039 | B3, proposed facet | `knowledge_type` (fact, mechanism, procedure), if the explain-back proposal is adopted | Withdrawn; depth axes `skill`, `detail` and `source` (C1); finding facet `stance` with the tutor as its consumer (C6) | The owner cut depth on three axes; explain-back is the `explain` level |
| ADR-0039 | B5, table | — | New row: order the waypoints of a road. Exact version: none (an ordering); used: one waypoint per requirement, ordered by step and `depends_on`; guarantee: none, work linear (C2) | B5 lists every selection with its bound |
| ADR-0039 | B7, judge slots | `judge.find`, `judge.link_type`, `judge.eval.*`, `judge.align`, `ingest.context_prefix` | Plus `judge.explain` on the learner's credentials, under B7b transport and B8 entitlement (C5) | Notes, explain-backs and the day-7 test need a grader |
| ADR-0039 | B11, ownership | — | SRV-MAZE: paths, waypoints, roads, appendix, lenses. SRV-RECALL: cards from completed waypoints, confidence, calibration, the C4 measurement. SRV-TUTOR: stuck events, the `stance` label. SRV-KB: `stance`. SRV-INGEST: the `references` overlay and the intake queue. SRV-AGENT: the `judge.explain` binding | Each new part has one owner spec |
| ADR-0017 | Archive layout | `manifest.json`, `knowledge/`, `sectors.json`, `lessons/`, `notes/`, `recall/cards.csv` and `recall/reviews.csv`, `transcripts/`, `materials/` | Plus `learner/signals.jsonl` (the C5 signals) and `tasks/<task>/` (archived appendices: path file, road, stuck events, note checks), both covered by the import invariant | The learner owns his signals (INV-L5-3) |

## Rework (A8)

| Item | Count or size |
| --- | --- |
| This ADR | 1 |
| Pointer lines: ADR-0039, ADR-0017 | 2 |
| `docs/roadmap.md`: one new row (SRV-MAZE, stage 7), sentences in the SRV-TUTOR, SRV-RECALL, SRV-KB, SRV-INGEST and SRV-EXPORT rows | 6 |
| `docs/progress.yaml`: tasks added (owner acceptance, SRV-MAZE, `source-intake`, the SRV-INGEST, SRV-TUTOR and judge-slot revisions) | 6 |
| Existing code, estimates | `ingest` (10,087 lines today): `references` overlay, queue rows and intake modes, +200–350. `tutor` (1,521): stuck events and the `stance` label, +100–200. `agent` and `config` (2,825 and 1,813): the `judge.explain` slot, +30–60. `obs` (7,917): prompt list and attribute allow-list, +20–40. New: `maze`, about 800–1,200. `recall` (built in stage 6, before SRV-MAZE): C4 and C5, +300–500 |
| Approved specs that change, each with its tests (H2), only once this ADR is accepted | SRV-INGEST, SRV-TUTOR, SRV-AGENT, SRV-CONFIG, SRV-OBS, and SRV-RECALL (approved in stage 6; revised with SRV-MAZE) |

## Consequences

- **Easier:**
  - a study task has a defined end: every reachable requirement at its target, gaps listed;
  - the owner moves the depth cut without touching the core;
  - every completed waypoint is a data point for recall, calibration and the minutes a waypoint costs.
- **Harder:**
  - 95 question templates must be written and reviewed before the four lenses work;
  - the owner reviews lenses, `stance` proposals and intake;
  - the C4 measurement asks the owner to study 100 concepts with reading only.
- **Forbidden:**
  - completing a waypoint by reading, outside the C4 reading arm;
  - writing an appendix into a pack or the registry;
  - inferring the learner's or an author's psychology;
  - automatic intake unless `source-intake` passes its rule.
- **Later:** a separate ADR on the author's thinking (owner decision 8).

## Decided by the agent, for the owner to confirm

1. **A new module, SRV-MAZE**, owns paths, waypoints, roads and lenses. It is separate from SRV-PLAN, which spreads pages over days and knows nothing of concepts.
2. **Axis values** are as in C1. There are 5 skill levels in Bloom's order, without its remember/understand split, plus `debug`, because finding an error is how this project checks understanding in labs.
3. **The default target** is `explain` × `mechanism` × `one_source` per course (initial value).
4. **The four initial lenses** are protocol, argument, attack and cost.
5. **"Waypoint" names the maze unit**, because "cell" already means a notebook cell.
6. **Minutes are the unit of a waypoint's cost**, an initial policy value until stuck events and completions measure it.
7. **The day-7 grade is pass or fail by `judge.explain`.** The owner can override any grade; an override is recorded and overrides are reported per arm, because the owner knows the arm.

## Open questions

1. **Which ledger line pays for question generation** from lens templates: the compile cap of ADR-0039 (Decided by the agent, item 8) or a line of its own?

## Sources

- H. L. Roediger III and J. D. Karpicke, "Test-Enhanced Learning: Taking Memory Tests Improves Long-Term Retention", *Psychological Science* 17(3), 249–255, 2006, doi:10.1111/j.1467-9280.2006.01693.x. Experiment 1 and Experiment 2 results as reported in the paper (copy read 2026-12-01: https://www.gwern.net/docs/spaced-repetition/2006-roediger.pdf).
- *Mastering Bitcoin* licences:
  - LICENSE on branch `develop`, read 2026-12-01: https://github.com/bitcoinbook/bitcoinbook/blob/develop/LICENSE
  - third-edition release note (CC BY-NC-ND 4.0 at release): https://github.com/bitcoinbook/bitcoinbook/releases/tag/third_edition_print1
