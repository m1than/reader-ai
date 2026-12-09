# @trace FR-AGENT-19
"""[unit] goal_line_amendment (ADR-0046 Rework row 4): task `intake` is on the `tutor` ledger line."""

from __future__ import annotations

import pytest

from .conftest import need


def test_intake_is_on_the_tutor_line() -> None:
    judges = need("reader.agent.judges")
    assert judges.TASK_LINES["intake"] == "tutor"
    assert judges.line_for("intake", None) == "tutor"
    assert judges.line_for("intake", "tutor") == "tutor"


@pytest.mark.parametrize("line", ["compile", "mcp", "eval", "index", "freshness"])
def test_intake_on_any_other_line_is_line_invalid(line: str) -> None:
    judges = need("reader.agent.judges")
    errors = need("reader.agent.errors")
    with pytest.raises(errors.AgentError) as refused:
        judges.line_for("intake", line)
    assert refused.value.code == "line_invalid"
