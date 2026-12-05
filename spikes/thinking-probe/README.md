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

## Run log

- 2026-12-05 21:29Z, agent, `bash spikes/thinking-probe/run.sh` (paid, run `20261205T212903Z`, V/wave4 after the
  merge): measured. Both models fail `override_rejected` (4 override calls, each 400 twice on `disabled`; both
  controls 200 with thinking). $0.0117. The API names `{"type": "between_tools"}` as the off value. RESULT.md.

## Review

(pending)
