"""SRV-AGENT FR-AGENT-14 with SRV-OBS FR-OBS-6: the agent.call span and the CLI's telemetry environment. [db]

@trace FR-AGENT-14 FR-AGENT-15 FR-OBS-6 FR-FRESH-13 FR-AGENT-8 FR-AGENT-9
"""

from __future__ import annotations

import dataclasses
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from obs.conftest import finished, obs_setup

from .conftest import CONFIG, FakeCli, FakeProxyClient, Pg, Script, need, world, write_config

pytestmark = pytest.mark.anyio


class SpanCli(FakeCli):
    """Records the traceparent current when the CLI starts (the SDK injects exactly that as TRACEPARENT)."""

    parents: list[str | None]

    async def __call__(self, request: Any) -> Any:  # type: ignore[override]
        self.parents.append(need("reader.obs.propagation").current_traceparent())
        async for message in super().__call__(request):
            yield message


async def _enabled_world(pg: Pg, tmp: Path, enabled: bool) -> Any:
    from reader.config import load_config

    w = await world(pg, tmp)
    (tmp / "cfg").mkdir(exist_ok=True)
    text = CONFIG.replace(
        "observability: { enabled: false }", f"observability: {{ enabled: {str(enabled).lower()} }}"
    )
    return dataclasses.replace(w, config=load_config(write_config(tmp / "cfg", text)))


def _call(w: Any) -> Any:
    provider = need("reader.agent.provider")
    return provider.StageCall(
        owner_id=w.users["ivan"],
        handle="ivan",
        run_id=uuid.uuid4(),
        lesson_id=None,
        stage="fact_check",
        task="fact_check",
        attempt=0,
        system="SYSTEM",
        prompt="PROMPT",
        max_output_tokens=16000,
        floor_usd=Decimal("0.25"),
        run_cap_usd=Decimal("8.00"),
    )


def _provider(w: Any, cli: FakeCli, tmp: Path) -> Any:
    home = tmp / "homes"
    home.mkdir(exist_ok=True)
    return need("reader.agent.provider").AgentProvider(
        w.engine, w.config, FakeProxyClient(cli), cli=cli, home_root=home
    )


async def test_enabled_adds_exactly_the_telemetry_env_and_a_current_span(pg: Pg, tmp_path: Path) -> None:
    cli_env = need("reader.obs.cli_env")
    w = await _enabled_world(pg, tmp_path, True)
    cli = SpanCli([Script(text="answer", cost=0.05)])
    cli.parents = []
    with obs_setup("worker") as (handle, memory):
        await _provider(w, cli, tmp_path).run(_call(w))
        spans = finished(handle, memory)
    env = cli.requests[0].env
    additions = cli_env.cli_env_additions()
    assert {k: env[k] for k in additions} == additions
    assert set(env) == {
        "PATH",
        "HOME",
        "LANG",
        "CLAUDE_CODE_OAUTH_TOKEN",
        "ANTHROPIC_BASE_URL",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC",
        "DISABLE_TELEMETRY",
        "CLAUDE_CODE_MAX_OUTPUT_TOKENS",
        *additions,
    }
    for blank in ("OTEL_LOG_RAW_API_BODIES", "ENABLE_BETA_TRACING_DETAILED", "BETA_TRACING_ENDPOINT"):
        assert blank not in env
    (call,) = [s for s in spans if s.name == "agent.call"]
    assert cli.parents == [f"00-{call.context.trace_id:032x}-{call.context.span_id:016x}-01"]
    attrs = dict(call.attributes)
    assert attrs["reader.task"] == "fact_check"
    assert attrs["reader.stage"] == "fact_check"
    assert attrs["gen_ai.request.model"] == "claude-sonnet-5-5"
    assert attrs["reader.cost_usd"] == pytest.approx(0.05)
    assert attrs["reader.stop_reason"] == "end_turn"
    # sdk_usage(): input 2, output 100, cache read 0, cache creation 7000 (all 1h) — exact (round 1 survivors).
    # SRV-OBS FR-OBS-12 (b): the GenAI semconv keys; the input count includes the cache.
    assert attrs["gen_ai.usage.input_tokens"] == 2 + 7000
    assert attrs["gen_ai.usage.output_tokens"] == 100
    assert attrs["gen_ai.usage.cache_read.input_tokens"] == 0
    assert attrs["gen_ai.usage.cache_write.input_tokens"] == 7000
    assert "gen_ai.usage.cache_read_input_tokens" not in attrs
    assert attrs["gen_ai.operation.name"] == "invoke_agent"
    assert attrs["gen_ai.provider.name"] == "anthropic"
    # FR-OBS-12 (c): the input part by pricing.yaml (sonnet: input 2, output 10, 1h write 4 per million).
    priced_in, priced_out = 2 * 2 + 7000 * 4, 100 * 10
    assert attrs["reader.cost_input_usd"] == pytest.approx(round(0.05 * priced_in / (priced_in + priced_out), 6))
    assert attrs["mlflow.spanType"] == "AGENT"
    assert call.kind.name == "CLIENT"


async def _settled_usd(w: Any) -> Decimal:
    from sqlalchemy import text

    async with w.engine.connect() as conn:
        (value,) = (await conn.execute(text("SELECT settled_usd FROM agent_spend WHERE kind = 'settle'"))).one()
    return Decimal(value)


async def test_failed_but_billed_call_records_the_settled_amount(pg: Pg, tmp_path: Path) -> None:
    """Two 2xx answers: the ledger settles max(sdk, reserve), not the SDK's 0.05; the span records the ledger's."""
    w = await _enabled_world(pg, tmp_path, True)
    cli = SpanCli([Script(assistant_error="rate_limit", is_error=True, cost=0.05, statuses=(200, 200))])
    cli.parents = []
    with obs_setup("worker") as (handle, memory):
        with pytest.raises(need("reader.agent.errors").AgentError):
            await _provider(w, cli, tmp_path).run(_call(w))
        (call,) = [s for s in finished(handle, memory) if s.name == "agent.call"]
    settled = await _settled_usd(w)
    assert settled != Decimal("0.05")
    attrs = dict(call.attributes)
    assert attrs["reader.cost_usd"] == float(settled)
    assert attrs["reader.error_code"] == "rate_limited"
    assert attrs["gen_ai.usage.output_tokens"] == 100  # span.settled ran on the failure path
    assert call.status.status_code.name == "ERROR"


async def test_a_continued_turn_past_100k_is_priced_as_a_sum(
    pg: Pg, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """FR-AGENT-8/-9 (thinking_off_amendment, review round 1): the measured 4-request Haiku row
    (spikes/retrieval-ablation/results/paid/prefixes/calls.jsonl) has 169,619 summed prompt tokens. Its stored usd,
    cross-check and span split use the lower tier, like its settlement: no false cost_crosscheck."""
    import logging

    from reader.config import load_config

    from .conftest import CONFIG_JUDGES

    caplog.set_level(logging.INFO, logger="reader.agent")
    w = await world(pg, tmp_path, CONFIG_JUDGES)
    (tmp_path / "cfg").mkdir(exist_ok=True)
    text = CONFIG_JUDGES.replace("observability: { enabled: false }", "observability: { enabled: true }")
    w = dataclasses.replace(w, config=load_config(write_config(tmp_path / "cfg", text)))
    usage = {
        "input_tokens": 8, "output_tokens": 1003, "cache_creation_input_tokens": 1736,
        "cache_read_input_tokens": 167875,
        "cache_creation": {"ephemeral_1h_input_tokens": 1736, "ephemeral_5m_input_tokens": 0},
    }
    cli = SpanCli([Script(text="prefix", cost=0.00252845, usage=usage, statuses=(200, 200, 200, 200))])
    cli.parents = []
    call = dataclasses.replace(
        _call(w), task="judge.find", stage="judge.find", line="compile", max_output_tokens=300,
        floor_usd=Decimal("0.002"), thinking_off=True,
    )
    with obs_setup("worker") as (handle, memory):
        await _provider(w, cli, tmp_path).run(call)
        (span,) = [s for s in finished(handle, memory) if s.name == "agent.call"]
    from sqlalchemy import text as sql

    async with w.engine.connect() as conn:
        settled, usd = (await conn.execute(sql("SELECT settled_usd, usd FROM agent_spend WHERE kind = 'settle'"))).one()
    assert (Decimal(settled), Decimal(usd)) == (Decimal("0.002528"), Decimal("0.002528"))
    messages = [(r.levelno, r.getMessage()) for r in caplog.records]
    assert any(m.startswith("continued_2xx") and lvl == logging.INFO for lvl, m in messages)
    assert not any(m.startswith("cost_crosscheck") for _, m in messages)
    assert any(m.startswith("tier_unknown") and lvl == logging.INFO for lvl, m in messages)
    agent = need("reader.obs.agent")
    pricing = need("reader.agent.pricing")
    mapped = pricing.map_usage(usage)
    # Haiku's above_100k rates are its base rates x 5, so the input share of the split is the same at both tiers;
    # the span still uses the summed flag (pinned here by equality, not by a difference).
    part = agent.priced_input_part("claude-haiku-5-5", Decimal("0.002528"), mapped, summed=True)
    assert dict(span.attributes)["reader.cost_input_usd"] == float(part)


async def test_lesson_course_and_step_reach_the_span(pg: Pg, tmp_path: Path) -> None:
    """Code review round 2: the provider passes the StageCall's lesson, course and step to `agent.call`."""
    w = await _enabled_world(pg, tmp_path, True)
    cli = SpanCli([Script(text="answer", cost=0.05)])
    cli.parents = []
    lesson, course = uuid.uuid4(), uuid.uuid4()
    call = dataclasses.replace(_call(w), lesson_id=lesson, course_id=course, step=4)
    with obs_setup("worker") as (handle, memory):
        await _provider(w, cli, tmp_path).run(call)
        (span,) = [s for s in finished(handle, memory) if s.name == "agent.call"]
    attrs = dict(span.attributes)
    assert (attrs["reader.lesson.id"], attrs["reader.course.id"], attrs["reader.step"]) == (str(lesson), str(course), 4)


async def test_the_settled_amount_is_quantized_once_for_ledger_and_span(pg: Pg, tmp_path: Path) -> None:
    """Code review round 1: an SDK cost below a micro-dollar's half (2.5e-6) is rounded once, half up, to the
    ledger's 0.000003, and the span records that same value; the input part derives from it."""
    w = await _enabled_world(pg, tmp_path, True)
    cli = SpanCli([Script(text="answer", cost=0.0000025)])
    cli.parents = []
    with obs_setup("worker") as (handle, memory):
        await _provider(w, cli, tmp_path).run(_call(w))
        (call,) = [s for s in finished(handle, memory) if s.name == "agent.call"]
    settled = await _settled_usd(w)
    assert settled == Decimal("0.000003")
    attrs = dict(call.attributes)
    assert attrs["reader.cost_usd"] == 0.000003
    assert 0 <= attrs["reader.cost_input_usd"] <= 0.000003
    assert Decimal(str(attrs["reader.cost_input_usd"])) == Decimal(str(attrs["reader.cost_input_usd"])).quantize(
        Decimal("0.000001"))


async def test_a_non_pipeline_stage_is_not_recorded(pg: Pg, tmp_path: Path, caplog: Any) -> None:
    import logging

    w = await _enabled_world(pg, tmp_path, True)
    cli = SpanCli([Script(text="answer", cost=0.05)])
    cli.parents = []
    call = dataclasses.replace(_call(w), stage="tutor")
    with caplog.at_level(logging.WARNING, logger="reader.obs"), obs_setup("worker") as (handle, memory):
        await _provider(w, cli, tmp_path).run(call)
        (span,) = [s for s in finished(handle, memory) if s.name == "agent.call"]
    assert "reader.stage" not in dict(span.attributes)
    assert not any("key=reader.stage" in r.getMessage() for r in caplog.records)  # never set, so never dropped


async def test_a_search_run_gets_the_telemetry_env_with_content_off(pg: Pg, tmp_path: Path) -> None:
    """FR-AGENT-14 with FR-AGENT-15 (SRV-FRESH FR-FRESH-13): a WebSearch call with observability on gets the
    telemetry additions and the search cap and nothing else; the tool content and detail flags are 0, which
    spikes/web-search-otel measured as keeping the query, titles, URLs and summary out of the exported spans."""
    cli_env = need("reader.obs.cli_env")
    provider = need("reader.agent.provider")
    w = await _enabled_world(pg, tmp_path, True)
    cli = SpanCli([Script(text="one line", cost=0.01, init_tools=["WebSearch"])])
    cli.parents = []

    async def hook(input_data: Any, tool_use_id: Any, context: Any) -> dict[str, Any]:
        return {}

    call = dataclasses.replace(
        _call(w), stage="search", task="freshness_web", max_output_tokens=1000, floor_usd=Decimal("0.02"),
        run_cap_usd=Decimal("1.00"), thinking_off=True, abort_on_retry=True,
        web_search=provider.WebSearchCall(
            allowance=provider.WebSearchAllowance(searches_max=1, searches_per_request_max=1, requests_max=3),
            hook=hook, max_turns=2,
        ),
    )
    with obs_setup("worker"):
        try:
            await _provider(w, cli, tmp_path).run(call)
        except need("reader.agent.errors").AgentError:
            pass  # the fake's usage shape is not the point here; the environment is
    env = cli.requests[0].env
    additions = cli_env.cli_env_additions()
    assert {k: env[k] for k in additions} == additions
    assert set(env) == {
        "PATH", "HOME", "LANG", "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_BASE_URL",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "DISABLE_TELEMETRY", "CLAUDE_CODE_MAX_OUTPUT_TOKENS",
        "MAX_THINKING_TOKENS", "CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION", *additions,
    }
    assert "CLAUDE_CODE_MODEL_CAPABILITIES" not in env  # FR-AGENT-13 (a): never on a tool call
    assert env["CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION"] == "1"
    for flag in ("OTEL_LOG_TOOL_CONTENT", "OTEL_LOG_TOOL_DETAILS", "OTEL_LOG_USER_PROMPTS"):
        assert env[flag] == "0"
    assert env["OTEL_LOGS_EXPORTER"] == "none"
    assert "OTEL_LOG_RAW_API_BODIES" not in env


async def test_disabled_keeps_fr_agent_6_exact(pg: Pg, tmp_path: Path) -> None:
    w = await _enabled_world(pg, tmp_path, False)
    cli = SpanCli([Script(text="answer", cost=0.05)])
    cli.parents = []
    await _provider(w, cli, tmp_path).run(_call(w))
    assert set(cli.requests[0].env) == {
        "PATH",
        "HOME",
        "LANG",
        "CLAUDE_CODE_OAUTH_TOKEN",
        "ANTHROPIC_BASE_URL",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC",
        "DISABLE_TELEMETRY",
        "CLAUDE_CODE_MAX_OUTPUT_TOKENS",
    }


async def test_failed_call_records_the_error_code(pg: Pg, tmp_path: Path) -> None:
    w = await _enabled_world(pg, tmp_path, True)
    cli = SpanCli([Script(assistant_error="rate_limit", is_error=True, cost=0.0)])
    cli.parents = []
    with obs_setup("worker") as (handle, memory):
        with pytest.raises(need("reader.agent.errors").AgentError):
            await _provider(w, cli, tmp_path).run(_call(w))
        (call,) = [s for s in finished(handle, memory) if s.name == "agent.call"]
    assert call.attributes["reader.error_code"] == "rate_limited"
    assert call.status.status_code.name == "ERROR"
    assert call.status.description is None
