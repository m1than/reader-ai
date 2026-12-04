# Owner decisions, 2026-12-04 (confirm round 2)

The owner ran `owner-confirm-2.sh --yes`: "исход по задумкам правильный" — every recommendation below is accepted.

1. ADR-0040 stage 2: run the two paid confirmation runs (spikes/judge-first-confirm; expected $0.33, at most $1.92);
   the agent runs them in the morning and evening Gulf windows and applies the pre-registered rule.
2. reader.yaml: `owner_judge_daily_usd: 3.00` (V.judge-gate-budget's owner step).
3. Lesson dataset: label the thinking moments with the model pass of spikes/lesson-dataset (Haiku 5.5, about $0.03),
   output private under ~/reader-live/datasets.
4. Agents may not read ~/reader-live/datasets: deny rules added to .claude/settings.json.
5. docs/research/course-structure-graph-2026-12.md, open questions: the recommended answers — objectives as explicit
   nodes; a course project of about 4 milestones (own proposed ADR and a planning-cost spike first); blocking rules
   from the start as recommended there; the ladder experiment alongside principle-pair; `contrasts` after the first
   course's re-check data; assumed concepts shown at G2 and collected for a later placement test.
6. docs/research/learning-skills-abstraction-2026-12.md, open questions: the recommended answers — target is transfer
   of each taught concept; the control arm with less support in the owner's course is accepted; course "mission"
   later; exercise text as the recommended form; A7 into the ADR-0041 amendment as a hypothesis; skill-pack export
   later.
7. docs/research/visual-learning-excalidraw-2026-12.md, open questions: the recommended answers — Excalidraw only
   where the learner draws (lessons), plain SVG for hub and course maps; drawing time per lesson as recommended;
   tutor-made diagrams later; half of the concepts without diagrams during the visual-moments spike is accepted;
   drawings are not shared with study partners. Integration path: the build-time patch (spike passed).
8. ADR-0043 and ADR-0044 are decided after their reviews finish (a later confirm command).
