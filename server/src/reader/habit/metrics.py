"""Pure habit metrics."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class OnTimeCounts:
    sessions: int
    on_time: int


def on_time_counts(
    started_on: date, today: date, cue_time: time, starts: list[datetime], zone: ZoneInfo
) -> OnTimeCounts:
    """FR-HABIT-7: a session start counts when it lies within 30 minutes of the nearest cue instant (the day
    before, the day or the day after), inclusive."""
    low = datetime.combine(started_on, time.min, tzinfo=zone)
    high = datetime.combine(today + timedelta(days=1), time.min, tzinfo=zone)
    selected = [s for s in starts if low <= s.astimezone(zone) < high]
    count = 0
    for stamp in selected:
        local = stamp.astimezone(zone)
        instants = [
            datetime.combine(local.date() + timedelta(days=i), cue_time, tzinfo=zone) for i in (-1, 0, 1)
        ]
        if min(abs((local - candidate).total_seconds()) for candidate in instants) <= 30 * 60:
            count += 1
    return OnTimeCounts(len(selected), count)
