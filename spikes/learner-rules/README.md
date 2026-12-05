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

---

# Part 1b: the serving model and the re-check cap (pre-registration, 2026-12-05)

**Task** (docs/progress.yaml `V.spike.learner-rules-1b`; ADR-0043 Decision 4, accepted 2026-12-04;
docs/decisions/2026-12-04-owner-confirm-3.md, Q2 and Q3). ADR-0043 states hypothesis **H-cap**: part 1's censoring
(92% of streak-3 mastery decisions without a later item) comes from the re-check cap of 5 and the order that serves
`mastered` last; a larger cap, or slots reserved for `mastered`, would give the precision report its later items.
Part 1b measures that, once, at $0, on simulated learners. **No number in it is a measurement of the owner.** Its
output is the recommendation of ADR-0043's rule; the cap and the order are then the owner's choice of a new
`rules_version` (ADR-0043 Decision 4, "Who decides"). This part changes no ADR and no live value.

## Files (added or changed for part 1b)

| File | What |
| --- | --- |
| `sim.py` | `Params.serving = "adr0043"`: ADR-0043 Decision 3's serving model (below); `Params.reserved_mastered`; `Params.review_first` (the session order). The default `"adr0041"` is part 1's schedule, byte-identical (`check.py` compares part 1's output for seeds 7, 8, 11 with its sha256 taken before this change) |
| `rules.py` | `derive`: `session_kind` and `served_as` read from the log's `session_start` and `serve` rows (Decision 3), refusals included; `probes`, `probe_window`: Decision 1's gap-flag probe; `day_of`: the calendar day in Asia/Dubai |
| `check.py` | Criterion H1b, added to part 1's checks (below) |
| `run1b.py`, `run1b.sh` | The pre-registered run: 7 configurations × 1,000 seeds (0–999), with per-run integrity assertions; writes `results/summary-1b.json` |

## The serving model (ADR-0043 Decision 3, as simulated)

1. **Sessions.** Every session writes a `session_start` row with its `session_kind`, `lesson` or `review`. A review
   session is a session of its own (id `s<day>r`), opened on a study day when gap flags of earlier sessions wait and
   the review is not declined. **On such a day the review session is opened first, then the lesson session**
   (chosen: part 1 also served the review before the lesson). Decision 3 allows either order ("whichever session
   the learner opens first"), and **review-first is the less favourable order for the probe**: a flagged concept
   that does not fit the review session's re-check cap gets its review items in that same session, which makes it
   `review_first` and, by the 1-day rule, no longer due in the lesson session. With the lesson session first, the
   same concept has up to two caps of re-check slots (lesson, then review session) before any review row. The
   baseline is therefore also run with the lesson session first (`cap5/slots0 lesson-first`, reported only, not a
   candidate; flags of the current session still wait for the next study day). Revised 2026-12-05 after
   deep-reviewer round 1.
2. **`serve` rows.** At `session_start` the server writes one `serve` row per scheduled item: first the due re-checks
   (`served_as = recheck`), then, in a review session, the review items (`served_as = review`), skipping any item
   already scheduled in that session. No item is served twice in a session. Dispute items are not simulated.
3. **Re-checks in every session.** Each session, lesson or review, schedules its own due re-checks under the cap. A
   concept re-checked in the review session is not due again that day (the 1-day rule: due = last counted day + 1),
   but due concepts left over by the review session's cap are served by the lesson session. **So a study day with a
   review session can serve up to twice the cap in re-checks**; this follows from Decision 3 ("every session ...
   schedules its due re-checks") and ADR-0041's per-session cap, and is reported (two-session day share).
4. **The cap and reserved slots** (H-cap). The due concepts are ordered as in ADR-0041 and part 1 (`gap`, `learning`,
   `mastered`; oldest due first). With `r` reserved slots, the `r` oldest due `mastered` concepts are taken first;
   the remaining `cap − taken` slots go to the rest in that order (mastered included). Fewer than `r` due `mastered`
   concepts leave the unused slots to the others. The chosen set is served in the ADR-0041 order. The item is the
   concept's least recently answered check item (ADR-0041). **Ties** on (state, due day) keep the order in which
   the concepts were first answered (a stable sort over the simulator's insertion order: earlier lesson first, then
   concept index), as in part 1. This differs from SRV-LEARNER's draft "ties by concept id" and decides which
   same-day flags miss a probe at the cap; it is stated, not varied.
5. **The review.** Whole flagged concepts, at most 10 review items counted by `served_as = review` rows (an item
   already scheduled as a re-check is skipped and does not use the budget); the rest wait for the next session. The
   learner learns with `p_review` before answering the concept's review items (part 1).
6. **`served_as` and `session_kind` are read from the events.** In this model an `answer` row carries neither: the
   replay derives them with `rules.derive` from the session's first `session_start` row and its `serve` row for the
   item (else `in_lesson` in a lesson session; else refused, which voids the run). Values on an answer row would be
   ignored (Decision 3: the server is the source). Decision 3's "and the item is in its pinned revision" is not
   simulated (there are no revisions), nor are dispute items. A concept flagged again while its review still waits
   is queued once (part 1 could queue it twice; in part 1b that would serve an item twice in a session). So a
   concept mastered, revoked and flagged again while its first review still waits is not queued again, and the
   waiting review may serve it in the same session or day as the new flag (deep-reviewer round 2: 0 occurrences in
   7 configurations × 300 seeds disjoint from 0–999).
7. **What counts** is part 1's (`rules.counted`, operationalisations 1–9 above unchanged): a re-check answer counts
   under the 1-day rule; review answers count without it (operationalisation 8). In-lesson answers are now
   `in_lesson` (ADR-0043's name; part 1 wrote `lesson`).
8. **The day.** The 1-day rule's calendar day is the owner's local day in **Asia/Dubai** (UTC+4, no daylight saving;
   the owner, confirm round 3, Q3). The simulation has integer days and sessions within a day, so the zone changes
   nothing in it; `rules.day_of` derives the day from `recorded_at` for part 2, with a `check.py` vector
   (19:59:59 UTC is still 4 December in Dubai; 20:00 UTC is 5 December).

Everything else, the learner and the schedule, is part 1's baseline (README tables above: 23 lessons, 8 concepts, 2
items, 1 session a day, 7 days a week, `p_decline` 0, slip 0.10, guess 0.2, forget 0.01, `p_prior` 0.3, `p_read`
0.7, `p_feedback` 0.3, `p_review` 0.6). No sensitivity configurations: ADR-0043 names only the cap grid.

## Arms

| Config | Cap | Slots reserved for `mastered` | Role |
| --- | --- | --- | --- |
| `cap5/slots0` | 5 | 0 | **baseline**: ADR-0041's values under the new serving model, run in the same session |
| `cap5/slots1` | 5 | 1 | candidate 1 |
| `cap5/slots2` | 5 | 2 | candidate 2 |
| `cap8/slots0` | 8 | 0 | candidate 3 |
| `cap8/slots1` | 8 | 1 | candidate 4 |
| `cap8/slots2` | 8 | 2 | candidate 5 |
| `cap5/slots0 lesson-first` | 5 | 0 | reported only: the baseline with the lesson session opened first on review days |

1,000 runs each, seeds 0–999 (part 1's), the same seeds in every configuration.

## Measures (ADR-0043 Decision 4), per configuration, at course end

The window is `[0, last study day + 1)` (operationalisation 6, course end); every flag and decision is evaluated
with what happened inside it.

1. **Uncensored decisions at course end** (judged): per run, the number of `mastered` decisions at streak 3 whose
   next counted event on the concept is at least 1 day later and inside the window (`rules.mastery_window`,
   part 1's unit, operationalisation 4). Statistic: the median over the 1,000 runs (`statistics.median`: with an
   even count it is the mean of the two middle values, so 29.5 does not meet 30); p10 and p90 by nearest rank,
   reported. Also reported: the censored share (pooled), and the share of uncensored decisions whose next counted
   event is a `recheck` (Decision 1's n counts "a later counted re-check"; part 1's unit counts any counted event;
   if the share is below 1, RESULT.md says how far the two units differ).
2. **Re-check minutes per study day** (judged): 1 minute per `serve` row with `served_as = recheck` (ADR-0041's 1
   minute an item). Per run, the mean over its study days (days with a `session_start`); statistic: **the median of
   those per-run means over the 1,000 runs**, which is judged. Reported, not judged: that median as a share of the
   60-minute day (Decision 4: "against the 60-minute day"); p90 of the per-run means; over all study days of all
   runs pooled, the daily p50, p90 and maximum and the share of days above 10 minutes. The other reading of
   "median re-check minutes a study day", the pooled daily median (nearest rank), is also put through the rule
   (`recommendation_pooled_daily_median_reading`), and RESULT.md states whether the pick is the same.
   Review items and lesson time are not in these minutes (Decision 4 names re-check minutes); review items per study
   day are reported.
3. **Days from a gap flag to its probe** (reported): over probed flags pooled over runs, probe day − flag day:
   median, p90 (nearest rank), mean, and the share within 1 day.
4. **Share of gap flags with a probe before the review** (reported): every gap flag raised in the window, each
   classified at course end as `probed` (its first counted `recheck` answer after the flag comes before any `review`
   answer on the concept, both inside the window), `review_first` (a review answer first) or `no_recheck` (neither
   inside the window, e.g. the last lesson's flags: the learner stops after it). Pooled: probed / all flags (the
   primary figure), review-first and no-re-check shares, and probed / (probed + review-first). "Before" is the
   order of answers, which in this simulation equals the order of `serve` rows.

Also reported: the share of probes answered correctly (Decision 1 reports it; Decision 2's confounds apply), the
median number of flags per run, and the share of study days with two sessions.

## Recommendation rule (ADR-0043 Decision 4, verbatim, applied in code by `run1b.py`)

> Recommend the smallest cap, then the fewest reserved slots, whose median uncensored decisions at course end are
> ≥ 30 and whose median re-check minutes are ≤ 10 a study day (*chosen*). If none qualifies, recommend no change.

- **Candidates:** the five configurations Decision 4 names, in the order cap 5 slots 1, cap 5 slots 2, cap 8 slots 0,
  cap 8 slots 1, cap 8 slots 2. The first that meets both bars is the recommendation; none → "no change".
- **The baseline** (cap 5, slots 0) is not a candidate (Decision 4 runs "the five configurations ... other than the
  baseline"); it is checked against the same two bars and reported (`baseline_meets_bars`). If it meets them,
  RESULT.md prints the rule's pick and, next to it, "the baseline already meets both bars", since cap 5 with no
  reserved slot is the literal smallest cap and fewest slots; the rule's output is not altered.
- The thresholds 30 and 10 are ADR-0043's (30 is ADR-0041's n; 10 is *chosen* in ADR-0043). This spike adds none.

**ADR-0043 `revisit_when` (3)** reads: "part 1b, at baseline and at course end, shows a probe before the review for
fewer than 90% of simulated gap flags". Reported mechanically as `revisit_when_3_fires`: measure 4's primary figure
(probed / all flags) in `cap5/slots0`, < 0.90 or not. That figure is from the review-first order, the lower of the
two session orders for the probe share; the lesson-first figure is reported next to it
(`revisit_3_lesson_first_below`), as is the resolved reading probed / (probed + review-first)
(`revisit_3_resolved_reading_below`). If either falls on the other side of 0.90 from the primary figure,
RESULT.md says so; `revisit_when_3_fires` stays the primary figure's. The result only reports it; acting on it is
the owner's.

## Criteria

| Id | Question | Pass iff |
| --- | --- | --- |
| H1b | Does the harness implement Decision 3 and the probe? | every check in `check.py` passes (part 1's 32 and part 1b's): part 1's simulation unchanged (3 sha256); Asia/Dubai day boundary; `derive` (serve row, in-lesson default, review session, retried start, client values ignored, 2 refusals); probe vectors (probe, review first, no re-check, causal window); and for caps/slots (5, 0), (5, 2), (8, 1) and (5, 0) lesson-first × seeds 7, 8: answer rows carry no `served_as`/`session_kind`, `derive` equals the simulator's own `served_as`, live state equals the replay of the derived log, no item twice in a session, re-checks before review items (rows and answers), the cap per session, reserved slots taken when `mastered` concepts are due, review sessions with re-checks exist |

There is no pass/fail on H-cap itself: Decision 4's rule turns the measures into a recommendation, and the
recommendation is the result.

## Void conditions

The run is void (fix the cause in a commit, log it, re-run) if: `check.py` fails; `derive` refuses an answer; a
per-run integrity assertion of `run1b.py` fails in any of the 7,000 runs (`integrity`: live state equals the replay
of the derived log; `derive` equals the simulator's own `served_as`; no item served twice in a session and every
served item answered; every answer counted; reserved slots honoured); a configuration has fewer than 1,000 runs;
the run is made from a commit other than the one recorded with this pre-registration's approval (`summary-1b.json`
records `meta.commit` and the spike directory's uncommitted changes, `meta.dirty`, which must be empty); an
exception stops it before `results/summary-1b.json` is written.

## Expected outcome (written before the run)

- Baseline: median uncensored decisions near part 1's 12 (the serving model adds re-checks only on review days);
  re-check minutes about 5–6 a study day; probe before review for about 93–97% of flags (gap is served first; the
  last lesson's flags have no re-check).
- Reserved slots raise uncensored decisions more per slot than a larger cap without reservation (`mastered` is last in
  the order). Expected recommendation: `cap5/slots1` or `cap5/slots2`; `revisit_when` (3) not firing.
- Lesson-first baseline: a probe share at or above the review-first one (an expectation from the mechanism, pooled;
  not guaranteed run by run, since the order also changes the random draws).

## Known by construction, not findings

- Minutes at cap 5 cannot exceed 10 a study day (at most two sessions, 5 each); at cap 8 up to 16. So every cap-5
  candidate meets the minutes bar by construction, and the rule's choice among them rests on decisions alone.
- Reserved slots take re-check slots from `gap` and `learning`; the probe share and delay can only stay or worsen
  at a fixed cap, which is why they are reported next to the rule.
- The learner stops after the last lesson: its flags are `no_recheck` and its decisions censored, as in part 1.
- `p_decline` is 0, so every flag gets a review session. With the review opened first, a flag's re-check is served
  in the review session ahead of its review items only if it fits that session's cap; a flag that does not fit is
  `review_first` (above, session order). By that mechanism the review-first order is expected to give the lower
  probe share of the two orders (an expectation, not a by-construction bound: the random draws differ).
- The re-check schedule of the counterfactual streak lengths is not re-simulated (operationalisation 3); part 1b
  reports streak 3 only.

**Cost:** $0. No model call, no network, no secret, no `reader up`, no Docker. Standard-library Python 3.14
(`python3 -I`). A timing call measured about 0.012 s per run (7,000 runs: under 2 minutes).

**No re-roll.** Seeds 0–999 are fixed and `bash spikes/learner-rules/run1b.sh` is run once. A bug found after the run
is fixed, logged below with its effect, and the whole run repeated; both results are kept. A changed configuration is
a new dated pre-registration, committed before its run.

## Run log (part 1b)

- 2026-12-05, agent, before the review: `check.py` run while writing the harness (79 checks, all pass; it prints
  no measure of part 1b). One timing call of `run1b.one_run` + `summarise` for seed 999 in each of the 6
  configurations, output not printed: 0.010 s per run. Pre-registration committed as 04d6bc92.
- 2026-12-05, deep-reviewer round 1 on 04d6bc92: changes-required, 1 blocking: the review-first session order was
  justified by a false claim and can only lower the probe share and `revisit_when` (3). Fixed before any run: the
  order stated as the less favourable one with its mechanism, the lesson-first baseline added as a reported-only
  configuration, how `revisit_when` (3) is read under it pre-registered, "Known by construction" corrected.
  Non-blocking ones taken: the tie-break stated; the baseline-meets-bars wording; the pooled-daily-median reading
  also put through the rule; the even-count median stated; the share of next events that are re-checks reported;
  per-run integrity assertions in `run1b.py` (void on failure) and a lesson-first case in `check.py` (91 checks);
  commit, dirty state and Python version recorded in `summary-1b.json`; the minutes as a share of 60; the revision
  condition stated as not simulated; a re-flagged concept queued once; `flags()` skips a review session's
  non-answer rows (part 1 unchanged: its review sessions have only answers; the 3 sha256 still match); stale
  `rules.py` docstrings. Timing call repeated over the 7 configurations (seed 999, output not printed): 0.012 s per
  run.
- 2026-12-05, deep-reviewer round 2 on 52c579bb: **approve**, no blocking (relayed by the coordinator). Non-blocking
  ones applied before the run: `run1b.py` now refuses (Void) before the first run if `git rev-parse` fails or the
  spike directory has uncommitted changes (a re-run after a void must first commit or move
  `results/summary-1b.json`, logged here); the re-queue sentence added to serving-model item 6; the lesson-first
  ordering stated as an expectation, not by construction; `run1b.sh` no longer forwards a run count. Committed as
  19eadb71.
- 2026-12-05T18:55:29Z, agent, `bash spikes/learner-rules/run1b.sh` (19eadb71): measured, not void. 91 checks
  pass; 7 × 1,000 runs, no integrity assertion raised; 80 s. Rule: recommend `cap5/slots1` (baseline also meets
  both bars); `revisit_when` (3) does not fire (0.955). Numbers in RESULT.md, `results/summary-1b.json`. Cost $0.
