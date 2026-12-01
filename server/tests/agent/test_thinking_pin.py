# @trace FR-AGENT-13
"""FR-AGENT-13 (a), thinking_off_amendment: the capability override rests on the bundled CLI's internals, so the
SDK and its bundled CLI are pinned. When this fails, the SDK or the CLI changed: re-read the CLI's thinking branch
and re-measure the override before moving the pins (bounds.sdk_version, bounds.cli_version). [unit]"""

from __future__ import annotations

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
