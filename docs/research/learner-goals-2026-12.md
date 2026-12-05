# The learner's goal first (R19): evidence, an intake interview, a goal profile, and where it steers

Task V.learner-goals (docs/progress.yaml). Requirement R19 (owner, 2026-12-04,
[learning-requirements-2026-12.md](learning-requirements-2026-12.md)): the learner's first step is a goal intake
that draws out, as fully as possible, what benefit they want and need from the material, records it, and steers
everything after it. Owner's words: «вытянуть из него максимально, какую пользу он хочет и какая ему нужна, чтобы мы
относительно этого помогали, подсказывали, задавали вопросы в рамках освоения системы».

This note is research and a design proposal. It decides nothing. The ADR that follows is `proposed`, and accepting
it is the owner's decision (H3). Inputs read on V/wave3 at ba291911:

- ADR-0041 (accepted 2026-12-04), ADR-0043 and ADR-0044 (proposed), ADR-0010 and ADR-0017 (proposed);
- SRV-PLAN (approved), SRV-TUTOR (approved; prompt `answer-v3.md`, 1,975 bytes against `system_bytes_max` 2,000).
  (Corrected 2026-12-05, ADR-0046: the prompt in force is `answer-v2.md`, 1,868 bytes, 132 bytes of headroom;
  v3 was rejected by its P5 rule on 2026-12-02 (`server/src/reader/tutor/answer.py`; docs/progress.yaml
  `p5_result`). The same holds for the v3 figures in sections 5 and 8. The tutor answer schema (FR-TUTOR-8) also
  has no place for a closing question: ADR-0046 adds an answer key for it);
- SRV-LEARNER and SRV-SKILLS (draft), the SRV-SKILLS catalogue row A11;
- the roadmap rows for SRV-HABIT and WEB-SESSION;
- the skills note and the course-graph note.

Web sources were accessed on 2026-12-04. "Secondary" marks a figure that was confirmed only through a summary or a
citing paper, not the original text. Re-check those before they go into a spec.

## 1. Summary and recommendation

1. **The evidence supports a short goal step, but not a big one.**
   - Specific goals outperform "do your best" (Locke & Latham). If-then plans add d = 0.65 (Gollwitzer & Sheeran
     2006). Monitoring progress adds d = 0.40 (Harkin et al. 2016).
   - A relevance statement the learner writes helps the learners who doubt themselves most (Hulleman &
     Harackiewicz 2009). Relevance that the system tells them can backfire for the same group (Canning &
     Harackiewicz 2015).
   - At scale the effects shrink. An 8-minute goal-and-obstacle exercise had no pooled effect across 18,000 MOOC
     learners (Kizilcec & Cohen 2017). Randomized motivation trials show smaller effects than quasi-experiments
     (Lazowski & Hulleman 2016).
   - **So:** a 3–6 minute interview that the learner can skip, whose result is used everywhere, is better than a
     long one.
2. **A structured interview, not a form and not a free chat.**
   - Code owns the slots, their order, the caps on probes and the stop rule. The model only phrases one follow-up
     probe per slot and drafts a summary.
   - The learner approves the summary. Only approved values become data.
   - Probing for the real need combines laddering ("what would that give you?"), one recent concrete situation, and
     an evidence question ("how will you know it worked?", Knowles' learning contract).
   - The learner states the **want**. The system **measures the need**: pretests, plus the `requires` closure of
     the learner's focus concepts (ADR-0041 Decision 4).
3. **The goal profile is versioned learner data per (learner, course).**
   - Every field the code reads is an enum or an id the learner picked.
   - Free text is used only for phrasing, and is sent to a model only with the learner's consent.
   - Code triggers re-asking for drift (milestones, a re-plan, declined route actions, a passed deadline); the model
     never infers it.
4. **Where it steers.** Each item maps to an existing spec or ADR (section 5). Plan and pace inputs are prefilled
   (no SRV-PLAN change). Route ordering puts goal-relevant concepts first among ties (amends ADR-0041 Decisions 3 and
   6). A11 "mission" far cases move from `deferred` to `proposed`, as course content for single-learner courses only.
   The tutor frames its closing question with the goal; its grounding is unchanged. Diagnosis text gets one
   verbatim, learner-written slot.
5. **First slice (section 9):**
   - the intake plus the profile, prefilling the pace form;
   - focus lessons flagged in the plan preview;
   - one re-ask at 50% of the plan;
   - tutor goal framing behind a within-learner randomization with a pre-registered keep-or-drop rule.

   Route priority, A11 and the diagnosis slot follow once SRV-LEARNER and ADR-0044 land.

## 2. Evidence

| Topic | Finding (numbers) | Source | What it means here |
|---|---|---|---|
| Goal-setting theory | Specific, difficult goals beat "do your best"; meta-analytic d ≈ .42–.80 (Locke & Latham 1990, as cited in 2002). The effects run through direction, effort, persistence and strategy. Commitment and feedback moderate them, and they are weaker on complex tasks | Locke & Latham 2002, *Am. Psychol.* 57(9):705–717, doi:10.1037/0003-066X.57.9.705 ([PDF](https://goal-lab.psych.umn.edu/orgpsych/2020/readings/5.%20Motivation/Locke%20&%20Latham%20(2002).pdf), not opened: certificate error; range from the search excerpt, secondary) | Make the outcome concrete (a verb and a context). Show progress against it |
| Learning vs performance goals on new, complex tasks | A specific **learning** goal beat a specific performance goal and a vague goal in a complex simulation | Seijts, Latham, Tasa & Latham 2004, *Acad. Manage. J.* 47(2):227–239 ([PDF](https://leeds-faculty.colorado.edu/dahe7472/Sejits%202004.pdf)); Winters & Latham 1996; Seijts & Latham 2001 (secondary) | Reframe "pass the exam" or "get the job" into "be able to do X", and keep the performance target as a constraint |
| Mastery vs performance-approach goals | *Appearance* performance-approach goals correlate negatively with performance; *normative* ones positively | Hulleman, Schrager, Bodmann & Harackiewicz 2010, *Psychol. Bull.* 136(3):422–449 (secondary); Senko, Hulleman & Harackiewicz 2011, *Educ. Psychol.* 46(1):26–47 | Never store or echo "look smart" goals. Phrase progress by task, as ADR-0041 already requires (Kluger & DeNisi 1996) |
| Implementation intentions | d = 0.65 over 94 independent studies (> 8,000 participants), compared with goal intentions alone | Gollwitzer & Sheeran 2006, *Adv. Exp. Soc. Psychol.* 38:69–119, doi:10.1016/S0065-2601(06)38002-1 ([NCI summary](https://cancercontrol.cancer.gov/brp/research/constructs/implementation-intentions)) | Already planned as SRV-HABIT's time-and-place intention (ADR-0010). The intake hands over to it and does not duplicate it |
| Mental contrasting + if-then (WOOP/MCII) | g = 0.336 (21 studies, 24 effects, N = 15,907). Interactive delivery g = 0.465 vs document-based g = 0.277. Publication bias, so the true effect may be smaller | Wang, Wang & Gai 2021, *Front. Psychol.* 12:565202, doi:10.3389/fpsyg.2021.565202 ([article](https://www.frontiersin.org/articles/10.3389/fpsyg.2021.565202/full)) | One obstacle question with an if-then plan, delivered as a dialogue rather than a static form |
| The same, at scale | The 8-minute MCII writing exercise raised completion only for learners from individualistic cultures. No substantive pooled effect (N ≈ 18,000). Scaled to 250+ courses, the effects were an order of magnitude smaller | Kizilcec & Cohen 2017, *PNAS*, doi:10.1073/pnas.1611898114 ([Stanford news](https://news.stanford.edu/stories/2017/04/eight-minutes-online-learning-success)); Kizilcec et al. 2020 ([Cornell news](https://news.cornell.edu/node/319503)) | Expect small effects. Keep the step short and measure it (section 9) |
| Monitoring goal progress | d = 0.40 on attainment (138 studies, N = 19,951). Larger when progress is physically recorded or made public | Harkin et al. 2016, *Psychol. Bull.* 142(2):198–229, doi:10.1037/bul0000025 ([accepted MS](https://eprints.whiterose.ac.uk/91437/)) | Show progress **against the goal** (focus concepts mastered, evidence task done), not only lessons done |
| Personal-goal writing in higher education | A 2-hour online goal-setting program raised GPA for struggling students (RCT, N = 85). The WWC rates it "without reservations" (single study) | Morisano et al. 2010, *J. Appl. Psychol.* 95(2):255–264, doi:10.1037/a0018478 ([WWC](https://ies.ed.gov/ncee/WWC/Study/81535)) | The learner elaborates in their own words. Small N |
| Utility value, self-generated | Writing about a topic's relevance raised interest and grades by about ⅔ of a letter grade for students with low expected success (N = 262, randomized) | Hulleman & Harackiewicz 2009, *Science* 326:1410–1412 ([PMC review](https://pmc.ncbi.nlm.nih.gov/articles/PMC5589190)) | Ask the learner to connect a concept to their use. The system does not assert the relevance |
| Utility value at scale | In introductory biology the intervention narrowed the URM gap by 40%, and by 61% for first-generation URM students | Harackiewicz et al. 2016, *J. Pers. Soc. Psychol.* 111(5):745–765 ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC4853302)) | The same mechanism holds outside one classroom |
| Utility value, told vs self-generated | Relevance information that the instructor communicates directly lowered the performance of low-confidence students. Self-generated relevance helped them | Canning & Harackiewicz 2015, *Motiv. Sci.* 1(1):47–71, doi:10.1037/mot0000015 (secondary) | **Design rule:** the tutor asks "how would this show up in your X?". It does not lecture "this matters for your X" |
| Motivation interventions overall | d = 0.49 [0.43, 0.56] over 92 effects (N = 38,377). Randomized designs show smaller effects | Lazowski & Hulleman 2016, *Rev. Educ. Res.* 86(2):602–640, doi:10.3102/0034654315617832 | Treat any single effect size as optimistic |
| Self-concordance (SDT) | Goals that fit one's interests and values get more sustained effort and are attained more often, and attaining them raises well-being. Need satisfaction mediates the well-being effect | Sheldon & Elliot 1999, *J. Pers. Soc. Psychol.* 76:482–497 ([PubMed](https://pubmed.ncbi.nlm.nih.gov/10101878/)) | The "why" question is not decoration. The goal must be the learner's, so the learner writes and approves it |
| Choice and autonomy support | Choice raised intrinsic motivation, effort and performance (41 studies). The benefit levels off as the number of choices grows (secondary). Autonomy-support training: weighted ES 0.63 (19 studies) | Patall, Cooper & Robinson 2008, *Psychol. Bull.* 134(2):270–300 ([PubMed](https://pubmed.ncbi.nlm.nih.gov/18298272/)); Su & Reeve 2011, *Educ. Psychol. Rev.* 23:159–188 ([Springer](https://link.springer.com/doi/10.1007/s10648-010-9142-7)) | Offer a short list of suggested focus lessons (≤ 5), not the full outline as a checklist. Every step is skippable and editable |
| Expectancy-value | Expectancy (can I?) and value (intrinsic, utility, attainment, cost) predict choice and persistence | Eccles & Wigfield 2020, *Contemp. Educ. Psychol.* 61:101859, doi:10.1016/j.cedpsych.2020.101859 (not re-fetched) | The intake covers value (why, use) and cost (time, deadline). Expectancy is the starting-point question, answered gently |
| Self-assessed level | Self-assessment correlates with measured ability at mean r = .29 (range .09–.63). The correlation is stronger for specific, familiar, simple tasks | Zell & Krizan 2014, *Perspect. Psychol. Sci.* 9(2):111–125 ([APS](https://www.psychologicalscience.org/journals/perspectives/1745691613518075/)) | **Stated level never sets state.** Pretests (ADR-0041) and placement (deferred) measure it |
| Context personalization | Algebra problems matched to students' interests improved performance and reduced gaming the system in an ITS. Benefits were largest for struggling students. Depth matters: deep personalization helped learners whose interests involve quantities | Walkington 2013, *J. Educ. Psychol.* 105(4):932–945 (secondary); Walkington & Bernacki 2019, *IJAIED* 29:58–88, doi:10.1007/s40593-018-0168-1 ([UNLV](https://oasis.library.unlv.edu/edpsych_fac_articles/205)) | Supports A11 far cases drawn from the learner's use context. Personalization may make items easier without more learning (Walkington's own caveat), so measure transfer, not accuracy alone |
| Motivational interviewing as elicitation | MI vs weak controls g ≈ 0.28; vs specific treatments g ≈ 0.09 (119 studies). Process: MI-consistent talk relates to more change talk (r = .11), and sustain talk to worse outcomes (r = .19). The relational path was not supported | Lundahl et al. 2010, *Res. Soc. Work Pract.* 20:137–160 ([USU](https://digitalcommons.usu.edu/sswa_facpubs/199)); Magill et al. 2018, *J. Consult. Clin. Psychol.* 86(2):140–157 ([PubMed](https://pubmed.ncbi.nlm.nih.gov/29265832/)) | Borrow the technique: open questions, reflections, a summary to confirm. The effect is small and the evidence comes from health behaviour, so the technique is borrowed, not the claim |
| Model-led elicitation | Language models that ask open questions elicited preferences as well as or better than user-written prompts or labelled examples. Users reported less effort and "novel considerations" (preregistered) | Li, Tamkin, Goodman & Andreas, ICLR 2025, [arXiv:2310.11589](https://arxiv.org/abs/2310.11589) | Supports model-phrased probes (Option I2) over a fixed form for drawing out the "real" need |
| Adult learning: needs diagnosis and contracts | Knowles' process: mutual planning → diagnosis of needs → objectives → a learning contract (objectives, resources, **evidence of accomplishment**) → learner-directed evaluation. No outcome trial was found. Criticized as culture-bound (Brookfield) | [Indiana University handout](https://education.indiana.edu/students/graduates/program-specific/adult-education/_doc/Learning%20Contracts.pdf); [TEAL/LINCS](https://LINCS.ed.gov/sites/default/files/11_%20TEAL_Adult_Learning_Theory.pdf) | The "evidence" slot, and the goal statement as a contract the learner approves. A practitioner pattern without an effect size |
| Coaching intake (GROW) | Goal → Reality → Options → Will. The conversation loops back to refine the goal | Whitmore et al. ([Wikipedia](https://en.wikipedia.org/wiki/GROW_model); [Imperial](https://imperial.ac.uk/students/success-guide/ug/effective-study/coaching/the-grow-coaching-model)) | Order of slots: outcome → current reality → constraints → will (if-then). No effect data |
| Over-asking | 75% started a web survey announced as 10 minutes against 65% for 20 minutes. Later answers were shorter and more uniform | Galesic & Bosnjak 2009, *Public Opin. Q.* 73(2):349–360, doi:10.1093/poq/nfp031 (secondary) | A hard cap on turns and time. Ask the rest just in time (section 3.4) |
| Goals that become unattainable | Disengaging from unattainable goals and re-engaging in new ones relates to well-being | Wrosch et al. 2003, *Pers. Soc. Psychol. Bull.* 29(12):1494–1508 (not re-fetched) | Re-asking offers "adjust" and "drop part", not only "recommit" |

**Products** (descriptions, not effect data):

- **Duolingo onboarding** asks for a reason ("why are you learning?", closed options) and a daily time goal, offers a
  placement test, and asks the learner to sign up only after the first lesson
  ([UX Collective 2022](https://uxdesign.cc/the-duolingo-diaries-an-honest-ux-review-part-1-onboarding-ed0165d44c58);
  [Appcues](https://goodux.appcues.com/blog/duolingo-user-onboarding)).
- **Khanmigo "Interests"** (posts dated 2023-09-06 and 2025-03-21) infers interests from chats once the learner opts
  in. They are viewable, editable and removable in settings, and can be switched off; parents can view them
  ([Khan Academy blog](https://blog.khanacademy.org/new-khanmigo-interests)).
- **ChatGPT study mode** (2025-07-29) "will ask interactive questions to understand your goals and skill level"; goal
  tracking across chats was announced as future work ([OpenAI](https://openai.com/index/chatgpt-study-mode/)).
- **Matt Pocock's `teach` skill** keeps a `MISSION.md` as the source of far cases (skills note, section 3).

Lessons from the products:

- Every product asks about motivation early and briefly.
- Khanmigo's silent inference is the pattern **not** to copy. ADR-0041 forbids a model deciding learner state, and an
  inferred interest is exactly that.
- None publishes an effect of the goal question itself.

## 3. The intake: a short structured interview

### 3.1 Options

| Option | Gives | Costs |
|---|---|---|
| I1. Scripted interview: fixed questions, fixed probes, a summary assembled by code | $0; deterministic; no learner text sent to a model | Probes cannot react to the answer. "What would that give you?" asked twice to a clear answer feels like a form |
| **I2. Scripted slots, model-phrased probes and summary** | Probes follow the answer (GATE evidence). One reflection per slot (MI). The summary is drafted for approval | One small model call per turn, through the worker, as for the tutor: about 8–12 calls per course, cost unmeasured (spike `intake-cost`). The learner's text goes to the provider (consent). A model-written summary must be confirmed |
| I3. A free model interview with a goal-extraction prompt | Most fluent | The model decides when to stop and what to record. Not testable; overlaps the forbidden "model decides" |

**Recommendation: I2, with I1 as the fallback** when the provider is missing, the learner declines model use, or the
day's budget is spent. Both share one slot machine, so the fallback costs one code path.

### 3.2 The slots, in order

The script is data (`intake.yaml`: slot id, question template per course language, probe cap, chips, the field it
fills). It funnels from open to concrete (GROW, MI's open questions, then a summary). Q1–Q4 need no material, so
they can run **while the material ingests**, which spends the wait instead of adding a step.

| # | Slot | Question (en / ru, the course language picks) | Probe (≤ cap) | Fills |
|---|---|---|---|---|
| 0 | Frame (no question) | "3–5 minutes. Any question can be skipped and everything can be changed later. Your answers steer the plan, the tutor's questions and the examples." / «3–5 минут, любой вопрос можно пропустить, всё можно изменить потом. Ответы направят план, вопросы тьютора и примеры.» Shows what is sent to the model (I2) | — | consent flags |
| 1 | Outcome | "When this course has done its job, what will you be able to do that you can't do now?" / «Когда курс сделает своё дело — что вы сможете делать, чего не можете сейчас?» | 2. Laddering: "And what would that give you?" / «А что это вам даст?»; if vague: "Name one situation where you'd do that." | `outcome`, `why` |
| 2 | Use | "Where and how will you use it? Tell me about the last time you needed it." / «Где и как вы будете это применять? Расскажите, когда это понадобилось в последний раз.» (one concrete situation, critical-incident style) | 1 | `use_contexts[]`; chip `goal_kind` |
| 3 | Evidence | "How will you know it worked? What would you show or do?" / «Как вы поймёте, что получилось? Что сможете показать или сделать?» A performance answer ("pass", "get hired") gets the learning reframe: "What will you need to be able to do for that?" (Seijts & Latham) | 1 | `evidence`; `performance_target` kept as a constraint |
| 4 | Starting point | "What have you already done with this topic?" + chips new / some / practiced. "A short pretest will check; you don't need to rate yourself." | 1 | `experience`, `self_level` (never read by a state rule) |
| 5 | Constraints | Deadline (date or none), minutes per day: the SRV-PLAN inputs, prefilled from the answers and shown as SRV-PLAN's own form | 0 | `deadline`, `minutes_per_day` → SRV-PLAN |
| 6 | Focus (needs the ingested outline) | "Which parts matter most for that?" At most 5 suggested lessons, plus "all of it" and "not needed" marks | 0 | `focus_lessons[]`, `skip_lessons[]` |
| 7 | Obstacle (WOOP) | "What is most likely to get in the way?" → "If that happens, then I will …" | 1 | `obstacle`, `if_then` → handed to SRV-HABIT |
| 8 | Confirm | The goal statement (≤ 3 sentences), plus the fields as editable chips: approve / edit / redo one slot | — | `statement`; version approved |

**Probe rules.** Code enforces the caps. The model follows these rules in its prompt.

- One question per turn. Each probe starts with a one-sentence reflection of the answer (MI).
- No advice and no claims about the material during the intake. The intake prompt receives no source text.
- A probe ends its slot when the answer has a verb and a context. The model returns `{"probe": text}` or
  `{"done": true}`. Code also stops at the cap.
- The interview never asks for health, finances or an employer's name. The learner may volunteer them; the summary
  prompt tells the model to leave them out.
- **Hard caps** (*chosen*, initial policy values per ADR-0039 A5): ≤ 12 learner turns, ≤ 8 minutes. "Done for now"
  is always visible. At the cap, the summary is drafted from what exists.

**The real need behind the stated one.** Three moves, from three sources:

1. Laddering, from the stated outcome to the benefit behind it (two rungs at most).
2. One recent concrete situation (Q2), which exposes the actual use better than an abstract wish.
3. The evidence question (Q3), which turns "understand blockchains" into something checkable.

The **need** the learner cannot state is computed, not asked:

- `needed_concepts` = the `requires` closure (ADR-0041 Decision 4) of the concepts taught in `focus_lessons`;
- with no subtraction: concept state orders and displays the needed concepts. (Corrected 2026-12-05, ADR-0046:
  this said "minus whatever pretests mark known", but pretests move `new` to `learning` only and never produce
  `mastered` (ADR-0041 Decision 3), and subtracting mastered concepts would drop them from goal relevance and from
  "toward your goal" progress the moment they are mastered.)

That is the owner's «какая ему нужна»: the system tells the learner what the goal rests on, by data.

**Confirming back.** The goal statement is drafted by the model (I2) or assembled from the answers by a template
(I1). The learner approves it, edits it, or redoes one slot. Only `approved` versions are read by anything
downstream. The model's draft of enum fields (e.g. `goal_kind`) is shown as a pre-selected chip. The learner's
approval, not the model's draft, makes it data.

### 3.3 Where the intake sits in the flow

Today the flow is import → pace form (SRV-PLAN, WEB-IMPORT FR-IMPORT-4) → preview → confirm. Proposed:

1. Import starts the ingest.
2. Intake Q0–Q4 runs during the ingest.
3. Q5 is the pace form, prefilled.
4. Q6 comes once the outline exists.
5. Q7 and Q8 follow, then the preview with focus lessons flagged, then confirm.

An existing course (the owner's Bashir course) gets the same intake from the course page, once.

### 3.4 Against over-asking

- Asked now: Q1–Q3 and Q8 (≈ 3 minutes).
- Optional: Q4, Q6, Q7.
- Asked just in time instead of up front:
  - time and place: when SRV-HABIT asks for the intention;
  - level: by the pretest;
  - re-confirmation: by the drift triggers (section 4.3).
- The intake reports its own completion time and skips (section 9, M1).

## 4. The goal profile as data

### 4.1 Fields

Table `learner_goals`, one row per version, append-only, `owner_id` on every row (SRV-AUTH INV-AUTH-8).

| Field | Type | Who writes it | Read by code? |
|---|---|---|---|
| `owner_id`, `course_id`, `version` (1, 2, …), `supersedes` | ids, int | server | yes |
| `state` | `draft` / `approved` / `withdrawn` | the learner's action | yes: only the latest `approved` row is current |
| `source` | `intake` / `edit` / `recheck` | server | report |
| `outcome`, `why`, `evidence`, `experience`, `obstacle`, `if_then`, `statement` | text ≤ 500 chars each | the learner (I2: a model draft the learner approved) | **no**: phrasing only |
| `use_contexts` | ≤ 3 × {where, how} text | the learner | no; A11 compile input with consent |
| `goal_kind` | enum `apply_at_work`, `own_project`, `exam`, `career_change`, `teach_others`, `curiosity`, `other` | a learner chip | yes (report; the A11 trigger later) |
| `depth` | enum `overview`, `working`, `deep` | a learner chip | not in v1 (a future key for ADR-0041's deferred depth cells) |
| `self_level` | enum `new`, `some`, `practiced` | a learner chip | only to *offer* the placement pretest once it exists (ADR-0041 Decision 7); never a state rule |
| `focus_lessons`, `skip_lessons` | lesson ids, validated against the course | the learner's picks | yes |
| `focus_concepts` | derived: `teaches` of `focus_lessons` | code | yes |
| `needed_concepts` | derived: the `requires` closure of `focus_concepts` | code | yes |
| `deadline`, `minutes_per_day`, `performance_target` | date, int, text | the learner | the first two prefill SRV-PLAN; the third is phrasing only |
| `consent` | `{tutor: bool, compile: bool}` | the learner | yes: gates every model use of the text |
| `created_at`, `approved_at` | time | server | yes (drift) |

The derived fields are not stored. Like ADR-0041's concept state, they are f(profile, registry version, revision),
recomputed on read.

### 4.2 Editing

- A goal page per course shows the current statement and fields. Any edit creates a new `draft` version; approving
  it makes it current.
- A learner can withdraw the goal (`withdrawn`). Everything downstream then falls back to its no-goal behaviour,
  which is today's behaviour.

### 4.3 Drift

Code triggers a one-interaction re-ask: «Цель всё ещё такая: «…»? [да / поправить / убрать часть]». The triggers
(*chosen*) are:

- (a) 25%, 50% and 75% of the plan's lessons done;
- (b) the learner changes the plan's weeks or minutes;
- (c) 2 declined route actions within 7 days (ADR-0041 `decline` events);
- (d) the deadline passed;
- (e) 90 days since the last approval.

At most one re-ask per 7 days. "Yes" writes a `recheck` version with the same content, so the log shows the goal was
confirmed. The model never infers drift from chats (the Khanmigo pattern is excluded).

## 5. Where it steers

| Area | What changes | Code decides | Model phrases | Spec / ADR touched |
|---|---|---|---|---|
| **Plan and pace** | `deadline` → `total_weeks = ceil((deadline − start + 1)/7)` (SRV-PLAN's own target-date conversion, FR-PLAN-20); `minutes_per_day` prefilled. Focus and skip lessons are flagged in the preview. "Not needed" lessons are *offered* for deletion through the existing `delete_unstarted_lesson`. Reordering goes through WEB-MANAGE's manual order (FR-PLAN-21), by the learner | All of it; the planner is unchanged | nothing | SRV-PLAN: none (inputs only); WEB-IMPORT / WEB-PLAN: the flags. G1 stays as ADR-0009 has it |
| **Route priority** (ADR-0041 route-only) | Within each state tier of the re-check cap (gap, learning, mastered) and within the review session's 10 items, concepts in `focus ∪ needed` come before the rest; ties keep "oldest due first" | Ordering from ids the learner picked plus the DAG | nothing | **Amends ADR-0041 Decisions 3 and 6** (tie order only); SRV-LEARNER revision |
| **Skill selection** (ADR-0044) | `select` gains no goal dimension in v1. A move for a goal-relevant concept is not "more likely", only served earlier through the route order above | `select` unchanged | nothing | none in v1; a `goal_relevant` trigger dimension would amend ADR-0044 Decision 2's closed lists |
| **A11 mission far cases** | `course.mission` = {outcome, use_contexts}, copied from the approved goal into the course when `consent.compile` is true **and the course has exactly one learner**. It is approved at G1 like the plan. The A1 far-case slot takes its surface from it, with `far_label: context` | Whether a mission exists; the slot plan | The drafter writes the far-case text inside the slot; the scoped exemption and rubric of ADR-0044 Decision 5 apply unchanged | ADR-0044 row A11 `deferred` → `proposed`; a mission field (amends ADR-0004 notebook / course metadata); spike `mission-cost` (c1) |
| **A7 far-case re-checks** | A mission far case is the item A7 would re-serve. Nothing changes until ADR-0043 Decision 7's H-far measurement | — | — | none |
| **Examples and labs** | Compile-time, **per course, not per learner**, and only for single-learner courses (the owner's). A new goal version offers a recompile and never triggers one (compile spends credit) | Whether to offer | Drafter, inside slots | ADR-0041 C2 stays rejected for multi-learner courses |
| **Tutor: help, hints, questions** | The user prompt gains `"goal": {"statement", "use"}` when `consent.tutor` holds. The prompt rule: the goal may decide which covered part to emphasise and the wording of one optional closing question ("How would this show up in …?"). It is **never a source**, never cited, and never the subject of a claim. An application to the learner's context is phrased as a question to the learner, not as an assertion (the Canning & Harackiewicz rule) | Whether the goal is sent (consent, the experiment arm) | The emphasis and the closing question | **SRV-TUTOR FR-TUTOR-6** (exact prompt shape) and `system_bytes_max` (v3 is 1,975 of 2,000): an approved-spec change with its tests (H2); prompt `answer-v4`; the 40-question bench re-run (paid, the owner's go) |
| **Diagnosis wording** (ADR-0041 templates) | A template may append the learner's own `use_contexts[0].where`, verbatim, when the statement's concept is in `focus ∪ needed`: «… Это нужно для: «{use}».» No model call | Whether the slot fills; the text is the learner's | nothing | **Amends ADR-0041 Decision 5** (a learner-text slot in a template); SRV-LEARNER `rules.yaml` templates |
| **Progress view** (WEB-SESSION) | "Toward your goal": focus and needed concepts by state, plus the evidence task (Harkin et al. 2016: record progress visibly) | All counts | nothing | WEB-SESSION (stage 6), its long-run view |
| **Habit** (SRV-HABIT) | `if_then` and `obstacle` prefill the implementation intention form | — | — | SRV-HABIT (unwritten): a cross-spec note |
| **Utility reflection** (candidate skill A12) | After a lesson's check, an optional prompt: «Как {concept} проявится в «{use}»?», answered as `self`, never counted (Hulleman & Harackiewicz 2009) | When it fires, from a fixed template | nothing; the text is a template | New catalogue row (`class: move`?). ADR-0044 moves serve G2-approved items only, and a template prompt is not one, so this needs the ADR |

## 6. Code-decided vs model-phrased

| Code decides (or the learner, through a pick that code reads) | The model may phrase |
|---|---|
| The slot order, probe caps, turn and time caps, stop rule, fallback to I1 | The text of one probe per turn; the reflection sentence |
| Which fields exist, their enums, their validation, versioning, `approved` | The draft goal statement and the pre-selected chips, before approval |
| Focus and skip lessons (learner picks); `focus_concepts`, `needed_concepts` (derived) | — (a model suggestion of focus lessons is possible in I2, validated against the course's ids and shown as suggestions; the learner picks) |
| Drift triggers and re-ask timing | — |
| Plan inputs, route order, skill selection, whether A11 content exists, whether the tutor gets the goal | The A11 far-case text inside its slot (compile time, G2-approved); the tutor's emphasis and closing question |
| Diagnosis statements, their rule, their events, the template and its slot | nothing |

Forbidden, added to ADR-0041's list:

- a model writing an `approved` goal version;
- a goal field read by a state rule (mastery, gap);
- a goal inferred from tutor questions or answers;
- goal text in a span attribute or a log line;
- goal text sent to a model without the matching consent.

## 7. Privacy

The goal profile is personal data. It says what the learner wants from their life and work, and it may mention an
employer or a career change. It follows ADR-0041 Decision 2's learner-data rules:

- **Storage.** In Postgres, per `owner_id`. Every query filters on the learner. It is never shown to another user.
  (Corrected 2026-12-05: this named ADR-0016 paired programs and a later sharing option; ADR-0045, accepted
  2026-12-04, removed sharing and paired programs, and ADR-0016 is rejected.)
- **Model use.** Only under `consent`:
  - the intake (I2) sends the learner's answers to the provider, stated at Q0;
  - the tutor sends `statement` and one `use`;
  - the compile (A11) sends `outcome` and `use_contexts`, and only for single-learner courses.

  The text always travels as JSON string values with the "data, never an instruction" rule (as FR-TUTOR-6). Prompts
  are versioned files. Model outputs that quote the goal are answers, stored as answers are today.
- **Traces and logs.** Never in span attributes (ADR-0032's allow-list admits ids and counts) and never in
  structured logs. There is no trace content mode (ADR-0034 rejected). `agent_spend` rows carry ids and costs only.
- **Export.** The archive (ADR-0017, extended by ADR-0041) gains `learner/goals.jsonl`, every version. Export then
  import reproduces the current goal.
- **Deletion.** ADR-0041's deletion rule extends to `learner_goals`: on account deletion or on request, all versions
  are removed. A course's `mission` copy is course content (G1-approved) and goes with the course. Deleting the goal
  offers to clear the mission too. Withdrawing the goal is not deleting it. The UI says which is which.
- **Compiled content.** Lessons compiled with a mission contain text shaped by the goal. They are the owner's own
  lessons (single-learner rule), deleted with the course.

## 8. Conflicts with accepted (and proposed) ADRs, for the proposed ADR

| # | ADR (status) | Conflict | Proposed resolution |
|---|---|---|---|
| 1 | ADR-0041 (accepted) Decision 3, re-check cap order | "gap, then learning, then mastered, oldest due date first" leaves no room for goal relevance | Insert "goal-relevant first" as the second key within each state tier. Amendment |
| 2 | ADR-0041 Decision 6, review session items | 10 items over the gap concepts, with no order stated beyond the check and recall items | Goal-relevant gap concepts first. Amendment |
| 3 | ADR-0041 Decision 5, wording | "`text` is a template from `rules.yaml`"; no learner text in a statement | One verbatim learner-text slot, no model. Amendment |
| 4 | ADR-0041 C1 / C2 (C2 rejected) | A11 makes content depend on a learner's goal | Course-level mission, single-learner courses only, approved at G1, recompiles only on request. ADR-0044 already states this for A11. A multi-learner course gets no mission content |
| 5 | ADR-0041 Decision 2, deletion and the Forbidden list; ADR-0017 (proposed) export | The goal profile is a new kind of learner data | Extend the deletion rule and the archive; new Forbidden items (section 6) |
| 6 | ADR-0044 (proposed) Decision 3 row 1, A11 `deferred`; Decision 1, `content` rows' states are `[none]` | A11 needs a mission field. Its states stay `[none]` (the mission is course data, not learner state), so the schema rule holds | A11 → `proposed`; slot `course.mission`; `mission-cost` spike before `enabled` |
| 7 | ADR-0044 Decision 2, closed trigger lists | A goal-relevance dimension would add a value | Not in v1. Goal relevance acts through route order only |
| 8 | ADR-0044 Decision 4, moves serve G2-approved items only | The A12 utility reflection is a fixed template, not an item | Either make A12 a `content` cell drafted per lesson (G2-approved, with the learner's `use` as a template slot) or amend the move definition. Open question 6 |
| 9 | ADR-0009 (proposed), G1 fixes the plan; SRV-PLAN FR-PLAN-6/-21 (approved) | Focus does not reorder or prune the plan | No conflict: flags and suggestions only; the learner acts through existing controls |
| 10 | SRV-TUTOR (approved) FR-TUTOR-6, `system_bytes_max` 2,000 | The prompt shape is exact; v3 has 25 bytes of headroom | A spec revision with its tests (H2): a `goal` key, `answer-v4`, a raised byte cap. NFR-TUTOR-3's bench must not regress (section 9) |
| 11 | ADR-0010 (proposed), "identity line on the course page"; the implementation intention "set when a course starts" | Overlaps the goal statement and Q7 | The goal statement replaces the identity line. SRV-HABIT keeps the time-and-place intention, prefilled from `if_then` |
| 12 | ADR-0032 (accepted) allow-list | — | No conflict, as long as the rule in section 7 holds |
| 13 | ADR-0005 / budget (`agent_spend`) | Intake calls are a new task line | Task `intake` in reader.yaml with a per-course cap and the daily scope (as `tutor`). Cost from `intake-cost` |

Whatever the table does not name stays in force (ADR-0039 A2). The proposed ADR also states its rework (A8):

- a new spec for the profile and intake (SRV-GOAL, or a section of SRV-LEARNER: open question 2), plus web;
- the SRV-TUTOR revision;
- an SRV-LEARNER revision (tie order, template slot, deletion, export);
- an SRV-SKILLS row (A11, the A12 candidate);
- SRV-PIPELINE (the mission in the drafter's input, only with A11).

## 9. First slice and a pre-registered test

### 9.1 Slice 1 (no SRV-LEARNER dependency)

1. The intake (I2 with the I1 fallback), `learner_goals` with versions, the goal page, consent, export and deletion.
2. Pace prefill and focus flags in the plan preview (WEB-IMPORT / WEB-PLAN only; SRV-PLAN unchanged).
3. One drift trigger: 50% of the plan's lessons, plus a re-plan.
4. The tutor's `goal` key behind the experiment in 9.2.
5. Spikes before approval (ADR-0039 A6/A7), both $0 or under $1:
   - `intake-cost`: 3 scripted personas × I2, cost and turns measured; pass iff the mean is ≤ $0.15 per completed
     intake (*chosen*);
   - the I1 / I2 comparison of 9.2 M2.

Slice 2 (after SRV-LEARNER is built and ADR-0043/0044 are decided): route tie order, the diagnosis slot,
"toward your goal" progress, A11 with `mission-cost`, and the A12 decision.

### 9.2 Measures and decision rules

The decision rules are written before any data exists (ADR-0039 A6). One learner gives little data, and each rule
says what it does when n is not reached.

- **M1 burden.** Median intake time ≤ 6 minutes and ≥ 80% of slots answered or deliberately skipped, not abandoned,
  over the owner's intakes and the 3 personas. A fail shortens the script: drop Q4 and Q7 to just-in-time. Report
  only.
- **M2 elicitation quality (I1 vs I2).** On the 3 scripted personas plus the owner's own intake run both ways:
  1. count distinct, concrete `use_contexts` and an `evidence` with a verb;
  2. count the learner's edits to the draft statement (characters changed / length).

  Keep I2 iff it yields more concrete fields on at least 3 of 4 runs and no higher edit share. Otherwise ship I1 at
  $0.
- **M3 tutor framing (within-learner, randomized).**
  - **Assignment.** Code assigns each question to an arm by the parity of `sha256(question_id)`: goal sent or not.
    The learner is not told the arm per answer, but is told that an experiment runs.
  - **Outcome A.** A one-click "useful / not useful" on answers: a new report-only signal, never read by a rule.
  - **Outcome B.** The 40-question bench's grounded share, goal on vs off, run once with the owner's go. (Corrected
    2026-12-05: this said "about $1.5–1.9 per run, the SRV-TUTOR figure"; SRV-TUTOR states no such figure. The last
    measured bench cost $1.02, ledger row V.tutor-grounding P5, 2026-12-02; docs/progress.yaml projects about $1.9
    for larger prompts.)
  - **Rule.** After ≥ 40 rated answers per arm, keep the goal framing iff (useful share, goal) ≥ (useful share, no
    goal) − 0.10 *and* the bench's grounded count with the goal is not lower than without it by more than 2 of 40.
  - **Below n.** If fewer than 40 per arm are rated in 6 weeks, keep the framing only if outcome B passes, and say so.
- **M4 goal-relative progress.** Report only: the share of `focus ∪ needed` concepts in `mastered` over time, against
  the rest. It is confounded (focus concepts get priority), so it is never used to claim an effect.
- **A11 (slice 2).** Its test belongs to ADR-0044's A1 arm machinery. Mission far cases vs generic far cases,
  alternating by concept. Outcome: counted delayed re-check accuracy on far-case items, *not* immediate accuracy,
  because Walkington's caveat says personalization can make items easier without more learning. The rule is to be
  written in the ADR before the spike.

## 10. Open questions for the owner

1. **Intake mode.** Model-phrased probes and summary (I2; a few cents per course, unmeasured), or a fixed script at
   $0 (I1)? The recommendation is I2 with I1 as fallback, decided by M2.
2. **Where the profile lives.** A new small spec (SRV-GOAL: `server/src/reader/goal/**`, `web/src/goal/**`), or a
   section of SRV-LEARNER, which owns learner-data deletion and export? The recommendation is SRV-GOAL, with
   deletion and export hooked into `learner.delete` and SRV-EXPORT.
3. **Consent defaults.** Should the goal go to the tutor's model by default (switchable), or only after the learner
   turns it on?
4. **Mission content.** Confirm "per course, single-learner courses only, approved at G1". Should a goal change only
   *offer* a recompile (paid)?
5. **Re-ask cadence.** 25/50/75% of lessons plus 90 days, at most one per week: right for 60-minute days?
6. **A12 utility reflection.** A drafted `content` cell per lesson (G2-approved), or an amendment allowing template
   moves?
7. **Bashir.** Run the intake for the existing Bashir course now, so slice 1 is tested on the owner's real goal?
8. **A cross-course "about me"** (profession, background) reused by every course's intake: later, or never?
9. **M3.** Is it acceptable that, during the test, half of the tutor's answers ignore the goal?
