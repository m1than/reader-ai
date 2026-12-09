"""SRV-HABIT INV-HABIT-1 holds for any finite study history."""

# @trace INV-HABIT-1

from hypothesis import given, settings
from hypothesis import strategies as st

from .conftest import day, need

HISTORY = st.tuples(st.integers(0, 50), st.integers(0, 30), st.sets(st.integers(0, 80)))


@settings(max_examples=150, deadline=None)
@given(HISTORY)
def test_tracker_properties(history: tuple[int, int, set[int]]) -> None:
    start_offset, span, studied_offsets = history
    today_offset = start_offset + span
    started_on, today = day(start_offset), day(today_offset)
    studied = {day(offset) for offset in studied_offsets}
    days = need("reader.habit.days")

    before = days.summarize(started_on, studied, today)
    assert before.double_misses == 0 or before.longest_run_days < span + 1
    assert before.current_run_days <= before.longest_run_days
    assert (before.plan == "two_minute") == before.missed_yesterday

    for offset in range(start_offset, today_offset + 1):
        after = days.summarize(started_on, studied | {day(offset)}, today)
        assert after.misses <= before.misses
        assert after.double_misses <= before.double_misses
        assert after.longest_run_days >= before.longest_run_days
