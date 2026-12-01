# @trace VEC-AGENT-1, FR-AGENT-9, FR-AGENT-6, FR-AGENT-10
"""Settlement and error classification from the measured error shapes (VEC-AGENT-1 `settlements`, with the
continued-turn cases of thinking_off_amendment), and the worst-case reserve formula (FR-AGENT-9)."""

from __future__ import annotations

import math
from decimal import Decimal
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from .conftest import FIXTURES, SPEC, load_yaml, need, spec_bounds

VECTORS = load_yaml(FIXTURES / "cost-vectors.yaml")


def _record(upstream: dict[str, Any] | None) -> Any:
    ledger = need("reader.agent.ledger")
    if upstream is None:
        return None
    return ledger.UpstreamRecord(
        statuses=tuple(upstream["statuses"]),
        refused=tuple(upstream.get("refused", ())),
        in_flight=upstream.get("in_flight", 0),
        failed=upstream.get("failed", 0),
    )


def _error_result(case: dict[str, Any]) -> bool:
    return bool(case.get("error_result", case.get("sdk_error") is not None))


def _continued(case: dict[str, Any]) -> dict[str, Any]:
    """The continued-turn arguments (thinking_off_amendment): usage, model and max_output_tokens, when given."""
    if "model" not in case:
        return {}
    pricing = need("reader.agent.pricing")
    usage = None if case["usage"] is None else pricing.Usage(**case["usage"])
    return {"usage": usage, "model": case["model"], "max_output_tokens": case["max_output_tokens"]}


@pytest.mark.parametrize("case", VECTORS["settlements"], ids=lambda c: c["name"])
def test_settlement_vectors(case: dict[str, Any]) -> None:
    ledger = need("reader.agent.ledger")
    record = _record(case["upstream"])
    if record is not None:
        assert record.any_2xx is case["upstream"]["any_2xx"]
        assert ledger.UpstreamRecord.from_json(record.as_json()) == record
    sdk = None if case["sdk_usd"] is None else Decimal(str(case["sdk_usd"]))
    settled, log_code = ledger.settle_amount(
        Decimal(str(case["reserve"])), record, sdk, error_result=_error_result(case), **_continued(case)
    )
    assert settled == Decimal(str(case["settled_usd"]))
    assert log_code == case.get("log")


def test_continued_turn_codes_and_bound() -> None:
    """FR-AGENT-9 continued turn: the bound is the spec's, and continued_2xx is the one INFO code."""
    ledger = need("reader.agent.ledger")
    bound, info = ledger.CLI_OUTPUT_RECOVERY_MAX, ledger.INFO_CODES
    assert bound == spec_bounds()["cli_output_recovery_max"]
    assert bound == 3
    assert info == frozenset({"continued_2xx"})


_TOKENS = st.integers(min_value=0, max_value=200_000)


@settings(max_examples=300, deadline=None)
@given(
    n=st.integers(min_value=2, max_value=7),
    cap=st.integers(min_value=1, max_value=4000),
    usage=st.tuples(_TOKENS, _TOKENS, _TOKENS, _TOKENS, _TOKENS),
    sdk=st.decimals(min_value=0, max_value=5, places=6),
    reserve=st.decimals(min_value=0, max_value=5, places=6),
    model=st.sampled_from(["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"]),
)
def test_multi_2xx_settles_at_least_sdk_and_recomputed(
    n: int, cap: int, usage: tuple[int, ...], sdk: Decimal, reserve: Decimal, model: str
) -> None:
    """For any clean record of n >= 2 2xx: settled >= the SDK cost; a continued_2xx settle is also >= the cost
    recomputed from the summed usage, and any other is >= the reserve."""
    ledger = need("reader.agent.ledger")
    pricing = need("reader.agent.pricing")
    u = pricing.Usage(*usage)
    record = ledger.UpstreamRecord((200,) * n, ())
    settled, code = ledger.settle_amount(reserve, record, sdk, usage=u, model=model, max_output_tokens=cap)
    assert settled >= sdk
    continued = n <= 1 + ledger.CLI_OUTPUT_RECOVERY_MAX and u.output >= (n - 1) * cap
    if continued:
        assert code == "continued_2xx"
        assert settled >= pricing.cost(model, u, summed=True)
    else:
        assert code == "multiple_2xx"
        assert settled >= reserve


@pytest.mark.parametrize("case", VECTORS["settlements"], ids=lambda c: c["name"])
def test_error_classification_vectors(case: dict[str, Any]) -> None:
    provider = need("reader.agent.provider")
    record = _record(case["upstream"])
    sdk = None if case["sdk_usd"] is None else Decimal(str(case["sdk_usd"]))
    code = provider.classify(
        assistant_error=case.get("sdk_error"),
        is_error=_error_result(case),
        sdk_usd=sdk,
        record=record,
    )
    assert code == case.get("error")


def test_transient_and_permanent_codes() -> None:
    errors = need("reader.agent.errors")
    for code in ("provider_unavailable", "rate_limited", "output_invalid"):
        assert isinstance(errors.agent_error(code), errors.TransientAgentError)
    for code in ("sdk_error", "tools_mismatch", "unknown_model", "provider_missing", "usage_unmapped"):
        error = errors.agent_error(code)
        assert isinstance(error, errors.AgentError)
        assert not isinstance(error, errors.TransientAgentError)
    for code in ("budget_exhausted", "task_budget_exhausted", "monthly_budget_exhausted"):
        assert isinstance(errors.agent_error(code), errors.BudgetRefused)


def test_every_code_has_one_class() -> None:
    """FR-AGENT-10 (ADR-0039 revision): every code the adapter raises is budget, permanent or transient; agent-proxy's
    forwarding refusals appear only in records (→ sdk_error) and its issue answers are mapped (FR-AGENT-6)."""
    errors = need("reader.agent.errors")
    classes = errors.ERROR_CLASSES
    assert not set(classes) & errors.PROXY_REFUSALS
    assert set(classes) | errors.PROXY_REFUSALS == set(load_yaml(SPEC)["errors"])
    for code, cls in classes.items():
        error = errors.agent_error(code)
        assert cls in ("budget", "permanent", "transient"), code
        assert isinstance(error, errors.BudgetRefused) == (cls == "budget"), code
        assert isinstance(error, errors.TransientAgentError) == (cls == "transient"), code
    for code in ("index_budget_exhausted", "eval_budget_exhausted", "daily_budget_exhausted"):
        assert classes[code] == "budget"
    for code in ("cap_missing", "line_invalid", "replay_miss", "judge_window_too_long", "judge_input_too_large"):
        assert classes[code] == "permanent"
    assert classes["lane_saturated"] == "transient"
    assert dict(errors.PROXY_CODES) == {"client_quota": "lane_saturated", "client_unknown": "sdk_error",
                                        "tools_not_allowed": "sdk_error", "bad_request": "sdk_error"}


def test_issue_refusals_settle_at_zero() -> None:
    """FR-AGENT-9 (e): no token reached the CLI, so the empty record settles at $0 whatever the reserve."""
    ledger = need("reader.agent.ledger")
    for case in VECTORS["issue_settlements"]:
        settled, log_code = ledger.settle_amount(Decimal(str(case["reserve"])), ledger.UpstreamRecord((), ()), None)
        assert (settled, log_code) == (Decimal(str(case["settled_usd"])), None)


@pytest.mark.parametrize(
    ("model", "chars", "max_out", "floor"),
    [
        ("claude-opus-5-5", 60034, 32000, Decimal("0.61")),  # L02 draft: the estimate is above the floor
        ("claude-sonnet-5-5", 100, 16000, Decimal("0.25")),  # a tiny prompt: the floor wins
        ("claude-opus-5-5", 300000, 32000, Decimal("0")),
    ],
)
def test_worst_case_reserve(model: str, chars: int, max_out: int, floor: Decimal) -> None:
    ledger = need("reader.agent.ledger")
    pricing = need("reader.agent.pricing")
    rates = pricing.load_pricing().models[model]
    b = spec_bounds()
    tokens = b["cli_system_tokens"] + math.ceil(chars / b["chars_per_token_floor"])
    expected = (Decimal(tokens) * rates["cache_write_1h"] + Decimal(max_out) * rates["output"]) / Decimal(
        10**6
    )
    expected = expected.quantize(Decimal("0.000001"))
    assert ledger.worst_case(model, chars, max_out) == expected
    assert ledger.reserve_amount(model, chars, max_out, floor) == max(floor, expected)
