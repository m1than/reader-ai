# Course structure and the theory–practice graph: what strong courses do, and a graph model for reader-ai (2026-12-04)

Input: the owner's request (2026-12-04, paraphrased from Russian): take the best course structures from Stanford,
Harvard and similar universities; understand how theory and practice are built there and how they are linked; and,
within reader-ai's concept, build that graph of links correctly too.

This note surveys well-documented courses and the course-design frameworks behind them. It extracts the link
structure they share, proposes a graph model on top of SRV-KB and ADR-0041, and pre-registers a first slice. It
decides nothing: ADRs, spec approval and priorities follow AGENTS.md.

Repository state read: V/wave3 in `reader-ai-kl-run`. That covers docs/architecture.md; ADR-0004, -0009, -0010,
-0015, -0039 and -0041 (ADR-0041 accepted 2026-12-04); SRV-KB, SRV-PIPELINE, SRV-LESSON and SRV-PLAN;
`server/src/reader/pipeline/stages.yaml`; `spec/fixtures/SRV-LESSON/cell.schema.json`; the three research notes of
2026-12; and `docs/progress.yaml`.

This pass made no model call that a budget pays for. Web pages were read on 2026-12-04. A claim marked
**unverified** could not be confirmed on a primary or authoritative page in this pass; re-check it before it enters
a spec or ADR.

## 0. Summary and recommendation

1. **What strong courses share.** The courses differ in surface but share one skeleton:
   - **A weekly cycle.** Theory, then guided practice in a small group, then independent practice, then a
     separate graded check. Examples: CS106A/B lecture → section → assignment; CS61A lecture → lab → discussion →
     homework; MIT 6.006 lecture → recitation → problem set → quiz.
   - **Incremental projects.** A whole task is built through checkpoints that reuse earlier work: CS144's eight
     TCP checkpoints, CS61A projects with checkpoints, CS231n's proposal → three milestones → report.
   - **Explicit prerequisite checks.** 6.006's Problem Set 0 is gated; CS229 has a Pset0.
   - **Practice before the graded check.** CS61A has learners "unlock" tests before coding. OLI places
     "Learn by Doing" practice before its hint-free "Did I Get This" checks.

   The courses that publish *data*, CMU OLI above all, add one more thing: an explicit map from every practice
   and assessment item to a learning objective and its skills.
2. **What the frameworks agree on.** Backward design, constructive alignment, ECD, KLI and 4C/ID all say the same
   thing: write the objective first, decide the evidence (assessment) second, and design activities that
   practise exactly what the evidence measures. The best effect sizes found are:
   - 4C/ID whole-task design, d = 0.79 (Costa et al. 2022);
   - worked examples in mathematics, g = 0.48 (Barbieri et al. 2023);
   - mastery learning, positive across 108 studies (Kulik et al. 1990). ADR-0041's "ES ≈ 0.52" for it could not
     be re-verified here; see section 2.

   Backward design and constructive alignment themselves have no meta-analytic evidence. They are design
   discipline, not tested interventions. ALEKS-style prerequisite navigation alone shows no advantage over normal
   teaching (g = 0.05, Sun et al. 2021).
3. **The graph.** These sources model theory and practice as a **tripartite alignment graph**:
   - concepts (knowledge components), linked to each other by `requires`;
   - objectives, each over concepts;
   - activities (explanations, examples, exercises, checks, projects), linked to objectives by typed edges:
     `teaches`, `practises`, `assesses`, `illustrates`.

   Validity is coverage: every objective is explained, practised and assessed, and no item is an orphan. Quality
   Matters 3.1 and 5.1 and OLI's "every objective has ≥ 1 skill" say this in words.
4. **Recommendation for reader-ai.** Build the graph as a **derived view**: a pure function of the G2-approved
   notebook metadata plus the SRV-KB registry version, not a new store. reader-ai already has three of the five
   pieces:
   - `con:` concepts with `requires` (SRV-KB);
   - lesson `teaches` (ADR-0041);
   - check items that assess exactly one concept (ADR-0041).

   Two things are missing: the link from **practice** (labs, worked examples) to concepts, and a **course-level
   project**. This note proposes:
   - adding them as cell facets;
   - checking coverage and order by code in the existing `rules` stage;
   - checking that each item really tests its objective in the adversarial review;
   - showing the owner an **alignment matrix** at G2 next to the SRV-KB batch.
5. **Lesson rhythm.** Entry re-checks and recall → pretest → explanation (concrete first) → worked example →
   completion problem → predict-then-run → independent lab → hint-free check → diagnosis and route. Every 5–6
   lessons the lesson's lab is a **project milestone** (an initial policy value, a hypothesis). ADR-0041's learner
   states change only the route, as accepted.
6. **First slice.** It costs $0 beyond an already planned spike:
   - `concepts` and `role` facets on `lab` and `explain` cells, ridden on ADR-0041's pending SRV-LESSON schema
     change;
   - the graph view and seven coverage rules in report-only mode;
   - the alignment matrix in the G2 report;
   - its cost measured inside the already planned `V.spike.prerequisites-cost` runs.

   Then a pre-registered compile-quality comparison and a learner-side estimate (section 7).

## 1. How the courses build theory and practice

All pages were read on 2026-12-04; URLs are under Sources.

### 1.1 Per course

| Course | Units and order | Weekly cycle | Practice ↔ objectives | Prerequisites | Difficulty ramp | Assessment timing |
|---|---|---|---|---|---|---|
| **Stanford CS106A** (Aut 2026) | Karel-like Bit, loops → functions/decomposition → images, nested loops → strings, doctests → grids → files → lists → drawing → dictionaries → sorting → whole programs | 3 lectures; a mandatory weekly section on the topic just lectured (from week 2); LaIR help evenings | Each section and assignment is named for the lecture topic; no published objective map | None | Assignments open with "Warmups" before the main program; assignments are "weighted toward later ones" (40% total) | Interactive grading 1-on-1 with the section leader; midterm, final (35%); buckets for functionality and style |
| **Stanford CS106B** | Python→C++ → containers → Big-O → recursion (3) → backtracking (2) → classes → pointers → heaps, linked lists, BSTs → sorting → Huffman → hashing → graphs | Lecture; section one topic behind | Assignments mirror lecture blocks (recursion études → backtracking → …) | "Course Placement" page (not fetched) | Études (small) before larger assignments | Two midterms, final |
| **Stanford CS229** | ML theory | Lectures, sections, problem sets | — | CS106A/B, CS109 or MATH151, MATH51; **Pset0** self-check | Problem sets → open project: proposal (300–500 words, "get feedback … early") → milestone (≤ 3 pages) → poster + report (≤ 5 pages); project 40% (Fall 2020 page; current weights behind a login, **unverified**) | Milestones are formative (feedback); final report summative |
| **Stanford CS231n** (Spr 2026) | A1 kNN/softmax/FC nets → A2 batchnorm, dropout, CNN, RNN → A3 transformers, SSL, diffusion | Lectures; assignments with code and written parts | — | Python/numpy, MATH51, CS109 level | Assignments 45% → project 35%: proposal 1% → milestones 1–3 (3% each, 10-min TA check-ins) → report 20% → poster 5% | Midterm 20% |
| **Stanford CS144** (Fall 2026) | 8 checkpoints, "each building on the earlier ones": warm-up → byte-stream reassembly → TCP receiver → TCP sender → real-world measurement → network interface → IP router → an "Internet + something creative" | Labs Wednesday, tutorials Thursday/Friday, weekly checkpoint release, due about 11 days later (overlapping) | Each checkpoint is one protocol component, tested automatically | — | Incremental whole system; the last checkpoint is open-ended | Lab correctness 20% + subjective lab grade 18%; quizzes best 6 of 8 (16%); midterm, final |
| **Harvard CS50** (College Fall 2026; CS50x) | Weeks 0–10: Scratch → C → arrays → algorithms → memory → data structures → Python → SQL → (AI) → HTML/CSS/JS → Flask → final project | Lecture → section (by comfort level) → shorts → problem set | Problem sets scored 2 × correctness + 2 × design + 1 × style; check50 checks may depend on earlier checks passing (`@check50.check(exists)`) | — | **Less/more comfortable** variants of the same problem; "we'll record the higher of your two scores"; staff check-ins after psets 3 and 6 | Three 1-hour quizzes (15% each), spaced through term; final project: proposal → status meeting → implementation → showcase |
| **Harvard CS61** (2026) | Systems programming: allocator → binary bomb → WeensyOS → stdio (2025 list, **unverified**) | Lectures Mon/Wed; required sections (material "may be tested") | Each problem set needs ≥ 3 progress commits | — | Problem sets every 1–2 weeks | Open-note tests every 2–3 weeks in section (60% with final); students must explain their code without AI |
| **MIT 6.006** (Spr 2020 OCW) | Data structures → sorting → hashing → trees/AVL → heaps → BFS/DFS → shortest paths → DP (4 lectures) → complexity | 2 lectures + 2 recitations a week; optional problem sessions | Problem sets weekly (18%) | 6.0001 and 6.042J; "we strongly caution against taking 6.006 before…"; **Problem Set 0** gates: a C or below requires a staff meeting | Recitation (guided) → problem set (independent) → quiz | Three quizzes with a review session before each; final 35% |
| **MIT 6.042J** (Spr 2015) | Discrete math | **Flipped**: reading + online problems before class (graded on participation); team problem solving in class with a TA coach | Online problems tied to each class's reading | 18.01 | Pre-class problems → team problems → problem sets (≤ 3 h) | Three midterms, final |
| **MIT 6.0001** (Fall 2016) | Intro Python | 2 lectures + optional recitation | Mandatory **finger exercises** (10%) per lecture | None | Finger exercises → 6 problem sets | Midterm, final |
| **MIT OCW (structure)** | Syllabus, calendar, lecture notes/videos, readings, assignments with solutions, exams with solutions | — | — | Stated in the syllabus | — | — |
| **Berkeley CS61A** (Fall 2026) | Functions → higher-order → recursion → data abstraction → objects → interpreters (projects Hog → Cats → Ants → Animator) | Lecture ("focus on examples (so watch the videos)") → **lab** (80 min, supervised, short guided questions) → **discussion** → **homework** (independent, with an AI tutor that asks questions) → **project** ("combine course ideas") | Labs start with "What Would Python Display" items that must be **unlocked** (predict the output) before coding; most labs open with a 10-minute quiz that is a variant of a homework problem | — | Lab (guided) → homework (independent) → project with checkpoints | Weekly quizzes (5 of 8 for full credit); midterms; final; projects 100 of 300 points |
| **CMU OLI** (statistics; psychology MOOC) | Modules → pages governed by learning objectives → skills | Reading interleaved with **Learn by Doing** (hints, feedback) and **Did I Get This** (no hints, feedback; "when students are expected to have achieved mastery") | Every page attached to objectives; every question tagged to skills | Course level | In-text practice → self-check → scored quizzes | Lovett, Meyer & Thille 2008: same exam results in 8 weeks instead of 15, CAOS gain 18 points against 3; Koedinger et al. 2015: +1 SD of doing ≈ 6× the benefit of +1 SD of reading or watching (correlational) |
| **Coursera** (mastery-learning guidance) | Weekly modules | Videos with in-video questions and end-of-lesson practice | "At least one practice question for each instructional item"; distractors from likely misconceptions | — | Practice → weekly graded summative | Summative weekly; multiple attempts; feedback points to material without the answer |
| **edX** (MOOC checklist) | Section → subsection → unit → components | "Interleaved videos and exercises"; videos 3–10 min | Objectives posted | Prerequisites stated; optional prerequisite self-assessment | — | Graded assignments with deadlines |

Notes on the evidence:
- The OK "unlocking" paper (Basu, Wu, Hou & DeNero, L@S 2015) reports a 79% drop in forum clarification questions
  on one problem in a 1,300-student course. Its claim that unlocking helped the course scale from 500 to 1,300
  students is the authors' own observation, not an experiment.
- CS61A replaced `ok` with pytest `--unlock` in Fall 2026.
- A "lab" component of CS50 appears on no current page (**unverified**).

### 1.2 Patterns across courses

| Pattern | Courses | What it means for a compiled lesson |
|---|---|---|
| Theory → guided practice → independent practice → separate check | CS106A/B, CS61A, 6.006, CS50, CS61 | A fixed order of roles inside a lesson |
| Practice inside the reading, before the check | OLI, Coursera, edX, 6.042 | Practice items sit between explanation cells, not only at the end |
| Predict or confirm the spec before coding | CS61A (WWPD, unlocking), CS106A warm-ups | A predict-then-run item before each lab |
| Hint-free mastery check, distinct from practice | OLI "Did I Get This", CS61A quizzes | ADR-0041's `check` cell: counted, no tutor |
| Prerequisite diagnostic before dependent material | 6.006 PS0 (gated), CS229 Pset0, edX self-assessment | ADR-0041's pretest, and the deferred placement pretest |
| Incremental whole-task project with checkpoints | CS144, CS61A, CS231n, CS229, CS50 | A course-level project: milestones in labs every few lessons |
| Two difficulty tracks for the same objective | CS50 | Optional (expertise reversal); deferred, as ADR-0041 defers depth cells |
| Frequent low-stakes checks, best-of-N | CS61A, CS144, CS61, CS50 | Many small counted items over a single exam: matches ADR-0041 |
| Explanation or oral check of one's own work | CS106A, CS50 check-ins, CS61, CS61A Preceptor | Self-graded explain-back; never counted (ADR-0041 A3) |
| Objectives mapped to skills and items | OLI, Coursera, edX | The alignment graph proposed here |

## 2. The frameworks behind the courses

| Framework | Prescribed structure | Link it implies | Strongest evidence found | Critique |
|---|---|---|---|---|
| **Backward design / UbD** (Wiggins & McTighe 1998) | 1. desired results; 2. acceptable evidence; 3. learning activities | objective ← assessed by evidence ← activities serve both | Practitioner reports; McTighe's own study list admits results depended on how it was implemented; no meta-analysis or RCT found | Says nothing about the order of instruction inside stage 3 |
| **Constructive alignment** (Biggs 1996, doi:10.1007/BF00138871); SOLO | Intended learning outcomes written as verbs; activities make learners perform the verb; assessment tests the same verb | `practises` and `assesses` must carry the same verb or level | Wang et al. 2013 (doi:10.1080/02602938.2012.658018): more deep and less surface approach in more aligned courses (self-report, not achievement) | No achievement effect size found |
| **Revised Bloom** (Anderson & Krathwohl 2001; Krathwohl 2002); **Fink** | 2-D table: knowledge (factual, conceptual, procedural, metacognitive) × process (remember … create); Fink's six kinds of significant learning | Each objective and item classified into a cell; alignment = same cell | Classification scheme, no effect size | Categories overlap; the hierarchy is relaxed |
| **Mastery learning / PSI** (Bloom 1968, Keller) | Short unit → formative test → correctives → retest → next | A check gates the next unit; remediation targets the failed check | Kulik, Kulik & Bangert-Drowns 1990 (doi:10.3102/00346543060002265): 108 studies, positive effects on exams. The 0.52 figure that ADR-0041 cites was **not re-verified** from the primary abstract in this pass. Bloom's "2 sigma" rests on two small 3-week dissertations and has not replicated; tutoring RCTs give 0.37 SD (Nickow et al. 2020, NBER w27476; von Hippel 2024) | Self-paced programs lowered college completion (Kulik 1990 abstract) |
| **KLI** (Koedinger, Corbett & Perfetti 2012, doi:10.1111/j.1551-6709.2012.01245.x) | Knowledge components (KCs); instructional events → learning events → KCs → assessment events; a KC model (Q-matrix) maps each task step to KCs | `item → KC` (assesses), `step → KC` (practises); a model is validated by **learning curves** (DataShop) | KC-model redesign gave faster mastery (Koedinger et al. AIED 2013, doi:10.1007/978-3-642-39112-5_43; effect size **unverified**); doer effect (L@S 2015, doi:10.1145/2724660.2724681, correlational) | A wrong KC split shows as a flat or jagged learning curve, which needs data |
| **Knowledge space theory / ALEKS** (Doignon & Falmagne 1985) | Items; a surmise (prerequisite) relation; knowledge states closed under it; **outer fringe** = "ready to learn" | `requires` (precedence) between items; the next item comes from the outer fringe | Sun et al. 2021 (doi:10.1080/19477503.2021.1926194): 33 studies, g = 0.05 [−0.01, 0.20] against traditional teaching, g = 0.43 as a supplement. Fang et al. 2019 (doi:10.1080/01443410.2018.1495829): "as good, but not better" | Navigation by prerequisites alone is not the active ingredient |
| **4C/ID** (van Merriënboer; *Ten Steps*) | Learning tasks (whole tasks) in **task classes** from simple to complex, support fading within each class; **supportive information** before or around a task class; **procedural information** just in time; **part-task practice** for recurrent skills | `task → objective` (whole-skill practice); `info supports task class`; `procedure just-in-time-for step`; `drill automates routine` | Costa, Miranda & Melo 2022 (doi:10.1007/s10984-021-09373-y): **d = 0.79** on performance, consistent across subject, design and outcome type, strongest in higher education | Heavy design effort |
| **Worked examples, fading, expertise reversal** | Example → completion problem → independent problem; fade the last step first; withdraw support as expertise grows | `example illustrates concept`; ordered `role`s per concept | Barbieri et al. 2023 (doi:10.1007/s10648-023-09745-1): g = 0.48 in mathematics; adding self-explanation prompts *reduced* the benefit there. Backward fading beat forward fading (Renkl et al. 2002). Expertise reversal (Kalyuga et al. 2003; Kalyuga 2007, doi:10.1007/s10648-007-9054-3) | Support that helps novices hurts experts |
| **Merrill's First Principles; Gagné's nine events** | Activation → demonstration → application → integration; problem-centred | demonstration precedes application | Mostly theoretical; no effect size found | — |
| **Evidence-centred design** (Mislevy, Almond & Lukas 2003, ETS RR-03-16) | Competency model (claims) ← evidence model (observables) ← task model | `item → observable → claim`; every item must justify which claim it informs | Design method | — |

Two findings matter for reader-ai's ADRs:
- **Prerequisite graphs are structure, not treatment.** ALEKS's near-zero standalone effect shows that `requires`
  edges and outer-fringe routing do not, by themselves, produce learning. The effects come from what is attached
  to each node: worked examples, practice with feedback, mastery checks and whole tasks. ADR-0041 already defers
  reordering along `requires` until learner-rules has data. This supports that deferral.
- **The mastery-learning figure needs a check.** ADR-0041 cites "mastery learning ES ≈ 0.52 (Kulik et al. 1990)".
  This pass confirmed 108 studies and positive effects from the abstract, but found the 0.52 only in secondary
  copies. Slavin 1987 attributes a 0.52 to an earlier 1986 Kulik analysis of pre-college studies. Re-check the
  primary text before the number is reused in a spec.

## 3. How these sources model the theory–practice link as a graph

### 3.1 Node types

| Node | Who uses it |
|---|---|
| Concept, skill or knowledge component | OLI (skill), DataShop (KC), Khan (skill), Learning Commons (LearningComponent), Math Academy (knowledge point) |
| Learning objective or outcome | OLI (LO, with sub-objectives at most 1 level deep), Torus (Objective), QM, Coursera, Open edX (outcome taxonomies, still at the design stage) |
| Content page or explanation | Torus (Page: "a collection of content and activities"), Learning Commons (Lesson, Material) |
| Activity, item or step | Torus (Activity: "a scorable interaction used in both practice or assessment contexts", with Parts), QTI item, ALEKS item, DataShop step |
| Assessment (unit test, challenge) | Khan, Learning Commons |
| Knowledge state | ALEKS / KST |
| Misconception | Learning Commons (`hinders` a construct); Coursera distractors from misconceptions |
| Competency framework item | 1EdTech CASE (CFItem), IEEE 1484.20.3, LRMI (DefinedTerm) |

### 3.2 Edge types

| Edge | Who uses it |
|---|---|
| `requires` / precedes / prerequisite | KST surmise relation, CASE `precedes`, LRMI alignment type `requires`, Khan's former knowledge map, Math Academy |
| `teaches` | schema.org `teaches` ("intended to help a person learn the competency"), OLI page → LO, Learning Commons `hasEducationalAlignment` |
| `assesses` | schema.org `assesses`, OLI question → skill, DataShop step → KC, QTI resource metadata → standard, xAPI `parent` → objective |
| `part_of` / `isChildOf` | CASE, Learning Commons `hasChild`, OLI LO → sub-objective → skill |
| `exemplar` (an example of best practice for) | CASE |
| Equivalence (`exactMatchOf`, `isRelatedTo`, `replacedBy`) | CASE; matches SRV-KB alias merges |

### 3.3 Explicit rules found

1. **OLI.** Every learning objective has at least one skill; a skill may belong to several objectives;
   sub-objectives go at most one level deep; deleting an objective removes its attachments, so no edge dangles.
2. **DataShop.** A step maps to zero or more KCs. A KC model is validated by learning curves.
3. **KST.** States are closed under the surmise relation. The outer fringe is the set of items whose
   prerequisites are all mastered.
4. **Khan Academy.** Mastered requires Proficient plus all of the skill's questions right on a later unit test or
   course challenge, so mastery needs a *later, separate* assessment.
5. **Quality Matters**, 7th edition, as quoted by Indiana University (QM wording is copyrighted):
   - 2.1: "The course-level learning objectives describe outcomes that are measurable."
   - 3.1: "The assessments measure the achievement of the stated learning objectives."
   - 5.1: "The learning activities help learners achieve the stated objectives."

   Together these require every objective to be measurable, assessed and supported by an activity.
6. **Coursera.** "At least one practice question for each instructional item."
7. **OLI research model.** It "assumed a minimum of two practice opportunities" to judge mastery (2018 paper,
   seen only as a snippet: **unverified**). That matches ADR-0041's ≥ 2 machine-graded check items per taught
   concept.

### 3.4 Automatic extraction is not trustworthy alone

The best prerequisite-extraction methods reach about **F1 0.75–0.85** on benchmark sets, under metrics that are
not comparable with each other:
- zero-shot GPT-4 on NLP concept graphs, about 0.77–0.80 (Yang et al. 2024, arXiv 2402.14293; snippet values,
  **unverified**);
- on 3,196 ESCO skills, best F1 0.83 by BERTScore, not by edge (arXiv 2507.18479).

So roughly one model-proposed edge in five is wrong. This supports ADR-0041's choice to have the owner approve
`requires` edges at G2 rather than fact-checking them, and it argues for showing *where each edge is used* (which
lesson's check depends on it) so the review is quick.

## 4. Proposed graph model for reader-ai

### 4.1 Principle: a derived view, not a new store

The graph is **computed**: `course_graph(notebooks at their G2 revisions, registry at version v) -> Graph`. It is a
pure function, like SRV-KB's `view`. Its nodes and edges are read from:
- notebook metadata that the drafter emits;
- cell metadata that the drafter emits;
- the registry.

Nothing new is persisted except what the registry already holds and two small additions (`contrasts` edges and
the project definition, below). This follows AGENTS.md's "data plus functions over it" and ADR-0041's
replayability (state = f(log, rules_version, registry_version)). The same function runs inside the `rules` stage
on one lesson and over the whole course for the G2 report and the course map.

### 4.2 Nodes

| Node | Id | Where reader-ai has it | Missing | Conflict with an accepted ADR |
|---|---|---|---|---|
| **Concept** | `con:…` | SRV-KB registry (approved, built): ids, aliases, merges, versions | Nothing for v1 | — |
| **Objective** | `obj:<lesson>:<n>` | Not present. ADR-0009 stage 2 names "lesson objectives", and SRV-PLAN defers "an agent-proposed plan (… lesson objectives …)". ADR-0041's `teaches` is the closest | Notebook metadata `objectives: [{id, concept, level, statement}]`, with `level` one of `remember`, `understand`, `apply`, `analyze`, and `statement` one sentence with a verb. **v1 restriction: one concept per objective**, so `teaches` = the set of objective concepts, and ADR-0041's per-concept counting is unchanged | None if `teaches` stays and is derived; a schema change in SRV-LESSON (H2 with VEC-LESSON-1). Adding notebook fields beyond ADR-0041's `teaches` should go into a proposed ADR amending ADR-0004 and ADR-0041 (see section 8) |
| **Explanation** | cell id | `explain`, `route`, `tradeoff`, `changed`, `erratum` cells; claims cite spans | `concepts` on these cells (today they carry `sectors` only) | — |
| **Worked example** | cell id | Not a kind; today it is an `explain` derivation or a `lab` | `role: worked` facet on `lab` (code example run in the kernel) or `explain` | Constructed example text is not a claim from the book: it collides with the `claim_uncited` / `explain_without_claims` rules (already raised in the skills note, section 4.4) |
| **Exercise / lab** | cell id | `lab` with asserts, verified twice in the sandbox (ADR-0009 stage 5) | `concepts` and `role: completion \| predict \| independent \| milestone` facets | Lab outcomes do **not** count toward mastery (ADR-0041 Decision 3: only first-attempt `check` answers count); recorded as `lab_run` events only. No conflict if kept so |
| **Check item** | cell id + item id | ADR-0041: `diagnostic` (pretest) and `check` items, each naming exactly one concept, keyed (SRV-LESSON rework pending) | `objective` on each item (derivable when one objective per concept per lesson) | — |
| **Recall card** | cell id | `recall`; ADR-0041 adds `concepts` (1–5) | Nothing beyond ADR-0041 | — |
| **Project and milestone** | `prj:<course>`, `ms:<course>:<n>` | Not present | A course-level whole task with ordered milestones, each realised as a `lab` with `role: milestone` in one lesson, reusing the previous milestone's code | ADR-0004 lists kinds; a project is a course-index artefact (`index.ipynb`). SRV-PLAN's deterministic planner cuts lessons by characters (owner decision 3), so it cannot place milestones at G1 without a planning model call: a proposed ADR and a cost spike |
| **Source span** | `spn:…` | SRV-INGEST spans; every claim cites one | — | — |
| **Lesson, course** | existing ids | SRV-LESSON, SRV-PLAN | — | — |
| *Misconception* (deferred) | — | — | As distractor metadata on choice items, later | — |

### 4.3 Edges

| Edge | From → to | Where it exists | Missing | Conflict |
|---|---|---|---|---|
| `requires` | concept → concept (DAG) | SRV-KB `kb_edges`, cycle check (FR-KB-3); the `prerequisites` stage (ADR-0041 Decision 4, not yet built) | — | — |
| `part_of` | concept → topic; cell → lesson → course | ADR-0039 L3 topic tree (≤ 3 levels; not in the SRV-KB slice); structural for cells | Topic edges in the registry (later) | ADR-0039 decision 11 keeps the tree shallow: respected |
| `teaches` | lesson → concept; explanation cell → objective | Lesson → concept: ADR-0041 `teaches` | Cell → objective (from cell `concepts`) | — |
| `illustrates` | worked example → objective | — | From `role: worked` + `concepts` | Uncited constructed text (above) |
| `practises` | lab (completion, predict, independent) → objective | — | From `role` + `concepts` on labs | Not counted (ADR-0041) |
| `assesses` | check / pretest item → concept (→ objective) | ADR-0041: exactly one concept | Item → objective | — |
| `recalls` | recall card → concept | ADR-0041 | — | — |
| `contrasts` | concept ↔ concept (confusable; symmetric) | — | A registry relation, approved at G2 like `requires`; not part of the DAG and not cycle-checked | A new L3 relation: needs a proposed ADR (ADR-0041 amended ADR-0039 only for `requires`). Different from ADR-0015's `contradicts`, which links findings |
| `applies_in` | concept → milestone | — | From the milestone lab's `concepts` | Waits for the project node |
| `builds_on` | milestone → previous milestone | — | Milestone order | Same |
| `cites` | cell → span | Claims cite spans (ADR-0009) | — | — |
| `precedes` (order) | cell → next cell | Notebook order | — | — |

Two kinds of edge, and the difference matters for verification:
- **Knowledge edges** (`requires`, `contrasts`, `part_of`) are claims about the domain. A model proposes them, the
  owner approves them at G2, and they are versioned in SRV-KB.
- **Alignment edges** (`teaches`, `illustrates`, `practises`, `assesses`, `recalls`, `applies_in`) are claims about
  *this lesson's content*. They are written into the notebook. Code checks their coverage and order; the
  adversarial reviewer checks that they are true (does this item really test this objective at this level?). They
  are approved with the lesson revision at G2.

### 4.4 Cardinality and validity rules (code, in the `rules` stage)

Every number marked *chosen* is an initial policy value and a hypothesis, as in ADR-0041. Each rule's status in the
first slice is noted after the rule: **report** shows the result in the G2 report; **blocking** fails the `rules`
check and loops back to the drafter.

**Within one lesson:**
- **G-1.** Every `teaches` concept has exactly one objective in the lesson (v1). Every objective's concept is in
  `teaches`. *Blocking*: it is structural.
- **G-2.** Every objective has at least one explanation cell whose `concepts` include it, with at least one
  claim citing a span (QM 5.1; ADR-0009). *Blocking.*
- **G-3.** Every objective at level `apply` or above has at least one practice node (`illustrates` or
  `practises`). Objectives at `remember` or `understand` may have none (*chosen*; constructive alignment). *Report*
  in the slice.
- **G-4.** Every objective has at least 2 machine-graded `check` items that assess its concept (ADR-0041;
  OLI's 2-opportunity model). *Blocking*: ADR-0041 already requires it.
- **G-5.** Every item, lab and worked example names at least one concept, and every named concept is in `teaches`
  or in its `requires` closure (no orphan practice). Pretest and check items name exactly one concept, which is in
  `teaches` (ADR-0041). *Report* for labs; *blocking* for items.
- **G-6, order (4C/ID; Merrill).** For each objective, the first counted `check` item comes after at least one
  explanation of it and, if G-3 applies, after one practice node. Within the practice nodes the roles appear in
  the order worked → completion → predict → independent, where present (Renkl backward fading). Pretest items and
  `predict` items are exempt: problem-before-instruction is allowed (Sinha & Kapur 2021, g = 0.36). *Report.*
- **G-7.** Caps: `teaches` ≤ 10 and check items ≤ 20 (ADR-0041); practice nodes per objective ≤ 4 (*chosen*, a
  cost bound). *Blocking.*

**Across the course** (computed over the lessons compiled so far):
- **G-8.** `requires` is acyclic (SRV-KB INV-KB-1). Already enforced.
- **G-9.** For every lesson L and concept c in `teaches(L)`, every concept c requires is taught in L or an earlier
  lesson, or is marked `assumed`: a prerequisite from outside the course and a candidate for the deferred
  placement pretest. A violation is reported at G2 and changes no order (ADR-0041 Decision 4: the G1 order is
  unchanged). *Report.*
- **G-10.** No orphan concept: every approved concept is taught by some lesson, required by a taught concept, or
  marked `assumed`. *Report.*
- **G-11.** Every project milestone applies at least one concept taught in or before its lesson, and builds on the
  previous milestone. *Later*, with the project node.

**Alignment truth** (adversarial review rubric; a model reads the lesson in a fresh context):
- Does each check item test its objective *at the stated level*, and could it be answered by surface matching?
- Does each lab practise the verb the check item tests (constructive alignment)?
- Is the worked example correct, and does the completion problem leave out the *last* step (backward fading)?

Findings are ordinary review findings: blocking ones loop, non-blocking ones become `open` cells (FR-PIPELINE-10).

### 4.5 Emission, verification and approval in the pipeline

| Step | What happens to the graph | Cost |
|---|---|---|
| `draft` | The drafter emits `objectives`, cell `concepts` and `role` facets, item `concepts` (ADR-0041) and `teaches` (derived). `con:` ids are matched against the registry by id or alias (FR-KB-4 `resolve`); unknown ids become new concepts in the lesson's batch | Extra output tokens; unmeasured |
| `rules` | `course_graph` on this lesson plus the registry; G-1 … G-7 (blocking or report); G-9 and G-10 against the lessons compiled so far | $0 (code) |
| `lab_verification` | Unchanged; also confirms that `role: completion` labs fail before the learner's step and pass with the reference step (two runs) | Kernel time |
| `fact_check` | Unchanged: claims in explanations; constructed examples are exempt but must not contain uncited factual claims | — |
| `adversarial_review` | The alignment-truth questions in its rubric | A longer rubric; unmeasured |
| `prerequisites` (ADR-0041) | Adds `requires` from `teaches` concepts; later also `contrasts` candidates | Measured by `V.spike.prerequisites-cost` |
| G2 | The owner sees, for the lesson: (1) the SRV-KB batch (new concepts, aliases, edges with sources, `dropped`, `restored`) and (2) an **alignment matrix**, one row per objective with columns explanation, example, completion, independent lab, check items (count), recall. A missing cell shows in red, and G-9 and G-10 are listed. Approving the lesson approves its alignment edges; approving the batch approves the knowledge edges (FR-KB-6) | Owner time; the matrix is the "curriculum map" of QM reviews |

A hand-built illustration of the metadata (no book text; ids from ADR-0039's example domain):

```yaml
# notebook metadata.reader (sketch, not a schema)
teaches: [con:hmac, con:hardened-derivation]          # derived from objectives
objectives:
  - { id: obj:L02:1, concept: con:hmac, level: apply,
      statement: "Compute an HMAC-SHA512 child key from a parent key and index" }
  - { id: obj:L02:2, concept: con:hardened-derivation, level: understand,
      statement: "Explain why a hardened index cannot be derived from an extended public key" }
# cell metadata.reader (sketch)
- { kind: explain, concepts: [con:hmac], claims: [...] }
- { kind: lab, role: worked,     concepts: [con:hmac], asserts: [...] }
- { kind: lab, role: completion, concepts: [con:hmac], asserts: [...] }
- { kind: check, items: [ { id: q1, concepts: [con:hmac], answer: {type: number, ...} }, ... ] }
```

## 5. The rhythm: per lesson and per course

### 5.1 Per lesson (one study day, 60 minutes, ADR-0010)

The workflow steps are ADR-0041 Decision 9's constant. Roles are the facets proposed in section 4.

| # | Step (ADR-0041 workflow) | Cell kind and role | Evidence | Course analogue |
|---|---|---|---|---|
| 0 | Entry: due re-checks (≤ 5) and recall cards | `check` items re-served, `recall` | Retrieval g = 0.50–0.61 (Rowland 2014; Adesope et al. 2017); spacing (Cepeda et al. 2006); ADR-0010's two-minute entry action | CS61A lab-opening quiz (a variant of homework) |
| 1 | start: pretest on `teaches`, key shown after | `diagnostic` | Pretested items g = 0.54 (St. Hilaire et al. 2024) | 6.006 PS0, CS229 Pset0 (course level) |
| 2 | explain: objectives stated, route, explanation (concrete first) | `route`, `explain`, `tradeoff`, `changed`, `erratum` | Supportive information before tasks (4C/ID); concreteness fading is a heuristic (Fyfe et al. 2014) | Lecture, reading |
| 3 | explain → practice: worked example | `lab` `role: worked` (or `explain`) | g = 0.48 (Barbieri et al. 2023) | Lecture examples (CS61A: "focus on examples") |
| 4 | practice: completion problem (last step blank) | `lab` `role: completion` | Backward fading (Renkl et al. 2002; Atkinson, Renkl & Merrill 2003) | Section, recitation, lab |
| 5 | practice: predict then run | `lab` `role: predict` (choice or number, uncounted) | Unlocking: −79% clarification questions (Basu et al. 2015); problem-first g = 0.36 (Sinha & Kapur 2021) | CS61A WWPD and unlocking |
| 6 | practice: independent lab | `lab` `role: independent` | Doing ≫ reading (Koedinger et al. 2015, correlational); OLI Learn by Doing | Homework, problem set |
| 7 | check: hint-free, ≥ 2 items per concept, tutor closed | `check` | Mastery checks (Kulik et al. 1990); answer-giving AI harms unassisted performance (Bastani et al. 2025) | OLI Did I Get This; quizzes |
| 8 | review: diagnosis, route actions, recall scheduled | job `learner.diagnose` | Task-directed feedback (Kluger & DeNisi 1996; Hattie & Timperley 2007) | Office hours, correctives in mastery learning |

Not every objective gets steps 3–6. G-3 requires practice only for `apply` and above, and G-7 caps practice
nodes per objective at 4. A conceptual lesson may be steps 0–2 and 7–8 only, which is also how 6.042's reading days
work.

### 5.2 Per course

- **Spacing across days** is already ADR-0041's re-checks (≥ 1 day; a doubling interval for `mastered`) plus FSRS
  recall. Nothing new is needed.
- **Interleaving** confusable concepts *inside review sessions only*, through `contrasts` edges (Brunmair &
  Richter 2019, g ≈ 0.42 for similar categories, weak for expository text). This needs the `contrasts` relation, so
  it is later.
- **A project spine** (4C/ID task classes; CS144, CS61A, CS231n). For a book course, one whole task built across
  the course:
  - a milestone every 5–6 lessons (*chosen*: about 4 milestones for the 23-lesson pilot, the order of CS231n's
    proposal + 3 milestones and CS61A's 4 projects);
  - each milestone is the lesson's independent lab and reuses the previous milestone's code, as CS144's
    checkpoints do;
  - support fades within a task class: the first milestone of a class is a completion problem, the next ones
    independent.

  This is the largest structural gap against the surveyed courses. reader-ai's lessons are cut by characters
  (SRV-PLAN owner decision 3), so the project must be planned *on top of* the cut: a course-level planning step
  that assigns milestones to existing lessons. It cannot reorder them.
- **Course-level checks** (midterm-like): not recommended as a separate artefact. CS61A, CS144 and CS61 show that
  frequent small counted checks plus re-checks do the job, and Khan's rule (mastery needs a later, separate
  assessment) is what ADR-0041's re-check already provides.
- **Time** stays inside the owner's 60 minutes: ADR-0041 review sessions take minutes from study days and move no
  dates. The per-step minutes are unmeasured; `spikes/study-rate` and stage-6 events will give them.

### 5.3 How ADR-0041 learner states adapt the rhythm (route-only)

| State of a concept | What the route does (v1, accepted) | What the graph enables later (deferred by ADR-0041 open question 2) |
|---|---|---|
| `new` | The full sequence | — |
| `learning` | Re-check due ≥ 1 day later | — |
| `gap` | Review session: the concept's check items and recall cards (≤ 10 items) | Serve the concept's *worked* and *completion* nodes again before its check items (still G2-approved content, so C1 holds); then the gap concept's `requires` parents if they are themselves `gap` (KST outer fringe, read backwards) |
| `mastered` | Re-check on a doubling interval | Skip the worked and completion nodes of that objective in later lessons that revisit it (expertise reversal); placement pretest over `assumed` concepts |
| `disputed` | Only the dispute item | — |

Every deferred action is a deterministic selection among already approved nodes using graph edges. That keeps
ADR-0041's C1 (no per-learner content) and its replay rule. It still needs the amendment ADR-0041 itself
anticipates.

## 6. Minimal first slice

**Scope.** $0 model cost beyond a spike that is already planned and owner-run.

1. **Schema.** Add `concepts` (1–5) and `role` (`worked | completion | predict | independent`) to `lab` cells, and
   `concepts` to `explain` cells. Add notebook-level `objectives` with one concept each. Ride on ADR-0041's
   SRV-LESSON rework row 3, which already changes `cell.schema.json` (`check`, `answer`, `concepts`, `teaches`).
   One H2 change instead of two.
2. **Drafter.** One more paragraph in the drafter prompt asking for objectives, cell concepts and roles. This
   rides on ADR-0041's rework row 4, which already changes the drafter to ask for keys and concepts.
3. **Graph view.** `course_graph(...)` as a pure function with property tests:
   - it is deterministic;
   - every edge's ends exist;
   - `teaches` = the set of objective concepts;
   - a notebook with one cell removed loses exactly that cell's edges.

   Its spec path is under a spec that claims it: SRV-PIPELINE's `rules`, or a small new spec.
4. **Rules.** G-1, G-2, G-4 and G-7 blocking: G-4 and G-7 are already ADR-0041's; G-1 and G-2 are structural.
   G-3, G-5 (labs), G-6, G-9 and G-10 report-only.
5. **G2 report.** The alignment matrix as text in the existing G2 report (FR-PIPELINE-8) until the G2 screen
   exists (V.kb-g2-route).
6. **Cost.** Measured inside `V.spike.prerequisites-cost` (two L02 runs of the new drafter prompt). Adding the
   graph fields to the same prompt measures them at no extra spend. The pass rule stays ADR-0041's: ≤ $8 per
   lesson.

**Not in the slice:** the project node and milestones; `contrasts`; adaptive use of worked and completion nodes;
placement. Each needs a proposed ADR (section 8).

## 7. Pre-registered measurement

Fixed before any data; to be reviewed by deep-reviewer with the spec. Compile pipeline verification is a complex
area under AGENTS.md.

### 7.1 Compile quality (available first, owner-free apart from labelling)

- **Design.** Within `V.spike.prerequisites-cost`'s two L02 runs, plus two more lessons when the drafter revision
  compiles them in normal use.
- **Primary measure: full-chain coverage.** The share of objectives that satisfy G-2, G-4 and, where it applies,
  G-3, computed by code on the final revision.
- **Secondary measures.**
  - The number of adversarial-review findings of the alignment kind ("item does not test its objective",
    "surface-matchable") per lesson.
  - Edge precision: the owner labels 30 randomly sampled alignment edges (item → concept, lab → concept) as right
    or wrong at G2, about 10 minutes.
  - Cost delta against ADR-0041's drafter without graph fields, when the spike has both.
- **Decision rule.**
  - Make G-3 and G-5 blocking if, on both L02 runs, coverage ≥ 0.9 (*chosen*) and the 95% Wilson lower bound
    of edge precision is ≥ 0.8. At n = 30 that needs at least 29 of 30 correct (lower bound 0.83; 28 of 30 gives
    0.79, the same arithmetic as ADR-0041's learner-rules).
  - Keep them report-only if coverage is below 0.9 but precision passes: the drafter misses links, but the links
    it makes are right.
  - Drop the role facets if precision fails, and report.
- **What it cannot show:** that learners learn more.

### 7.2 Learner outcomes (stage 6, after learner-rules part 2)

- **Design: within-learner, objectives randomised.** For each lesson, each `apply`-level objective is assigned by
  sha256(objective id, salt) to the *ladder* arm (worked → completion → independent) or the *lab-only* arm (one
  independent lab). Both arms get the same check items. The assignment is in the content, approved at G2, so it
  is route-only for the learner (ADR-0041 C1).
- **Primary outcome:** first-attempt correctness on the objective's `check` items at the end of the lesson.
- **Secondary outcomes:**
  - correctness at the first re-check ≥ 1 day later, reported apart from first exposure (ADR-0041 Consequences);
  - minutes per objective (report only; no rule uses time).
- **Analysis.** Difference in proportions with a Newcombe (Wilson) 95% interval, plus a logistic model with a
  lesson random intercept as a sensitivity analysis.
- **Power, stated honestly.** About 23 lessons at an assumed 2–3 `apply` objectives per lesson gives about 25–35
  objectives per arm. A difference near Barbieri's g = 0.48 needs about 70 per arm for 80% power. The pilot is an
  **estimate, not a test**, as in the skills note.
- **Decision rule.**
  - Keep the ladder for all `apply` objectives if the interval's lower bound is above −0.10 (no evidence of harm)
    and the point estimate is ≥ +0.05.
  - Drop it if the upper bound is below 0.
  - Otherwise extend data collection to a second course.
- **Collision with `principle-pair`.** The skills note's experiment also randomises concepts. Run the two
  sequentially, or factorially with independent salts and pre-registered main effects only (open question 4).
- **Validation by data (KLI), $0, report only.** Per concept, the error rate by opportunity number from
  `learner_events`. A concept whose curve is flat or rises over ≥ 4 opportunities is flagged as a candidate
  wrong split or bad item for the owner. This is DataShop's KC-model check, done by code.

## 8. Conflicts and ADR work this implies

| Change | Accepted ADR it touches | Handling |
|---|---|---|
| Notebook `objectives`; `concepts` and `role` facets on `lab` and `explain` | ADR-0004 (key fields per kind), ADR-0041 Decision 1 (`teaches` only) | A proposed ADR amending ADR-0004 and ADR-0041. It can be bundled with the learner-rules amendment that `docs/progress.yaml` already anticipates (`served_as`, re-check budget) and with the skills note's A7, so one review covers them |
| Constructed worked examples and completion problems | ADR-0009 "every claim cites a span"; rules `claim_uncited`, `explain_without_claims` | A marker for constructed text (shared with the skills note's `principle-pair`); factual statements inside it still cite spans; lab verification checks the code |
| `contrasts` relation | ADR-0039 L3 as amended by ADR-0041 (only `requires` added) | Proposed ADR; SRV-KB gains a symmetric edge table, not cycle-checked |
| Project and milestones | ADR-0004 (kinds, course index), SRV-PLAN (deterministic cut, owner decision 3), ADR-0005 cost | Proposed ADR plus a planning-cost spike; milestones are placed on existing lessons, never reorder them |
| Serving worked or completion nodes again for `gap`; skipping them for `mastered`; placement | ADR-0041 Decision 6 (two actions only), Decision 7 (placement deferred), open question 2 | Wait for learner-rules part 2, as the owner decided on 2026-12-04 |
| Counting lab outcomes toward mastery | ADR-0041 Decision 3 | Not proposed: labs stay `lab_run` events |
| Mastery ES ≈ 0.52 citation | ADR-0041 Context and rejected option C3 | Re-check the primary source; correct the citation in the next ADR touching ADR-0041 if it does not hold |

## 9. Open questions for the owner

1. **Objective as a node.** Do you want explicit objectives (verb plus level, one concept each in v1) shown at G2,
   or is `teaches` plus the alignment matrix by concept enough? This note recommends objectives: they are what
   constructive alignment and QM check, and they cost one sentence per concept.
2. **Course project.** Should a course carry a project spine (about 4 milestones over 23 lessons), planned once
   after G1 on top of the character-based cut? It is the largest gap against Stanford, Berkeley and Harvard
   courses, but it needs a proposed ADR and a planning-cost spike.
3. **Blocking or report.** Which rules should block a compile from the start? This note proposes G-1, G-2, G-4
   and G-7, with the rest report-only until section 7.1 has data.
4. **Two experiments on one learner.** Run the ladder experiment and `principle-pair` one after the other, or
   together with independent randomisation?
5. **The `contrasts` relation.** Is interleaved discrimination in review sessions worth a new registry relation
   now, or after the first course's re-check data?
6. **External prerequisites.** Should concepts the book assumes (`assumed`) be collected for a later placement
   pretest, or simply shown at G2?

## Sources

All accessed 2026-12-04 unless stated.

Courses:
- Stanford CS106A: https://web.stanford.edu/class/cs106a/ ; syllabus (Summer 2026): https://web.stanford.edu/class/archive/cs/cs106a/cs106a.1268/syllabus
- Stanford CS106B: https://web.stanford.edu/class/cs106b/
- Stanford CS229: https://cs229.stanford.edu/ ; projects (Fall 2020): https://cs229.stanford.edu/projects_fall2020.html
- Stanford CS231n: https://cs231n.stanford.edu/ ; https://cs231n.stanford.edu/assignments.html ; https://cs231n.stanford.edu/project.html
- Stanford CS144: https://cs144.github.io/
- Harvard CS50x: https://cs50.harvard.edu/x/ ; Problem Set 1: https://cs50.harvard.edu/x/psets/1/ ; CS50 College syllabus (Fall 2026): https://cs50.harvard.edu/college/2026/fall/syllabus/
- check50: https://cs50.readthedocs.io/projects/check50/en/latest/check_writer/ ; style50: https://cs50.readthedocs.io/style50/
- Harvard CS61: https://cs61.seas.harvard.edu/site/2026/CourseDescription/
- MIT 6.006 (Spring 2020): https://ocw.mit.edu/courses/6-006-introduction-to-algorithms-spring-2020/pages/syllabus/ ; calendar: https://ocw.mit.edu/courses/6-006-introduction-to-algorithms-spring-2020/pages/calendar/
- MIT 6.042J (Spring 2015): https://ocw.mit.edu/courses/6-042j-mathematics-for-computer-science-spring-2015/pages/syllabus/
- MIT 6.0001 (Fall 2016): https://ocw.mit.edu/courses/6-0001-introduction-to-computer-science-and-programming-in-python-fall-2016/pages/syllabus/
- Berkeley CS61A (Fall 2026): https://cs61a.org/fa26/ ; https://cs61a.org/fa26/syllabus/ ; https://cs61a.org/fa26/labs/lab01/
- Basu, Wu, Hou & DeNero 2015, *Problems Before Solutions*, L@S, doi:10.1145/2724660.2724679
- Bier, Lip, Strader, Thille & Zimmaro 2014, *An Approach to Knowledge Component/Skill Modeling in Online Courses*: https://research.google/pubs/an-approach-to-knowledge-componentskill-modeling-in-online-courses/
- Koedinger, Kim, Jia, McLaughlin & Bier 2015, *Learning is Not a Spectator Sport*, L@S, doi:10.1145/2724660.2724681
- Lovett, Meyer & Thille 2008, JIME, doi:10.5334/2008-14
- Coursera, *How to Integrate Mastery Learning into Course Design* (2019): https://blog.coursera.org/how-to-integrate-mastery-learning-into-course-design ; https://blog.coursera.org/courseras-commitment-to-learning-how-we-support-skill-development/
- edX MOOC Development Checklist: https://courses.edx.org/c4x/edX/edX101/asset/edX_MOOC_Development_Checklist-a11y.pdf ; Open edX course outline: https://docs.openedx.org/en/open-release-sumac.master/educators/concepts/open_edx_platform/outline_studio_lms.html

Frameworks:
- Wiggins & McTighe, *Understanding by Design*; McTighe's research list: https://jaymctighe.com/wp-content/uploads/2025/11/UbD-Research-Studies.docx-11.25.25.pdf
- Biggs 1996, Higher Education 32, doi:10.1007/BF00138871 ; Wang et al. 2013, doi:10.1080/02602938.2012.658018
- Krathwohl 2002, *A Revision of Bloom's Taxonomy*, Theory Into Practice 41(4); Fink, integrated course design: https://ut.edu/content/dam/ut/uploadedFiles/Academics/TeachingGuild/integrated_course_design.pdf
- Kulik, Kulik & Bangert-Drowns 1990, doi:10.3102/00346543060002265 ; Bloom 1984, doi:10.3102/0013189X013006004 ; von Hippel 2024: https://www.educationnext.org/two-sigma-tutoring-separating-science-fiction-from-science-fact/ ; Nickow, Oreopoulos & Quan 2020, NBER w27476
- Koedinger, Corbett & Perfetti 2012, doi:10.1111/j.1551-6709.2012.01245.x ; Koedinger, Stamper, McLaughlin & Nixon 2013, doi:10.1007/978-3-642-39112-5_43 ; DataShop KC models: https://zion.andrew.cmu.edu/help?page=kcm
- Knowledge spaces: Falmagne et al., https://arxiv.org/pdf/1511.06757 ; Fang, Ren, Hu & Graesser 2019, doi:10.1080/01443410.2018.1495829 ; Sun et al. 2021, doi:10.1080/19477503.2021.1926194
- van Merriënboer, Kirschner & Frèrejean, *Ten Steps to Complex Learning*; Costa, Miranda & Melo 2022, doi:10.1007/s10984-021-09373-y
- Barbieri et al. 2023, doi:10.1007/s10648-023-09745-1 ; Renkl & Atkinson 2003, Educ. Psychol. 38 ; Atkinson, Renkl & Merrill 2003, J. Educ. Psychol. 95 ; Kalyuga et al. 2003, Educ. Psychol. 38(1) ; Kalyuga 2007, doi:10.1007/s10648-007-9054-3
- Merrill 2002, doi:10.1007/BF02505024 ; Gagné's nine events: https://www.niu.edu/citl/resources/guides/instructional-guide/gagnes-nine-events-of-instruction.shtml
- Mislevy, Almond & Lukas 2003, ETS RR-03-16: https://files.eric.ed.gov/fulltext/ED483027.pdf

Graph models and standards:
- OLI learning objectives and skills: https://olihelp.freshdesk.com/support/solutions/articles/32000023904-what-are-learning-objectives-and-skills- ; sub-objectives: https://olihelp.freshdesk.com/support/solutions/articles/32000033141-how-to-add-objectives-and-sub-objectives ; analytics: https://olihelp.freshdesk.com/support/solutions/articles/32000026089-course-data-analytics
- Torus developer docs: https://simon-initiative.github.io/oli-torus/overview-1.html
- Khan Academy mastery: https://support.khanacademy.org/hc/da/articles/360007253831-What-is-self-paced-Mastery
- 1EdTech CASE v1.1 information model: https://www.imsglobal.org/sites/default/files/spec/case/v1p1/information_model/caseservicev1p1_infomodelv1p0.html
- schema.org `teaches`: https://schema.org/teaches ; AlignmentObject: https://schema.org/AlignmentObject ; LRMI 1.1: http://wiki.creativecommons.org/LRMI/Properties/1.1/AlignmentObject
- IEEE 1484.20.3-2022: https://standards.ieee.org/ieee/1484.20.3/10749/
- Learning Commons knowledge graph: https://docs.learningcommons.org/knowledge-graph/entity-and-relationship-reference/learning-components
- Quality Matters rubric (as quoted by Indiana University): https://ooe.iu.edu/program-support/quality-matters/qm-rubric.html
- Pan, Li, Li & Tang 2017, ACL: https://aclanthology.org/P17-1133/ ; Yang et al. 2024, arXiv 2402.14293 ; ESCO-PrereqSkill, arXiv 2507.18479

Learning science reused from earlier notes (sources there): retrieval, pretests, spacing, feedback (docs/research/learning-requirements-2026-12.md); interleaving, productive failure, concreteness fading, Bastani et al. 2025 (docs/research/learning-skills-abstraction-2026-12.md).

Repository: ADR-0004, ADR-0009, ADR-0010, ADR-0015, ADR-0039, ADR-0041; SRV-KB, SRV-LESSON, SRV-PIPELINE, SRV-PLAN; `server/src/reader/pipeline/stages.yaml`; `spec/fixtures/SRV-LESSON/cell.schema.json`; `docs/progress.yaml` (V.spike.prerequisites-cost, V.spike.learner-rules, V.kb-registry-slice, V.kb-g2-route).
