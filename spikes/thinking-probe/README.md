# Spike: thinking-probe

**Question** (docs/progress.yaml `V.thinking-off` follow_up and `V.agent-thinking`; owner decision
docs/decisions/2026-12-06-owner-confirm-6.md, item 3): with SRV-AGENT FR-AGENT-13 (a)'s capability override
(`CLAUDE_CODE_MODEL_CAPABILITIES=<model>*=-rejects_disabled_thinking` next to `MAX_THINKING_TOKENS=0`), does a
tool-less call on `claude-sonnet-5-5` and on `claude-opus-5-5` succeed with 0 thinking tokens? FR-AGENT-13 (a): "A
model joins the set only by a probe of at most 3 calls that all succeed with 0 thinking tokens." A model that passes
joins `bounds.thinking_override_models` through an SRV-AGENT amendment (owner, item 3); a model that fails stays out,
and SRV-OBS / SRV-TUTOR texts say "thinking not guaranteed off" (V.thinking-off follow_up).

Background (V.thinking-off root_cause; spikes/mcp-judge/RESULT.md "Thinking is not off today"): the bundled CLI
2.1.330 sends `thinking: {type: "disabled"}` only for a model that does not reject disabled thinking; its model table
marks `claude-haiku-5-5`, `claude-sonnet-5-5` and `claude-opus-5-5` `rejects_disabled_thinking`, so for them it sends
no `thinking` field and adaptive thinking applies. The override flips the capability; on Haiku 5.5 the API accepted
`disabled` (REF-AGENT-9: 3 of 3 calls, thinking 0). Thinking left on costs output: the prerequisites-cost draft spent
12,935 of 32,000 output tokens thinking (spikes/prerequisites-cost/RESULT.md); the intake reported 931 thinking tokens
on Sonnet 5.5 (spikes/intake-cost/RESULT.md).

Pre-registered 2026-12-06, before any paid run. Nothing here is imported by shipped code.

**Three probes.** The sections from "What runs" to "Revisions before the run" are probe 1's pre-registration (the
capability override; measured, run 20261205T212903Z, RESULT.md); its code is at commit 59f5f831. Probe 2 (section
"Probe 2" below, 2026-12-06; measured, run 20261206T145451Z) ran from commit cc60cd14. Probe 3 (section "Probe 3",
2026-12-06) is a new configuration and is what `run.sh` runs now; where it differs, it overrides the earlier
sections.

## What runs

`bash spikes/thinking-probe/run.sh` (paid) runs, in one container, `probe.py call`: a recording proxy on
127.0.0.1:8080 and six sequential calls through the Agent SDK.

| Part | Value | Source |
| --- | --- | --- |
| SDK / CLI | `claude-agent-sdk==0.2.187`, bundled CLI 2.1.330, installed in this spike's image (`Dockerfile`); the container reports both and any other pair voids the run | server/pyproject.toml, server/uv.lock; SRV-AGENT `bounds.sdk_version`, `bounds.cli_version` |
| Call shape | what SRV-AGENT's provider builds for a tool-less `thinking_off` call (`provider.sdk_options`, `_drive`): `tools=[]`, `allowed_tools=[]`, `setting_sources=[]`, `max_turns=1`, a custom system prompt file, every inherited variable blanked, `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`, `DISABLE_TELEMETRY=1`, `CLAUDE_CODE_MAX_OUTPUT_TOKENS=1024`, `MAX_THINKING_TOKENS=0`; `ANTHROPIC_BASE_URL` = the local recording proxy (the server's points at agent-proxy). The SDK's `max_budget_usd` = the call's reserve | SRV-AGENT FR-AGENT-6, FR-AGENT-13 |
| Override arm | adds `CLAUDE_CODE_MODEL_CAPABILITIES=<model>*=-rejects_disabled_thinking`. `self-test` asserts the form equals `provider.thinking_env("claude-haiku-5-5")` and that the control equals `provider.thinking_env(<model>)` today | FR-AGENT-13 (a) |
| Control arm | `MAX_THINKING_TOKENS=0` alone, today's setting for Sonnet and Opus 5.5 | FR-AGENT-13 (a) |
| Prompt | synthetic, no book text: three short counting problems, "reply with only the three answers" (`probe.py` `PROMPT`; answers 1/4, 24, 400, reported, not judged); system prompt one line (`SYSTEM`) | (chosen: multi-step problems with a bare-answer reply invite adaptive thinking without asking for it) |
| Output cap | 1,024 tokens (*chosen*: room for the control's thinking to show; the CLI's recovery may add up to 3 re-requests, each capped at 1,024) | SRV-AGENT `bounds.cli_output_recovery_max` |
| Recording proxy | forwards only `POST /v1/messages` for the call's model to https://api.anthropic.com; the Authorization header passes untouched and no header value is read or recorded. Per request it records the request's `thinking` field (verbatim, ≤ 300 characters of JSON), `output_config`, `max_tokens`, the status, the response's content-block types (counts), usage and stop reason, and for an error status its `error.type` and at most 300 characters of `error.message` (API text). It refuses (403, recorded) a request with tools, another model, `max_tokens` > 1,024, or a fifth request in one call | spikes/web-search/live.py (pattern) |
| Container | `reader-spike-thinking-probe`, labelled `thinking-probe`, named `thinking-probe-<run id>`; read-only root, `--cap-drop ALL`, `no-new-privileges`, 2 GiB, 256 PIDs, `timeout -s KILL 900`; the token on stdin only | spikes/intake-cost/run.sh |

**Order** (fixed): `claude-sonnet-5-5` O1, O2, C; then `claude-opus-5-5` O1, O2, C. O = override arm, C = control.
A call ends at its first `api_retry` (as FR-AGENT-13 (d)) or after 120 s.

## Arms

Per model, 3 calls (the owner's "at most 3 calls each"):

- **O1, O2 (override)**: the configuration under test. These are the calls the rule judges.
- **C (control, stated before the run)**: today's setting on the same prompt. It is the positive control: it shows
  that this prompt makes the model think when thinking is not disabled, so 0 thinking tokens on O1 and O2 are the
  override's doing and not the model choosing not to think. It also checks the root cause: its request must not
  carry `disabled`. (The dry run shows what the CLI sends today: `{"type": "adaptive", "display": "updates"}`, not an
  absent field as V.thinking-off's root_cause reads the binary; either way adaptive thinking applies.)

The override is therefore judged on 2 calls per model, not 3; FR-AGENT-13 (a)'s "at most 3 calls that all succeed"
is read as: every override call succeeds with 0 thinking tokens, and the probe spends at most 3 calls on the model.

## Metrics (per call; N = 3 per model)

- **Thinking tokens, as the settle path measures them** (`reader.agent.pricing.map_usage`, the `thinking` column of
  agent_spend): `ResultMessage.usage.output_tokens_details.thinking_tokens`; None when absent. Also reported:
  `ResultMessage.model_usage[*].thinkingTokens` (as `map_model_usage`), and per upstream request the response's
  `output_tokens_details.thinking_tokens` and its `thinking` / `redacted_thinking` content blocks (proxy).
- **The request's `thinking` field**, per upstream request (proxy): expected `{"type": "disabled"}` on O calls and
  anything but `disabled` on C (the dry run shows `{"type": "adaptive", "display": "updates"}`).
- **Evidence for 0 thinking.** The settle-path count alone is weak: the CLI fills it with 0 even for a call whose
  every request was answered 400 (dry run). So the per-response evidence carries the judgement: every request of a
  successful override call must be a settled, parsed 200 with no `thinking` / `redacted_thinking` block and no
  `output_tokens_details.thinking_tokens` > 0 (absent per response is allowed), and the request must have carried
  `disabled`.
- Output tokens (`ResultMessage.usage.output_tokens`), upstream requests per call, statuses, stop reason, wall time,
  the answer (≤ 200 characters).
- Cost: SDK `total_cost_usd` (reported) and the proxy's sum recomputed from each response's usage with
  `server/src/reader/agent/pricing.yaml` (self-test compares the rates).
- Errors: the SDK error (exception class, `AssistantMessage.error`, result subtype) and the proxy's per-request
  status, `error.type` and message.

## Decision rule (pre-registered)

Per model, from its O1 and O2 (the owner's rule: "a model passes iff every call reports 0 thinking tokens and no
error; else it fails"), made checkable:

An error counts as measured only when the API answered the `disabled` request itself; an error that never reached
the API, or that the API gave for a reason the control shares (token, model id, route), measured nothing about the
override and is void (revision 1 below). A **measured fail code** on an override call is any of:

1. `override_rejected`: the API answered 400 with `error.type` `invalid_request_error` to a request that carried
   `thinking: {type: "disabled"}`, and the same model's control was answered 200 (the control is the differential:
   same token, model id, route and prompt, without `disabled`). This is the override being rejected by the API; its
   `error.message` is reported.
2. `thinking_nonzero`: the settle-path count > 0, or any 200 response with `thinking` / `redacted_thinking` blocks or
   `output_tokens_details.thinking_tokens` > 0.
3. `request_not_disabled`: a forwarded request without `thinking: {type: "disabled"}` (the override did not reach the
   request builder; thinking was then the model's choice, so a 0 would prove nothing).
4. `thinking_unreported`: the call succeeded but the settle path has no count (the server could not show thinking 0
   either; as spikes/mcp-judge V-1, "an unreported count fails").
5. `other_error:<class>`: the API answered a `disabled` request 200 and the call still failed (the CLI or SDK
   rejected what came back). This includes a call that exhausts the 1,024 output cap through all four requests and
   ends in an error result: under the owner's "no error" rule that is a fail, though caused by the cap, and the
   report says so.

Precedence: a run-level void (wrong SDK/CLI pair, stream incomplete) outranks everything, then a measured fail code,
then a call-level void. Code 4 applies only to a call with no void code. For code 1 the control counts as answered
only when it got a 200 and no 400.

**Outcome per model:**

- **fail** if any override call has a measured fail code (whatever else holds).
- else **void** if any void condition below holds for the model;
- else **pass**: both override calls succeeded, every one of their upstream requests carried `disabled` and was
  answered by a settled, parsed 200 with no thinking block and no per-response thinking tokens, the settle path
  reports 0 on each; and the control was answered and thought.

A pass adds the model to `bounds.thinking_override_models` (SRV-AGENT amendment, deep-reviewer); the amendment cites
it as "2 of 2 override calls plus one control", not "3 calls" (Haiku's REF-AGENT-9 was 3 of 3), and corrects
FR-AGENT-13 (a)'s "sends no `thinking` field" to the observed `{"type": "adaptive", "display": "updates"}`. A fail
keeps it out and the follow-up texts say "thinking not guaranteed off"; with `override_rejected` the report says the
API refuses `disabled` for that model.

**Scope of a result.** The probe's call differs from a production call in: no `cli_env_additions()` (observability
variables, on when the stack's observability is enabled), `Accept-Encoding: identity` and a buffered response at the
proxy, this custom system prompt and prompt, an output cap of 1,024. The forwarded header set is agent-proxy's
(`proxy.py`).

## Void conditions

Per model, the run did not measure what the rule judges when, and no measured fail code exists:

- the container's SDK or CLI version is not 0.2.187 / 2.1.330 (`sdk_or_cli_version`, whole run);
- the collector did not see the end of the stream (`stream_incomplete`, whole run);
- an override call is missing (`override_calls_missing`, `:cap` when the cap refused it);
- an override call failed only transiently: `api_retry`, a 120 s timeout, an upstream 429 / 5xx / 529, or a forwarded
  request the proxy could not settle (`transient`);
- an override call failed and no `disabled` request of it was answered by the API (`harness_error:<class>`: the CLI
  did not start, ran out of memory, the proxy saw nothing);
- an upstream 4xx other than 429 and other than code 1's 400 (`upstream_4xx:<status>`: an expired token 401, a
  refused credential 403, an unknown model id 404), or code 1's 400 while the control got no 200
  (`override_400_control_unanswered`);
- a successful override call with a request that was not a settled, parsed 200 (`response_unverified`);
- the proxy refused one of the call's requests (`proxy_refused:<code>`: tools, another model, `max_tokens` > 1,024, a
  fifth request);
- a successful reply names another model (`model_mismatch`) or none (`model_unverified`); a result with no request
  seen by the proxy (`no_request_seen`);
- the positive control is missing: C got no 200 (`control_failed:<error>`), C was answered and did not think
  (`control_no_thinking`), C's request carried `disabled` (`control_request_disabled`), or C is missing
  (`control_missing`).

A void is fixed in a commit, logged below, and re-run only for the void model (the per-model no-re-roll record lets
run.sh skip a model already measured), inside what is left of the $1 lifetime cap; a void model's re-run repeats all
three of its calls, and its earlier override calls are discarded, not counted. A re-run is a second paid run: the
coordinator decides it.

## Expected outcome (stated before the run)

Both models pass, with medium confidence: Haiku 5.5 carries the same CLI capability and the API accepted `disabled`
3 of 3 (REF-AGENT-9). The alternative is `override_rejected` (a 400 naming thinking), which the CLI's own capability
table predicts and its error text ("…available with thinking turned off on this model…") shows exists for some
models. The controls are expected to think (the intake measured 931 thinking tokens on Sonnet 5.5 with today's
setting), possibly to the 1,024 cap with a CLI recovery request.

## Cost

Per call a reserve, its upper bound: 4 requests (1 + the CLI's 3 recovery re-requests); request k's input is the
base (0.6 tokens per byte of system and prompt + 1,000 `bounds.cli_overhead_tokens`) plus k × (1,024 + 200) tokens of
earlier output and recovery message, all at the 1-hour cache-write rate (the highest input rate); every output at the
cap. Sonnet $0.091040, Opus $0.182080 a call; the whole run $0.819360 ≤ the $1.00 lifetime cap
(`budget.thinking_probe_by_agent`, live_runs_usd). The driver enforces: prepare refuses unless the run's upper
estimate fits what is left of the cap after every earlier run (host-global ledger `~/reader-live/thinking-probe/`,
as intake-cost) and the live budget left (`live_runs_usd − spent_usd`) is ≥ $1.00; a call starts only when what is
left covers its reserve; each call is charged max(SDK-reported cost, the proxy's recomputed sum), and its reserve
when anything forwarded went unsettled or it failed with nothing seen by the proxy; the proxy refuses a fifth request
(count and record in one critical section) or a larger `max_tokens`. The input side of the reserve is assumed, not
enforced: the dry run's request bodies were 2,291–2,398 bytes, which at SRV-AGENT's `chars_per_token_floor` 2.0 is
at most 1,199 tokens against the reserve's 1,294-token base (490 bytes × 0.6 + 1,000). If calls overshoot their
reserves, `left` shrinks by their real charges and a call starts only while `left` covers its reserve, so the total
passes $1.00 only by what the last started call charges beyond `left`; reaching that needs more than the run's
$0.180640 margin in cumulative input overshoot (about 22,500 Opus input tokens against 2.4 kB bodies). A connection
that fails before anything is sent (DNS, TCP, TLS; connect timeout 10 s, inside the call's 120 s) settles at $0, so a
down network does not use up the cap. When `run_void` is set, a model's `fail` codes and `override_rejected` flag in
verdict.json are not measurements and RESULT.md does not quote them as such. The ledger row's `usd` is the SDK-reported total (spike skill § 6).

## No re-roll

A measured pass or fail for a model is final for this configuration (SDK/CLI version, env, prompt, output cap). run.sh
refuses a model measured in any earlier run (host ledger or results/). A changed configuration is a new dated
pre-registration, committed before its run.

## Dry run

`bash spikes/thinking-probe/run.sh --dry-run`: the same image, CLI and proxy, with `--network none`, a placeholder
token and a stub upstream inside the proxy: a request with `disabled` on Opus answers 400 (`invalid_request_error`);
any other `disabled` request answers text with `thinking_tokens` 0; a request without `disabled` answers a thinking
block, then text, with `thinking_tokens` 60. Its harness checks: Sonnet passes, Opus fails with `override_rejected`
and no other code, every override request carried `disabled` and no control request did, nothing voids the run, the
spend settles. The 401 / 404 / harness-error / control-failed paths are covered by `self-test` on synthetic rows.
Results go to a temporary directory; no ledger row. It is a harness check, not a measurement, except that it shows
what the CLI's request builder sends (no model involved).

Dry run at the pre-registration commit (agent, 2026-12-06, $0): harness checks ok. Observed, CLI 2.1.330 against the
stub: with the override the request carries `{"type": "disabled"}` for both `claude-sonnet-5-5` and
`claude-opus-5-5`; without it, `{"type": "adaptive", "display": "updates"}`; after a 400 the CLI sends the same
request once more (2 requests per call, both 400), then the SDK raises `ResultError`; `ResultMessage.usage` carries
`output_tokens_details.thinking_tokens` from the response and `model_usage[*].thinkingTokens` the same number, but
also 0 on a call whose requests were all answered 400 (so the settle path alone cannot show thinking off). Request
bodies 2,291–2,398 bytes, `max_tokens` 1,024 on every request. Re-run after revision 1: harness checks ok.

## Privacy

The prompt is synthetic. stdout and results hold codes, counts, USD, the requests' `thinking` / `output_config`
fields, the API's error messages and the ≤ 200-character answers. No header value, token or environment value is
recorded. The container's stderr goes to `~/reader-live/thinking-probe/<run id>.stderr` (owner only), outside the
repository. Before `results/` is committed, each recorded `error_message` (≤ 300 characters of API text) is read.

## Files

- `run.sh`: the runner (paid or `--dry-run`).
- `probe.py`: self-test, prepare, call (container), collect, spent.
- `Dockerfile`: python 3.14 + `claude-agent-sdk==0.2.187`.
- `results/<run id>/`: budget.json, run.json, spend.jsonl, calls.jsonl, verdict.json.

## Revisions before the run

1. 2026-12-06, after deep-reviewer round 1 (changes, on 35445cf3). Blocking: a 401/403/404 on every call (an
   expired token, an unknown model id) or a CLI that never reached the API was a measured fail. Now:
   `override_rejected` needs a 400 `invalid_request_error` on `disabled` and a control answered 200; other 4xx are
   void (`upstream_4xx`); an error with no `disabled` request answered is void (`harness_error`); `other_error` fails
   only after a 200. Non-blocking, applied: `response_unverified` (every request of a successful override call a
   settled, parsed 200); `control_failed`; the proxy's request cap counts and records in one critical section; the
   call's records are copied under the lock; request body bytes and `max_tokens` recorded; the Metrics line on the
   control's field, the evidence note, the amendment wording, the scope list, the error-message read before commit.
2. 2026-12-06, after deep-reviewer round 2 (approve, on 48dc0a65), its non-blocking items: the reserve base corrected
   to 1,294 tokens and the overshoot sentence reworded (Cost); a connect failure (DNS, TCP, TLS) settles at $0 and is
   void `harness_error`; run-level voids outrank measured fails; `thinking_unreported` only on a call with no void
   code; the control counts as answered for code 1 only with a 200 and no 400; code 5 names the output-cap case.
   Self-test cases added for each; dry run re-run ok.
3. 2026-12-06, after deep-reviewer round 3 (approve, on 24c61a2b), its non-blocking items: `model_unverified` is
   checked before `thinking_unreported`; the connect timeout is 10 s; docstrings and the Cost sentence match.

## Probe 2: `between_tools` through the CLI's extra body

Pre-registered 2026-12-06, after run 1 and before probe 2's run.

**Question.** Run 1 measured that claude-sonnet-5-5 and claude-opus-5-5 answer `thinking: {"type": "disabled"}` with
400 `invalid_request_error`, and the API's message names the off value: "send \"thinking\": {\"type\":
\"between_tools\"} instead … The model does not think before responding" (RESULT.md). Does a tool-less call whose
request carries exactly `thinking: {"type": "between_tools"}` succeed on each model with 0 thinking tokens?

**How the field reaches the request.** The bundled CLI 2.1.330 has no setting that sends `between_tools`. An
investigator read its bundle (statically): the CLI parses the environment variable `CLAUDE_CODE_EXTRA_BODY` (a JSON
object) and spreads it into the `/v1/messages` body after its own `thinking` key, so the variable's `thinking`
replaces the CLI's; it is ignored only in HIPAA mode and applies to every request the CLI process makes. With tools,
`between_tools` returns the short updates between tool calls as thinking blocks, so this probe and any use of its
result are tool-less only. The dry run at this revision confirms the wire shape against the stub (below).

**Arm** (per model, B1 and B2): probe 1's call exactly as in "What runs" (SDK 0.2.187 / CLI 2.1.330, the tool-less
call shape, the synthetic prompt and system prompt, the 1,024 output cap, the recording proxy, the container), with
the environment `MAX_THINKING_TOKENS=0` (today's setting for these models, `provider.thinking_env`; self-test checks
it) plus `CLAUDE_CODE_EXTRA_BODY={"thinking":{"type":"between_tools"}}`. No capability override: the request then
keeps the shape the API accepted on run 1's controls (no `temperature`, `output_config` `{"effort": "medium"}`), and
only `thinking` differs. A fallback arm (the same environment plus the capability override) is **not** run in this
probe; it would be a third run, and the coordinator decides it.

**Order** (fixed): `claude-sonnet-5-5` B1, B2; then `claude-opus-5-5` B1, B2. A call ends at its first `api_retry`
or after 120 s.

**No new control.** Run 1's controls stand as the positive control: same CLI, call shape, prompt and cap, today's
setting, answered 200 with 225 (Sonnet) and 115 (Opus) thinking tokens. So this prompt makes both models think when
thinking is not off, and the token, the model ids and the route worked. Its limit: one control call per model; a pass
reads "0 thinking tokens on 2 of 2 `between_tools` calls, where today's setting thought on 1 of 1 (run 1)", no more.

**Recorded in addition** (proxy, per request; reported, not judged): `temperature` (presence and value) and the
`anthropic-beta` header's value (a list of feature names; the only header value read). For the diff against run 1's
control: run 1 recorded `output_config` (`{"effort": "medium"}` on both controls); it did not record `temperature` or
`anthropic-beta`, so those two are reported only.

**Metrics** (per call; N = 2 per model): the request's `thinking` field; each request's status; each 200 response's
content-block types and `usage.output_tokens_details.thinking_tokens`; the settle-path count
(`ResultMessage.usage.output_tokens_details.thinking_tokens`, as `reader.agent.pricing.map_usage`);
`model_usage[*].thinkingTokens` (reported); output tokens; requests per call; stop reason; wall time; the answer
(≤ 200 characters, reported); cost (SDK-reported and the proxy's recomputed sum); errors as in probe 1.

### Decision rule (probe 2, pre-registered)

A call **passes** iff it ended without error, the proxy forwarded **exactly one** request for it, that request
carried `thinking` equal to `{"type": "between_tools"}` (nothing more in the field) and was answered by a settled,
parsed 200 with no `thinking` / `redacted_thinking` block, the response reported
`output_tokens_details.thinking_tokens` = 0, and the settle path reported 0.

A **measured fail code** on a call is any of:

1. `between_tools_rejected`: the API answered 400 with `error.type` `invalid_request_error` to a request that carried
   `between_tools`, and the recorded `error.message` names the field (case-insensitive `thinking` or `between_tools`,
   as run 1's message did). Its `error.message` is reported. There is no control differential in this probe: run 1's
   controls showed the token, model ids and route answered 200; the message criterion keeps an account error with the
   same status and type (for example "Your credit balance is too low …") from becoming a measured fail, and such a 400,
   like any other 4xx, is void (below). After this code the fallback arm is **not** run here.
2. `thinking_nonzero`: the settle-path count > 0, or any 200 response with a `thinking` / `redacted_thinking` block or
   `output_tokens_details.thinking_tokens` > 0.
3. `request_not_between_tools`: a forwarded request whose `thinking` is not exactly `{"type": "between_tools"}` (the
   extra body did not reach the request builder, or was merged with other keys; the CLI's own `adaptive`, no field,
   or `disabled`).
4. `thinking_unreported`: the call succeeded and has no void code, but the settle path or a response reported no
   thinking count (the server could not show thinking 0; run 1's 200 responses all reported it). Unlike probe 1, a
   response without the count fails here. RESULT.md reports this code as "thinking count unreported", never as
   "thought".
5. `multiple_requests`: the call succeeded, but more than one request was forwarded, each a settled 200 (the CLI's
   output recovery re-requested); a pass needs exactly one.
6. `other_error:<class>`: the API answered a `between_tools` request 200 and the call still failed (the CLI or SDK
   rejected what came back, or the output cap was exhausted through all four requests).

Precedence: a run-level void outranks everything, then a measured fail code, then a call-level void. Codes 4 and 5
apply only to a call with no void code and none of codes 1, 2, 3 and 6; they may occur together.

**Outcome per model:** **fail** if either call has a measured fail code; else **void** if a void condition holds;
else **pass** (both calls passed).

**Void conditions** (probe 1's, without the control's): `sdk_or_cli_version` and `stream_incomplete` (whole run);
`calls_missing` (`:cap` when the cap refused a call); `transient` (`api_retry`, the 120 s timeout, an upstream 429 /
5xx / 529, or a forwarded request the proxy could not settle); `harness_error:<class>` (the call failed and no
`between_tools` request was answered: the CLI did not start, a connect failure, nothing reached the proxy);
`upstream_4xx:<status>` (any 4xx other than 429 and other than code 1's 400: an expired token 401, a refused
credential 403, an unknown model id 404, a 400 of another error type, a 400 `invalid_request_error` whose message
names neither `thinking` nor `between_tools`, such as a credit-balance error); `response_unverified` (a
successful call with a request that was not a settled, parsed 200); `proxy_refused:<code>` (tools, another model —
the extra body applies to every request of the CLI process, so a side request would show here — `max_tokens` >
1,024, a fifth request); `model_mismatch`, `model_unverified`, `no_request_seen`.

**What a result means.** A pass is the evidence for an SRV-AGENT amendment (its own task, deep-reviewer) that sends
`between_tools` on tool-less calls for that model (through `CLAUDE_CODE_EXTRA_BODY`, or agent-proxy rewriting the
field), cited as "2 of 2 calls, thinking-probe probe 2, with run 1's control"; it does not add the model to
`bounds.thinking_override_models`, which means the capability override that run 1 failed. A fail keeps the model at
"thinking not guaranteed off" (SRV-OBS / SRV-TUTOR texts); with `between_tools_rejected` the report quotes the API's
message and the coordinator decides whether the fallback arm runs as a third run. A void is fixed in a commit,
logged, and re-run only for the void model (both its calls), inside what is left of the cap; the coordinator decides.
A call that fails with nothing seen by the proxy is charged its full reserve (probe 1's rule), so a run where all four
calls do so counts $0.546240 and leaves $0.442060, less than a full re-run's estimate: such a run ends this line
under the $1 cap for a two-model re-run (prepare would refuse it; a one-model re-run, Sonnet $0.182080 or Opus
$0.364160, would still fit).

**Expected outcome** (stated before the run): both models pass, with medium-high confidence: the API's own message
names `between_tools` as the off value and says the model does not think before responding, and the dry run shows
the CLI sends exactly that field with nothing else changed. The alternatives: `between_tools_rejected` (for example
the value needs a header or a request shape the CLI does not send), or `thinking_nonzero` (thinking blocks despite no
tools).

**Cost.** Each call's reserve as in probe 1 (Cost): Sonnet $0.091040, Opus $0.182080 (4 requests at the 1,024 cap,
input at the 1-hour cache-write rate, base 1,294 tokens; the dry run's bodies, 2,377–2,383 bytes, are inside probe
1's 2,291–2,398). Probe 2's upper estimate is 2 × 0.091040 + 2 × 0.182080 = **$0.546240**, below the **$0.988300**
left of the $1.00 lifetime cap after run 1 counted $0.011700 (host ledger end row; self-test asserts the estimate
and that it fits under 1.00 − 0.0117 as a literal; prepare reads the real ledger, which at this revision gives
$0.0117 spent and no model measured in probe 2).
Enforcement is probe 1's, unchanged: prepare sums every earlier run of every probe (host ledger and local results)
and refuses an estimate above what is left; the live budget left must be ≥ $1.00 ($43.95 at this revision); a call
starts only while what is left covers its reserve; each call is charged as in probe 1.

**Permission.** `budget.thinking_probe_by_agent` lets the agent run `bash spikes/thinking-probe/run.sh` "(<= 3 calls
each on claude-sonnet-5-5 and claude-opus-5-5)", lifetime cap $1. Run 1 made 3 calls a model; probe 2 adds 2 (5 in
all). On its face the recorded permission (progress.yaml `budget.thinking_probe_by_agent`,
docs/decisions/2026-12-06-owner-confirm-6.md: "at most 3 calls each") does not cover probe 2, and the runner reads
the Keychain token (spike skill §3, §4.3: a recorded owner permission for the kind of run, separate from the money).
So **the paid run waits for a recorded owner decision** that extends the line to probe 2 (2 calls per model, inside
the same $1 lifetime cap), or the owner runs it. No agent reading of the line, and no review verdict, stands in for
that decision. The money fits the lifetime cap either way.

**No re-roll (per probe).** A measured pass or fail in probe 2 is final for this configuration. Host-ledger rows,
`budget.json`, `run.json` and `verdict.json` now carry `probe`; a record without it is probe 1's. run.sh refuses a
model measured in an earlier probe 2 run; probe 1's measured models do not block probe 2 (a new configuration), and
its spend counts against the lifetime cap. Run 1's results stay as committed.

**Dry run (probe 2).** `bash spikes/thinking-probe/run.sh --dry-run`, as probe 1's dry run, with the stub changed to
what run 1 saw: `disabled` answers 400 `invalid_request_error` on every model; `between_tools` answers text only with
`thinking_tokens` 0; anything else answers a thinking block, then text, with `thinking_tokens` 60. Harness checks:
both models pass with no fail or void code, all four calls ran, each sent exactly one request carrying exactly
`{"type": "between_tools"}`, nothing voids the run, the spend settles. The 400, 401/403/404, wrong-field,
unreported-count, re-request, transient, harness-error, cap and proxy-refusal paths are covered by `self-test` on
synthetic rows.

Dry run at this revision (agent, 2026-12-05 21:38Z, $0): harness checks ok. Observed, CLI 2.1.330 against the stub
(no model involved): with the extra body every request (one per call, four calls) carried `thinking:
{"type": "between_tools"}` exactly, so the CLI's own `{"type": "adaptive", "display": "updates"}` was replaced, not
merged; no `temperature`; `output_config` `{"effort": "medium"}` (as run 1's controls); `max_tokens` 1,024; bodies
2,383 bytes (Sonnet) and 2,377 (Opus); `anthropic-beta`: `claude-code-20250219, oauth-2025-04-20,
interleaved-thinking-2025-05-14, context-management-2025-06-27, per-turn-control-2026-07-01,
mid-conversation-tool-changes-2026-07-01, thinking-token-count-2026-05-13, effort-2025-11-24,
extended-cache-ttl-2025-04-11`. Re-run after probe 2 revision 1: harness checks ok, the same observations.

**Privacy.** As probe 1, plus the `anthropic-beta` value (feature names, no credential; at most 300 characters,
with its full length recorded as `anthropic_beta_chars`, so a truncation shows). stdout now also prints the recorded
request fields (`thinking`, `output_config`, `max_tokens`, `temperature`, `anthropic-beta`); no other header value,
token or environment value.

**Probe 2 revisions before its run.**

1. 2026-12-06, after deep-reviewer round 1 (changes, on ef56da60). Blocking: (a) a 400 `invalid_request_error` on a
   `between_tools` request was a measured fail whatever its cause, so an account error with the same status and type
   (an exhausted credit balance) would have been final; now code 1 needs the message to name `thinking` or
   `between_tools`, any other such 400 is void `upstream_4xx:400` (self-test rows for a credit-balance and an empty
   message). (b) The permission sentence left a question only the owner can answer to the coordinator; now the paid run
   waits for a recorded owner decision (Permission). Non-blocking, applied: codes 4 and 5 may co-occur (text aligned
   with the code); `thinking_unreported` is reported as "count unreported", not "thought"; the all-harness-error cost
   note; the self-test wording in Cost; `anthropic_beta_chars`; the stdout privacy text in probe.py and here.
2. 2026-12-06, after deep-reviewer round 2 (approve, on 6fdb946d), its non-blocking items: code 1 matches against the
   recorded `error_message`, which keeps at most 300 characters of the API's text; a field name beyond character 300
   would be missed, so the cut can only turn a rejection into void `upstream_4xx:400`, never a void into a fail (it
   errs safe; run 1's message named the field within its first 60 characters). A run.sh comment rewrapped; the Review
   section records both rounds. No rule or code change.

**Files.** `probe.py` (the arm, the stub, the proxy's two extra fields, the probe 2 verdict and dry-run check, the
per-probe no-re-roll), `run.sh` (comments and the ledger row's text); `Dockerfile` unchanged.

## Probe 3: `between_tools` without the CLI's `clear_thinking` edit

Pre-registered 2026-12-06, after probe 2's run (20261206T145451Z) and before probe 3's run.

**Question.** Probe 2 put exactly `thinking: {"type": "between_tools"}` on the wire, and the API refused every request
with 400 `invalid_request_error`, with a different message per model (results/20261206T145451Z/calls.jsonl):
claude-sonnet-5-5 "`clear_thinking_20251015` strategy requires `thinking` to be enabled or adaptive" (the CLI also
sends a `context_management` edit, so Sonnet never judged `between_tools` itself); claude-opus-5-5 "\"thinking.type
.between_tools\" is not supported for this model." (the value itself refused; run 1's Opus message also pointed to
`adaptive` plus `output_config.effort`, not to `between_tools`, which only Sonnet's message named). Does a tool-less
call on **claude-sonnet-5-5** whose request carries exactly `thinking: {"type": "between_tools"}` and **no**
`clear_thinking_*` edit succeed with 0 thinking tokens? Opus is not run: nothing in this arm touches its refusal, so
its probe 2 fail stands (no re-roll; revision 1 below).

**How the CLI builds `context_management`** (read statically, $0). File: the SDK 0.2.187 wheel's
`claude_agent_sdk/_bundled/claude` (CLI 2.1.330, 363,855,808 bytes, sha256 `f7c5093b9dd6560d08af28bc27b123fb55091dea
e3180ac39df199522da86815`). The binary holds the CLI's JavaScript source as text; offsets are absolute byte offsets
(`grep -a -b -o -F '<text>'`, each string found once in the source copy):

| Offset | Text | Meaning |
| --- | --- | --- |
| 301,296,741 | `function Hjn(e){let{hasThinking:o=!1,toolClearing:r}=e??{},g=[];if(o)g.push({type:"clear_thinking_20251015",keep:"all"});if(r)g.push(r);return g.length>0?{edits:g}:void 0}` | the only builder of the edit list: `clear_thinking_20251015` (string at 301,296,824) is added iff `hasThinking`; a tool-result-clearing edit iff one is passed; no edits, no field |
| 302,420,515 | `G3=s.CLAUDE_CODE_DISABLE_THINKING,Oz=Eo.type!=="disabled"&&!G3` | `hasThinking` is false when the env variable is true |
| 302,421,210 (the assignment) | `…else if(Eo.type==="disabled"&&ve()==="firstParty"&&!G3&&En.thinking.supported&&!Qse())y_={type:"disabled"}` | the CLI's own `thinking` (`y_`): `adaptive` / `enabled` only under `Oz`, `disabled` only under `!G3`; with the variable true, `y_` stays undefined (no field) |
| 302,423,236 | `Uz=Hjn({hasThinking:Oz,toolClearing:Vb?.edit})` | the call site; `Vb` (302,409,355, `Vb=Dar(e,…)`) is the tool-result-clearing plan, which a one-turn tool-less call has no tool results for |
| 302,429,309 / 302,429,354 / 302,429,529 | `thinking:y_,` … `...Uz&&Ng&&Ua.includes(The)&&{context_management:Uz}` … `...x7(),...Op,` | body order: the CLI's `thinking`, then its `context_management`, then `Op` spread after both |
| 302,418,791 / 302,347,735 | `Op=_Nt(Qg)`; `function _Nt(e){let o=process.env.CLAUDE_CODE_EXTRA_BODY,…` | `Op` is the parsed `CLAUDE_CODE_EXTRA_BODY` object, so any key in it (`thinking`, `context_management`) replaces the CLI's |
| 288,629,258 / 288,684,899 / 288,480,187 / 288,480,006 / 288,252,026 | `CLAUDE_CODE_DISABLE_THINKING:()=>Je`; `Je=L.bool()`; `bool:()=>a`; `a=r((n)=>Ne(n))`; `function Ne(e){if(!e)return!1;…return["1","true","yes","on"].includes(n)}` | the env registry declares the variable a bool, and `1` is true (it is also truthy if `s` hands over the raw string; how `s` resolves was not traced) |

So: (1) the CLI sends `clear_thinking_20251015` exactly when it considers thinking on; there is no separate setting or
`DISABLE_*` variable for the edit, and the `context-management-2025-06-27` beta name stays in `anthropic-beta`
either way. (2) `CLAUDE_CODE_DISABLE_THINKING=1` turns that gate off, and with it the CLI's own `thinking` field; the
extra body then supplies `thinking`. (3) The extra body can also replace `context_management` (spread order above),
e.g. `{"edits": []}`. Other effects of the variable: `Oz` also gates `temperature` (302,425,261:
`Pv=!Oz&&En.acceptsTemperature?ae.temperatureOverride??1:void 0`), so with the variable set the CLI sends
`temperature: 1` to a model that accepts it; for Sonnet 5.5 the dry run recorded `temperature_present [False]` on
every request (so the CLI treats it as not accepting one), and an amendment must carry this. `function uxr` (292,093,813) feeds `thinkingIsOn` to the
tool-result-clearing plan (`Dar`) and to the message normalisers; a one-turn tool-less call has no tool results and
no earlier thinking blocks (the dry run shows no `context_management` at all). `function B5` (about 324,048,785)
also returns true when the variable is set; its use was not traced (round 3 review), and the dry run's request shows
no effect of it on the wire. Probe 2's recorded rows lack the field (its
proxy did not record it), but its request bodies (2,383 / 2,377 bytes) are 81 bytes longer than this probe's dry run
(2,302 / 2,296), exactly the length of `,"context_management":{"edits":[{"type":"clear_thinking_20251015","keep":"all"}]}`.

**Arm** (Sonnet, D1 and D2; the smallest change): probe 2's arm exactly (probe 1's call shape, prompt, system
prompt, 1,024 cap, proxy, container, `MAX_THINKING_TOKENS=0`, `CLAUDE_CODE_EXTRA_BODY={"thinking":{"type":
"between_tools"}}`, no capability override) plus `CLAUDE_CODE_DISABLE_THINKING=1`. Not run: the alternative arm that
keeps the CLI's thinking on and adds `"context_management": {"edits": []}` to the extra body (whether the API accepts
an empty list is unknown, and it would drop a tool-clearing edit too); it would be a fourth probe.

**Order** (fixed): `claude-sonnet-5-5` D1, D2. A call ends at its first `api_retry` or after 120 s. **No new
control**: run 1's Sonnet control stands (probe 2, "No new control"); a pass reads "0 thinking tokens on 2 of 2 calls,
where today's setting thought on 1 of 1 (run 1)".

**Recorded in addition** (proxy, per request): `context_management` (presence, the value when ≤ 300 characters of
JSON, else its keys, and the list of edit `type`s from the full value). Reported, and judged only by code 3b.

### Decision rule (probe 3, pre-registered)

Probe 2's rule, applied to the D calls, with one pass condition and two codes added. A call **passes** iff it ended
without error, the proxy forwarded **exactly one** request for it, that request carried `thinking` equal to
`{"type": "between_tools"}` and **no** `context_management` edit whose type starts with `clear_thinking` (another edit
is reported, not judged), and it was answered by a settled, parsed 200 with no `thinking` / `redacted_thinking`
block, the response reported `output_tokens_details.thinking_tokens` = 0, and the settle path reported 0.

A **measured fail code** on a call is any of:

1a. `context_management_rejected`: a 400 `invalid_request_error` to a `between_tools` request whose recorded
   `error.message` names `context_management`, `context-management` (the beta name) or `clear_thinking`
   (case-insensitive; checked first, so probe 2's Sonnet message, which names both `clear_thinking` and `thinking`, is
   this code). Reported with its message.
1b. `between_tools_rejected`: such a 400 whose message names `thinking` or `between_tools` and not 1a's words
   (typically the value itself refused; the regex also matches, say, a refused `interleaved-thinking-…` beta, so
   RESULT.md takes the cause from the quoted message, not from the code name). Reported with its message.
2. `thinking_nonzero`, 3. `request_not_between_tools`, 4. `thinking_unreported`, 5. `multiple_requests`,
6. `other_error:<class>`: as in probe 2. (Code 4 assumes the API reports the count with thinking off; the tutor-call
   spike reported 0 thinking tokens on Sonnet 5.5 in 10 of 10 calls, docs/progress.yaml `S0.spike.tutor-call`.)
3b. `clear_thinking_sent`: a forwarded request carried a `clear_thinking_*` edit (the variable did not keep the CLI
   from adding it; may co-occur with 1a). Like code 3 it judges the request, not the answer, so it is a measured fail
   even when the answer was a void status (a 401, say): the configuration did not produce the request under test.

Precedence as probe 2: a run-level void, then a measured fail code, then a call-level void; codes 4 and 5 only on a
call with no void code and none of 1a, 1b, 2, 3, 3b, 6. Any other 4xx (401, 403, 404, a 400 of another type, a 400
`invalid_request_error` whose message names none of the words above, such as a credit-balance error) is void
`upstream_4xx:<status>`. **Outcome per model** and **void conditions**: probe 2's, unchanged.

**What a result means.** A pass is the evidence for an SRV-AGENT amendment (its own task, deep-reviewer) that, on
tool-less calls for claude-sonnet-5-5, sets `CLAUDE_CODE_DISABLE_THINKING=1` and sends `between_tools` through
`CLAUDE_CODE_EXTRA_BODY` (or agent-proxy rewrites `thinking` and drops the edit), cited as "0 thinking tokens on 2 of
2 calls, thinking-probe probe 3, where today's setting thought on 1 of 1 (run 1)"; it states the variable's other
effects (the `temperature` gate above). A fail keeps Sonnet at "thinking not guaranteed off" (SRV-OBS /
SRV-TUTOR texts); 1a or 1b quotes the API's message, and the coordinator decides whether another arm is worth a probe.
A void is fixed in a commit, logged, and re-run inside what is left of the cap; the coordinator decides. Opus stays at
"thinking not guaranteed off" on probe 2's measured `between_tools` refusal; the values its messages name
(`adaptive` with `output_config.effort`) are thinking left on, not off.

**Expected outcome** (stated before the run): Sonnet passes, medium confidence: its run-1 message names
`between_tools` as the off value ("The model does not think before responding"), its probe 2 refusal names only the
edit, and the dry run shows the request without it. The alternatives: `between_tools_rejected` (the value needs
something else the CLI does not send), `context_management_rejected` (for example the `context-management-2025-06-27`
beta without an edit list refused), or `thinking_nonzero`.

**Cost.** Probe 2's Sonnet reserve unchanged: $0.091040 a call; probe 3's upper estimate 2 × 0.091040 =
**$0.182080**, below the **$0.988300** left of the $1.00 lifetime cap (run 1 counted $0.011700, probe 2's run $0;
host ledger and committed results; self-test asserts that the committed results count $0.0117 and block no model of
probe 3). Enforcement as probes 1 and 2: prepare sums every earlier run of every probe and refuses an estimate above
what is left, the live budget left must be ≥ $1.00 ($43.95 at this revision), a call starts only while what is left
covers its reserve, each call is charged as in probe 1. If both calls failed with nothing seen by the proxy, the run
would count $0.182080 and leave $0.806220.

**Permission.** The owner's line (`budget.thinking_probe_by_agent`) allows "up to 5 calls per model in total …: probe
1's 3 and probe 2's 2" (owner confirm round 7): all 5 Sonnet calls are used. Probe 3's paid run therefore **waits for
a recorded owner decision** for 2 more Sonnet calls inside the same $1 lifetime cap (docs/progress.yaml
`V.spike.thinking-probe` `probe3.ask`). `prepare` enforces it: a paid run is refused unless that budget line grants
probe 3 calls in the grant form `probe 3's <n>`, on that same physical line with an ASCII apostrophe (the coordinator
records the owner's decision there, as round 7 added "probe 2's 2"; a grant wrapped onto a continuation line is not
read, which errs safe); today's line does not, and this holds whoever runs `run.sh`, the owner included. Self-test checks the
match on synthetic lines only (the live file changes with the owner's decision, and run.sh runs self-test first). No
agent reading of the line and no review verdict stands in for that decision.

**No re-roll (per probe).** A measured pass or fail in probe 3 is final for this configuration. Records carry
`probe: 3`; run.sh refuses a model measured in an earlier probe 3 run; the measured models of probes 1 and 2 do not
block probe 3, and their spend counts against the lifetime cap. Their results stay as committed. Opus is left out
because its probe 2 fail would be re-rolled otherwise.

**Dry run (probe 3).** `bash spikes/thinking-probe/run.sh --dry-run`, the stub extended to what run 2 saw: `disabled`
answers 400; `between_tools` on Opus answers run 2's Opus 400 (not exercised: Opus is not called); a request whose
`thinking` is neither `enabled` nor `adaptive` and that carries a `clear_thinking_*` edit answers run 2's Sonnet 400;
`between_tools` without it answers text only with `thinking_tokens` 0; anything else answers a thinking block, then
text, with `thinking_tokens` 60. Harness checks: Sonnet passes with no fail or void code, both calls ran, each sent
exactly one request carrying exactly `{"type": "between_tools"}` and no `clear_thinking_*` edit (read from the
recorded edit types, and the stub would have refused it), nothing voids the run, the spend settles. It shows what the
CLI puts on the wire, not what the API answers. The new codes, the stub's run-2 refusals, the permission guard and the
committed results' accounting are covered by `self-test`.

Dry run at the first revision (agent, 2026-12-06 15:04Z, run 20261206T150434Z in a temporary directory, $0; both
models then): harness checks ok. Observed, CLI 2.1.330 against the stub (no model involved): every request (one per
call, four calls) carried `thinking: {"type": "between_tools"}` exactly and **no `context_management` key**; no
`temperature`; `output_config` `{"effort": "medium"}`; `max_tokens` 1,024; bodies 2,302 bytes (Sonnet) and 2,296
(Opus); `anthropic-beta` the same nine names as probe 2 (`context-management-2025-06-27` still among them). The
reviewer reproduced it (run 20261206T150757Z). Re-run after revision 1 (agent, 2026-12-06 ~15:11Z, Sonnet only,
$0): harness checks ok, 2 calls, one request each, the same observations (2,302-byte bodies, no `context_management`).

**Privacy.** As probe 2, plus the request's `context_management` value (edit types and settings, no content).

**Files.** `probe.py` (Sonnet only, the arm, `CLAUDE_CODE_DISABLE_THINKING`, the proxy's `context_management`
fields, the stub's run-2 refusals, codes 1a and 3b, the dry-run check, per-probe no-re-roll at probe 3, the
permission guard in `prepare`), `run.sh` (comments and the ledger row's text); `Dockerfile` unchanged.

**Probe 3 revisions before its run.**

1. 2026-12-06, after deep-reviewer round 1 (changes, on 4a2f8634). Blocking: the premise that probe 2's refusal was
   the clear_thinking edit on both models was false for Opus, whose 400 was "\"thinking.type.between_tools\" is not
   supported for this model." (the value refused; probe 2's committed calls.jsonl). Running Opus again would re-roll
   that measured fail and spend 2 calls on a predictable answer. Now: Sonnet only (Question, Arm, Order, Expected
   outcome, Cost $0.182080, Permission and ask: 2 Sonnet calls); the stub answers Opus `between_tools` with run 2's
   400; RESULT.md, the run log and progress.yaml `probe2.result` corrected to the per-model messages. Non-blocking,
   applied: code 1a also matches `context-management` (the beta name); `prepare` refuses a paid run unless
   `budget.thinking_probe_by_agent` names `probe 3`; code 3b's interaction with a void status stated. Dry run re-run:
   ok.
2. 2026-12-06, after deep-reviewer round 2 (changes, on cf470179). Blocking: self-test asserted that the live
   progress.yaml grants no probe 3, so after the owner's decision the pre-registered runner would fail its own
   self-test; now self-test checks synthetic lines only and `prepare` alone reads the live file. Non-blocking, applied:
   the guard matches only the grant form `probe 3's <n>` (negative self-test rows added); Permission and the ask say
   the line must grant probe 3 whoever runs it. Self-test and dry run re-run: ok.
3. 2026-12-06, after deep-reviewer round 3 (changes, on edc05324). Blocking: self-test still asserted on the live
   `results/` (probes 1-2 count $0.0117 and block nothing), so after any probe 3 run that counted money or measured
   Sonnet, self-test, the runner and a void's re-run would fail; now it copies only runs 20261205T212903Z and
   20261206T145451Z into a temporary directory and asserts on that copy (the live directory is `prepare`'s).
   Non-blocking, applied: the guard's same-line, ASCII-apostrophe form stated (wrapped-line negative in self-test) and
   the refusal message, run.sh and progress.yaml wording aligned; the bundle notes the `temperature` gate (302,425,261)
   and the untraced `B5`; code 1b's label vs its message; code 4 backed by the tutor-call spike; the pass citation
   keeps "1 of 1 (run 1)". Self-test and dry run re-run: ok.

## Run log

- 2026-12-05 21:29Z, agent, `bash spikes/thinking-probe/run.sh` (paid, run `20261205T212903Z`, V/wave4 after the
  merge): measured. Both models fail `override_rejected` (4 override calls, each 400 twice on `disabled`; both
  controls 200 with thinking). $0.0117. The API names `{"type": "between_tools"}` as the off value. RESULT.md.
- 2026-12-06 14:54Z, agent, `bash spikes/thinking-probe/run.sh` (paid, probe 2, run `20261206T145451Z`, owner confirm
  round 7): measured. Both models fail `between_tools_rejected`: every request carried `thinking: between_tools`
  (CLAUDE_CODE_EXTRA_BODY works on the wire) and got 400: Sonnet "`clear_thinking_20251015` strategy requires
  `thinking` to be enabled or adaptive", Opus "\"thinking.type.between_tools\" is not supported for this model."
  (corrected 2026-12-06, probe 3 revision 1: this line first gave Sonnet's message for both). $0. RESULT.md, "Probe 2".
- 2026-12-06 15:22Z, agent, `bash spikes/thinking-probe/run.sh` (paid, probe 3, run `20261206T152221Z`, owner confirm
  round 8): measured. claude-sonnet-5-5 **pass**: D1 and D2 each one request with `thinking: between_tools` and no
  `context_management`, 200, text block only, 0 thinking tokens per response and on the settle path. $0.009116.
  RESULT.md, "Probe 3".

## Review

- Probe 1: deep-reviewer rounds 1 (changes), 2 and 3 (approve); recorded in docs/progress.yaml
  (`V.spike.thinking-probe` `review`) and in "Revisions before the run".
- Probe 2, round 1 on ef56da60: VERDICT changes. Blocking: an account-error 400 could become a final
  `between_tools_rejected` (fixed: the message must name `thinking` or `between_tools`); the permission question was
  left to the coordinator (fixed: the paid run waits for a recorded owner decision). Applied as probe 2 revision 1.
- Probe 2, round 2 on 6fdb946d: VERDICT approve, no blocking. Non-blocking: keep the owner ask (kept); the
  300-character `error_message` cut errs safe (noted in probe 2 revision 2); a run.sh comment width and this section
  (fixed in revision 2).
- Probe 3, round 1 on 4a2f8634: VERDICT changes. Blocking: Opus's probe 2 refusal was the value itself, so probe 3 on
  Opus would re-roll a measured fail (fixed: Sonnet only; records corrected). Bundle offsets and the dry run verified
  by the reviewer. Applied as probe 3 revision 1.
- Probe 3, round 2 on cf470179: VERDICT changes. Blocking: self-test asserted on the live progress.yaml, so the runner
  would fail once the owner grants probe 3 (fixed: synthetic rows only). Applied as probe 3 revision 2.
- Probe 3, round 3 on edc05324: VERDICT changes. Blocking: self-test asserted on the live `results/`, which probe 3's
  own run changes (fixed: a copy of runs 1 and 2 only). Applied as probe 3 revision 3.
- Probe 3, round 4 on 837f8972: VERDICT approve, no blocking. Non-blocking, applied without a further round: the
  `temperature` sentence cites the dry run's `temperature_present [False]`; the refusal message and run.sh say "that
  same physical line" as the README does. The negated-grant limit of the guard stays as documented.
