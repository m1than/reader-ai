# @trace FR-AGENT-13
"""FR-AGENT-13 (a), thinking_off_amendment: the capability override rests on the bundled CLI's internals, so the
SDK and its bundled CLI are pinned. When this fails, the SDK or the CLI changed: re-read the CLI's thinking branch
and re-measure the override before moving the pins (bounds.sdk_version, bounds.cli_version). [unit]"""

from __future__ import annotations

import json
from typing import Final

import pytest

from .conftest import need, spec_bounds


def test_sdk_and_bundled_cli_are_the_pinned_versions() -> None:
    import claude_agent_sdk
    from claude_agent_sdk._cli_version import __cli_version__

    b = spec_bounds()
    assert claude_agent_sdk.__version__ == b["sdk_version"], (
        f"claude-agent-sdk is {claude_agent_sdk.__version__}, pinned {b['sdk_version']}: FR-AGENT-13 (a)'s thinking "
        "override was measured on the pinned SDK; re-read its CLI and re-measure before moving the pin"
    )
    assert __cli_version__ == b["cli_version"], (
        f"the bundled CLI is {__cli_version__}, pinned {b['cli_version']}: FR-AGENT-13 (a)'s thinking override was "
        "measured on the pinned CLI; re-read its thinking branch and re-measure before moving the pin"
    )


def test_override_models_are_the_measured_set() -> None:
    provider = need("reader.agent.provider")
    pricing = need("reader.agent.pricing")
    models = spec_bounds()["thinking_override_models"]
    assert provider.THINKING_OVERRIDE_MODELS == frozenset(models) == {"claude-haiku-5-5"}
    assert set(models) <= set(pricing.load_pricing().models)
    assert provider.thinking_env("claude-haiku-5-5") == {
        "MAX_THINKING_TOKENS": "0",
        "CLAUDE_CODE_MODEL_CAPABILITIES": "claude-haiku-5-5*=-rejects_disabled_thinking",
    }
    for model in ("claude-sonnet-5-5", "claude-opus-5-5"):
        assert provider.thinking_env(model) == {"MAX_THINKING_TOKENS": "0"}


OFF: Final = {"MAX_THINKING_TOKENS": "0"}
HAIKU: Final = {**OFF, "CLAUDE_CODE_MODEL_CAPABILITIES": "claude-haiku-5-5*=-rejects_disabled_thinking"}
EXTRA_BODY: Final = '{"thinking":{"type":"between_tools"}}'  # byte-equal to probe 3's (run 20261206T152221Z)
SONNET_PAIR: Final = {**OFF, "CLAUDE_CODE_DISABLE_THINKING": "1", "CLAUDE_CODE_EXTRA_BODY": EXTRA_BODY}


def test_between_tools_models_are_the_measured_set() -> None:
    """between_tools_amendment: bounds.between_tools_models, measured in thinking-probe probe 3; disjoint from the
    override set."""
    provider = need("reader.agent.provider")
    pricing = need("reader.agent.pricing")
    models = spec_bounds()["between_tools_models"]
    assert provider.BETWEEN_TOOLS_MODELS == frozenset(models) == {"claude-sonnet-5-5"}
    assert set(models) <= set(pricing.load_pricing().models)
    assert not provider.BETWEEN_TOOLS_MODELS & provider.THINKING_OVERRIDE_MODELS


def test_thinking_env_is_the_exact_dict_per_model_field_and_tool_call() -> None:
    """FR-AGENT-13 (a1)-(a3): the exact additions per model and per `between_tools`, and nothing beyond
    MAX_THINKING_TOKENS=0 on a tool call."""
    provider = need("reader.agent.provider")
    want = {
        ("claude-haiku-5-5", False): HAIKU,
        ("claude-haiku-5-5", True): HAIKU,
        ("claude-sonnet-5-5", False): OFF,
        ("claude-sonnet-5-5", True): SONNET_PAIR,
        ("claude-opus-5-5", False): OFF,
        ("claude-opus-5-5", True): OFF,
    }
    for (model, between_tools), env in want.items():
        assert provider.thinking_env(model, between_tools=between_tools) == env, (model, between_tools)
        tool = provider.thinking_env(model, between_tools=between_tools, tool_call=True)
        assert tool == OFF, (model, between_tools)
    pair = provider.thinking_env("claude-sonnet-5-5", between_tools=True)
    assert json.loads(pair["CLAUDE_CODE_EXTRA_BODY"]) == {"thinking": {"type": "between_tools"}}


def test_worker_held_pair_values_are_passed_blank(monkeypatch: pytest.MonkeyPatch) -> None:
    """FR-AGENT-13 (a2) with FR-AGENT-6: a value the worker itself holds never reaches the CLI unless the rule
    sets it."""
    provider = need("reader.agent.provider")
    monkeypatch.setenv("CLAUDE_CODE_EXTRA_BODY", '{"thinking":{"type":"enabled"}}')
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_THINKING", "0")
    haiku = provider.cli_env(provider.thinking_env("claude-haiku-5-5", between_tools=True))
    assert haiku["CLAUDE_CODE_EXTRA_BODY"] == haiku["CLAUDE_CODE_DISABLE_THINKING"] == ""
    sonnet = provider.cli_env(provider.thinking_env("claude-sonnet-5-5", between_tools=True))
    assert sonnet["CLAUDE_CODE_EXTRA_BODY"] == EXTRA_BODY
    assert sonnet["CLAUDE_CODE_DISABLE_THINKING"] == "1"
