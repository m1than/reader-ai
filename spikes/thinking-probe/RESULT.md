# thinking-probe — result

One paid run, 2026-12-05 (UTC), run id `20261205T212903Z`, run by the agent (budget line `thinking_probe_by_agent`,
owner confirm round 6), from V/wave4 after the merge of the pre-registered probe (README.md, deep-reviewer approve
rounds 2 and 3). CLI 2.1.330, claude-agent-sdk 0.2.187. Raw files: `results/20261205T212903Z/`.

**Outcome: both models fail with `override_rejected`.** The pre-registered rule (README) is applied as written:

| Model | O1 (override) | O2 (override) | C (control, no override) | Verdict |
| --- | --- | --- | --- | --- |
| claude-sonnet-5-5 | 400, 400 (`disabled` sent twice) | 400, 400 | 200, 225 thinking tokens, adaptive | fail: override_rejected |
| claude-opus-5-5 | 400, 400 | 400, 400 | 200, 115 thinking tokens, adaptive | fail: override_rejected |

Spend $0.0117 (the two controls; the rejected requests cost nothing), counted against the $1 lifetime cap.

## What the API said

Every rejected request carried `thinking: {"type": "disabled"}` (FR-AGENT-13 (a)'s capability override did change the
CLI's request, as the dry run showed) and got `400 invalid_request_error`:

> To turn thinking off on this model, send "thinking": {"type": "between_tools"} instead of {"type": "disabled"}. The
> model does not think before responding. The short updates it writes between tool calls come back as thinking blocks.

So on claude-sonnet-5-5 and claude-opus-5-5 thinking **can** be turned off, but with a different request value,
`between_tools`, which the bundled CLI 2.1.330 does not send under either setting (without the override it sends
`{"type": "adaptive", "display": "updates"}`).

## Consequences

1. `bounds.thinking_override_models` must **not** gain Sonnet or Opus 5.5: with the override every call fails.
2. FR-AGENT-13 (a)'s text "sends no thinking field" is wrong for these models: the CLI sends `adaptive`. The SRV-AGENT
   amendment should say so.
3. The way to thinking-off is a request carrying `between_tools`. Candidates, unmeasured: a CLI setting that emits it
   (to be found in the CLI bundle), or the stack's agent-proxy rewriting `thinking` on the way out for listed models.
   Either needs its own probe; the $0.988 left on this line covers one more probe of this size.
4. For the draft's output headroom (prerequisites-cost option (c), owner confirm round 6): thinking took 12,935 of
   32,000 output tokens on run 1. If `between_tools` works through one of the paths above, that headroom returns
   without raising the cap; until then the other levers (a raised draft cap, constrained prose) remain.
