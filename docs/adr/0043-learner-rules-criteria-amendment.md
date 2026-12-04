---
id: ADR-0043
title: Learner-rules criteria from the part-1 simulation — pooled replay with two checkpoints, a slip-aware streak test by a pooled BKT fit, a review-independent false-alarm probe, `served_as` and the session kind in learner events (amends ADR-0041)
status: proposed            # the owner decides (H3)
date: 2026-12-04
verified_by: "proposed: spikes/learner-rules part 1b, pre-registered in its README and reviewed before it runs ($0, simulated learners), applying criteria B1-B3 of Decision 6; SRV-LEARNER tests that `served_as` is assigned by the server from the session's `serve` rows, that a retried session start writes no second schedule, that no item is served twice in one session, that every session serves its due re-checks before any review item, and that export then import reproduces `serve` rows and `served_as`; trace-check green"
revisit_when: "proposed: part 1b fails B1; at both checkpoints of Decision 1 the pooled fit is valid and no streak length in {2, 3, 4, 5} reaches the statistic of Decision 2; the fit is invalid at two successive checkpoint attempts with at least 200 counted answers each; or more than half of 20 or more gap flags have no probe"
supersedes: []
amends: [ADR-0041]
---

## Context

ADR-0041 (accepted by the owner, 2026-12-04; open questions answered the same day: Q1 a minimal SRV-KB registry slice before stage 6, built; Q2 reorder, depth and placement decided after learner-rules; Q3 a 4-hour idle end of a session) fixes the learner model and pre-registers a $0 replay, learner-rules, that may change two values after 4 weeks of the owner's stage-6 events: the mastery streak (3) and the gap error run (2).

Part 1 of that spike ([spikes/learner-rules/RESULT.md](../../spikes/learner-rules/RESULT.md), 2026-12-04; pre-registration and result each approved by deep-reviewer) ran ADR-0041's own schedule with simulated learners: 15 configurations × 1,000 seeds, $0. **No number in it is a measurement of the owner.** It found that the criteria, as written, cannot do their job:

| Criterion | Finding (baseline unless noted) | Why |
| --- | --- | --- |
| D: can a 4-week replay decide? | **Fail, robust (12 of 12).** Week 4: median 8 uncensored mastery decisions against n ≥ 30, and 10 included gap flags against n ≥ 20. At course end (week 12) still 12 decisions; flags reach 20 in weeks 7–10 | The re-check cap of 5 is hit on 96% of study days (4.81 a day); `mastered` is served last, so 92% of streak-3 decisions are censored (no later item) |
| M, S: the streak rule | M pass, **not robust (8 of 12)**: fails at slip 0.15, forgetting 0.03 a day, 10 concepts a lesson, 3 items a concept. Streak 3 is selected in ≤ 0.5% of runs in any configuration while its known share is ≥ 0.969. At baseline the rule selects 2 in 62% of runs | Precision counts a slip or forgetting after mastery as a wrong mastery decision: at streak 3, known share 0.989 against precision 0.791. RESULT.md calls the selection of 2 "no evidence for moving the streak to 2" |
| G: the false-alarm measure | **Fail.** In every configuration where every review is taken (the baseline and 11 of the 12 sensitivity configurations) it classifies no flag and reads 0 false alarms, against a simulated truth of 13–28% at slip ≥ 0.10. At 3 items a concept it reads 0.148 against 0.190; with no review taken, 0.346 against 0.150 | ADR-0041's own review session follows nearly every flag, and "no review in between" is the measure's condition |
| The event log | — | `rules.py` needs `served_as` (re-check, in-lesson, review, dispute) and whether a session is a review session; ADR-0041's event table records neither |

Two more facts bound the fix:
- **A smaller n does not help under the same bar.** The Wilson 95% lower bound (z = 1.96) of x correct out of n reaches 0.80 only at n ≥ 16, and for 16 ≤ n ≤ 24 only with every decision correct (16/16: 0.806; 20/20: 0.839; 19/20: 0.764; 23/24: 0.798); at n = 30 it needs 29 (computed, this ADR). At a slip of 0.10, 16 correct in a row has probability 0.9^16 ≈ 0.19 even when every decision is right.
- **ADR-0041 already allows a BKT comparison at $0 on the replay** (Rejected options, A2): BKT was rejected for the live rules because 4 parameters per concept cannot be fitted from one learner's few answers per concept. Pooled over all of the learner's concepts, it is 4 parameters in all.

The research note [docs/research/learning-skills-abstraction-2026-12.md](../research/learning-skills-abstraction-2026-12.md) (2026-12-04) proposes far-case check items (its catalogue rows A1 and A7) that change which items learner-rules reads; Decision 7 takes them up.

This ADR changes how learner-rules decides, what the log records and the order in which a session serves its items. It changes **no state rule and no value**: streak 3, error run 2, 10 attempts, the 1-day rule, the re-check cap of 5 and its order stay as ADR-0041 set them. ADR-0039 A6 applies: the new decision rules are written here, before part 1b and the real replay run.

## Options

| Question | Option | Gives | Costs (numbers) |
| --- | --- | --- | --- |
| n and the window (D) | **P1. Pooled, cumulative, two checkpoints** | Every counted event since stage 6 began, across all of the learner's courses; a decision needs two checkpoints with fresh data between them | The 4-week date becomes "when n is met twice": flags in weeks 7–10 at the first checkpoint (simulated); mastery precision at baseline not within one course |
| | P2. Smaller n, same bar | Earlier verdicts | n < 16 can never pass 0.80; 16–24 needs a perfect run (computed above) |
| | P3. Lower the bar | Earlier verdicts | A precision bound that slips already depress, read with less certainty; it does not fix what precision measures |
| Streak length (M) | **S1. Pooled BKT fit, robust over its likelihood set** | Separates slip and guess from mastery; uses every counted answer, so censoring does not shrink n | A model fit; identifiability unmeasured on real data, hence the likelihood-set rule and the validity gate (Decision 2) |
| | S2. Precision relative to a ceiling (accuracy on concepts correct ≥ 5 times in a row) | Model-free; cancels slip | Needs the same later items that 92% censoring removes |
| | S3. Keep ADR-0041's precision bound | No change | Not robust (8 of 12); selects 2 through slip in 62% of baseline runs, and 3 in ≤ 0.5% of runs while streak 3 is ≥ 96.9% known |
| False alarms (G) | **F1. The probe: the first re-check after the flag, before any review, read through the pooled fit** | Independent of whether a review follows; corrects for guess, slip and part of the learning from the key | The same fit as S1; one answer per flag |
| | F2. The probe's raw share correct | No model | Reads guessing (0.2 simulated) and learning from the key as false alarms |
| | F3. Keep ADR-0041's measure | No change | Classifies no flag whenever every review is taken (by construction) |
| The log | **L1. A server-written `serve` row per scheduled item; `served_as` and `session_kind` assigned by the server** | The replay reads them from the log alone; export → import keeps them; served but unanswered items are visible | One event kind and two columns |
| | L2. Record them in `detail` | No schema change | `detail` is kind-specific free data; nothing makes the server, not the client, the source |
| Re-check cap and order | **H1. A hypothesis with a measurement plan** | No live change before evidence | Censoring stays as simulated until measured |
| | H2. Change the cap or reserve slots for `mastered` now | More uncensored decisions | Unmeasured: minutes a day and gap-flag delay unknown |
| Far-case items (note A1, A7) | **T1. A1 as ordinary check items through its own spec; A7 a hypothesis with a measurement plan; Decisions 2–3 decide nothing on faceted items until a per-facet fit is pre-registered** | No rule change; facet accuracy measured before re-checks change | Delayed transfer unmeasured until A1 items exist |
| | T2. A7 now: re-checks serve the far-case item | Every re-check tests transfer | Harder items read as slips or forgetting under one pooled guess and slip; unmeasured rise in revocations and gap flags |

## Decision

P1, S1, F1, L1, H1, T1. Every number marked *chosen* is an initial policy value (ADR-0039 A5).

**1. Pooled replay, two checkpoints.** learner-rules part 2 replays, at $0, every counted event (ADR-0041 Decision 3's definition, unchanged) since the learner's first stage-6 event, across all of the learner's courses. Concepts are keyed by canonical `con:` id at the run's `registry_version`. It runs weekly from 4 weeks after that first event; weekly runs report, and only the two checkpoints below decide.
- **Checkpoint A** of a criterion is the first weekly run at which its n is met and its fit is valid (Decision 2). If the fit is invalid there, A moves to the next weekly run at which it is valid.
- **Checkpoint B** is the first later weekly run that adds at least n new units since A (new mastery decisions for the streak, new probed flags for the gap rule) and has a valid fit. B is judged on the whole log, so its data overlap A's; the n new units are the fresh part, and the overlap is accepted.
- **Change.** A value changes only when A and B select the same value and it differs from ADR-0041's value. It changes once: after one change, that criterion stops deciding and reports only. A further change needs a new ADR, so the cumulative log never mixes two `rules_version`s inside one decision.
- **No change** at B (the two disagree, or both select ADR-0041's value): the value stays, and the criterion reports only from then on.
- n is not lowered (P2 rejected).
- **ADR-0041 open question 2** (reorder, depth, placement) is taken up once both criteria have reached checkpoint B, or at the end of the first course, whichever is first.

**2. The streak length, by a pooled BKT fit.** The live rule stays A1 (rules as data). BKT (Corbett & Anderson 1995) is a replay-only measure here.
- **Fit.** Four parameters, p(L0), p(T), guess, slip, shared by all of the learner's concepts. They are fitted by maximum likelihood on each concept's counted events in `seq` order, over a fixed grid: step 0.05 for p(L0) and p(T) in [0.05, 0.95], and for guess and slip in [0.05, 0.45] (*chosen*; 19 × 19 × 9 × 9 = 29,241 points). The fit uses all the counted events of the run.
- **Valid fit**, all three:
  - at least 200 counted answers (*chosen*);
  - the maximum lies inside the grid, not on a guess or slip bound of 0.45 (*chosen*: a known learner answers correctly more often than an unknown one);
  - refitted without the last 2 weeks, its next-answer log loss on those weeks (at least 50 counted answers, *chosen*) is lower than that of a constant predictor at the earlier weeks' accuracy, clamped to [0.01, 0.99].

  An invalid fit decides nothing; the run reports it.
- **Statistic.** For each streak length k in {2, 3, 4, 5}, the replay at k (spike operationalisation 3) yields its mastery decisions. For each decision, the filtered posterior P(known) after the deciding answer; the statistic is the mean over all decisions at k, censored ones included, since the posterior needs no later item.
- **Selection.** k is the smallest length whose statistic is ≥ 0.95 (*chosen*; Corbett & Anderson 1995 use 0.95 as the mastery criterion) over at least 30 decisions at k (ADR-0041's n).
- **The likelihood set (identifiability).** BKT parameter sets with nearly equal likelihood can give different posteriors. So a selection counts only if every grid point within 4.74 log-likelihood units of the maximum selects the same k (*chosen*: half the 95% point of χ² with 4 degrees of freedom, a profile-likelihood region). Otherwise the run selects nothing, which counts as "no change" at a checkpoint.
- **Known biases, stated.**
  - BKT has no forgetting, so forgetting reads as slip.
  - One pooled guess covers `choice`, `number` and `exact` items, whose guess rates differ.

  Part 1b measures both in simulation (Decision 6).
- **Still reported, deciding nothing in any case:** ADR-0041's mastery precision with its Wilson bound, separately for re-served and first-exposure items and by `served_as`. The precision rule no longer selects a streak length, whatever part 1b finds. At baseline it selected 2 through slip in 62% of simulated runs.

**3. The gap rule, by a review-independent probe.**
- **The probe** of a gap flag is the concept's first counted answer with `served_as = recheck` after the flag, served before any `review` item on that concept. Decision 4 makes that the normal case.
- **A flag has no probe** when, within the run:
  - no such re-check occurred;
  - a review item on the concept came first;
  - or the concept became `disputed` before the probe.

  The last is informative missingness: a learner who disputes may know the concept. Flags without a probe are counted and reported by reason.
- **Estimate.** For each probed flag, the fit's smoothed posterior P(known) of the state that emitted the flagging answer (before that answer). It is computed from the concept's counted answers up to and including the probe and none after. f̂ is the mean over probed flags.
- **Rule.** The error run changes from 2 to 3 under Decision 1's checkpoints, with n = 20 probed flags (ADR-0041's n), when f̂ > 0.5 (ADR-0041's "more than half"). The same likelihood-set rule applies: every grid point within 4.74 units must give f̂ on the same side of 0.5. It needs the same valid fit as Decision 2.
- **Known bias, stated.** The key shown after a wrong answer can teach. The fit's p(T) absorbs part of that learning, and the rest reads as a false alarm, which biases toward a looser gap rule. Part 1b measures the simulator's version of this bias; item-specific memory of a seen key is not in the simulator.
- **Still reported, deciding nothing:** ADR-0041's measure (two counted correct answers with no review in between).

**4. Sessions record how each item was served (amends ADR-0041 Decisions 2, 3 and 6).**
- **Opening a session.** The server writes `session_start`. A retried start with the same session id inserts nothing and writes nothing else.
- **Session kind.** A review session is a session of its own, opened from a `learner_routes` review action (ADR-0041 Decision 6 a); its `session_kind` is `review`. Every other session is `lesson`. The server sets `session_kind` on the `session_start` row only, from how the session was opened, never from the client.
- **The `serve` kind.** In the transaction that inserts `session_start`, and only if that row was inserted, the server writes one `serve` row per item it schedules into the session:
  - first the due re-checks (ADR-0041's cap and order), `served_as = recheck`;
  - a `disputed` concept's dispute item, `served_as = dispute`;
  - in a review session, then the review items, `served_as = review`, skipping any item already scheduled in this session.

  A `serve` row's id is derived from (learner, session, item), so no item is served twice in one session.
- **Order.** Every session, lesson or review, schedules its due re-checks and dispute items before anything else. A concept's probe therefore precedes any review of it, whichever session the learner opens first. A re-check answered earlier that day is no longer due, because of the 1-day rule.
- **`served_as`** is a column, set by the server on `serve`, `answer` and `recall_rating` rows and null on every other kind:
  - an answer takes the `served_as` of its session's `serve` row for that item;
  - with no such row, it is `in_lesson`, and only if the session is a lesson session and the item belongs to the session's pinned revision;
  - otherwise the server refuses the answer.

  The `serve` rows are authoritative. They also show the items served and never answered, which the replay needs for censoring.
- **First attempt.** ADR-0041's "first attempt per (item, session)" is unchanged; with one `serve` row per item and session, an item has one first attempt per session.
- **Deletion and export.** The deletion rule and the export of ADR-0041 cover the new kind and columns unchanged.

**5. The re-check cap and order: a hypothesis, not a decision.** Hypothesis H-cap: censoring comes from the cap and the order. The cap of 5 is hit on 96% of simulated study days, and `mastered` is served last. A larger cap, or slots reserved for `mastered`, would give ADR-0041's precision measure the later items it lacks.
- **Measurement plan.** Part 1b runs the five configurations of cap ∈ {5, 8} × slots reserved for `mastered` ∈ {0, 1, 2} other than the baseline (5, 0), on the same 1,000 seeds. It reports:
  - uncensored decisions at course end;
  - re-check minutes per study day, at ADR-0041's 1 minute an item, against the 60-minute day;
  - days from a gap flag to its probe;
  - Decision 2's selection.
- **Recommendation rule** (written now): recommend the smallest cap, then the fewest reserved slots, whose median uncensored decisions at course end are ≥ 30 and whose median re-check minutes are ≤ 10 a study day (*chosen*); if none qualifies, recommend no change.
- **Who decides.** The cap and the order are policy values in `rules.yaml` (ADR-0039 A5). A change is a new `rules_version`, proposed to the owner with part 1b's numbers; it applies only after the owner agrees.

**6. Part 1b, pre-registered before the real replay (A6).** A $0 simulation that runs once. It reuses part 1's harness, seeds and 15 configurations, and simulates Decisions 1–4 as written: the serving model of Decision 4, with `served_as` and `session_kind` read from the events, and both checkpoints. Its README section is written and reviewed before it runs.

**Configurations added**, with the expected k\* or false-alarm rate from the closed form P(known | k correct) = K(1 − s)^k / (K(1 − s)^k + (1 − K)g^k). Here K = p_prior + (1 − p_prior) × p_read is the known share at the first counted answer; the closed form ignores learning and forgetting between answers. The simulated values are computed first and are the ones judged.
- **k3:** p_prior 0.1, p_read 0.3, guess 0.2, slip 0.10. K = 0.37, and the closed form gives 0.922 at length 2 and 0.982 at length 3, so k\* = 3 with a margin.
- **fa-high:** p_prior 0.6, slip 0.40. The closed form gives P(known | 2 wrong) = 0.65, so the true false-alarm rate is expected above 0.5. At baseline the closed form gives 0.056 against a simulated 0.175, which is why the simulated value is judged.
- **guess-mixed:** half the items guess 0.25 (`choice`), half 0.02 (`number`).
- **feedback:** p_feedback 0 and 0.6.
- **negative control:** correctness independent of the state, correct with probability 0.6.
- **H-cap:** the five configurations of Decision 5.

**Criteria.** Robust means the same verdict in at least 10 of part 1's 12 sensitivity configurations.
- **B1, the fit.**
  - Valid at checkpoint A in at least 90% of baseline runs.
  - In at least 80% of baseline runs, the fitted guess and slip lie within 0.10 of the simulator's values (*chosen*).
  - In the negative control, no value changes in at least 95% of runs.
- **B2, the streak.** Let k\* be the smallest length whose simulated known share is ≥ 0.95.
  - Where k\* ≠ 3 (the baseline, where part 1 measured k\* = 2), P(the streak changes to k\*) ≥ 0.5.
  - Where k\* = 3 (k3), P(the streak changes) ≤ 0.10.
  - In every configuration, P(it changes to a value other than k\*) ≤ 0.10.
  - The k\* = 3 condition holds in guess-mixed too, if its k\* is 3.
- **B3, the gap rule.** The simulated truth is computed over the same probed flags.
  - Where it is ≤ 0.5 (part 1: 0.028–0.281 in every configuration), P(the error run changes) ≤ 0.10, robust.
  - In fa-high, P(it changes) ≥ 0.5.
  - In the baseline, at least half of all flags have a probe.
  - |f̂ − truth| pooled is reported, including under feedback.

**Outcomes, fixed now:**
- **B1 fails, or B2 fails, or B2 passes but not robustly:** Decision 2 is not used. The streak stays 3 for stage 6, precision is reported only, and a change needs a new ADR.
- **B1 fails** also disables Decision 3.
- **B3 fails, or passes but not robustly:** Decision 3 is not used. The error run stays 2, and both measures are reported only.
- **k3's simulated k\* is not 3, or fa-high's simulated truth is ≤ 0.5:** the criterion that needed that configuration cannot be tested. It counts as failed, with that outcome.

Every outcome is reported to the owner. A failed criterion is not retuned and re-run (part 1's no-re-roll rule).

**Bias, stated.** The simulated learner is BKT-shaped (with forgetting), so B1–B3 are an optimistic check of S1 and F1. On real data the checks are the validity gate and the likelihood-set rule.

**7. Far-case items: hypotheses with a measurement plan, not a decision.** The research note [docs/research/learning-skills-abstraction-2026-12.md](../research/learning-skills-abstraction-2026-12.md) (2026-12-04) proposes two skills that touch the items learner-rules reads. Section 4.2 has its catalogue, rows A1 and A7; section 4.4 its conflicts with ADR-0041; section 7, question 5, asks whether A7 belongs in this amendment.
- **A1, principle-pair.** For each `teaches` concept, the drafter writes two cases and a principle, and the lesson's check gets two machine-graded items naming that concept: a principle item and a far-case item (`facet: principle`, `facet: far_case`). The far case is labelled by what differs: domain, context or representation (Barnett & Ceci 2002).
  - **It fits ADR-0041's limits.** The two items are the concept's 2 required machine-graded items, so 10 concepts × 2 = 20 stays within the check cell's cap. They count as ordinary first-attempt `check` items, and no state rule changes.
  - **It is not per-learner adaptation.** It is compile-time content approved at G2, the same for every learner, so ADR-0041's rejection of C2 stands.
  - **Its decision is elsewhere.** Its cost spike, `principle-pair-cost`, and its within-learner experiment are pre-registered in the note (sections 5 and 6); its decision belongs to its own spec.
  - **It already changes what learner-rules reads.** ADR-0041's "least recently answered" re-check rotates between a concept's two items, so about every second re-check, and every second probe, would be a far-case item, and an error run of 2 inside one check would include a transfer item. Harder far-case items under one pooled guess and slip read as slips or forgetting.
  - **Therefore (pre-committed):** once any counted item carries a `facet`, Decisions 2 and 3 decide nothing until a per-facet fit (guess and slip per facet) is pre-registered and passes part-1b-style checks. Until then both values stay at ADR-0041's.
- **A7, the far-case probe in re-checks.** A due re-check would always serve the concept's `far_case` item instead of ADR-0041's "least recently answered machine-graded check item". That changes ADR-0041 Decision 3's item choice and would need its own amendment.
  - **Hypothesis H-far:** a far-case re-check measures delayed transfer of the concept, not recall of a seen item.
  - **Risk:** more revocations and gap flags through item difficulty, not through the learner. The note expects far-case items to be harder; that is unmeasured.
- **Measurement plan.** A7 is not switched on here. The real replay reads each item's `facet` from the served revision, as it reads `answer_type`. Once A1 items exist, each weekly run reports:
  - first-attempt accuracy by facet and by `served_as`;
  - the share of re-checks and probes by facet;
  - revocation and gap-flag rates before and after A1 items appear;
  - the per-facet fit, report-only until pre-registered as above.

  A7 is proposed to the owner only if the 95% Newcombe interval of (principle accuracy − far-case accuracy), on first-attempt answers on concepts in `mastered`, has an upper bound ≤ 0.10 (*chosen*). That needs about 100 answers per facet: at accuracy 0.85 the half-width is 0.099. Otherwise re-checks keep ADR-0041's item choice.
- **ADR-0041's limits hold** for both: adaptation stays route-only, and no model decides mastery or grades an item.

## Rejected options — why (numbers)

- **P2.** Under the 0.80 Wilson bound no n below 16 can pass, and 16–24 needs a perfect run (23 of 24 gives 0.798). At a slip of 0.10, 16 correct in a row has probability 0.19 even when every decision is right.
- **P3.** It keeps a measure that counts slips as wrong mastery: at streak 3, precision 0.791 against a known share of 0.989 (simulated). A lower bar would select by slip rate, not by mastery.
- **S2.** It needs later items after mastery, and 92% of streak-3 decisions have none (simulated, cap 5).
- **S3.** It is not robust: 8 of 12 configurations agree. Where it fails, `revisit_when` would probably fire, with a single-run probability of 0.88–0.93, although streak 3 is ≥ 96.9% known. Where it passes, it selects 2 through slip.
- **F2.** It reads guessing as a false alarm. Guess is 0.2 in the simulation, against true false-alarm rates of 0.150–0.190 in the four configurations in which flags can be classified (RESULT.md's G table). The raw share is dominated by the error it should measure.
- **F3.** It classifies no flag whenever every review is taken: the baseline and 11 of the 12 sensitivity configurations, by construction.
- **L2.** A rule would read `detail`, which ADR-0041 keeps free-form and kind-specific. Nothing would make the server, not the client, the source.
- **H2.** Its cost in minutes a day and its effect on gap-flag delay are unmeasured; part 1b measures both first (ADR-0039 rule A7).
- **T2.** Far-case accuracy relative to principle items is unmeasured, and Decision 2's pooled fit has one guess and one slip for all items. Switching re-checks to far cases before facet accuracy is known could move revocations and gap flags through item difficulty alone.

## Consequences

- **Live values are unchanged** until a checkpoint pair, or the owner on part 1b's numbers, changes one through `rules.yaml`. The only live behaviour that changes is the serving order of Decision 4.
- **The replay date moves.** learner-rules part 2 is a series of weekly runs. Each criterion decides at most once, at its checkpoint pair, and may report "kept, too few decisions" for the whole pilot course; ADR-0041 already allows that outcome. Because the BKT statistic counts censored decisions too, its n is met earlier than precision's; part 1b reports the week.
- **One fit, two rules.** The streak and the gap rule depend on the same pooled fit. An invalid fit, a failed B1 or the arrival of faceted items freezes both at their ADR-0041 values.
- **The log grows** by one `serve` row per scheduled item: up to 5 re-checks and 10 review items a session (ADR-0041's caps).
- **Forbidden, added to ADR-0041's list:**
  - a client-supplied `served_as` or `session_kind`;
  - a decision rule or replay criterion that decides on `detail`. Reporting may read it: client times live there, and learner-rules reports time.

## Amends

| ADR | Section | Was | Becomes | Why |
| --- | --- | --- | --- | --- |
| ADR-0041 | Decision 2, the event table | Kinds `answer`, `recall_rating`, `lab_run`, `dispute`, `decline`, `session_start`, `session_end`; no field for how an item was served | Kind `serve` added (server-written at session start, id from learner, session and item); `served_as` (`in_lesson`, `recheck`, `review`, `dispute`) on `serve`, `answer` and `recall_rating`; `session_kind` (`lesson`, `review`) on `session_start`; an answer with no `serve` row outside the pinned revision is refused | Part 1: the replay cannot tell a re-check from a review answer (RESULT.md item 4) |
| ADR-0041 | Decision 3, re-checks; Decision 6 (a), review sessions | Re-checks at the start of a later session; a review session inserted into a study day | A review session is its own session. Every session schedules its due re-checks and dispute items first, and no item twice | Decision 3's probe precedes any review |
| ADR-0041 | Decision 3, learner-rules | One run after 4 weeks; the streak by a Wilson bound on precision; the gap by "two correct with no review in between" | Pooled cumulative weekly runs that decide only at two checkpoints, once; the streak by the pooled BKT posterior and the gap by the probe, each with a validity gate and the likelihood-set rule, conditional on part 1b's B1–B3 and on no faceted items. The old measures are reported only, and the precision rule selects nothing in any case | Part 1: D fail, M not robust, G fail |
| ADR-0041 | Consequences, Forbidden | Five items | Two more: a client-supplied `served_as` or `session_kind`; a decision on `detail` | Decision 4 |
| ADR-0041 | `verified_by`, the learner-rules clause | "the stage-6 spike learner-rules applying the rules in Decision 3" | "… applying Decision 3's rules as amended by ADR-0043, after part 1b" | Decision 6 |
| ADR-0041 | `revisit_when`, first clause | "learner-rules finds no streak length in {2, 3, 4, 5} that passes its rule on two consecutive runs" | This ADR's `revisit_when`: no length reaches the statistic at both checkpoints with a valid fit, or the fit is invalid at two successive checkpoint attempts with ≥ 200 counted answers | The old clause would fire through slip, not through the rule |
| ADR-0041 | Open question 2 (answered: after learner-rules) | "after learner-rules" | After both criteria reach checkpoint B, or at the end of the first course, whichever is first | Decision 1 makes learner-rules a series |

Whatever the table does not name stays in force (A2). That includes every live value: streak 3, error run 2, 10 attempts, the 1-day rule, the cap of 5 and its order, and the dispute rules.

## Rework (A8)

| Order | Artifact | Change | ~Lines (estimate) | Approved ids that change with their tests (H2) |
| --- | --- | --- | --- | --- |
| 1 | SRV-LEARNER (new spec, drafted in this change as `status: draft`) | Encodes ADR-0041 and, conditional on this ADR's acceptance, the `serve` kind, `served_as`, `session_kind` and the serving order. Decisions 1–3 and 5–7 live in the replay spike, not in shipped code | in that spec | none (not yet approved) |
| 2 | spikes/learner-rules | Part 1b README section (pre-registration, reviewed before the run); `sim.py` simulates Decision 4's serving model; `rules.py` reads `served_as` and `session_kind` from the events instead of the simulator's sidecar; the fit, the likelihood set, f̂ and the checkpoints | 400–700 | none (a spike) |
| 3 | docs/roadmap.md, docs/progress.yaml | One sentence in the SRV-LEARNER row (A4); an owner task to accept this ADR; part 1b gated on it | 1 + tasks | none |

This ADR adds one pointer line to ADR-0041 (A3).

## Open questions

1. Accept the new learner-rules criteria (Decisions 1–3, conditional on part 1b) and the session and event-log changes (Decision 4)?
2. After part 1b reports H-cap's numbers, which cap and order should stage 6 use? The answer is a policy value; this ADR only measures and recommends.
3. The calendar day of the 1-day rule needs a time zone that the server, not the client, supplies. The spike's operationalisation 1 uses the learner's local day. SRV-LEARNER puts the zone in `rules.yaml`, with the initial value `UTC` (chosen), which may put your day boundary in the evening or at night. Which zone do you study in?
4. Far-case items (Decision 7; research note section 7, question 5): build A1 principle-pair through its own spec and cost spike, and leave A7 (far-case re-checks) to the facet measurement? Or fold A7 in now? This ADR recommends the first.

## Sources

- Corbett & Anderson 1995, doi:10.1007/BF01099821 (BKT; the 0.95 mastery criterion).
- Wilson 1927, doi:10.1080/01621459.1927.10502953 (the score interval of ADR-0041's bound). Newcombe 1998, Statistics in Medicine 17(8), doi:10.1002/(SICI)1097-0258(19980430)17:8<873::AID-SIM779>3.0.CO;2-I (the interval of a difference of proportions).
- spikes/learner-rules/README.md and RESULT.md (part 1, 2026-12-04): every simulated number above.
- docs/research/learning-skills-abstraction-2026-12.md (2026-12-04): skills A1 and A7, sections 4.2, 4.4, 5–7. Barnett & Ceci 2002, Psychol. Bull. 128(4), PMID 12081085 (far-transfer distance labels), as cited there.
