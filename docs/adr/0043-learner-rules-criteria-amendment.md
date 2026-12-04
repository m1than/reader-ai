---
id: ADR-0043
title: Learner-rules criteria from the part-1 simulation — pooled weekly replay, a slip-aware streak test by a pooled BKT fit, a review-independent false-alarm measure, `served_as` and the session kind in learner events (amends ADR-0041)
status: proposed            # the owner decides (H3)
date: 2026-12-04
verified_by: "proposed: spikes/learner-rules part 1b, pre-registered in its README before it runs ($0, simulated learners), with criteria B1-B3 below; SRV-LEARNER tests that every answer event carries a server-assigned `served_as` and every event the session's `session_kind`, that a session serves its re-check and dispute items before its review items, and that `serve` events make the log self-contained (replaying an export gives the same served_as); trace-check green"
revisit_when: "proposed: part 1b fails B1 (the pooled fit is valid in fewer than 90% of baseline runs at course end); the real replay finds the pooled fit invalid on two consecutive weekly runs with at least 200 counted answers; or more than half of 20 or more included gap flags have no probe (no re-check before the review)"
supersedes: []
amends: [ADR-0041]
---

## Context

ADR-0041 (accepted by the owner, 2026-12-04; open questions answered the same day: Q1 a minimal SRV-KB registry slice before stage 6, built; Q2 reorder, depth and placement decided after learner-rules; Q3 a 4-hour idle end of a session) fixes the learner model and pre-registers a $0 replay, learner-rules, that may change two values after 4 weeks of the owner's stage-6 events: the mastery streak (3) and the gap error run (2).

Part 1 of that spike ([spikes/learner-rules/RESULT.md](../../spikes/learner-rules/RESULT.md), 2026-12-04; pre-registration and result each approved by deep-reviewer) ran ADR-0041's own schedule with simulated learners: 15 configurations × 1,000 seeds, $0. **No number in it is a measurement of the owner.** It found that the criteria, as written, cannot do their job:

| Criterion | Finding (baseline unless noted) | Why |
| --- | --- | --- |
| D: can a 4-week replay decide? | **Fail, robust (12 of 12).** Week 4: median 8 uncensored mastery decisions against n ≥ 30, and 10 included gap flags against n ≥ 20. At course end (week 12) still 12 decisions; flags reach 20 in weeks 7–10 | The re-check cap of 5 is hit on 96% of study days (4.81 a day); `mastered` is served last, so 92% of streak-3 decisions are censored (no later item) |
| M, S: the streak rule | M pass, **not robust (8 of 12)**: fails at slip 0.15, forgetting 0.03 a day, 10 concepts a lesson, 3 items a concept. Streak 3 is selected in ≤ 0.5% of runs in any configuration while its known share is ≥ 0.969 | Precision counts a slip or forgetting after mastery as a wrong mastery decision: at streak 3, known share 0.989 against precision 0.791. With n small, the Wilson bound fails too |
| G: the false-alarm measure | **Fail by construction.** With every review taken it reads 0 false alarms against a simulated truth of 13–28% (slip ≥ 0.10); with no review taken it reads 0.346 against 0.150 | ADR-0041's own review session follows nearly every flag, and "no review in between" is the measure's condition |
| The event log | — | `rules.py` needs `served_as` (re-check, in-lesson, review, dispute) and whether a session is a review session; ADR-0041's event table records neither |

Two more facts bound the fix:
- **A smaller n does not help under the same bar.** The Wilson 95% lower bound (z = 1.96) of x correct out of n reaches 0.80 only at n ≥ 16, and for 16 ≤ n ≤ 20 only with every decision correct (16/16: 0.806; 20/20: 0.839; 19/20: 0.764); at n = 30 it needs 29 (computed, this ADR). A learner with a 10% slip almost never gives an all-correct run of 16 or more.
- **ADR-0041 already allows a BKT comparison at $0 on the replay** (Rejected options, A2): BKT was rejected for the live rules because 4 parameters per concept cannot be fitted from one learner's few answers per concept. Pooled over all of the learner's concepts, it is 4 parameters in all.

This ADR changes how learner-rules decides and what the log records. It changes **no live rule and no value**: streak 3, error run 2, 10 attempts, the re-check cap of 5 and its order stay as ADR-0041 set them. ADR-0039 A6 applies: the new decision rules are written here, before part 1b and the real replay run.

## Options

| Question | Option | Gives | Costs (numbers) |
| --- | --- | --- | --- |
| n and the window (D) | **P1. Pooled, cumulative, weekly** | Every counted event since stage 6 began, across all of the learner's courses, re-run weekly from week 4; each criterion acts only once its own n is met | The 4-week date becomes "when n is met": flags in weeks 7–10 (simulated); mastery at baseline not within one course |
| | P2. Smaller n, same bar | Earlier verdicts | n < 16 can never pass 0.80; 16–20 needs a perfect run (computed above) |
| | P3. Lower the bar | Earlier verdicts | A precision bound that slips already depress, read with less certainty; it does not fix what precision measures |
| Streak length (M) | **S1. Pooled BKT fit, posterior at the decisions** | Separates slip and guess from mastery; uses every counted answer, so censoring does not shrink n | A model fit; identifiability unmeasured on real data, so a validity gate (Decision 2) |
| | S2. Precision relative to a ceiling (accuracy on concepts correct ≥ 5 times in a row) | Model-free; cancels slip | Needs the same later items that 92% censoring removes |
| | S3. Keep ADR-0041's precision bound | No change | Not robust (8 of 12); selects 3 in ≤ 0.5% of runs while streak 3 is ≥ 96.9% known |
| False alarms (G) | **F1. The probe: the first re-check after the flag, before any review, read through the pooled fit** | Independent of whether a review follows; corrects for guess, slip and learning from the key | The same fit as S1; one answer per flag |
| | F2. The probe's raw share correct | No model | Reads guessing (0.2 simulated) and learning from the key as false alarms |
| | F3. Keep ADR-0041's measure | No change | Reads 0 whenever reviews are taken (by construction) |
| The log | **L1. `served_as` and `session_kind` as server-assigned columns, plus a server-written `serve` event** | The replay reads them from the log alone; export → import keeps them | Two columns and one event kind |
| | L2. Record them in `detail` | No schema change | `detail` is kind-specific free data; rules would read an unconstrained field |
| Re-check cap and order | **H1. A hypothesis with a measurement plan** | No live change before evidence | Censoring stays as simulated until measured |
| | H2. Change the cap or reserve slots for `mastered` now | More uncensored decisions | Unmeasured: minutes a day and gap-flag delay unknown |
| Far-case items (research note A1, A7) | **T1. A1 as ordinary check items; A7 a hypothesis with a measurement plan** | No rule change; facet accuracy measured before re-checks change | Delayed transfer unmeasured until A1 items exist |
| | T2. A7 now: re-checks serve the far-case item | Every re-check tests transfer | Harder items read as slips or forgetting under one pooled guess and slip; unmeasured revocation and gap-flag rise |

## Decision

P1, S1, F1, L1, H1, T1. Every number marked *chosen* is an initial policy value (ADR-0039 A5).

**1. Pooled, cumulative, weekly replay.** learner-rules part 2 runs weekly, $0, from 4 weeks after the learner's first stage-6 event. Each run replays every counted event since that first event, across all of the learner's courses; concepts are keyed by canonical `con:` id at the run's `registry_version`. Each criterion below acts only once its own n is met; until then it reports "kept, too few decisions". "Two consecutive runs" (ADR-0041 `revisit_when`, and Decisions 2 and 3 here) means two consecutive weekly runs that each meet that n. n is not lowered (P2 rejected).

**2. The streak length, by a pooled BKT fit.** The live rule stays A1 (rules as data). BKT (Corbett & Anderson 1995) is a replay-only measure.
- **Fit.** Four parameters, p(L0), p(T), guess, slip, shared by all of the learner's concepts, fitted by maximum likelihood on the counted events (ADR-0041 Decision 3's definition, unchanged) of each concept in `seq` order. The method is deterministic (no random restarts); its grid or iteration is fixed in the spike's pre-registration.
- **Valid fit**, all three: at least 200 counted answers (*chosen*); guess < 0.5 and slip < 0.5 (*chosen*: a known learner answers correctly more often than an unknown one); and, fitted on all but the last 2 weeks, its next-answer log loss on the last 2 weeks is lower than that of a constant predictor at the fitted weeks' accuracy (*chosen*). An invalid fit decides nothing; the run reports it.
- **Statistic.** For each streak length k in {2, 3, 4, 5}, the replay at k (spike operationalisation 3) yields its mastery decisions. For each, the fit's filtered posterior P(known) after the deciding answer. The statistic is their mean over all decisions at k, censored ones included, since the posterior needs no later item.
- **Rule.** Keep the smallest k whose statistic is ≥ 0.95 (*chosen*; Corbett & Anderson 1995 use 0.95 as the mastery criterion) over at least 30 decisions at k (ADR-0041's n). The live streak changes only when two consecutive valid runs select the same k and it is not 3. Otherwise it stays 3.
- **Still reported, deciding nothing:** ADR-0041's mastery precision with its Wilson bound, separately for re-served and first-exposure items and by `served_as`.

**3. The gap rule, by a review-independent probe.**
- **The probe** of a gap flag is the concept's first counted answer with `served_as = recheck` after the flag. It must be served before any review item on that concept (`served_as = review`). Decision 4's ordering makes that the normal case. A flag with no probe in the window is excluded and counted.
- **Estimate.** For each probed flag: the fit's smoothed posterior P(known) at the flagging answer, given the concept's counted answers up to and including the probe and none after it. The estimated false-alarm rate f̂ is the mean over probed flags. It needs the same valid fit as Decision 2; an invalid fit decides nothing.
- **Rule.** The error run moves from 2 to 3 when two consecutive valid runs each have at least 20 probed flags (ADR-0041's n) and f̂ > 0.5 (ADR-0041's "more than half"). Otherwise it stays 2.
- **Known bias, stated.** BKT has no forgetting, and the key shown after a wrong answer can teach. The fit's p(T) absorbs part of that learning. What it does not absorb reads as a false alarm, which biases toward a looser gap rule. Part 1b measures the size of this bias against the simulated truth.
- **Still reported, deciding nothing:** ADR-0041's measure (two counted correct answers with no review in between).

**4. The log records how an item was served (amends ADR-0041 Decision 2).**
- **`served_as`** is a column, assigned by the server, never by the client: `in_lesson`, `recheck`, `review` or `dispute`. It is set on `answer` and `serve` events and is null on every other kind.
- **`serve`** is a new event kind, written by the server in the transaction that opens a session. It writes one row per item the server schedules into that session — re-checks, the dispute item, review items — each with its `served_as`. An `answer` takes the `served_as` of its session's `serve` row for that item, else `in_lesson`. The log alone therefore reproduces what was served, and the replay and export → import need nothing else.
- **`session_kind`** (`lesson` or `review`) is a column set from the session's `session_start` on every event of that session.
- **Order inside a session.** A session serves its `recheck` and `dispute` items before its `review` items. A concept's probe (Decision 3) therefore comes before that session's review of it.
- **Deletion and export.** The deletion rule and the export of ADR-0041 cover the new kind and columns unchanged.

**5. The re-check cap and order: a hypothesis, not a decision.** Hypothesis H-cap: censoring comes from the cap and the order. The cap of 5 is hit on 96% of simulated study days, and `mastered` is served last. A larger cap, or slots reserved for `mastered`, would give the precision measure its later items, and Decision 2 would no longer need them.
- **Measurement plan.** Part 1b runs, on the same 1,000 seeds, cap ∈ {5, 8} × slots reserved for `mastered` ∈ {0, 1, 2}. It reports:
  - uncensored decisions at course end;
  - re-check minutes per study day, at ADR-0041's 1 minute an item, against the 60-minute day;
  - days from a gap flag to its probe;
  - Decision 2's selected length.
- **What may change, and who decides.** Nothing changes from this ADR. The cap and the order are policy values in `rules.yaml` (ADR-0039 A5). A change is a new `rules_version`, proposed to the owner with part 1b's numbers, and it applies only after the owner agrees.

**6. Part 1b, pre-registered before the real replay (A6).** It is a $0 simulation that reuses part 1's harness, seeds and 15 configurations, adds the configurations below, and runs once. Its README section is written and reviewed before it runs. Configurations added:
- guess = 0.35, so that a streak longer than 2 can be needed (k\*, defined as in part 1 but on a known share ≥ 0.95, is computed and reported first);
- the six H-cap configurations above.

Criteria, judged at course end, robust if the same verdict holds in at least 10 of the 12 sensitivity configurations (part 1's rule):
- **B1, fit.** The pooled fit is valid in at least 90% of baseline runs (*chosen*).
- **B2, streak.** In the baseline and in the guess-0.35 configuration, P(Decision 2 selects k\*) ≥ 0.5.
- **B3, false alarms.** Pooled over runs, |f̂ − the simulated true false-alarm rate| ≤ 0.10 (*chosen*), and at least half of the included flags have a probe.

**Bias, stated.** The simulated learner is BKT-shaped (with forgetting), so B1–B3 are an optimistic check of S1 and F1. The real replay's validity gate (Decision 2) is the check on real data.

**Outcomes, fixed now:**
- B1 or B2 fails: Decision 2 is not used. The streak keeps ADR-0041's precision rule, with Decision 1's pooling.
- B3 fails: Decision 3 is not used. The error run stays 2, and both measures are reported only.

Either outcome is reported to the owner. A failed criterion is not retuned and re-run (part 1's no-re-roll rule).

**7. Far-case items: hypotheses with a measurement plan, not a decision.** The research note [docs/research/learning-skills-abstraction-2026-12.md](../research/learning-skills-abstraction-2026-12.md) (2026-12-04) proposes two skills that touch the items learner-rules reads. Section 4.2 has its catalogue, rows A1 and A7. Section 7, question 5, asks whether A7 belongs in this amendment.
- **A1, principle-pair.** For each `teaches` concept, the drafter writes two cases and a principle, and the lesson's check gets two machine-graded items naming that concept: a principle item and a far-case item. They are labelled `facet: principle` and `facet: far_case`, and the far case is labelled by what differs (domain, context or representation; Barnett & Ceci 2002).
  - This fits ADR-0041 as it stands. The two items are the concept's 2 required machine-graded items, so 10 concepts × 2 = 20 stays within the check cell's cap. They count as ordinary first-attempt `check` items, and no live rule changes.
  - It is compile-time content, approved at G2, so it is route-only for the learner (ADR-0041 C1).
  - Its cost spike, `principle-pair-cost`, and its within-learner experiment are pre-registered in the note (sections 5 and 6). Its decision belongs to its own spec, not to this ADR.
- **A7, the far-case probe in re-checks.** A due re-check would serve the concept's `far_case` item instead of ADR-0041's "least recently answered machine-graded check item". That changes ADR-0041 Decision 3's item choice, so it would need this or a later amendment.
  - **Hypothesis H-far:** a far-case re-check measures delayed transfer of the concept, not recall of a seen item. It does so without changing the mastery rule's evidence more than the item's difficulty does.
  - **Risk:** far-case items are harder (the note expects this, unmeasured). Pooled BKT (Decision 2) assumes one guess and one slip for every item. Harder re-checks would read as slips or forgetting after mastery, so A7 would raise revocations and gap flags through item difficulty, not through the learner. It would also change Decision 3's probe.
- **Measurement plan.** A7 is not switched on here.
  - The real replay reads each item's `facet` from the served revision, as it reads `answer_type`.
  - Once A1 items exist, each weekly run reports first-attempt accuracy by facet and by `served_as`, and Decision 2's fit with guess and slip fitted per facet. The fit's validity gate is unchanged.
  - A7 is proposed to the owner only if, over at least 30 first-attempt answers per facet (ADR-0041's n), far-case accuracy on concepts in `mastered` is within 0.10 of principle-item accuracy (*chosen*).
  - Otherwise re-checks keep ADR-0041's item choice, and far-case items are reported only.
- **ADR-0041's limits hold** for both: adaptation stays route-only, and no model decides mastery or grades an item.

## Rejected options — why (numbers)

- **P2.** Under the 0.80 Wilson bound no n below 16 can pass, and 16–20 needs a perfect run (19 of 20 gives 0.764). At a slip of 0.10, a run of 16 correct has probability 0.9^16 ≈ 0.19 even when every decision is right.
- **P3.** It keeps a measure that counts slips as wrong mastery: at streak 3, precision 0.791 against a known share of 0.989 (simulated). A lower bar would select by slip rate, not by mastery.
- **S2.** It needs later items after mastery, and 92% of streak-3 decisions have none (simulated, cap 5).
- **S3.** It is not robust: 8 of 12 configurations agree. Where it fails, `revisit_when` would probably fire, with a single-run probability of 0.88–0.93, although streak 3 is ≥ 96.9% known.
- **F2.** It reads guessing as a false alarm. Guess is 0.2 in the simulation, against a true false-alarm rate of 0.15–0.19. The raw share is dominated by the error it should measure.
- **F3.** It classifies no flag whenever every review is taken: the baseline and 11 of the 12 sensitivity configurations, by construction.
- **L2.** A rule would read `detail`, which ADR-0041 keeps free-form and kind-specific. Nothing would make the server, not the client, the source.
- **H2.** Its cost in minutes a day and its effect on gap-flag delay are unmeasured; part 1b measures both first (ADR-0039 rule A7).
- **T2.** Far-case accuracy relative to principle items is unmeasured, and Decision 2's pooled fit has one guess and one slip for all items. Switching re-checks to far cases before facet accuracy is known could move revocations and gap flags through item difficulty alone.

## Consequences

- **Live behaviour is unchanged** until a weekly run, or the owner on part 1b's numbers, changes a value through `rules.yaml`.
- **The replay date moves.** learner-rules part 2 is a series of weekly runs, not a single 4-week run, and may report "kept, too few decisions" for the whole pilot course. ADR-0041 already allows that outcome; this ADR makes it the expected one for the streak rule unless the fit is valid.
- **One fit, two rules.** The streak and the gap rule depend on the same pooled fit. An invalid fit freezes both at their ADR-0041 values.
- **The log grows** by one `serve` row per scheduled item: up to 5 re-checks and 10 review items a session (ADR-0041's caps).
- **Forbidden, added to ADR-0041's list:** a client-supplied `served_as` or `session_kind`; a rule or replay reading `detail`.

## Amends

| ADR | Section | Was | Becomes | Why |
| --- | --- | --- | --- | --- |
| ADR-0041 | Decision 2, the event table | Kinds `answer`, `recall_rating`, `lab_run`, `dispute`, `decline`, `session_start`, `session_end`; no field for how an item was served | Kind `serve` added; columns `served_as` (`in_lesson`, `recheck`, `review`, `dispute`; server-assigned) and `session_kind` (`lesson`, `review`) | Part 1: the replay cannot tell a re-check from a review answer (RESULT.md item 4) |
| ADR-0041 | Decision 3, re-checks | Re-checks at the start of a later session | Also: in any session, `recheck` and `dispute` items come before `review` items | Decision 3's probe precedes the review |
| ADR-0041 | Decision 3, learner-rules | One run after 4 weeks; the streak by a Wilson bound on precision; the gap by "two correct with no review in between" | Weekly cumulative pooled runs; the streak by the pooled BKT posterior with a validity gate; the gap by the probe's smoothed posterior; both conditional on part 1b's B1–B3. The old measures are reported only | Part 1: D fail, M not robust, G fail by construction |
| ADR-0041 | `revisit_when`, first clause | "learner-rules finds no streak length in {2, 3, 4, 5} that passes its rule on two consecutive runs" | "two consecutive valid weekly runs select the same streak length other than 3, or the fit is invalid on two consecutive runs with ≥ 200 counted answers" | The old clause would fire through slip, not through the rule |

Whatever the table does not name stays in force (A2). That includes every live value: streak 3, error run 2, 10 attempts, the 1-day rule, the cap of 5 and its order, and the dispute rules.

## Rework (A8)

| Order | Artifact | Change | ~Lines (estimate) | Approved ids that change with their tests (H2) |
| --- | --- | --- | --- | --- |
| 1 | SRV-LEARNER (new spec, draft in this change) | `served_as`, `session_kind`, the `serve` kind, the in-session order; the conditional requirements of Decisions 2–3 are only in the replay spike, not in shipped code | in that spec | none (not yet approved) |
| 2 | spikes/learner-rules | Part 1b README section (pre-registration, reviewed before the run); `rules.py` reads `served_as` and `session_kind` instead of the simulator's sidecar; the fit and f̂ | 300–500 | none (a spike) |
| 3 | docs/roadmap.md | One sentence in the SRV-LEARNER row (A4) | 1 | none |

This ADR adds one pointer line to ADR-0041 (A3).

## Open questions

1. Accept the change of learner-rules' criteria (Decisions 1–3, conditional on part 1b) and the event-log additions (Decision 4)?
2. After part 1b reports H-cap's numbers, which cap and order should stage 6 use? The answer is a policy value; this ADR only measures.
3. The calendar day for the 1-day rule needs a time zone that the server, not the client, supplies. SRV-LEARNER puts it in `rules.yaml` with the initial value `UTC`, a chosen value. Which zone do you study in?
4. Far-case items (Decision 7; research note section 7, question 5): build A1 principle-pair through its own spec and cost spike, and leave A7 (far-case re-checks) to the facet measurement? Or fold A7 in now? This ADR recommends the first.

## Sources

- Corbett & Anderson 1995, doi:10.1007/BF01099821 (BKT; the 0.95 mastery criterion).
- Wilson 1927, doi:10.1080/01621459.1927.10502953 (the score interval used by ADR-0041's bound).
- spikes/learner-rules/README.md and RESULT.md (part 1, 2026-12-04): every simulated number above.
- docs/research/learning-skills-abstraction-2026-12.md (2026-12-04): skills A1 and A7, sections 4.2, 4.4, 5–7. Barnett & Ceci 2002, Psychol. Bull. 128(4), PMID 12081085 (far-transfer distance labels), as cited there.
