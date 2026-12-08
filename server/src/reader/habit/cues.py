"""Pure cue timing and selection."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

WINDOW = timedelta(minutes=120)


@dataclass(frozen=True)
class DueCue:
    day: date
    kind: str
    plan: str


def due_cue(intention: object, studied: set[date], sent: set[date], now: datetime, zone: ZoneInfo) -> DueCue | None:
    local = now.astimezone(zone)
    cue_time: time = intention.cue_time
    for d in (local.date(), local.date() - timedelta(days=1)):
        if d < intention.started_on or d in sent or d in studied:
            continue
        due = datetime.combine(d, cue_time, tzinfo=zone)
        if due <= local < due + WINDOW:
            missed = d - timedelta(days=1) not in studied and d > intention.started_on
            return DueCue(d, "missed_day" if missed else "daily_cue", "two_minute" if missed else "normal")
    return None
