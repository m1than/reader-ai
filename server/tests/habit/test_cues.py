"""SRV-HABIT cue selection matches the hand-built cue moments."""

# @trace FR-HABIT-5
# @trace FR-HABIT-6
# @trace INV-HABIT-2
# @trace VEC-HABIT-2

from datetime import time
from types import SimpleNamespace

from .conftest import ZONE, day, fixture, instant, need


def test_cue_vectors() -> None:
    cues = need("reader.habit.cues")
    for case in fixture("cues.yaml")["cases"]:
        intention = SimpleNamespace(
            cue_time=time.fromisoformat(case["cue_time"]),
            started_on=day(case.get("started_on", 0)),
        )
        studied = {day(offset) for offset in case["studied"]}
        sent = {day(offset) for offset in case["sent"]}
        result = cues.due_cue(
            intention,
            studied,
            sent,
            instant(case["now_day"], case["now"]),
            ZONE,
        )
        expected = case["expect"]
        assert result is None if expected is None else (result.day, result.kind, result.plan) == (
            day(expected["day"]), expected["kind"], expected["plan"]
        ), case["id"]


def test_long_outage_drops_every_expired_day() -> None:
    cues = need("reader.habit.cues")
    intention = SimpleNamespace(cue_time=time(8), started_on=day(0))
    # A 13:00 run is outside today's and yesterday's 08:00 windows.
    assert cues.due_cue(intention, set(), set(), instant(4, "13:00"), ZONE) is None


def test_two_day_scan_drops_yesterday_after_its_window() -> None:
    cues = need("reader.habit.cues")
    intention = SimpleNamespace(cue_time=time(8), started_on=day(0))
    # Today's window remains open; yesterday's expired cue is not replayed.
    result = cues.due_cue(intention, set(), set(), instant(4, "09:59"), ZONE)
    assert result is not None and result.day == day(4)
