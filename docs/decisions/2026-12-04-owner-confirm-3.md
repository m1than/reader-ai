# Owner decisions, 2026-12-04 (confirm round 3)

The owner ran `owner-confirm-3.sh --yes`: "исход по задумкам правильный".

ADR-0043 — accepted. Open questions:
1. Learner-rules as reporting only and the session/event-log changes: yes.
2. Re-check cap and order: decided after part 1b's H-cap numbers by the ADR's recommendation rule.
3. The 1-day rule's time zone: the owner's local zone, Asia/Dubai (instead of the initial UTC).
4. A1 through its own spec and cost spike; A7 and objectives left to their measurements and own ADRs: yes.

ADR-0044 — accepted. Open questions:
1. Skills as code-selected `skills.yaml` rows and the `skills_plan` stage before `draft`: yes.
2. The scoped exemption and the new `principle_pair` kind: yes.
3. E1–E7 accepted, with E4 (`assist`) derived at report time from `tutor_questions` rather than a new event kind.
4. A1's control arm on the owner's own course: acceptable.
5. Enabling A1 freezes learner-rules' streak and gap changes until a per-facet fit is pre-registered: accepted.
6. A9 keeps excluding `gap` concepts: yes.
7. `principle-pair-cost` runs jointly with `prerequisites-cost` (two L02 runs with both drafter changes).
8. Output cap: adopt patch-based revise first (cost-per-page lever 4); until it lands, A1 is capped at 4 concepts
   per lesson.

Dataset labeller: the agent may run `bash spikes/lesson-dataset/label.sh` itself (Keychain read inside the spike
container only, lifetime cap $0.10, recorded in the ledger) — budget line `dataset_label_by_agent` and an allow rule.
