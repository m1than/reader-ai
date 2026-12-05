# Spike: learner-rules — RESULT (part 1: harness and simulation; part 2, the real replay, pending)

**Question** (README.md, pre-registered and approved by deep-reviewer round 2 before the run): can ADR-0041's
mastery and gap rules, as written, decide in a 4-week replay, does the streak rule select the length a known truth
calls right, and can the false-alarm measure classify gap flags? Measured on **simulated learners** on ADR-0041's own
schedule. **No number here is a measurement of the owner**, and this run is not one of the "two consecutive runs" of
ADR-0041's `revisit_when`. The real replay (part 2) needs about 4 weeks of stage-6 events, which do not exist yet.

**Run.** 2026-12-04, `bash spikes/learner-rules/run.sh` once: `check.py` (32 checks), then `run.py` with 15
configurations × 1,000 seeds (0–999), 3 min 3 s, $0, no model call, no network. Output: `results/summary.json`
(`criteria`, then per configuration the distributions over runs and the pooled totals at weeks 1–26 and at course
end). Baseline: 23
lessons, 8 concepts each, 2 check items per concept, 1 session a day, the course ends on day 79 (week 12); learner
assumptions in README.md.

## Verdicts

| Id | Verdict at baseline | Robust? (same in N of 12 sensitivity configurations) | Notes |
| --- | --- | --- | --- |
| H | **pass** | — | 32 of 32 checks |
| D | **fail** | yes, 12/12; both decline configurations fail too | 4-week replay cannot decide |
| M | pass (P = 0.62) | **no**, 8/12; fails at slip 0.15, forget 0.03, teaches 10, 3 items per concept | k\* = 2 by construction (README); both decline configurations fail (0.431, 0.204) |
| G | fail (classifiable share 0.000) | 12/12; by construction in 11 (every review taken), measured in `items=3` (0.444: 10 review items cover only 3 concepts, the rest wait a session) | the informative part is the decline configurations, below |
| S | **pass** (slip 0.05: P(some length passes) = 0.997 at course end) | generic form 8/12, same four configurations differ | baseline (slip 0.10) generic: P = 0.62; both decline configurations fail (0.43, 0.20) |

## Measured numbers (pooled over 1,000 runs unless marked)

**D: a 4-week replay cannot decide.**

| Configuration | Week 4: median uncensored mastery decisions at streak 3 (p10–p90) | Week 4: median included gap flags (p90) | First week the median reaches 30 decisions / 20 flags | Course end: median decisions (p10–p90) |
| --- | --- | --- | --- | --- |
| baseline | 8 (4–15) | 10 (13) | none within the course / week 7 | 12 (5–24) |
| slip 0.03 | 21 (11–25) | 9 | week 7 / week 8 | 42 (30–55) |
| slip 0.05 | 16 (8–24) | 9 | week 10 / week 8 | 34 (23–46) |
| teaches 5 | 21 (15–26) | 7 | week 7 / week 9 | 50 (41–60) |
| items 3 | 30 (22–37) | 12 | week 4 / week 7 | 73 (61–85) |
| teaches 10 | 4 (0–8) | 11 | none / week 7 | 4 (0–8) |
| 5 days a week (ends week 16) | 7 (3–10) | 7 | none / week 10 | 9 (5–20) |

No configuration reaches both medians at week 4. Gap flags reach 20 in weeks 7–10 everywhere. Mastery decisions with
a later item reach 30 only in 4 of 15 configurations, and at baseline not within the course. The learner stops after
the last lesson, so the last lessons' decisions get no later re-check (README); this overstates course-end
censoring somewhat.

**Why: the re-check cap is saturated.** At baseline 4.81 re-checks are served per study day against the cap of 5,
and 96% of study days hit the cap (every configuration: 4.77–4.81, 94–96%). `mastered` is served last, so 92% of
streak-3 mastery decisions are censored at course end (60% with 5 concepts a lesson, 65% with 3 items, 98% with 10
concepts).

**M and S: the streak rule.**

| Configuration | P(some length passes) at course end (week 4, week 8) | Selected length at course end | Pooled precision at length 2 / 3 / 4 / 5 | Pooled known share at length 2 / 3 |
| --- | --- | --- | --- | --- |
| baseline | 0.62 (0.24, 0.51) | 2: 0.62, none: 0.38 | 0.867 / 0.791 / 0.789 / 0.700 | 0.979 / 0.989 |
| slip 0.03 | 1.00 (0.88, 1.00) | 2: 1.00 | 0.938 / 0.816 / 0.827 / 0.784 | 0.978 / 0.992 |
| slip 0.05 | 1.00 (0.72, 0.98) | 2: 0.997 | 0.918 / 0.798 / 0.830 / 0.727 | 0.978 / 0.991 |
| slip 0.15 | 0.07 (0.06, 0.07) | 2: 0.07, none: 0.93 | 0.810 / 0.819 / 0.799 / 1.0 (tiny n) | 0.977 / 0.985 |
| forget 0 | 0.89 (0.36, 0.76) | 2: 0.89, 3: 0.002 | 0.887 / 0.900 / 0.900 / 0.895 | 0.982 / 0.996 |
| forget 0.03 | 0.12 (0.12, 0.12) | 2: 0.12 | 0.808 / 0.781 / 0.713 / 0.449 | 0.972 / 0.969 |
| items 3 | 0.16 | 2: 0.16 | 0.836 / 0.773 / 0.773 / 0.760 | 0.978 / 0.995 |

- **Streak 3, ADR-0041's chosen value, is selected in at most 0.5% of runs in any configuration.** The known share at
  streak 3 is 0.97–1.00 everywhere, but its pooled precision is 0.74–0.90 and below 0.80 in 8 of 15 configurations.
  The selected length is 2 in every run that selects one, except 0.2% (forget 0) and 0.5% (teaches 5) of runs at
  length 3. Length 3 can pass and still not be selected, because the rule takes the smallest passing length (forget
  0: length 3 passes in 10.2% of runs, and is selected in 0.2%). Why length 2 passes more often was not measured.
- Precision is below the known share: at streak 3, 0.989 known against 0.791 precision at baseline (a gap of
  0.198), and 0.996 against 0.900 with no forgetting (0.096, about the slip of 0.10). The two figures have different
  denominators: the known share is over all decisions in the window, precision over the uncensored ones only (8% at
  baseline). The remainder of the baseline gap is consistent with forgetting over a long wait for the later item
  (the saturated cap); the wait itself was not measured, so README's closed form was not evaluated.
- k\* = 2 in every configuration, as README predicted by arithmetic. This learner model never makes a longer streak
  necessary, so M's pass says nothing about whether the rule discriminates between lengths, and it is no evidence
  for moving the streak to 2.
- Decisions from `gap`: 16% of uncensored streak-3 decisions at baseline (4–20% across configurations), with precision 0.73–0.91.
  Decided by an answer in a review session (operationalisation 8): 7% at baseline (0–14%).
- First-exposure share: 0 in every configuration, by construction (README); the re-served vs first-exposure split
  cannot be informed by this simulation.

**G: the false-alarm measure.**

| Configuration | Classifiable share of included flags | Review in between | Operational false-alarm rate | True false-alarm rate | Sensitivity / specificity (classifiable flags) | P(rule moves error run to 3) |
| --- | --- | --- | --- | --- | --- | --- |
| baseline (every review taken) | 0.000 | 1.000 | 0.000 | 0.175 | — | 0.00 |
| 3 items per concept | 0.444 | 0.556 | 0.148 | 0.190 | 0.81 / 0.73 | 0.00 |
| decline 0.5 | 0.497 | 0.503 | 0.171 (0.344 among classifiable flags) | 0.165 | 0.79 / 0.75 | 0.00 |
| decline 1 (no review) | 1.000 | 0.000 | 0.346 | 0.150 | 0.79 / 0.73 | 0.04 |

- With every review taken, the measure reads 0 false alarms while the simulated truth is 13–28% at slip ≥ 0.10
  (2.8% and 6.3% at slip 0.03 and 0.05). Where the classifiable share is 0 it cannot move the error run to 3; at
  `items=3` and decline 0.5 it did not in any of 1,000 runs.
- At decline 0.5 the operational 0.171 next to the true 0.165 is not agreement: half the flags are unclassifiable,
  and among the classifiable ones the rate is 0.344, the same over-read as at decline 1.
- Where flags are classifiable, the measure over-reads: at decline 1 it reports 0.346 against a true 0.150
  (specificity 0.73, measured). The likely cause, not measured: a not-known learner still answers two in a row
  correctly by guessing or by learning from the key.
- Excluded flags (fewer than 2 later study days): 3–4%. `short`: 0%. Flags by the 10-attempt rule: 0.1–0.6%.

## What it means for ADR-0041 (pre-registered interpretations; changes go into a new ADR, `status: proposed`)

1. **D fail (robust).** By design, the 4-week replay ends "kept, too few decisions": the re-check cap of 5 is
   hit on 96% of study days and `mastered` is served last, so mastery decisions rarely get the later
   item the precision needs. At baseline the median does not reach 30 within the 23-lesson course. Per the
   pre-registration: the rule cannot decide within one pilot course and needs pooling across courses or a smaller n.
   The gap half reaches 20 flags in weeks 7–10, so a "run until n" replay date is week 7–10 for the gap rule only.
   Hypotheses from this run, not measured as remedies: a larger re-check budget for `mastered` (the cap and the
   priority order were not varied); more check items per concept (3 items reaches a median of 30 decisions in week
   4, but in that configuration P(some length passes) is only 0.16 at course end).
2. **M pass, not robust; S pass.** At slip 0.05 the 0.80 bound is attainable (length 2, by course end). At slip 0.15
   or forgetting 0.03 a day, nothing passes in 88–93% of runs, and ADR-0041's `revisit_when` ("no streak length in
   {2, 3, 4, 5} passes on two consecutive runs") would probably fire (single-run probability 0.88–0.93) although the known share at streak 3 stays ≥ 0.969
   there. Two measured causes: precision counts slips and forgetting as wrong mastery, and n is small (at slip 0.15
   the median uncensored n at streak 3 is 6; at teaches 10, length 2 has precision 0.847 yet passes in only 39% of
   runs). Per the pre-registration: compare
   lengths by a measure that separates slip from mastery, or fit BKT on the replay ($0, ADR-0041 already allows it).
3. **G fail (by construction).** The false-alarm measure is confounded by the route itself: ADR-0041's own review
   session follows nearly every flag, so the measure reads 0 and the error run never moves to 3. Without reviews it
   over-reads (0.35 against 0.15). Per the pre-registration: use a measure that does not depend on the absence of a
   review, for example the outcome of the re-check served before the review session.
4. **For the stage-6 spec, whatever the ADR decides:** the event log must record `served_as` (re-check, in-lesson,
   review, dispute) and the review session kind, which ADR-0041's event table lacks (README); the real replay should
   assert that at least one event is counted.
5. **Open question 2 (reorder, depth, placement)** stays after the real replay; this simulation adds nothing to it
   beyond the above.

## Run log

See README.md "Run log": two pre-registration review rounds (changes-required, then approve) before this single run.
Result review: deep-reviewer round 3 changes-required (2 blocking: remedies labelled pre-registered that were not;
the precision-gap claim not shown by the numbers), both fixed in the text with its non-blocking notes; no number
changed, nothing re-run. Round 4: **approve**. README's "no sensitivity parameter touches the review" is left as
pre-registered; `items=3` contradicts it (see the verdict table), so cite this file, not that line.

---

# Part 1b — RESULT: the serving model and the re-check cap (H-cap)

**Question** (README.md "Part 1b", pre-registered; deep-reviewer round 1 changes-required on 04d6bc92, round 2
**approve** on 52c579bb; non-blocking fixes committed as 19eadb71 before the run): under ADR-0043 Decision 3's
serving model, with `served_as` and `session_kind` read from the events, how many mastery decisions get a later
item, at what cost in re-check minutes, how fast a gap flag gets its probe, and how often the probe precedes the
review, for the baseline (cap 5, no reserved slot) and ADR-0043 Decision 4's five configurations; then Decision 4's
recommendation rule. **Simulated learners (part 1's baseline learner), not the owner.**

**Run.** 2026-12-05T18:55:29Z–18:56:49Z, agent, `bash spikes/learner-rules/run1b.sh` once, commit 19eadb71
(`meta.commit` in the results file, `meta.dirty` empty), Python 3.14.6: `check.py` 91 of 91 checks, then
`run1b.py` 7 configurations × 1,000 seeds (0–999), 80 s, every per-run integrity assertion held (none raised).
Output: `results/summary-1b.json`. $0, no model call, no network. Course: 80 study days (last day 79) in every
configuration.

## H1b

**Pass**: 91 of 91 checks (part 1's 32 and part 1b's 59). Part 1's simulation is unchanged (3 sha256 match).

## Measured (1,000 runs per configuration; medians over runs, shares pooled)

| Config | Uncensored decisions at course end, median (p10–p90) | Censored share | Re-check minutes a study day, median of run means (share of 60 min) | Daily p50 / p90 / max; days > 10 min | Probe before review (of all flags) | Review first | No re-check | Probe before review (probed + review-first) | Meets both bars |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `cap5/slots0` (baseline) | 46 (31–60) | 0.754 | 6.53 (0.109) | 5 / 10 / 10; 0.000 | **0.955** | 0.016 | 0.029 | 0.983 | yes |
| `cap5/slots1` | 71 (66–75) | 0.549 | 6.60 (0.110) | 5 / 10 / 10; 0.000 | 0.913 | 0.059 | 0.029 | 0.940 | **yes** |
| `cap5/slots2` | 86 (79–93) | 0.209 | 6.39 (0.106) | 5 / 10 / 10; 0.000 | 0.844 | 0.126 | 0.031 | 0.870 | yes |
| `cap8/slots0` | 133 (120–147) | 0.401 | 11.06 (0.184) | 8 / 16 / 16; 0.435 | 0.970 | 0.002 | 0.027 | 0.998 | no (minutes) |
| `cap8/slots1` | 134 (121–147) | 0.395 | 11.09 (0.185) | 8 / 16 / 16; 0.438 | 0.965 | 0.008 | 0.026 | 0.991 | no (minutes) |
| `cap8/slots2` | 136 (126–148) | 0.372 | 11.06 (0.184) | 8 / 16 / 16; 0.437 | 0.953 | 0.021 | 0.026 | 0.979 | no (minutes) |
| `cap5/slots0 lesson-first` (reported only) | 60 (45–75) | 0.688 | 6.63 (0.110) | 5 / 10 / 10; 0.000 | 0.971 | 0.000 | 0.029 | 1.000 | (not a candidate) |

**Days from a gap flag to its probe:** median 1, p90 1, mean 1.0, share within 1 day 1.000 in every configuration
(every probe comes on the next study day; the simulated learner studies every day).

**Also reported:** the next counted event after every uncensored decision is a `recheck` (share 1.000 everywhere),
so part 1's unit and Decision 1's "later counted re-check" agree. Probes answered correctly: 0.475–0.496.
Flags per run (median): 41 at baseline, 37–42.5 at cap 5 review-first, 43 lesson-first, 56 at cap 8. Study days
with two sessions: 0.32–0.37 at cap 5, 0.45–0.46 at cap 8. Review items a study day: 0.50–0.55 at cap 5
review-first, 1.05 lesson-first, 0.68–0.70 at cap 8.

## The recommendation rule (ADR-0043 Decision 4, applied mechanically by `run1b.py`)

| Candidate (rule order) | Median decisions ≥ 30 | Median re-check minutes ≤ 10 | Qualifies |
| --- | --- | --- | --- |
| cap 5, slots 1 | 71: yes | 6.60: yes | **yes, first** |
| cap 5, slots 2 | 86: yes | 6.39: yes | yes |
| cap 8, slots 0 | 133: yes | 11.06: no | no |
| cap 8, slots 1 | 134: yes | 11.09: no | no |
| cap 8, slots 2 | 136: yes | 11.06: no | no |

**The rule's output: recommend cap 5 with 1 slot reserved for `mastered` (`cap5/slots1`).** The baseline already
meets both bars (46 decisions, 6.53 minutes): cap 5 with no reserved slot is the literal smallest cap and fewest
slots, so "no change" also meets them (pre-registered wording; the rule's output is not altered). Under the other
reading of the minutes bar (pooled daily median: 5 at cap 5, 8 at cap 8) the pick is the same, `cap5/slots1`.

**ADR-0043 `revisit_when` (3)** (probe before the review for fewer than 90% of flags, at baseline, course end): the
baseline figure is 0.955, so **it does not fire**. The resolved reading (0.983) and the lesson-first baseline
(0.971) are on the same side of 0.90. Reported, not judged: reserved slots lower the probe share at cap 5 (0.913
with 1 slot, **0.844 with 2 slots, below 0.90**), because they take re-check slots from `gap` concepts, which then
meet their review first.

## Compared with the expectations (written before the run)

- Baseline decisions: expected near part 1's 12; **measured 46** (censored 0.754 against part 1's 0.92). Wrong.
  Part 1b's serving model differs from part 1's in three ways: review days run two sessions, each with its own cap
  (6.53 re-check minutes a day against part 1's 4.81 re-checks); the review skips an item already served as a
  re-check in its session; and a concept flagged again while its review waits is queued once. How much each contributes to the difference was **not measured**; the first is the
  likely main one (an estimate, not a measurement). The lesson-first baseline gives 60.
- Minutes about 5–6 a day at baseline: measured 6.53, slightly above. Probe share 0.93–0.97: measured 0.955.
- Recommendation `cap5/slots1` or `cap5/slots2`: measured `cap5/slots1`. `revisit_when` (3) not firing: as
  expected. Lesson-first probe share at or above review-first: 0.971 ≥ 0.955, as expected.
- "Reserved slots raise decisions more per slot than a larger cap without reservation": **wrong**. At cap 5 the
  first reserved slot adds 25 decisions and the second 15; 3 more cap slots (cap 8) add 87, 29 a slot, but cost 4.5
  more minutes a day and fail the 10-minute bar. At cap 8, reserved slots add 1 and 3.

## What it means (for the owner's choice; no ADR or live value changes here)

1. ADR-0043 Decision 4's rule recommends **cap 5 with 1 reserved `mastered` slot** as the next `rules_version`
   (ADR-0039 A5). The baseline already meets both bars, so no change also meets them. It applies only after the
   owner agrees (Decision 4, "Who decides"); the owner's confirm round 3 said the cap and order are decided by
   this rule's output.
2. Consistent with H-cap in the simulation: censoring falls with reserved slots (0.754 → 0.549 → 0.209) and with a larger cap
   (0.401). But under Decision 3's serving model the baseline already reaches the n of 30 by course end (median 46),
   which part 1's schedule did not (12).
3. Reserved slots trade probe coverage for decisions: with 2 slots, 12.6% of gap flags get their review before a
   probe, enough to fire `revisit_when` (3) had it been the baseline. With 1 slot, 5.9%.
4. Re-check minutes stay at 6.4–6.6 a study day at cap 5 (about 11% of the 60-minute day; at most 10 on a review
   day), and 11.1 at cap 8 (16 on a review day, 44% of days above 10).

## Run log

README.md "Run log (part 1b)": two pre-registration review rounds (changes-required, then approve), the
non-blocking fixes committed as 19eadb71, then this single run. No void, no re-run. Result review: deep-reviewer
**approve** on 15b512c6, no blocking; its non-blocking text fixes applied (two ranges corrected, the expectation on
reserved slots marked wrong, "consistent with H-cap", the third serving-model difference, the baseline sentence in
item 1); no number changed. The run's times trace to the README run log; `summary-1b.json` records no timestamp.
