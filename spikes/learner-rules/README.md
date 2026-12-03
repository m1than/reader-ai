# Spike: learner-rules (pre-registration)

**Task** (docs/progress.yaml `V.spike.learner-rules`; ADR-0041 Decision 3, accepted 2026-12-04): a $0 replay of the
owner's `learner_events` after 4 weeks of stage-6 use, applying the pre-registered mastery and gap rules
(machine-graded outcomes only, censoring, re-served vs first-exposure precision). ADR-0041 open question 2 (reorder,
depth, placement) is decided after this spike.

**What exists today: no learner data.** Stage 6 (SRV-LEARNER) is not built, so there is no `learner_events` table and
no 4-week log. The replay as defined cannot run before about 4 weeks after stage 6 ships. This spike therefore has two
parts:

1. **Now ($0, this pre-registration):** the replay harness (`rules.py`), checked against hand-built vectors, and a
   simulation of the ADR's own schedule with simulated learners whose assumptions are stated below. The simulation
   asks whether the rule *as written* can decide anything in 4 weeks, whether its streak-length selection picks the
   length a known truth says it should, and whether its false-alarm measure can classify flags. It measures the
   rule's design, not the owner. **No simulated number is a measurement of the owner, and this run is not one of the
   "two consecutive runs" of ADR-0041's `revisit_when`.**
2. **Later ($0, unchanged rule):** the real replay. `rules.py` runs on the owner's `learner/events.jsonl` export
   (ADR-0017 archive, ADR-0041 Export) with ADR-0041 Decision 3's criteria verbatim and this README's
   operationalisations. Its result goes into its own `RESULT.md` section. The task stays open for it.

No model call, no network, no secret, no `reader up`. Standard-library Python (`python3 -I`, 3.14).

## Files

| File | What |
| --- | --- |
| `rules.py` | ADR-0041's transition table (`step`), what counts (`counted`), insert-or-ignore and `seq` order (`normalise`), and the two measures: mastery decisions with their next counted item (`decisions`, `mastery_window`), gap flags with their follow-up (`flags`, `gap_window`); Wilson lower bound |
| `sim.py` | A simulated learner on ADR-0041's schedule; writes an event log in the shape `rules.py` reads, plus a truth sidecar (did the learner know the concept just before each answer) |
| `check.py` | Criterion H: vectors for every row of the transition table, what counts (self-graded included), operationalisation 8, the gap measure on the re-check-then-review shape, the simulator's live state against the replay, no review on its flag's day, duplicate and reordered delivery, window causality, a positive and a negative control |
| `run.py` | The pre-registered run: 15 configurations × 1,000 seeds (0–999); computes the verdicts D, M, G, S and their robustness; writes `results/summary.json` |
| `run.sh` | `check.py`, then `run.py` |

## Operationalisations of ADR-0041 text (fixed before the run)

ADR-0041 leaves these open; the harness fixes them, and the later real replay uses the same choices.

1. **Calendar day.** `day` is the learner's local calendar day of `recorded_at`. "At least 1 day later" means
   `day ≥ decision day + 1`.
2. **Revocation counters.** `mastered` + wrong → `learning`, streak 0, error run 1 (the ADR), and the attempt count
   restarts at 1 with this answer (chosen; the ADR resets attempts only on entering `gap` or `mastered`).
3. **Counterfactual streak lengths.** Streak lengths 2–5 are each replayed over the same log, which the live system
   produced at streak 3. What is counted does not depend on the streak length (the 1-day rule reads the last counted
   event, not the state), so all four replays see the same counted events; the re-check *schedule* they would have
   produced differs and is not re-simulated. Stated as a bias, not corrected.
4. **Mastery precision unit.** A transition into `mastered` (from `learning` or `gap`), paired with the first counted
   event on that concept with `seq` after it and `day ≥ decision day + 1`, inside the window. None → censored and
   excluded. **Re-served** = that item had any earlier `answer` event by the learner; otherwise first exposure.
5. **Gap flag unit.** A transition into `gap` (error run or 10 attempts). "Later sessions" = later study days (distinct
   days with a lesson session after the flag); a review session on the same day as a lesson session is not a second
   session. A flag with fewer than 2 later study days in the window is excluded. An included flag is a **false alarm**
   iff its next two counted answers on the concept are both correct and no review session serving that concept starts
   at or before the second of them. An included flag with fewer than 2 later counted answers in the window is
   `short` and is not a false alarm (the ADR excludes only flags with fewer than 2 later sessions). An included flag
   that is neither `short` nor has a review in between is **classifiable**: only those can be read either way.
6. **Windows.** Weeks 1–26, `day < 7w` from day 0 (the first study day), and **course end**: `day ≤` the course's
   last study day. Every measure is causal, so the log is replayed once and each window evaluated from stored days
   (checked against replaying the truncated log, `check.py`).
7. **Pretests, recall, disputes** are not simulated: pretests only move `new` → `learning`; recall ratings and
   self-graded answers change no state; disputes need a learner model of their own.
8. **Review-session answers count**, as first attempts per (item, session), and the 1-day rule is not applied to
   them: the ADR names the 1-day rule for re-checks and the dispute item only. Consequence (a `check.py` vector): a
   flag on day 0, a correct re-check on day 1 and both review items correct on day 1 give `gap` → `mastered` on day
   1, with one item counted twice that day. The alternative reading (the 1-day rule for every counted answer, so
   review answers on the re-check's day do not count) is not run; the result reports how many decisions come from
   `gap` and how many are decided in a review session, so the size of this choice is visible.
9. **Self-graded answers** are recognised by `answer_type` (`self`) and never counted (ADR-0041 Decision 1, 3).

## What the real replay needs that ADR-0041's event table lacks

`rules.py` reads fields the table does not have:
- `day`: derivable from `recorded_at` and the learner's time zone;
- `cell_kind` (`check` vs `diagnostic`) and `answer_type` (`choice`, `number`, `exact`, `self`): derivable from the
  served revision's cell, if `cell` and `item` resolve to it;
- `served_as` (`recheck` vs in-lesson vs `review`; a dispute item is a re-check under the same 1-day rule): only if
  the re-check scheduler records it, e.g. in `detail`;
- `session_kind` (`review` vs lesson): from `learner_routes`.

The stage-6 spec needs to record `served_as` and `session_kind`. This is reported, not fixed here.

## Simulated learner (assumptions, none measured)

Schedule, from the ADR and sourced numbers:

| Parameter | Baseline | Source |
| --- | --- | --- |
| Lessons | 23, then the learner stops | pilot/bashir/course.yaml |
| Sessions | 1 per calendar day, 7 days a week | 60 minutes a day: SRV-PLAN default (ADR-0010); 7 days a week: chosen |
| Sessions per lesson | 3 and 4 alternating (mean 3.5): 80 sessions, the course ends on day 79, in week 12 | spikes/study-rate: 4,860 theory minutes / 23 lessons = 211 min ≈ 3.5 sessions of 60 min |
| Concepts per lesson (`teaches`) | 8 | chosen; ADR-0041 caps 10; L02's count is measured later by `prerequisites-cost` |
| Check items per concept | 2 | ADR-0041 minimum |
| Check cell | closes the lesson's last session; every item answered once | ADR-0041 Decision 1 |
| Re-checks | at session start, due concepts in `gap`, `learning`, `mastered`, oldest due first, cap 5; the concept's least recently answered check item; due = last counted day + 1 (`learning`, `gap`), + a doubling interval from 1 day (`mastered`); no recall cards | ADR-0041 Decision 3 (the no-card rule) |
| Review session | the next session after the flag's session (flags of the current session wait: `learner.diagnose` runs after `session_end`), after its re-checks and before the lesson; whole flagged concepts, ≤ 10 items, the rest at the next session; taken unless declined | ADR-0041 Decisions 2, 5, 6 (a) |
| Live rules | streak 3, error run 2, 10 attempts | ADR-0041 |

Every session emits a `session_start` event; only `answer` events change state.

Learner, a two-state (known / not known) model per concept in the style of BKT (Corbett & Anderson 1995), all values
chosen:

| Parameter | Baseline | Meaning |
| --- | --- | --- |
| `p_prior` | 0.3 | known before the lesson |
| `p_read` | 0.7 | learned by studying the lesson, before its check |
| `p_feedback` | 0.3 | learned from the key shown after a wrong answer |
| `p_review` | 0.6 | learned in a review session |
| `p_decline` | 0 | a review session is not taken (declined, or no free minute on 2 days) |
| `guess` | 0.2 | correct while not known |
| `slip` | 0.10 | wrong while known |
| `forget` | 0.01 | per calendar day since the concept was last practised, known → not known |

Sensitivity, one parameter at a time (12 configurations): `slip` 0.03, 0.05, 0.15; `guess` 0; `forget` 0, 0.03;
`teaches` 5, 10; 3 items per concept; 5 study days a week (the course then ends in week 16); `p_prior` 0.1, 0.6.
Reported separately (2 more): `p_decline` 0.5 and 1, the cases in which the ADR's false-alarm measure can classify a
flag at all.

**Truth.** For a mastery decision, "known" = the learner knew the concept just before the deciding answer. For a gap
flag, a **true false alarm** = the learner knew the concept just before the flagging answer.

**Known by construction, not findings:**
- First-exposure share is 0: every check item is answered in the lesson check, so every later item is re-served. The
  simulation cannot inform the ADR's re-served vs first-exposure split.
- D's flag half fails by arithmetic: 8 lesson checks in 4 weeks × 8 concepts × a flag probability of about 0.1 per
  concept gives about 7 flags against 20.
- With every review taken, a lesson-check flag is followed by a re-check and then the review on the next study day,
  so nearly every flag has a review in between and the false-alarm rate reads about 0 whatever the truth. That is
  why G asks whether flags are classifiable, and why the decline configurations exist.
- Mastery precision is about K × (1 − slip) × (1 − forget)^gap + (1 − K) × guess, with K the known share among
  decisions: it under-reads K by about slip + forgetting. Reported as a description, not judged.
- k\* = 2 by arithmetic in every configuration: P(known | 2 correct) = 0.79 × 0.81 / (0.79 × 0.81 + 0.21 × 0.04)
  = 0.987 at baseline, about 0.98 or more in all others (deep-reviewer round 2). So M reduces to "P(length 2 passes
  the ADR bar by course end) ≥ 0.5". This learner model never makes a longer streak necessary, so the result cannot
  show whether the rule discriminates between lengths, and is no evidence for moving the streak to 2.
- G's baseline verdict and its robustness are fixed by construction (no sensitivity parameter touches the review);
  the informative G result is the decline configurations' classifiable share, sensitivity and specificity.
- The learner stops after the last lesson, so the last lessons' decisions and flags get no re-check or review; course
  end censoring and exclusion are slightly overstated against a learner who keeps reviewing.
- `p_decline` is drawn once per session for all waiting flags together, not per flag.
- S: the pre-registered verdict is the `slip` = 0.05 configuration's; `criteria.S.baseline` in `summary.json` is the
  generic verdict at baseline, the robustness reference only.

## Measures

Per configuration, over 1,000 seeds, at each week 1–26 and at course end:

- mastery decisions at streak 3: uncensored n (median, p10, p90), censored share, first-exposure share, share from
  `gap` and its precision, share decided in a review session;
- for each streak length 2–5: P(passes: n ≥ 30 and Wilson 95% lower bound ≥ 0.80), P(some passes), the selected
  length (smallest passing; none if none passes; ADR-0041's fallback "keep 3" is **not** counted as selecting 3);
- pooled precision and pooled known share at each streak length;
- gap flags: count, excluded, `short`, review-in-between and classifiable shares, the operational and the true
  false-alarm rate, and among classifiable flags the sensitivity (true false alarms read as false alarms) and
  specificity (true flags read as not false alarms); P(n ≥ 20 included and > half false alarms);
- re-checks served per study day and the share of study days at the cap of 5.

## Criteria (pre-registered; computed by `run.py`)

| Id | Question | Pass iff |
| --- | --- | --- |
| H | Does the harness apply ADR-0041's table? | every check in `check.py` passes |
| D | Can a 4-week replay decide? | at week 4, the median of uncensored mastery decisions at streak 3 is ≥ 30 **and** the median of included gap flags is ≥ 20 (two separate medians over runs). Also reported: the first week, up to course end, at which each median reaches its n; "none" if the course ends first |
| M | Does the streak rule pick the right length? | Let k\* be the smallest streak length in 2–5 whose pooled known share at course end is ≥ 0.90 (none if none). Pass iff, at course end, P(the rule selects k\*) ≥ 0.5 (if k\* is none: P(no length passes) ≥ 0.5) |
| G | Can the false-alarm measure classify flags? | pooled at course end, classifiable flags / included flags ≥ 0.5. Sensitivity and specificity are reported for every configuration, not judged |
| S | Is the streak rule's bar attainable? | in the `slip` = 0.05 configuration, P(some streak length passes) ≥ 0.5 at course end. Also reported for every configuration, and at weeks 4 and 8 |

**Robustness.** Each criterion's verdict is also computed for each of the 12 sensitivity configurations (S in its
generic form: P(some length passes) ≥ 0.5 in that configuration). A baseline verdict is **robust** if the same verdict
holds in at least 10 of the 12; otherwise it is assumption-dependent, and the differing configurations are listed.
The two decline configurations are reported for every criterion and are not in the count.

The values 0.90, 0.5 (M, G, S), 10 of 12 and 1,000 seeds are chosen. ADR-0041's own numbers (30, 20, 0.80, 2–5, one
half) are used as written.

**Expectations written before the run** (to compare with, not to decide anything): D fails (above); G fails at
baseline and passes with `p_decline` = 1; S and M uncertain.

**What each failure would mean for ADR-0041** (decided now, applied after the run):

- **D fail:** the 4-week replay ends "kept, too few decisions" by design, not by little use. If the medians reach
  their n before course end, recommend that the real replay run until then, with that week as its expected date; if
  not, the rule cannot decide within one pilot course and needs pooling across courses or a smaller n.
- **M fail:** the precision bound does not select the length a known truth calls right; recommend comparing streak
  lengths by a measure that separates slip from mastery (for example the precision difference between lengths), or
  fitting BKT on the replay (ADR-0041 already allows it at $0).
- **G fail:** the false-alarm measure is confounded by the route itself (the review session teaches); recommend a
  measure that does not depend on the absence of a review session, for example the re-check answer served before the
  review session.
- **S fail:** with a 5% slip the 0.80 bound at n ≥ 30 is not reached at any length within the course, and ADR-0041's
  `revisit_when` ("no streak length passes on two consecutive runs") would fire because of the measure, not the rule.

Any change to ADR-0041 that follows goes into a new ADR with `status: proposed` (AGENTS.md); this spike edits no ADR.

**No re-roll.** Seeds 0–999 are fixed and the run is made once. If a bug in `rules.py`, `sim.py` or `run.py` is found
after the run, it is fixed, recorded in the run log below with its effect, and the whole run is repeated; both
results are kept.

## Run log

- 2026-12-04, before the first review: `check.py` was run while writing the harness. Its negative control at 8
  concepts per lesson gave only 6 uncensored decisions over 20 seeds and was changed to 1 concept per lesson. That is
  one observation made before the run: with many gap concepts, the re-check cap censors mastery decisions. One timing
  call of `run.one_run` (seed 999, output not printed) measured 0.03 s per run.
- 2026-12-04, deep-reviewer round 1: changes-required (6 blocking). Fixed before any run: same-session review
  (flags of the current session now wait for the next session); G redefined as classifiability, with decline
  configurations; M redefined as agreement with the truth-selected length, the precision gap described in closed
  form; operationalisation 8 stated, with its vector and the from-`gap` and in-review splits; the course stops at 23
  lessons and M, G, S are judged at course end; self-graded answers filtered by `answer_type`. Non-blocking ones
  taken: live state == replay check, verdicts computed in code, by-construction facts listed, `session_start`
  events, the review cap serves whole concepts, the field list, the progress entry, the `revisit_when` note.
- 2026-12-04, deep-reviewer round 2: **approve**, no blocking. Its notes added above under "Known by construction"
  before the run. The real replay should assert that at least one event is counted (a log without `answer_type`
  counts nothing).
