# Owner decisions, 2026-12-05 (confirm round 5)

The owner ran `owner-confirm-5.sh --yes` («Я во всем тут сейчас доверяю тебе»).

ADR-0046 — accepted, with the recommended answers:
1. Accept: yes.
2. Intake mode: I2 (model-phrased probes and summary) with I1 (fixed script) as the fallback, if intake-cost passes; otherwise I1.
3. Consent: all three flags (intake, tutor, compile) start off until the learner turns them on.
4. The profile lives in a new spec SRV-GOAL; deletion and export hooked into SRV-AUTH and the archive.
5. A11 mission: read from the current goal at compile time, single-learner courses only, under compile consent; a goal
   change only offers a paid recompile; per-lesson assignment.
6. Re-ask: at 50% of lessons, a re-plan, a passed end date; at most once a week; more only after M1.
7. A12 utility reflection: neither now; decide after M3.
8. Run the intake on the Bashir course once slice 1 is built: yes.
9. Cross-course "about me": not in v1.
10. M3: half of tutor answers without the goal during the test is acceptable, at most 6 weeks or 40 rated answers per arm.
11. Money: the agent may run intake-cost itself ($1 lifetime cap); the raise for mission-cost ($8) is decided when
    principle-pair-cost has passed.

Paid spikes the agent may run itself (Keychain read inside the spike container only, never printed; each run recorded
in the ledger):
- `bash spikes/intake-cost/run.sh` — budget line `intake_cost_by_agent`, lifetime cap $1 from live_runs_usd.
- `bash spikes/prerequisites-cost/run.sh` — budget line `prereq_cost_by_agent`, lifetime cap $16 from live_runs_usd
  (the joint prerequisites-cost + principle-pair-cost, two L02 runs, each bounded by the $8 per-lesson cap), only after
  its pre-registration has deep-reviewer approval.
