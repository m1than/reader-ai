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
CLI's request, as the dry run showed) and got `400 invalid_request_error`, with a different message per model
(corrected 2026-12-06, thinking-probe probe 3 revision 1: this section first quoted Sonnet's message for both). On
claude-sonnet-5-5:

> To turn thinking off on this model, send "thinking": {"type": "between_tools"} instead of {"type": "disabled"}. The
> model does not think before responding. The short updates it writes between tool calls come back as thinking blocks.

On claude-opus-5-5:

> "thinking.type.disabled" is not supported for this model. Use "thinking.type.adaptive" and "output_config.effort"
> to control thinking behavior.

So on claude-sonnet-5-5 the API names a different off value, `between_tools`, which the bundled CLI 2.1.330 does not
send under either setting (without the override it sends `{"type": "adaptive", "display": "updates"}`); on
claude-opus-5-5 it names no off value.

## Consequences

1. `bounds.thinking_override_models` must **not** gain Sonnet or Opus 5.5: with the override every call fails.
2. FR-AGENT-13 (a)'s text "sends no thinking field" is wrong for these models: the CLI sends `adaptive`. The SRV-AGENT
   amendment should say so.
3. On Sonnet, the way to thinking-off is a request carrying `between_tools` (Opus's message names no off value;
   probe 2 then measured Opus refusing `between_tools`). Candidates, unmeasured: a CLI setting that emits it
   (to be found in the CLI bundle), or the stack's agent-proxy rewriting `thinking` on the way out for listed models.
   Either needs its own probe; the $0.988 left on this line covers one more probe of this size.
4. For the draft's output headroom (prerequisites-cost option (c), owner confirm round 6): thinking took 12,935 of
   32,000 output tokens on run 1. If `between_tools` works through one of the paths above, that headroom returns
   without raising the cap; until then the other levers (a raised draft cap, constrained prose) remain.

## Probe 2 (2026-12-06, run `20261206T145451Z`)

Pre-registered in README "Probe 2" (deep-reviewer approve round 2), run by the agent after owner confirm round 7.
Arm: env `MAX_THINKING_TOKENS=0` plus `CLAUDE_CODE_EXTRA_BODY={"thinking":{"type":"between_tools"}}`, no capability
override, 2 calls per model.

**Outcome: both models fail `between_tools_rejected`; $0** (every request was refused, so nothing was billed).

- The env route works on the wire: all 8 requests (4 calls × the CLI's one retry) carried exactly
  `thinking: {"type": "between_tools"}`; no `temperature`; `output_config {"effort": "medium"}`, as run 1's controls.
- Every request got `400 invalid_request_error`, with a different message per model (corrected 2026-12-06, probe 3
  revision 1: this item first gave Sonnet's message for both):
  - claude-sonnet-5-5: "`clear_thinking_20251015` strategy requires `thinking` to be enabled or adaptive". The CLI
    also sends a `context_management` edit with the `clear_thinking_20251015` strategy (`anthropic-beta` carries
    `context-management-2025-06-27`), and the API refuses that strategy unless thinking is on. So on Sonnet
    `between_tools` itself was not judged.
  - claude-opus-5-5: "\"thinking.type.between_tools\" is not supported for this model." The value itself is refused.

## What is left

A third arm would send `between_tools` **and** drop the `clear_thinking` edit, on Sonnet only (Opus refuses the
value). It is pre-registered as README "Probe 3": `CLAUDE_CODE_DISABLE_THINKING=1` keeps the CLI from adding the edit
(bundle evidence there; the alternative, the extra body overriding `context_management`, is not run). The owner's line
allows at most 5 calls per model and all 5 are used, so probe 3 needs a new owner decision (2 Sonnet calls, upper
estimate $0.182080; the $1 cap has $0.9883 left). Until then: Sonnet and Opus 5.5 think on every call (`adaptive`),
and the draft's headroom comes from a raised draft cap or constrained prose.

## Probe 3 (2026-12-06, run `20261206T152221Z`)

Owner confirm round 8. Arm: `MAX_THINKING_TOKENS=0`, `CLAUDE_CODE_DISABLE_THINKING=1` and
`CLAUDE_CODE_EXTRA_BODY={"thinking":{"type":"between_tools"}}`, claude-sonnet-5-5 only, 2 calls.

**Outcome: claude-sonnet-5-5 passes.** Both calls: one request, `thinking: {"type":"between_tools"}`, no
`context_management`, no `temperature`, status 200, one text block, 0 thinking tokens in each response and on the
settle path, stop `end_turn`; 214 and 242 output tokens; $0.00442 and $0.004696 (total $0.009116). Against run 1's
Sonnet control (adaptive: 225 thinking tokens of 236 output) the same prompt now spends no output on thinking.

## Consequences (after probe 3)

1. **Sonnet 5.5: thinking off is possible** with the env pair above on tool-less calls. SRV-AGENT's FR-AGENT-13 (a)
   should gain a third branch for `bounds.between_tools_models = [claude-sonnet-5-5]` (spec amendment + Red/Green,
   deep-reviewer), replacing "send no thinking field"; never on tool calls (with tools, between_tools returns thinking
   blocks between tool calls). SRV-GOAL's intake and SRV-TUTOR (Sonnet) then get it unchanged; their allowances become
   headroom.
2. **Opus 5.5: no off value is accepted** (`between_tools` refused as unsupported; `disabled` refused). The L02 draft
   and review run on Opus (deploy/reader.example.yaml), so the draft's 12,935 thinking tokens are not removed this
   way. Unmeasured: Opus with `CLAUDE_CODE_DISABLE_THINKING=1` alone (the CLI then sends no `thinking` field and no
   clear_thinking edit; whether Opus then thinks by default is unknown) — a one-call probe would settle it. Otherwise
   the draft's headroom comes from the draft running on Sonnet with thinking off, a raised draft cap, or constrained
   prose (prerequisites-cost option (c), owner confirm round 6).
