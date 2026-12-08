# Research: model IDs in config and OpenTelemetry tracing of LLM calls (2026-12-08)

Question from the owner: move model IDs into config or aliases, look at OpenTelemetry tracing of LLM calls ("Magpie" was named as one option), and propose the abstractions. Read-only research on branch `V/wave5`; nothing is changed or committed.

Summary of findings:

1. The repository is further along than the request assumes. Tracing with `gen_ai.*` spans, a cost attribute and a pricing table keyed by full model ID already exist (SRV-OBS, SRV-AGENT FR-AGENT-14, ADR-0018, ADR-0032). The gaps are: model aliases and capabilities are hardcoded in several modules, not in one catalog; `gen_ai.response.model` is never recorded; and the cost attribute is custom (`reader.cost_usd`) because the GenAI conventions define no cost attribute.
2. "Magpie" does not exist in this repository, and a web search found no LLM-observability or OTel product of that name. Section 4 lists the real options.
3. The GenAI conventions are still in Development status as of late 2026. Anthropic's own OTel spans (beta) also follow that status. Attribute names must stay behind one mapping module, as ADR-0018 already says.
4. Recommendation: keep the accepted stack (Agent SDK/CLI spans, reader-ai parent spans, Rotel, MLflow, Jaeger). Add a model catalog, one `llm` call wrapper that is the existing `agent_call` generalised, and two attributes. Do not adopt a new tracing backend or an OpenLLMetry instrumentor now.

## 1. Current state

### 1.1 Hardcoded model IDs and aliases (all under `server/src/reader`)

| Where | What | Why it matters |
| --- | --- | --- |
| `agent/pricing.py:22-26` | `ALIASES = {"opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5", "haiku": "claude-haiku-5-5"}` | The alias map lives in code, while the prices live in `agent/pricing.yaml`. Two files must agree. |
| `agent/pricing.yaml:18-20` | Prices keyed by full ID; Haiku has an `above_100k` tier | Good: pricing is data keyed by full ID. |
| `agent/provider.py:62` | `THINKING_OVERRIDE_MODELS = {"claude-haiku-5-5"}` | A per-model capability hardcoded as a set of IDs (FR-AGENT-13 a1). |
| `agent/provider.py:65` | `BETWEEN_TOOLS_MODELS = {"claude-sonnet-5-5"}` | Same problem (FR-AGENT-13 a2). |
| `agent/provider.py:400-414` | Task model is resolved with `task_model()` then `resolve_model()`, then `agent_call(...)` is opened | The one choke point for every Agent SDK call. Good place for the wrapper. |
| `agent/judges.py:55-60` | `Slot(..., "haiku")`, `Slot(..., "opus")`: the v1 binding of each judge slot, as aliases | Judge bindings are data, but they sit in code. `deploy/reader.example.yaml` repeats them (judge.* lines). |
| `agent/judges.py:63-71` | `TASK_LINES` maps task to budget line | Fine: budget lines are not models. |
| `config/effective.py:100` | `TASK_MODEL_DEFAULTS = {"intake": "sonnet"}` | A default model in code (FR-CONFIG-31). |
| `tutor/routes.py:34` | `PRECHECK_MODEL = "claude-sonnet-5-5"` | A full ID in code, used for the daily pre-check worst case (line 131). |
| `obs/align.py:49` | `DEFAULT_MODEL = "opus"` | A judge default in code, used by `_default_judge` (line 246). |
| `config/validate.py:291` | `tasks.*.model` is an open text field | Accepts any string; `resolve_model` then refuses unknown names (`unknown_model`). Good. |
| `deploy/reader.example.yaml:15-36` | `tasks:` block sets `opus`, `sonnet`, `haiku` per task | Users already configure aliases here. |
| `obs/attributes.py:54` | `gen_ai.request.model` with `enum_from: models` | The allow-list is derived from the same table, so it stays in step. |

Full-ID strings outside `pricing.yaml`: only `provider.py:62,65`, `tutor/routes.py:34` and tests. Aliases are spread over `pricing.py`, `judges.py`, `effective.py`, `align.py` and `reader.example.yaml`.

Spec anchors already in place: SRV-AGENT FR-AGENT-6 (provider port, alias resolution, `unknown_model`), FR-AGENT-8 (pricing as data, cross-check), FR-AGENT-13 (thinking-off per model), FR-AGENT-17 (`above_100k` tier, search fee), FR-AGENT-18 (judge slots), SRV-CONFIG FR-CONFIG-28 and FR-CONFIG-31 (task model defaults, judge budget). `spec/modules/SRV-CONFIG.yaml:68` says `tasks.*.model` is an "open set" non-empty string.

### 1.2 How calls are made

- All model calls go through the Claude Agent SDK, which runs the Claude Code CLI as a child process (`agent/provider.py`, `ClaudeAgentOptions` at about lines 280-300, `model=request.model`). Provider calls from the owner's account go through a forwarding proxy that allows only `POST /v1/messages` (SRV-AGENT, REF-AGENT-4; ADR-0025). So there is no second, direct SDK call path to instrument.
- The judge, tutor, compile and freshness paths all resolve a model with `resolve_model` and call `Provider.run` (`pipeline/steps.py:465`, `pipeline/runs.py:247`, `tutor/jobs.py:213`, `search/policy.py:216`, `freshness/check.py:47`, `obs/eval.py:157`, `lane.py:175`, `search/judge_wait.py:194`).
- `ingest/prefixes.py:183` also resolves a task model.
- The embedding service (`search/embed_service.py`, bge-m3) is a local model, not a Claude model; it is out of scope for the Claude catalog but its ID (`search/params.py:21`) should go into the same catalog as `kind: local`.

### 1.3 Existing tracing

- `obs/agent.py:103-127`: `agent_call()` opens the `agent.call` span (CLIENT kind) with `reader.task`, `reader.stage`, `gen_ai.request.model` (the resolved full ID, passed from `provider.py:414`), `gen_ai.operation.name = invoke_agent`, `gen_ai.provider.name = anthropic`, plus lesson, course and step ids.
- `obs/agent.py:44-70` (`AgentSpan.settled`): sets `gen_ai.usage.input_tokens` (input + cache read + cache write, the semconv convention), `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens`, `gen_ai.usage.cache_write.input_tokens`, `reader.cost_usd` (settled amount) and `reader.cost_input_usd` (input share, computed from the same rates). `reader.stop_reason` is set too.
- `obs/agent.py` never sets `gen_ai.response.model`. A grep over `server/src` finds it nowhere. The value exists: `result.model` is read in `tutor/jobs.py:266-269` and `pipeline/steps.py:193`.
- `provider.py:507-523`: cost is computed with `cost(model, usage, summed=...)`, cross-checked against the SDK's own cost (`log_crosscheck`), and the span is settled with the same quantised value as the ledger (FR-AGENT-14).
- `obs/cli_env.py:12-24`: the CLI's own OTel is turned on per run (traces only, OTLP/HTTP to `http://rotel:4318`, the four content flags forced to 0). So CLI-generated spans (`claude_code.*` names, beta) nest under `agent.call` through the propagated `TRACEPARENT`.
- `obs/attributes.py:40-70,190-205`: the attribute allow-list (SRV-OBS, VEC-OBS-4). Only listed keys leave the process; content is never emitted.
- `deploy/compose.yaml`, ADR-0032: Rotel is the collector; MLflow is the trace store (SQLite on its own volume); ADR-0033: Jaeger waterfall view beside MLflow, both accepted. Both are fed by Rotel with `--exporters=mlflow:otlp,jaeger:otlp`.
- `deploy/otel/mlflow-catalog/anthropic.json`: the MLflow model catalog lists the Claude IDs with all prices set to 0.0. So MLflow does not price calls, and reader-ai's own `pricing.yaml` stays the source of cost.
- `docs/research/agent-tracing-2026-11.md` (findings 1-6) and ADR-0018 already compare Phoenix, Langfuse, Opik, MLflow, and Jaeger/Tempo, and set the rule that the data of record (`agent_runs`, the ledger) lives in Postgres, not in telemetry.

### 1.4 Example config

`deploy/reader.example.yaml` (only the example file was read): `tasks:` (lines 15-36) binds each task to an alias (`opus`, `sonnet`, `haiku`); `budgets:` is per monthly and per run; `observability: { enabled: true, retention_days: 30 }` at the end. No model IDs and no prices appear in it.

## 2. What the OpenTelemetry GenAI conventions say

Sources: [GenAI spans](https://opentelemetry.io/docs/specs/semconv/gen-ai/gen-ai-spans/) (page now moved; see next line), [GenAI spans in the new repo](https://raw.githubusercontent.com/open-telemetry/semantic-conventions-genai/main/docs/gen-ai/gen-ai-spans.md), [semconv GenAI repo](https://github.com/open-telemetry/semantic-conventions-genai), [OpenAI client spans](https://opentelemetry.io/docs/specs/semconv/gen-ai/openai/index.md).

- **Location and status.** The conventions moved out of the core repo into `semantic-conventions-genai`; the old page says it "is no longer maintained in this repository". The new repo's README has no release tag and its schema URL is still `TODO` at the time of fetch. The GenAI spans document is marked **Development**. Only `error.type`, `server.address` and `server.port` in its fetch-response section are Stable. (fetched 2026-12-08)
- **Model attributes.** `gen_ai.request.model` (the model the request was sent to) is in the GenAI registry, Development, Recommended for OpenAI spans. `gen_ai.response.model` (the model that produced the response, example `gpt-4-0613`) is Recommended and Development. Sources: the OpenAI client page above and the registry at <https://opentelemetry.io/docs/specs/semconv/registry/attributes/gen-ai/index.md>.
- **Span name.** `{gen_ai.operation.name}` is the SHOULD form; provider-specific conventions may differ. The OpenAI page uses `{operation} {model}`.
- **Token usage.** `gen_ai.usage.input_tokens` and `gen_ai.usage.output_tokens` exist; the cache attributes (`gen_ai.usage.cache_read.input_tokens`, `gen_ai.usage.cache_write.input_tokens`) are used by Anthropic and by reader-ai. The conventions do not say whether cached tokens are inside `input_tokens`. Anthropic's spec says yes (see 3.1), which matches SRV-OBS FR-OBS-12 b.
- **Cost.** There is no cost attribute in the conventions (the GenAI spans page has none). Cost therefore stays under a `reader.*` key (`reader.cost_usd`, `reader.cost_input_usd`), as now.
- **Stability warning.** A secondary article reports that "every gen_ai attribute" was Development in mid-2026 and that the conventions were deprecated in the core repo at v1.42.0; the primary pages do not settle the second claim, so treat it as unverified: <https://dev.to/azena-ai/opentelemetrys-genai-semantic-conventions-are-not-stable-yet-heres-what-actually-shipped-in-2026-3mke>.

## 3. Vendor and ecosystem instrumentation

### 3.1 Anthropic's own OpenTelemetry spans (beta)

Source: <https://platform.claude.com/docs/en/api/opentelemetry/spans> (fetched 2026-12-08).

- Status: "OpenTelemetry export is in beta ... Span names and attributes can change during the beta."
- The SDK and the API both emit spans. The SDK span is `CLIENT`; the API span is `SERVER`; the API span is a child of the SDK span through `traceparent`. Spans include `anthropic.messages.create`, `anthropic.model_request`, `anthropic.tool_use` and `anthropic.session.turn`.
- Attributes use the GenAI names where they exist (`gen_ai.request.model`, `gen_ai.response.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens`, `gen_ai.usage.cache_write.input_tokens`, `gen_ai.operation.name`); Anthropic-only ones use `anthropic.` (for example `anthropic.usage.cache_creation.ephemeral_5m_input_tokens`).
- `gen_ai.usage.input_tokens` "cache reads and writes included", as in reader-ai.
- The spans follow the GenAI conventions at a pinned commit (`e57c543b`, 24 Sept 2026), "still in development".
- The `supportedModels` list includes `claude-opus-5-5`, `claude-sonnet-5-5` and `claude-haiku-5-5`.
- No cost attribute.
- Relevance: when reader-ai calls the Anthropic API directly (not through the CLI), these spans are available and nest correctly. For the Agent SDK path, the CLI's spans and our `agent.call` already cover the same ground. Attribute names here should be checked against our mapping module when the spec moves from beta.

### 3.2 Official OpenTelemetry

- No official Anthropic instrumentation ships in `opentelemetry-python-contrib`. An open feature request asks for one modelled on the OpenAI instrumentation: <https://github.com/open-telemetry/opentelemetry-python-contrib/issues/3949> (found by search, not fetched).
- The GenAI semantic conventions are the only vendor-neutral layer; see section 2.

### 3.3 OpenLLMetry / Traceloop

- `opentelemetry-instrumentation-anthropic` on PyPI comes from the OpenLLMetry project, not from OTel contrib: <https://pypi.org/project/opentelemetry-instrumentation-anthropic/>.
- License Apache-2.0; actively maintained by Traceloop: <https://github.com/traceloop/openllmetry>. The GitHub page does not say the Anthropic package follows the GenAI conventions, so verify its attribute names before use.
- Fit: a drop-in instrumentor for direct SDK calls. reader-ai's main path is the Agent SDK, which already emits spans; the instrumentor would add a second, overlapping span per call.

### 3.4 OpenInference / Arize Phoenix

- OpenInference is Apache-2.0 and has Anthropic instrumentation for Python (`openinference-instrumentation-anthropic`), JavaScript and Go: <https://github.com/Arize-ai/openinference>. Its attributes use the `openinference.*` namespace, not `gen_ai.*`.
- Phoenix (the backend) is under Elastic License 2.0 and cannot be offered to third parties as a managed service (already noted in ADR-0018's research doc: <https://arize.com/docs/phoenix/self-hosting/license>). Fine for owner-only use.

### 3.5 Langfuse

- Langfuse has an integration guide for the Claude Agent SDK (<https://langfuse.com/integrations/frameworks/claude-agent-sdk>), which uses OpenInference instrumentation; its core is MIT. It needs six services (web, worker, Postgres, Redis, ClickHouse, S3/MinIO) for production; the cost is in `docs/research/agent-tracing-2026-11.md` Finding 4. (Licence and footprint from that note; not re-verified in this session.)

### 3.6 "Magpie"

No product or project named Magpie appears in the repository (`grep -rni magpie` over the whole worktree returns nothing), and a web search for "Magpie LLM observability OpenTelemetry tracing" returned only generic OpenTelemetry-for-LLM articles and no such product (search 2026-12-08). It may be an internal name, a name from another project, or a misremembered one. Ask the owner what it refers to before it enters any decision. The options in the table below are the closest real ones.

## 4. Tracing backend options

| Option | What it is | License | Fit for reader-ai | Verdict |
| --- | --- | --- | --- | --- |
| **Current: Rotel + MLflow (+ Jaeger)** | Rotel collector fans out OTLP; MLflow stores traces (ADR-0032); Jaeger waterfall (ADR-0033); both accepted | Apache-2.0 (Rotel, MLflow, Jaeger) | Already built; owner-only dashboard; traces lossy, data of record in Postgres (ADR-0018) | **Keep** |
| Anthropic native OTel spans | Spans from the SDK and the API (beta, section 3.1) | Anthropic service terms | Good as a second source for direct API calls; beta; no cost | Use as input when a direct API path appears; no switch |
| OpenLLMetry / Traceloop instrumentor | Auto-instrumentation of the Anthropic SDK | Apache-2.0 | Duplicates the CLI spans on the Agent SDK path | Not now; consider only for direct SDK calls |
| OpenInference + Phoenix | Anthropic instrumentation + Phoenix UI and evals | Apache-2.0 instrumentation; Phoenix ELv2 | Lighter than Langfuse; datasets and experiments; not an MLflow replacement for model registry | Spike only if MLflow fails the "why did this stage fail" test (ADR-0032 revisit) |
| Langfuse | Full LLM platform: traces, scores, prompts, datasets | MIT core | Heaviest: six services, 9 CPU and 21.5 GiB minimum next to reader-ai (research note, Finding 4) | Not for v1 |
| Official OTel contrib | No Anthropic package yet (section 3.2) | Apache-2.0 | Nothing to adopt | Wait |
| Magpie | Not found | — | — | Ask the owner |

Recommendation: keep the accepted stack. The model catalog and the call wrapper (section 5) make the backend a collector configuration, as ADR-0018 requires. Revisit only when a measured problem appears (MLflow memory limit, or a trace-search need MLflow cannot meet). A backend spike, if wanted, is a pre-registered `spikes/` run (spike skill), not a new ADR.

## 5. Proposed abstractions

### 5.1 Model catalog (data, one file)

One data file, `server/src/reader/agent/models.yaml`, replaces the scattered tables. It is loaded with the existing pricing loader and checked by tests:

```yaml
# models.yaml: the catalog of every model reader-ai may call (SRV-AGENT). Full IDs are the keys.
as_of: 2026-11-03
aliases: { opus: claude-opus-5-5, sonnet: claude-sonnet-5-5, haiku: claude-haiku-5-5 }
roles:                      # what the code asks for; the config may override a role per task
  tutor: sonnet
  intake: sonnet
  precheck: sonnet          # tutor/routes.py PRECHECK_MODEL
  compile.draft: opus
  compile.fact_check: sonnet
  compile.review: opus
  judge.find: haiku
  judge.eval: opus          # obs/align.py DEFAULT_MODEL
models:
  claude-haiku-5-5:
    input: 0.10          # per million tokens; rates as today
    ...
    capabilities: { thinking_off: override }     # replaces THINKING_OVERRIDE_MODELS
    tiers: { above_100k: {...} }
  claude-sonnet-5-5:
    capabilities: { thinking_off: between_tools }  # replaces BETWEEN_TOOLS_MODELS
```

- `roles` are the defaults currently in code (`TASK_MODEL_DEFAULTS`, `PRECHECK_MODEL`, `DEFAULT_MODEL`, the `Slot.v1` bindings). `reader.yaml` `tasks.<name>.model` keeps working and wins over a role.
- `models` keys are full IDs; `aliases` map the short names users type. An alias change is one line, and its effect on cost is visible in the pricing table.
- `capabilities` replace the two frozensets in `provider.py:62,65`. `thinking_env()` reads the capability instead of a set membership test.
- Pins: a full ID is recorded everywhere the span says `gen_ai.request.model`, so a change of alias target is traceable.
- Config: keep `tasks.*.model` as is (open text, validated by `resolve_model`). Add an optional `models:` section to `reader.yaml` only if the owner wants per-install price overrides; not needed for the first step.

### 5.2 One LLM call wrapper

`obs/agent.py:agent_call` already is the wrapper; the proposal is to make it the single entry for every model call and to give it the same attribute set everywhere:

```python
with llm_call(role="compile.draft", model=resolved, operation="invoke_agent") as call:
    result = await run_sdk(...)
    call.finished(usage=usage, response_model=result.model, cost=settled_usd, stop=stop_reason)
```

- Span: `CLIENT` kind, name `{gen_ai.operation.name} {gen_ai.request.model}` (semconv SHOULD form) or keep today's `agent.call` name, which SRV-OBS and the traces already use; renaming is a breaking change for MLflow views, so keep `agent.call` unless the owner asks.
- Attributes: `gen_ai.operation.name`, `gen_ai.provider.name=anthropic`, `gen_ai.request.model` (resolved full ID), **new** `gen_ai.response.model` (from `result.model`), `gen_ai.usage.*` (as now), `reader.role` (new, replaces the task name for routing views), and `reader.cost_usd` plus `reader.cost_input_usd` (as now).
- Cost: computed only by `pricing.cost()`, never by the span code. The span receives the settled amount that the ledger writes (FR-AGENT-14).
- Plug-in points: `agent/provider.py:400-414` (resolve role, open the call) and `provider.py:507-523` (settle). Every caller already goes through `Provider.run`, so no caller changes.
- Content: unchanged; the allow-list (`obs/attributes.py`) stays the only gate.
- Mapping module: the `gen_ai.*` key names live in `obs/attributes.py` (ADR-0018 rule: one place). Keep them there.

### 5.3 Where it plugs in (summary)

| Concern | Today | Proposed |
| --- | --- | --- |
| Alias to full ID | `pricing.py:22-26` and `judges.py` `Slot.v1` | `models.yaml` `aliases` |
| Role defaults | `effective.py:100`, `routes.py:34`, `align.py:49`, `judges.py:55-60` | `models.yaml` `roles` |
| Capability per model | `provider.py:62,65` | `capabilities` field |
| Prices | `pricing.yaml` | same file, merged into `models.yaml` (one table; the "must equal" test goes away) |
| Span creation | `obs/agent.py:agent_call` | same function, generalised with `role` and `response_model` |
| Collector and backend | Rotel to MLflow and Jaeger | unchanged |

## 6. Migration plan (small steps, spec first)

Each step is one PR with a Red test first. The complex-area rule applies to steps 1, 2, 4 and 5 (pricing and cost math, auth-free but cost-bearing): `deep-reviewer` must approve before a spec goes `approved` (AGENTS.md "Complex work"). Spec IDs are existing unless marked NEW.

1. **Spec the catalog.** Amend SRV-AGENT FR-AGENT-6 (aliases from `models.yaml`, not from `pricing.py`) and FR-AGENT-8 (one table, pricing keyed by full ID). Add NEW `FR-AGENT-NEW-catalog` for roles and capabilities. Spike: none needed, no new number. Test: loading the catalog gives the same aliases and rates as today (golden test on the current `pricing.yaml`).
2. **Move aliases and rates into `models.yaml`.** Delete `ALIASES` in `pricing.py`, keep `load_pricing()` API. Tests: `tests/…` for `resolve_model("sonnet") == "claude-sonnet-5-5"`, for `unknown_model`, and the cost recompute of the existing spike numbers (FR-AGENT-8 cross-check).
3. **Capabilities replace the frozensets.** SRV-AGENT FR-AGENT-13 (a1, a2): `thinking_env()` reads `capabilities`. Test: same env output for haiku and sonnet as today (golden). Complex area (provider) → deep-reviewer.
4. **Roles replace code defaults.** SRV-CONFIG FR-CONFIG-31 (intake default), SRV-TUTOR precheck clause (the `PRECHECK_MODEL` worst case; its FR ID to confirm in `spec/modules/SRV-TUTOR.yaml`), SRV-OBS align default (`obs/align.py:49`; the owning FR ID to confirm in SRV-OBS), SRV-AGENT FR-AGENT-18 (judge slot `v1` bindings become `roles` defaults). Test: `reader doctor` still names any missing role; the example config and defaults give the same bindings.
5. **Record `gen_ai.response.model`.** Amend SRV-OBS FR-OBS-12 (b) and SRV-AGENT FR-AGENT-14 to set it from `result.model`; add it to `obs/attributes.py` allow-list with `enum_from: models`. Test: VEC-OBS-4 key sets and the live check finds the attribute on an `agent.call` span (`e2e/live/stage-2.sh`, stage the owner runs against `reader up`). Spend-free: a unit test with the SDK result fixture.
6. **Add `reader.role` to spans.** Amend SRV-OBS FR-OBS-6 (agent.call attributes). Test: attribute allow-list fixture `spec/fixtures/SRV-OBS/attributes.yaml` updated together with the spec (H2).
7. **Generalise `agent_call` into `llm_call`** (optional, only if a second call path appears). If done, it is an SRV-OBS FR-OBS-6 revision and a NEW spec ID for the wrapper; the current name stays until then.
8. **Watch the conventions.** Add a one-line check to `spikes/` or to a trace test that compares our `gen_ai.*` key list with the pinned Anthropic spans commit (section 3.1). Triggered by the conventions' first stable release (ADR-0018 revisit condition). No spec change until then.
9. **Backend decision (only if needed).** If MLflow fails the stage-2 live check, write a new ADR as `proposed` (owner decides), with a pre-registered spike comparing MLflow and Phoenix on one compiled lesson (spike skill). Do not change the collector now.

Owner decisions needed: (a) what "Magpie" means; (b) whether per-install price overrides belong in `reader.yaml` (step 1); (c) whether the span name should move to the semconv `{operation} {model}` form, which breaks existing MLflow views (step 6).

## 7. Sources

- OpenTelemetry GenAI spans (moved notice): <https://opentelemetry.io/docs/specs/semconv/gen-ai/gen-ai-spans/>
- GenAI spans in the new repo, Development status, span name: <https://raw.githubusercontent.com/open-telemetry/semantic-conventions-genai/main/docs/gen-ai/gen-ai-spans.md>
- GenAI semconv repository (no release, schema URL TODO): <https://github.com/open-telemetry/semantic-conventions-genai>
- GenAI registry attributes: <https://opentelemetry.io/docs/specs/semconv/registry/attributes/gen-ai/index.md>
- OpenAI client spans (gen_ai.request.model Development): <https://opentelemetry.io/docs/specs/semconv/gen-ai/openai/index.md>
- Anthropic OpenTelemetry span reference (beta, conventions commit e57c543b): <https://platform.claude.com/docs/en/api/opentelemetry/spans>
- Anthropic SDK OTel setup (linked from the reference, not fetched): <https://platform.claude.com/docs/en/manage-claude/opentelemetry/sdk>
- OTel contrib issue for an Anthropic instrumentation (search result): <https://github.com/open-telemetry/opentelemetry-python-contrib/issues/3949>
- OpenLLMetry (Traceloop), Apache-2.0: <https://github.com/traceloop/openllmetry>; PyPI package: <https://pypi.org/project/opentelemetry-instrumentation-anthropic/>
- OpenInference, Apache-2.0, Anthropic instrumentation: <https://github.com/Arize-ai/openinference>
- Arize Phoenix license (ELv2): <https://arize.com/docs/phoenix/self-hosting/license>
- Langfuse Claude Agent SDK integration: <https://langfuse.com/integrations/frameworks/claude-agent-sdk>
- MLflow Tracing (already in SRV-OBS): <https://mlflow.org/docs/latest/genai/tracing/>
- Secondary, unverified stability claim: <https://dev.to/azena-ai/opentelemetrys-genai-semantic-conventions-are-not-stable-yet-heres-what-actually-shipped-in-2026-3mke>

Repository files read: `server/src/reader/agent/{pricing.py,pricing.yaml,provider.py,judges.py}`, `server/src/reader/obs/{agent.py,attributes.py,cli_env.py,align.py}`, `server/src/reader/config/effective.py`, `server/src/reader/config/validate.py`, `server/src/reader/tutor/routes.py`, `deploy/reader.example.yaml`, `deploy/otel/mlflow-catalog/anthropic.json`, `docs/adr/{0005,0018,0032,0033,0034,0038}`, `docs/research/agent-tracing-2026-11.md`, `spec/modules/{SRV-AGENT,SRV-OBS,SRV-CONFIG}.yaml`. No `.env` or secret file was read.
