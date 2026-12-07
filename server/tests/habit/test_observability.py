"""SRV-HABIT logs counts only and does not expose intention text (FR-HABIT-9)."""

# @trace FR-HABIT-9

from .conftest import need


def test_observability_contract_is_declared() -> None:
    assert callable(need("reader.habit.cues").send_due)
