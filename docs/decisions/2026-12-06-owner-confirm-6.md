# Owner decisions, 2026-12-06 (confirm round 6)

The owner ran `owner-confirm-6.sh --yes --budget 90`.

1. prerequisites-cost (undecided, spikes/prerequisites-cost/RESULT.md): option (c) then (b). First fix the draft's
   output headroom (thinking off on the draft model if the probe below shows it works; else a raised draft output cap
   or a constrained prose length, chosen by the agent with deep-reviewer approval), then a new dated pre-registration:
   two L02 runs without A1, inside what is left of `prereq_cost_by_agent` ($12.74), run by the agent. Run 2's F of
   $6.87 is not accepted as a pass on its own.
2. principle-pair-cost (fail): A1 stays off (ADR-0044 revisit_when); revisit after the draft headroom fix.
3. Thinking-off probe: the agent may build and run `bash spikes/thinking-probe/run.sh` (at most 3 calls each on
   claude-sonnet-5-5 and claude-opus-5-5; Keychain read inside the spike container only, never printed), budget line
   `thinking_probe_by_agent`, lifetime cap $1 from live_runs_usd. A model that passes joins
   bounds.thinking_override_models through the SRV-AGENT amendment (V.thinking-off follow-up).
4. ADR-0047: a fifth deep-reviewer round on the round-4 fix (f22b9f16) is allowed; acceptance is decided after it.
5. budget.live_runs_usd raised from 66 to 90.
