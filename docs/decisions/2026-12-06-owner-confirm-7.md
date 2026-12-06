# Owner decisions, 2026-12-06 (confirm round 7)

The owner ran `owner-confirm-7.sh --yes`.

1. thinking-probe 2: the agent may run `bash spikes/thinking-probe/run.sh` for probe 2 (2 calls per model on
   claude-sonnet-5-5 and claude-opus-5-5 with thinking {"type":"between_tools"} through CLAUDE_CODE_EXTRA_BODY), inside
   the same $1 lifetime cap of `thinking_probe_by_agent` (which now reads "up to 5 calls per model in total").
2. ADR-0047: a sixth deep-reviewer round on the round-5 fixes is allowed; acceptance is decided after it.
3. SRV-GOAL: a fifth deep-reviewer round is allowed. Open points, recommended answers:
   (1) a deleted course's goal is hidden, and a restore brings it back (SRV-LESSON deletes courses reversibly);
       ADR-0046 D6's "deleted with the course" is read as "with the course's final purge";
   (2) thinking on the intake's Sonnet calls: off with between_tools if thinking-probe 2 passes, else budgeted;
   (3) during ingestion goal.turn may wait behind the main lane and fall back to the fixed script (I1) in v1; a fast
       lane is a later SRV-EVENTS change.
