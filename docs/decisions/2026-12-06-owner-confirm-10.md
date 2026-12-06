# Owner decisions, 2026-12-06 (confirm round 10)

The owner ran `owner-confirm-10.sh --yes` («Давай сделаем 2 пунктов как описано»: speed-up items 1 and 4).

1. Standing spike budget (`budget.spikes_by_agent`): the agent may run paid spikes without a per-spike confirmation,
   each at most $5 and all of them together at most $25, from `live_runs_usd`. Each run needs a pre-registration with
   deep-reviewer approve committed before it, runs through `bash spikes/<name>/run.sh`, reads the Keychain only inside
   its spike container (never printed) and gets a ledger row. A spike above $5 still needs the owner.
2. The agent may switch the kernel runtime for live checks with `~/reader-live/kernel-runtime.sh b|docker|status`
   (edits only the `kernels:` line of the owner's reader.yaml, never prints it) and switches back to docker after.
3. Unchanged: ADR status, spec `implemented`, DoD waivers and the merge to main are the owner's.
