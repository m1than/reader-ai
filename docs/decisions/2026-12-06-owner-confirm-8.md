# Owner decisions, 2026-12-06 (confirm round 8)

The owner ran `owner-confirm-8.sh --yes --clean-docker`.

1. thinking-probe 3: the agent may run `bash spikes/thinking-probe/run.sh` for probe 3 (2 calls on claude-sonnet-5-5,
   thinking between_tools plus CLAUDE_CODE_DISABLE_THINKING=1), inside the same $1 lifetime cap of
   `thinking_probe_by_agent`.
2. Review rounds beyond four (standing, until revoked): deep-reviewer rounds on a spec or ADR draft may continue while
   each round's blocking count is lower than the previous round's, up to 8 rounds in total. At 8 rounds, or when the
   count does not fall, the task is blocked for the owner as AGENTS.md says. ADR status and spec `implemented`
   remain the owner's.
3. Leftover testcontainers Postgres containers older than 2 hours removed with their volumes. The script's filter
   named the image by tag, which matched nothing (the image is untagged, pulled by digest), so it removed 0; the agent
   then ran the same rule with the digest filter under this approval and removed 20 (2026-12-06).
