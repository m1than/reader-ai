"""SRV-HABIT day metrics match the hand-built tracker vectors."""

# @trace FR-HABIT-3
# @trace FR-HABIT-4
# @trace INV-HABIT-1
# @trace VEC-HABIT-1

from .conftest import day, fixture, need


def test_tracker_vectors() -> None:
    days = need("reader.habit.days")
    for case in fixture("tracker.yaml")["cases"]:
        result = days.summarize(
            day(case["started_on"]), {day(offset) for offset in case["studied"]}, day(case["today"])
        )
        assert result.plan == case["expect"]["plan"], case["id"]
        for field in (
            "missed_yesterday",
            "studied_today",
            "misses",
            "double_misses",
            "longest_run_days",
            "current_run_days",
            "days_studied",
        ):
            assert getattr(result, field) == case["expect"][field], (case["id"], field)
