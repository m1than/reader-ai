# Owner decisions, 2026-12-06 (confirm round 9)

The owner ran `owner-confirm-9.sh --yes`.

ADR-0047 — accepted (reviewed to approve in round 8), with the recommended answers:
1. Excalidraw 0.18.1, patched at build time by the fail-closed plugin, CSP unchanged, Mermaid the notebook fallback: yes.
2. `graph` grading: exact edge-set equality, no partial credit.
3. The role table of Decision 5 (new → worked, learning → completion, gap → draw, mastered → none, disputed → worked):
   yes, as an initial policy value; `visual-moments` is the evidence for changing it.
4. At most 3 diagrams per lesson, of which at most 2 graph items (1 per concept); 3 minutes per graph item in a
   review session.
5. Maps of the `requires` graph (hub, course, prerequisite strip): native SVG, decided when the hub is specified.
6. `roughness` 0 (clean lines).
7. Stay on 0.18.1 until a security advisory or a needed fix; upgrade only with a new patch table and a passing harness.
8. `diagram-cost` runs after the `prerequisites-cost` re-run, under its own budget line `diagram_cost_by_agent`
   ($16 from live_runs_usd, run by the agent after a deep-reviewer-approved pre-registration); until then diagrams
   are owner-written only.

SRV-GOAL — an eighth and last deep-reviewer round on the round-7 fix (ebf32539) is allowed; on VERDICT approve the
agent approves the spec (approved_by: agent). Any blocking finding in round 8 blocks the task for the owner again.
