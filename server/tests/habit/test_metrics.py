"""SRV-HABIT on-time session metrics match their vectors."""

# @trace FR-HABIT-7
# @trace VEC-HABIT-3

from datetime import time

from .conftest import ZONE, day, fixture, instant, need


def test_on_time_vectors() -> None:
    metrics = need("reader.habit.metrics")
    for case in fixture("on_time.yaml")["cases"]:
        starts = [instant(row["day"], row["at"]) for row in case["starts"]]
        result = metrics.on_time_counts(
            day(case["started_on"]), day(case["today"]), time.fromisoformat(case["cue_time"]), starts, ZONE
        )
        assert (result.sessions, result.on_time) == (case["expect"]["sessions"], case["expect"]["on_time"]), case[
            "id"
        ]
