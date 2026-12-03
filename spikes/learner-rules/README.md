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
   asks whether the rule *as written* can decide anything in 4 weeks, and whether its two measures track what they are
   meant to measure. It measures the rule's design, not the owner.
2. **Later ($0, unchanged rule):** the real replay. `rules.py` runs on the owner's `learner/events.jsonl` export
   (ADR-0017 archive, ADR-0041 Export) with ADR-0041 Decision 3's criteria verbatim and this README's
   operationalisations. Its result goes into its own `RESULT.md` section. The task stays open for it.

No model call, no network, no secret, no `reader up`. Standard-library Python (`python3 -I`, 3.14).

## Files

| File | What |
| --- | --- |
| `rules.py` | ADR-0041's transition table (`step`), what counts (`counted`), insert-or-ignore and `seq` order (`normalise`), and the two measures: mastery decisions with their next counted item (`decisions`, `mastery_window`), gap flags with their follow-up (`flags`, `gap_window`); Wilson lower bound |
| `sim.py` | A simulated learner on ADR-0041's schedule; writes an event log in the shape `rules.py` reads, plus a truth sidecar (did the learner know the concept just before each answer) |
| `check.py` | Criterion H: vectors for every row of the transition table, what counts, duplicate and reordered delivery, window causality, a positive and a negative control |
| `run.py` | The pre-registered run: 13 configurations × 1,000 seeds (0–999), 26 simulated weeks each; writes `results/summary.json` |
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
   reported as `short` and is not a false alarm (the ADR excludes only flags with fewer than 2 later sessions).
6. **Windows.** Weeks 1–26 from the first event, `day < 7w`. Every measure is causal, so the log is replayed once and
   each window evaluated from stored days (checked against replaying the truncated log, `check.py`).
7. **Pretests, recall, disputes, declines** are not simulated: pretests only move `new` → `learning`; recall ratings
   and self-graded answers change no state; disputes and declines need a learner model of their own. In the
   simulator every review session is taken (no decline) and always fits the day.

## What the real replay needs that ADR-0041's event table lacks

`rules.py` reads three fields the table does not have: `day` (derivable from `recorded_at` and the learner's time
zone), `served_as` (`recheck` vs in-lesson vs review; derivable only if the re-check scheduler records it, e.g. in
`detail`) and `session_kind` (`review` vs lesson; derivable from `learner_routes`). The real replay needs the stage-6
spec to record the last two. This is reported, not fixed here.

## Simulated learner (assumptions, none measured)

Schedule, from the ADR and sourced numbers:

| Parameter | Baseline | Source |
| --- | --- | --- |
| Sessions | 1 per calendar day, 7 days a week | the owner's 60-minute days (SRV-PLAN default, ADR-0010) |
| Sessions per lesson | 3 and 4 alternating (mean 3.5) | spikes/study-rate: 4,860 theory minutes / 23 lessons = 211 min ≈ 3.5 sessions of 60 min |
| Concepts per lesson (`teaches`) | 8 | chosen; ADR-0041 caps 10; L02's count is measured later by `prerequisites-cost` |
| Check items per concept | 2 | ADR-0041 minimum |
| Check cell | closes the lesson's last session; every item answered once | ADR-0041 Decision 1 |
| Re-checks | at session start, due concepts in `gap`, `learning`, `mastered`, oldest due first, cap 5; the concept's least recently answered check item; due = last counted day + 1 (`learning`, `gap`), + a doubling interval from 1 day (`mastered`); no recall cards | ADR-0041 Decision 3 (the no-card rule) |
| Review session | the session after a flag, before the lesson; the flagged concepts' check items, ≤ 10 items | ADR-0041 Decision 6 (a) |
| Live rules | streak 3, error run 2, 10 attempts | ADR-0041 |

Learner, a two-state (known / not known) model per concept in the style of BKT (Corbett & Anderson 1995), all values
chosen:

| Parameter | Baseline | Meaning |
| --- | --- | --- |
| `p_prior` | 0.3 | known before the lesson |
| `p_read` | 0.7 | learned by studying the lesson, before its check |
| `p_feedback` | 0.3 | learned from the key shown after a wrong answer |
| `p_review` | 0.6 | learned in a review session |
| `guess` | 0.2 | correct while not known (a mix of choice and numeric items) |
| `slip` | 0.10 | wrong while known |
| `forget` | 0.01 | per calendar day since the concept was last practised, known → not known |

Sensitivity, one parameter at a time (12 configurations): `slip` 0.03, 0.05, 0.15; `guess` 0; `forget` 0, 0.03;
`teaches` 5, 10; 3 items per concept; 5 study days a week; `p_prior` 0.1, 0.6.

**Truth.** For a mastery decision, "known" = the learner knew the concept just before the deciding answer. For a gap
flag, a **true false alarm** = the learner knew the concept just before the flagging answer.

## Measures

Per configuration, over 1,000 seeds, at each week 1–26:

- mastery decisions at streak 3: uncensored n (median, p10, p90), censored share, first-exposure share and precision;
- for each streak length 2–5: P(passes: n ≥ 30 and Wilson 95% lower bound ≥ 0.80), P(none passes), the selected length;
- pooled precision at each streak length, and the pooled known share at streak 3;
- gap flags: count, excluded share, `short` share, review-in-between share, the operational false-alarm rate, the true
  false-alarm rate, P(n ≥ 20 included and > half false alarms, i.e. the rule would move the error run to 3);
- re-checks served per study day and the share of study days at the cap of 5.

## Criteria (pre-registered)

Each criterion is evaluated at the baseline and reported for all 13 configurations. A verdict is **robust** if the
same verdict holds in at least 10 of the 12 sensitivity configurations; otherwise it is reported as
assumption-dependent, with the configurations that differ.

| Id | Question | Pass iff |
| --- | --- | --- |
| H | Does the harness apply ADR-0041's table? | every check in `check.py` passes |
| D | Can a 4-week replay decide? | at week 4, the median run has ≥ 30 uncensored mastery decisions at streak 3 **and** ≥ 20 included gap flags. Also reported: the first week at which each median reaches its n (or "> 26") |
| M | Does mastery precision track mastery? | at week 26, \|pooled precision at streak 3 − pooled known share at streak 3\| ≤ 0.10 |
| G | Does the false-alarm rate track false alarms? | at week 26, \|operational false-alarm rate − true false-alarm rate\| ≤ 0.10 |
| S | Is the streak rule's bar attainable? | with `slip` = 0.05, P(some streak length passes) ≥ 0.5 at week 26. Also reported: the same at baseline and every configuration, and at weeks 4 and 8 |

The thresholds 0.10, 0.5, 10 of 12 and 1,000 seeds are chosen. ADR-0041's own numbers (30, 20, 0.80, 2–5, one half)
are used as written.

**Expectations written before the run** (so the result can be compared with them, not to decide anything): D fails
(re-checks are capped at 5 a session and `mastered` is served last, so few decisions get a later item within 4
weeks); M fails or is close (a known learner still slips and forgets, so precision under-reads mastery by about
slip + forgetting); G fails (a review session follows almost every flag, so few flags can be classed false alarms);
S is uncertain.

**What each failure would mean for ADR-0041** (decided now, applied after the run):

- **D fail:** the 4-week replay ends "kept, too few decisions" by design, not by little use. Recommend that the real
  replay run until each n is reached, with the measured weeks as its expected date, and report it.
- **M fail:** the precision measure mixes slips and forgetting into "wrong mastery". Recommend reporting it next to a
  slip estimate, or comparing streak lengths by their precision difference rather than an absolute bound.
- **G fail:** the false-alarm measure is confounded by the route itself (the review session teaches). Recommend a
  measure that does not depend on the absence of a review session, e.g. the re-check answer served before the review
  session.
- **S fail:** with realistic slip the 0.80 bound at n = 30 is not reachable at any streak length, and ADR-0041's
  `revisit_when` ("no streak length passes on two consecutive runs") would fire because of the measure, not the rule.

Any change to ADR-0041 that follows goes into a new ADR with `status: proposed` (AGENTS.md); this spike edits no ADR.

**No re-roll.** Seeds 0–999 are fixed and the run is made once. If a bug in `rules.py`, `sim.py` or `run.py` is found
after the run, it is fixed, recorded in the run log below with its effect, and the whole run is repeated; both
results are kept.

## Run log

- 2026-12-04, before this pre-registration was reviewed: `check.py` was run while writing the harness. Its negative
  control at 8 concepts per lesson gave only 6 uncensored decisions over 20 seeds and was changed to 1 concept per
  lesson (n = 708). That is the one observation made before the run: with many gap concepts, the re-check cap
  censors mastery decisions. One timing call of `run.one_run` (seed 999, output not printed) measured 0.03 s per run.
