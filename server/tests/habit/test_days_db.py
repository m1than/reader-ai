"""SRV-HABIT reads study days from the learner event log (FR-HABIT-3)."""

# @trace FR-HABIT-3

from .conftest import need


def test_studied_days_reader_is_declared() -> None:
    store = need("reader.habit.store")
    assert callable(store.studied_days)
