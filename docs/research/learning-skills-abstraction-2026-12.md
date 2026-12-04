# Learning skills that push toward abstraction: survey, catalogue, first slice (2026-12-04)

Input: the owner's request (2026-12-04, paraphrased from Russian): study the `learn` skill and similar ones;
the hub is largely made of skills; take the existing ones and point them at one goal, a learner who is made to
think more abstractly. This note surveys existing tutoring skills and the learning science on abstraction and
transfer, maps reader-ai's current implicit skills, proposes a catalogue, and pre-registers a first slice. It
decides nothing: ADRs, spec approval and priorities follow AGENTS.md.

Repository state read: V/wave3 in `reader-ai-kl-run` (ADR-0041 accepted 2026-12-04; SRV-TUTOR answer-v3;
`pipeline/stages.yaml`; `prompts/draft.v1.md`; `docs/research/learning-requirements-2026-12.md`;
`spikes/learner-rules` part 1 result in `docs/progress.yaml`). No model call was made for this note.

## 0. Summary and recommendation

1. **What to take from existing skills.** All the good ones (Anthropic `learn`, Claude learning mode, OpenAI
   study mode, LearnLM, Khanmigo, Matt Pocock's `teach` and `grilling`, the owner's `fintech-highload-tutor`)
   share one idea: the learner does the thinking, the tutor holds back the answer and gives one scaffold per
   turn. None of them targets *abstraction* explicitly; the closest move is `learn`'s "reflective pause"
   ("summarize back, predict what changes, invent your own example"). Their weak point is the same one
   ADR-0041 already guards against: a model judging whether the learner understood.
2. **What the science says moves abstraction and transfer.** Comparing two cases that share a structure
   (Gentner et al. 2003; Alfieri et al. 2013, d ≈ 0.50), stating the principle *after* the comparison
   (Alfieri moderators), two analogs instead of one (Gick & Holyoak 1983), self-explanation, especially
   menu-based "which principle justifies this step" (Bisra et al. 2018, g = 0.55; Atkinson, Renkl & Merrill
   2003), concreteness fading (Fyfe et al. 2014), interleaving confusable categories (Brunmair & Richter 2019,
   g ≈ 0.42), problem solving before instruction (Sinha & Kapur 2021, g = 0.36), and teaching others
   (Kobayashi 2019, g = 0.35–0.56). Far transfer is the hardest outcome and is often not reached
   (Atkinson et al. 2003; Barnett & Ceci 2002).
3. **The hub as skills.** reader-ai already *is* a composition of skills, declared as data: seven compile
   stages, the tutor's grounded answer, ADR-0004/0041 cell kinds, and ADR-0041's rule-based diagnosis and
   route. The proposal is a catalogue of eleven abstraction skills (section 4), each a *declared move*: a
   trigger, a cell or prompt fragment, a machine grader, and a measure. Most of them are compile-time content
   (cells and check items approved at G2), not live model behaviour, which keeps them inside ADR-0041
   (rules decide, the route adapts, no model grades) and SRV-TUTOR's grounding.
4. **Packaging.** Inside the app, a skill is a row in a `skills.yaml` that code selects by trigger; it is not
   an Agent SDK model-invoked skill, because SDK skills are model-invoked, filesystem-loaded and need the
   Skill tool and extra turns (Claude Code docs, fetched 2026-12-04), which the one-call, no-tool tutor
   (SRV-TUTOR FR-TUTOR-7) deliberately avoids. The same rows export as a `SKILL.md` pack for the roadmap's
   "Bring your own agent" epic.
5. **First slice.** One compile skill, **`principle-pair`**: for each concept a lesson `teaches`, the drafter
   writes two short cases with different surface features that share the concept's structure, a
   comparison prompt, the principle revealed after the attempt, and two machine-graded check items:
   one *principle* item (pick the principle that explains both) and one *far-case* item (apply it to a third,
   surface-different case). Measured by a pre-registered within-learner comparison over concepts (section 6),
   plus a $-bounded compile-cost spike before any spec is approved.

## 1. What "skill" means here

- **Agent Skills (Anthropic).** A folder with `SKILL.md` (YAML frontmatter `name`, `description`; Markdown
  instructions; optional resources). Metadata is always in context; the body loads when the model invokes the
  skill. In the Agent SDK, skills are "defined as filesystem artifacts", "model-invoked", loaded through
  `settingSources`, scoped by the `skills` option, and "the SDK doesn't provide a programmatic API for
  registering them" ([Agent SDK skills](https://code.claude.com/docs/en/agent-sdk/skills), fetched
  2026-12-04). Official examples: [github.com/anthropics/skills](https://github.com/anthropics/skills)
  ("many skills in this repo are open source (Apache 2.0)"); its README lists no education skill.
- **In reader-ai, a skill is a declared move**, the way `stages.yaml` declares compile stages (ADR-0009) and
  ADR-0041 Decision 9 declares the lesson workflow: who triggers it, what it shows or asks, how the answer is
  graded, and what it is allowed to change. AGENTS.md's "declarative style: data plus functions over it"
  applies.

## 2. Existing tutoring skills and products

Local skills were read in full; nothing is copied into the repository beyond short attributed quotes. The
`learn` skill ships with an Apache 2.0 `LICENSE.txt`.

| Skill / product | What it does | Evidence base | Failure modes | What to take |
|---|---|---|---|---|
| **`learn`** (Anthropic skill, synced to `~/.claude/skills/synced/.../learn`) | "The goal is not to answer the learner's question but to help them be able to answer it themselves." Diagnose first with one calibrating question; each turn one question plus one scaffold; moves: guided discovery, direct explanation, worked parallel example, inline visual, reflective pause ("summarize back, predict what changes if a parameter changes, or invent their own example"); separate impatient from stuck; academic integrity rules | Cites "research finds that dialogue without diagnosis produces more engagement and no more learning" without a reference | Its own list: over-questioning, answers hidden in hints, visuals that give the answer, false praise. It decides by itself when the learner "explains it back correctly", which is a model judging understanding | The one-question-one-scaffold rhythm; the reflective pause as the abstraction hook; "diagnose before you teach" (ADR-0041's pretest already does this by rule) |
| **Claude learning mode** (Claude for Education, 2025-04-02; later for all users; Claude Code "Learning" and "Explanatory" output styles) | Socratic questions ("How would you approach this problem?") instead of answers; Claude Code's Learning style leaves `TODO(human)` parts for the user | Product announcement, no published outcome study found ([Anthropic, 2025-04-02](https://www.anthropic.com/news/introducing-claude-for-education); [Engadget](https://engadget.com/ai/anthropic-brings-claudes-learning-mode-to-regular-users-and-devs-170018471.html)) | Learner can switch it off; no measured effect | Completion tasks (leave the last step to the learner) map to faded worked examples |
| **OpenAI study mode** (2025-07-29) | Custom system instructions "written with teachers, scientists, and pedagogy experts": Socratic questions, hints, self-reflection prompts, knowledge checks | No outcome data at launch; study with Stanford SCALE announced ([OpenAI](https://openai.com/index/chatgpt-study-mode/); [TechCrunch](https://techcrunch.com/2025/07/29/openai-launches-study-mode-in-chatgpt)) | One click back to plain answers; "may lead to occasional inconsistencies" (OpenAI) | Prompt-only pedagogy is fragile; reader-ai's equivalent should be content plus rules |
| **LearnLM / Google pedagogical framework** | Five principles: inspire active learning, manage cognitive load, adapt to the learner, stimulate curiosity, deepen metacognition | Jurenka et al., [arXiv 2407.12687](https://arxiv.org/abs/2407.12687) (v4 2025-12-02): educators and learners preferred LearnLM-Tutor over prompted Gemini; preference, not learning gains; [framework PDF](https://services.google.com/fh/files/misc/googlespedagogicalframework.pdf) | Rubric evaluations of tutor turns, not learner outcomes | Evaluation-driven loop: per-move rubrics for compile review, outcome measures for learners |
| **Khanmigo** | Socratic math tutor; keeps learners at the "Goldilocks" edge; a separate system checks calculations | Khan blog posts: long prompts made the model "randomly ignore different parts"; structured learning history gave a small gain in next-item correctness; problem-type examples in the prompt showed no effect ([Khan blog](https://blog.khanacademy.org/khan-academys-7-step-approach-to-prompt-engineering-for-khanmigo); [learnings](https://blog.khanacademy.org/?p=21314)) | Promotional sources; arithmetic errors needed a separate checker | Short prompts per move; a code checker for numbers (reader-ai's lab asserts already do this) |
| **GPT Tutor vs GPT Base** (Bastani et al., PNAS 2025) | Field experiment, ~1,000 high-school students | Practice scores +48% (Base) / +127% (Tutor); unassisted exam −17% for Base, no difference for Tutor; students overestimated their learning ([doi:10.1073/pnas.2422633122](https://ideas.repec.org/a/nas/journl/v122y2025pe2422633122.html)) | Answer-giving AI harms later unassisted performance; guardrails only remove the harm | Grade without the tutor present (ADR-0041's check cell does); never let practice scores stand in for learning |
| **MathDial** (Macina et al., EMNLP Findings 2023) | Tutoring dialogue dataset | ChatGPT asked to tutor "directly reveals the solution 66% of times" ([arXiv 2305.14536](https://arxiv.org/abs/2305.14536)) | Telling instead of scaffolding is the default LLM behaviour | Do not rely on a prompt to withhold; withhold by UI (keys hidden until the attempt, ADR-0041) |
| **Harvard PS2 AI tutor** (Kestin et al., Sci. Rep. 2025) | Course-specific AI tutor built on research-based design, crossover RCT against in-class active learning | d ≈ 0.63 by linear regression (authors: underestimate from a ceiling), N = 142 / 174 ([PMC12179260](https://pmc.ncbi.nlm.nih.gov/articles/PMC12179260/)) | One course, Harvard students, short term | Structured, pre-authored lesson scaffolds plus an AI tutor can work; the design, not the chat, carries the effect |
| **Matt Pocock `teach`** (plugin cache, mattpocock-skills 1.3.1) | Stateful teaching workspace: `MISSION.md`, lessons, reference sheets, learning records; separates "fluency strength" from "storage strength"; retrieval, spacing, interleaving; quiz options of equal length | Cites desirable difficulties; no outcome data | Model-judged zone of proximal development; no grading beyond quizzes | The mission (why the learner studies) as the source of far cases; equal-length options as a check-item authoring rule |
| **Matt Pocock `grilling` / `grill-me`** | "Interview the user relentlessly", rounds over a decision tree, one recommended answer per question | None (design method) | Not a learning method; can feel adversarial | Useful for the owner at G1/G2 (stress-test a plan or a principle statement), not for learners |
| **`fintech-highload-tutor`** (owner's own) | Map first, then one layer at a time; one question per turn; every "wrong" comes with a number; tracks the learner's weak spots and re-checks them | Encodes the owner's preferences | Weak spots tracked by the model in prose | The owner wants numeric proof and re-checks of weak spots: this is ADR-0041's re-check rule, done by code |
| **Feynman technique / explain-back** | Explain a concept in plain words, find gaps, simplify | No direct trials of the named technique found; the mechanism is self-explanation and learning-by-teaching (section 3) | Free text needs a grader; self-assessment is miscalibrated (Bastani et al.) | Keep as self-graded (`answer.type: self`) with a key; never counted |
| **Flashcard / SRS skills** (Anki-style generators, `learn`'s resource creation) | Generate cards; schedule by SM-2/FSRS | Retrieval g = 0.50–0.61, spacing (note 2026-12, section 2) | Cards of isolated facts train recall, not abstraction | SRV-RECALL already plans FSRS; add *principle* cards (front: two cases, back: the shared principle) |

## 3. Learning science for abstraction and transfer

| Mechanism | Evidence | Design consequence |
|---|---|---|
| **Analogical comparison / contrasting cases** | Comparing two negotiation cases beat studying the same cases separately; teams that analysed separately were no better than no training (Gentner, Loewenstein & Thompson 2003, J. Educ. Psychol. 95(2), [eScholarship](https://escholarship.org/content/qt75d3z32s/qt75d3z32s.pdf); Loewenstein, Thompson & Gentner 2003, AMLE). Meta-analysis: 57 experiments, 336 tests, d ≈ 0.50; moderators: the comparison's objective, *principle given after* comparison better than before, *finding similarities* better than similarities and differences, content, test lag (Alfieri, Nokes-Malach & Schunn 2013, Educ. Psychol. 48(2), doi:10.1080/00461520.2013.775712; d value from secondary copies, the abstract was not re-fetched) | Two cases, explicit prompt "what do both share", principle revealed after the attempt |
| **Schema induction from two analogs** | One story with a stated principle or diagram rarely transferred; the same aids "proved highly beneficial when paired with two" (Gick & Holyoak 1983, Cogn. Psychol. 15(1), [Deep Blue](https://deepblue.lib.umich.edu/items/196ea13e-fb69-4a74-a6f9-864c81aed465)) | One example per concept is not enough for abstraction; two with different surfaces is the minimum |
| **Self-explanation** | g = 0.55 over 69 effects; prompt type moderates (interrogative ≈ 0.56, imperative ≈ 0.40, predirected ≈ 0.70; moderators from a secondary summary) (Bisra et al. 2018, Educ. Psychol. Rev. 30, doi:10.1007/s10648-018-9434-x) | Ask *why* per step; menu-based ("which principle justifies this step?") is machine-gradable |
| **Worked examples → completion → problems (fading)** | Backward fading plus prompts to name the principle behind each step fostered near transfer reliably, far transfer not reliably (Atkinson, Renkl & Merrill 2003, JEP 95(4)) | Faded lab cells (learner writes the last step, asserts grade it); principle items for each step; do not promise far transfer |
| **Concreteness fading** | Concrete → pictorial → symbolic, faded explicitly; reviewed for maths and science (Fyfe, McNeil, Son & Goldstone 2014, Educ. Psychol. Rev. 26(1), doi:10.1007/s10648-014-9249-3); later work questions how broadly the sequence applies (Educ. Psychol. Rev. 2020, doi:10.1007/s10648-020-09581-7) | A compile rule: each taught concept has a concrete instance (lab or worked case) before its general statement. A heuristic, not a guarantee |
| **Interleaving** | g ≈ 0.42; stronger when categories are similar to each other and items within a category vary; weak or negative for expository texts and words (Brunmair & Richter 2019, Psychol. Bull. 145(11), [PubMed](https://pubmed.ncbi.nlm.nih.gov/31556629/)) | Interleave *discrimination* items between confusable concepts in review sessions; not for prose reading |
| **Problem solving before instruction (productive failure)** | g = 0.36 [0.20, 0.51], 53 studies; bias-adjusted 0.87; reversed for young children and domain-general skills (Sinha & Kapur 2021, Rev. Educ. Res.) | A "predict before you read" item on the lesson's core problem; ADR-0041's pretest already sits there |
| **Learning by teaching** | Preparing to teach g = 0.35, teaching after preparing g = 0.56, larger when interactive (Kobayashi 2019, Jpn. Psychol. Res., doi:10.1111/jpr.12221); 2024 update g = 0.27 over 39 studies | Explain-back to the tutor is plausible but free text; self-graded only |
| **Engagement modes (ICAP)** | Interactive > Constructive > Active > Passive predicted learning (Chi & Wylie 2014, Educ. Psychol. 49(4)); contested boundary conditions | Every abstraction skill must require the learner to *produce* something (a choice with a reason, a prediction, a mapping) |
| **Retrieval practice and transfer** | Retrieval g = 0.50–0.61; transfer d ≈ 0.40 (Pan & Rickard 2018) (note 2026-12, section 2) | Principle items in re-checks give spaced retrieval of the abstraction itself |
| **Far transfer** | A single effect size for far transfer is "misguided"; distance has content and context dimensions (Barnett & Ceci 2002, Psychol. Bull. 128(4), [PubMed](https://pubmed.ncbi.nlm.nih.gov/12081085/)) | Label each far case by what differs (domain, context, representation); report results per label |

Two caveats. Most effects are lab studies with students over hours, not a professional over a 23-lesson
course. And "think more abstractly" as a general trait is not trained by these methods; they build
abstract *schemas for the taught concepts*, which then transfer within limits (Barnett & Ceci 2002;
note 2026-12 on WM training not transferring).

## 4. The hub as a composition of skills

### 4.1 Skills reader-ai already has (implicit)

| Layer | Skill | Declared in | Grader |
|---|---|---|---|
| compile | `draft` (whole lesson from spans), `rules`, `lab_verification`, `fact_check`, `adversarial_review`, `revise`, `findings` | `server/src/reader/pipeline/stages.yaml`, `prompts/*.v1.md` | code rules, sandbox asserts, model verdicts per claim, fresh-context reviewer |
| compile (planned) | `prerequisites` (requires edges) | ADR-0041 Decision 4 | owner at G2 |
| cell | `diagnostic` (pretest, keyed), `route`, `explain`, `changed`, `erratum`, `tradeoff`, `lab`, `check` (planned), `recall`, `notes`, `open` | `spec/fixtures/SRV-LESSON/cell.schema.json`, ADR-0004, ADR-0041 Decision 1 | choice/number/exact keys; self-grade; asserts |
| tutor | grounded answer: blocks with source aliases and a verified 5–30 word quote; `gaps`; `insufficient` | `server/src/reader/tutor/prompts/answer-v3.md`, SRV-TUTOR INV-TUTOR-2 | code checks ids and quotes |
| learner | concept state, re-checks, gap/mastery, disputes, review sessions, recall scheduling | ADR-0041 Decisions 2–6 (SRV-LEARNER, unspecced) | rules in `learner/rules.yaml` |
| owner | G1 plan approval, G2 publish, review queue | ADR-0009, ADR-0039 | the owner |

None of these asks the learner for the *shared structure* or the *principle*. The `explain` cell states
claims; `tradeoff` names options and why others were rejected (closest to abstraction); `recall` cards are
front/back facts; the tutor answers the question asked and, by answer-v3's rule, writes no block that does
not answer it.

### 4.2 Proposed catalogue

Each skill is one row of a proposed `skills.yaml`: `id`, `layer` (compile, cell, tutor, route), `trigger`,
`move`, `abstraction push`, `grading`, `prompt` (versioned file), `schema` (cell or item facet),
`rules` (compile-time checks), `measure`. "Counted" means it can move ADR-0041 concept state (machine-graded
`check` item, first attempt).

| # | Skill | Layer and trigger | Move | Abstraction push | Grading | Conflicts and notes |
|---|---|---|---|---|---|---|
| A1 | **principle-pair** (first slice) | compile; every `teaches` concept | Two short cases with different surface features sharing the concept's structure; prompt "what do both share?"; principle shown after the attempt; then a principle item and a far-case item | Comparison then principle (Alfieri; Gick & Holyoak); far case tests transfer | Principle item: `choice` (distractors are neighbouring concepts' principles and a surface restatement); far case: `choice` or `number`. Both counted `check` items naming the one concept | Cases are exercises, not claims about the book: needs a cell kind or field exempt from claim citation, while the principle statement cites spans. Adds draft output tokens: needs a cost spike under the $8 cap (ADR-0041 Consequences) |
| A2 | **name-the-principle (per step)** | compile; every `lab` and worked example | After a worked step, a menu "which principle justifies this step?" | Self-explanation, menu form (Atkinson et al. 2003; Bisra et al. 2018) | `choice`; counted if it is a `check` item, otherwise recorded only | Cheap; the options come from the lesson's own `teaches` list |
| A3 | **faded worked example** | compile; computational concepts with a lab | Lab with the last step blank; then the last two (backward fading) | Learner must generate the step from the rule | Lab asserts (`lab_run` event); not counted under ADR-0041 (only `answer` events on `check` items count) | Needs `lab_run` outcomes in the event; counting would amend ADR-0041 Decision 3 |
| A4 | **concrete-first ordering** | compile rule; every `teaches` concept | Rule: a concrete instance (lab or worked case) precedes the general `explain` claim | Concreteness fading (Fyfe et al. 2014) | Pipeline `rules` (code), not the learner | Heuristic; may not fit every material (2020 critique); report-only at first |
| A5 | **predict-then-run** | cell; before a lab | Learner predicts the lab's output (number or choice), then runs it | Commits to a model before evidence (PS-I, pretest effect) | `number`/`choice`; uncounted pretest-like, moves `new` → `learning` only | Fits ADR-0041's pretest semantics if placed in `diagnostic` |
| A6 | **discriminate (interleaved)** | route; review sessions with ≥ 2 confusable concepts | Mixed items "which concept applies here?" across concepts that share surface features | Interleaving of similar categories (Brunmair & Richter 2019) | `choice` naming the correct concept; an item must name one concept (ADR-0041), so the item's concept is the correct answer's | ADR-0041 orders re-checks gap → learning → mastered; interleaving reorders *within* a review session only. Confusable pairs need a new registry relation or reuse of shared sectors |
| A7 | **far-case probe in re-checks** | route; a concept's re-check is due | Serve the concept's far-case item instead of the least recently answered item | Delayed transfer test | Counted `check` item | Changes ADR-0041's item choice ("least recently answered"): needs an amendment; the learner-rules part 1 result already proposes amending that ADR (`served_as`) |
| A8 | **principle card** | cell; `recall` | Card front: two cases; back: the shared principle with its citation | Spaced retrieval of the abstraction, not the fact | FSRS rating (self), feeds SRV-RECALL only | No conflict |
| A9 | **tutor abstraction follow-up** | tutor; after a grounded answer on a cell whose concept has a principle item | Code appends one existing principle item from the lesson ("what is the general rule here?") under the answer | Turns a fact lookup into a generalisation attempt | The item's own key; recorded, not counted (it is not a first-attempt check in sequence) | No model change: answer-v3 forbids non-answer blocks, so the item is attached by code outside the model output; zero extra model cost |
| A10 | **explain-back** | tutor or cell; end of lesson, optional | Learner writes the principle in their own words; then sees the key principle and self-grades | Generation (ICAP constructive; learning by teaching) | `answer.type: self`; never counted | Model feedback on the learner's text would be a model judging understanding (ADR-0041 A3 rejected) and learner text in a prompt (injection surface, ADR-0041 B3); deferred |
| A11 | **mission far case** | compile, per course | Far cases drawn from the learner's stated goal (Pocock's `MISSION.md`; e.g. the owner's fintech systems) | Transfer to the context the learner cares about | Same as A1 | Needs a per-course "mission" field; personalised content per learner is ADR-0041 C2 (rejected) unless the course has one learner; for the owner's single-learner courses it is compile-time content |

Skills considered and left out: Socratic dialogue as the main mode (MathDial's 66% reveal rate; prompt-only
pedagogy is unreliable), model-graded free-text explanations (ADR-0041 A3), and `grilling` for learners
(an owner tool at G1/G2).

### 4.3 How a skill is packaged

- **In the app (recommended).** `server/src/reader/learning/skills.yaml` (path illustrative; it needs a spec
  that claims it) lists the rows above. Compile skills add a prompt fragment that the drafter composes into
  `draft.v1.md`'s successor and a `rules` entry that checks the output (for A1: each `teaches` concept has
  two cases, a principle item and a far-case item, options of similar length, the principle cites ≥ 1 span).
  Cell skills are schema facets on `check` items (`facet: principle | far_case | discriminate`), so the
  learner events can report per facet without changing state rules. Route skills are rule entries in
  ADR-0041's `rules.yaml`. Tutor skills are code paths around the unchanged answer call. Code, not the model,
  selects a skill by its trigger: this keeps every decision replayable from the log (ADR-0041 Decision 3).
- **Not as model-invoked SDK skills inside the tutor.** SDK skills load from the filesystem through
  `settingSources`, are "model-invoked", and need the Skill tool (Agent SDK docs, 2026-12-04). The tutor is
  one call with a custom system prompt, thinking off and an output cap (SRV-TUTOR design notes,
  REF-TUTOR-7); a Skill tool turn would add latency, tokens and a non-replayable choice.
- **As a Claude Code skill pack (roadmap "Bring your own agent", v2).** Each row renders to a
  `SKILL.md` (frontmatter `name`, `description` with the trigger; body: the move, the grading rule, and the
  reader-ai MCP tools it reads). Generated from `skills.yaml` by a committed generator (AGENTS.md: generated
  files come from committed generators). The `learn` skill's tone and anti-patterns section are a good
  model for the body; its text is not copied.

### 4.4 Conflicts to resolve before any spec

| Rule | Conflict | Proposed handling |
|---|---|---|
| ADR-0041: graded items name exactly one concept | Comparison and discrimination items involve two concepts | The item names the concept whose principle is the correct answer; distractor concepts go in `detail`-free item metadata, not in `concepts` |
| ADR-0041: only first-attempt `check` answers count; re-check item = least recently answered | Far-case items are harder; counting them changes mastery precision; A7 changes item choice | Count A1's items as ordinary check items (no rule change); report precision per facet in learner-rules; A7 waits for the ADR amending ADR-0041 that learner-rules part 1 already suggests |
| ADR-0041: ≤ 20 check items, ≥ 2 machine-graded per concept, ≤ 10 concepts | A1 adds 2 items per concept: with 10 concepts that is 20 items already | A1's two items *are* the 2 required items for a concept (principle + far case), so the cap holds |
| ADR-0041 C1: route only, no per-learner content | A11 personalises content | Only for single-learner courses, as compile-time content approved at G2 |
| SRV-PIPELINE rules `explain_without_claims`, `claim_uncited`; ADR-0009 "every claim cites a span" | Invented cases and far cases are not in the source | A new field or kind marks exercise text as "constructed, not a claim"; the principle and any factual statement inside the case still cite spans; adversarial review checks that the key follows from the cited principle; numeric keys are checked by a lab where possible |
| SRV-TUTOR answer-v3: "Do not write a block that does not answer the question"; answers from sources only | A9 adds a question | Attached by code after validation, outside the model's blocks |
| ADR-0004 cell kinds | A new kind or facet | A schema change in SRV-LESSON with ADR-0041's pending rework (it already adds `check`); a new kind would need a proposed ADR |
| Cost (ADR-0005, $8 per lesson cap) | A1 enlarges the draft | Measured by a spike before approval (section 5) |
| AGENTS.md complex work | Compile verification stages are a complex area | deep-reviewer approval before the spec is approved |

## 5. Minimal first slice: `principle-pair` (A1), with A9 as an optional zero-cost add-on

**Scope.** Compile-time only, inside ADR-0041's accepted design:

1. Drafter prompt fragment: for each `teaches` concept, write `cases` (2, different surface features,
   ≤ 120 words each, constructed), a comparison prompt, the `principle` (one sentence, citing ≥ 1 span),
   and two `check` items naming that concept with `facet: principle` and `facet: far_case`, each
   machine-graded, options of near-equal length (Pocock's quiz rule), the far case labelled by what differs
   (domain / context / representation, after Barnett & Ceci 2002).
2. UI: cases first, then a free "what do both share?" box (self, uncounted), then the principle revealed,
   then the check items at the lesson's end (Alfieri: principle after comparison).
3. Rules (code): two cases per concept; principle cites a span; items present, keyed, one concept each;
   item cap unchanged.
4. Adversarial review rubric gains two questions: is the far case answerable from the principle alone; can
   the principle item be answered by surface matching.

**Before the spec: a cost spike, `principle-pair-cost`** (AGENTS.md: numbers measured in `spikes/`). Two runs
of the drafter with the fragment on L02, as ADR-0041's `prerequisites-cost` does. Pass iff the measured first
pass plus three loops at the per-loop cost plus `prerequisites` stays ≤ $8 per lesson, and rules pass on
both runs. Spend from `budget.live_runs_usd`; the exact figure is unmeasured.

**A9 add-on.** When the tutor answers on a cell whose concept has a `principle` item, code shows that item
under the answer. No model change, no extra call.

## 6. Pre-registered measurement

Fixed before any learner data, to be reviewed by deep-reviewer with the spec.

- **Design: within-learner, concepts randomised.** For each lesson, its `teaches` concepts are split by
  sha256(concept id, salt) into *pair* (A1 cases + principle reveal) and *control* (no cases, no reveal).
  Both arms get the same two check items (principle, far case). Randomisation is in the content, approved at
  G2, so it is route-only for the learner.
- **Primary outcome:** first-attempt correctness on `far_case` items at the end-of-lesson check.
- **Secondary:** first-attempt correctness on `principle` items; on far-case items at a re-check ≥ 1 day later
  when ADR-0041 serves one (reported separately as delayed, per ADR-0041 Consequences); time on cell (report
  only, ADR-0041 uses no time rule).
- **Analysis:** difference in proportions pair − control with a Newcombe (Wilson) 95% interval; a sensitivity
  analysis with a logistic model with a lesson random intercept.
- **Sample and power, stated honestly.** The pilot has about 23 lessons (learner-rules part 1) and at most 10
  concepts per lesson; with an assumed 4–5 concepts per lesson that is about 50 concepts per arm. A
  difference of 0.55 → 0.75 (h ≈ 0.43, near Alfieri's d ≈ 0.50) needs about 88 per arm for 80% power at
  α = 0.05 (two-sided; n = 2((1.96 + 0.84)/h)² for the arcsine difference). The pilot is therefore underpowered, and is pre-registered as
  an *estimate*, not a test.
- **Decision rule (pre-registered):** keep A1 if the interval's lower bound is above −0.10 (no evidence of
  harm) and the compile spike passed; promote it to all concepts if the point estimate is ≥ +0.10; drop it if
  the upper bound is below 0. Otherwise keep the split and extend data collection to a second course.
- **Item-quality checks:** a far-case item whose first-attempt accuracy is ≥ 0.95 across both arms is
  reported as too easy; adversarial review's "answerable by surface matching" findings are counted per
  lesson.
- **Stop and report** after the course ends or 8 weeks, whichever first; report n per arm, censored items,
  and per far-case label (domain, context, representation).
- **What it cannot show:** a general gain in abstract thinking; effects beyond this learner and material.

## 7. Open questions for the owner

1. Is the target *transfer of each taught concept* (measurable here) rather than a general "abstract
   thinking" trait (not trainable by these methods, per the evidence above)? This note assumes yes.
2. A1's control arm gives half the concepts less support during the pilot. Acceptable for the owner's own
   course, or should the pilot run on a second, lower-stakes course?
3. Should a course carry a "mission" (A11: far cases from the learner's own field, as in
   `fintech-highload-tutor`), and who writes it: the owner at G1, or a short intake?
4. Exercise text that is constructed, not from the book: a new cell kind (ADR-0004 amendment, proposed ADR)
   or a field on `explain`?
5. Should A7 (far cases in re-checks) be folded into the ADR amending ADR-0041 that learner-rules part 1
   already suggests, so the two amendments land together?
6. Export the catalogue as a Claude Code skill pack now (owner's own Claude Code use) or only with the v2
   "Bring your own agent" epic?

## Sources

Fetched or searched 2026-12-04 unless stated.

- Anthropic, *Introducing Claude for Education*, 2025-04-02: https://www.anthropic.com/news/introducing-claude-for-education
- Engadget, learning mode for all users: https://engadget.com/ai/anthropic-brings-claudes-learning-mode-to-regular-users-and-devs-170018471.html
- Claude Agent SDK, *Extend agents with skills*: https://code.claude.com/docs/en/agent-sdk/skills
- anthropics/skills repository: https://github.com/anthropics/skills
- OpenAI, *Introducing study mode*, 2025-07-29: https://openai.com/index/chatgpt-study-mode/ ; TechCrunch: https://techcrunch.com/2025/07/29/openai-launches-study-mode-in-chatgpt
- Jurenka et al., *Towards Responsible Development of Generative AI for Education*, arXiv 2407.12687 (v4 2025-12-02): https://arxiv.org/abs/2407.12687 ; Google pedagogical framework: https://services.google.com/fh/files/misc/googlespedagogicalframework.pdf
- Khan Academy blog: https://blog.khanacademy.org/khan-academys-7-step-approach-to-prompt-engineering-for-khanmigo ; https://blog.khanacademy.org/?p=21314
- Bastani et al. 2025, PNAS 122(26), doi:10.1073/pnas.2422633122: https://ideas.repec.org/a/nas/journl/v122y2025pe2422633122.html
- Macina et al. 2023, MathDial, EMNLP Findings: https://arxiv.org/abs/2305.14536
- Kestin et al. 2025, Sci. Rep., doi:10.1038/s41598-025-97652-6: https://pmc.ncbi.nlm.nih.gov/articles/PMC12179260/
- Gentner, Loewenstein & Thompson 2003, J. Educ. Psychol. 95(2): https://escholarship.org/content/qt75d3z32s/qt75d3z32s.pdf
- Alfieri, Nokes-Malach & Schunn 2013, Educ. Psychol. 48(2), doi:10.1080/00461520.2013.775712 (abstract figures from secondary copies, not re-fetched)
- Gick & Holyoak 1983, Cogn. Psychol. 15(1): https://deepblue.lib.umich.edu/items/196ea13e-fb69-4a74-a6f9-864c81aed465
- Bisra, Liu, Nesbit, Salimi & Winne 2018, Educ. Psychol. Rev. 30, doi:10.1007/s10648-018-9434-x (moderator values from the Clearing House Unterricht summary)
- Atkinson, Renkl & Merrill 2003, JEP 95(4), *Transitioning from studying examples to solving problems* (abstract via search)
- Fyfe, McNeil, Son & Goldstone 2014, Educ. Psychol. Rev. 26(1), doi:10.1007/s10648-014-9249-3; critique doi:10.1007/s10648-020-09581-7
- Brunmair & Richter 2019, Psychol. Bull. 145(11): https://pubmed.ncbi.nlm.nih.gov/31556629/ (g = 0.42 from secondary sources)
- Sinha & Kapur 2021, Rev. Educ. Res., *When problem solving followed by instruction works*
- Kobayashi 2019, Jpn. Psychol. Res., doi:10.1111/jpr.12221; Kobayashi 2024, Educ. Psychol. Rev.
- Chi & Wylie 2014, Educ. Psychol. 49(4), doi:10.1080/00461520.2014.965823
- Barnett & Ceci 2002, Psychol. Bull. 128(4): https://pubmed.ncbi.nlm.nih.gov/12081085/
- Local: the `learn` skill (Apache 2.0) and `fintech-highload-tutor` under `~/.claude/skills/synced/`; mattpocock-skills 1.3.1 `teach`, `grilling`, `grill-me` under `~/.claude/plugins/cache/claude-plugins-official/`.
- Repository: ADR-0004, ADR-0009, ADR-0041; SRV-TUTOR; SRV-LESSON; `pipeline/stages.yaml`; `prompts/draft.v1.md`; `tutor/prompts/answer-v3.md`; `docs/research/learning-requirements-2026-12.md`; `docs/progress.yaml` (V.spike.learner-rules part 1).
