"""Quiet hours (SRV-NOTIFY FR-NOTIFY-9): the instant a quiet window releases a notification."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo


def _at(day: date, clock: time, zone: ZoneInfo) -> datetime:
    """The local time on `day` as an instant (fold=0: the first occurrence of a repeated time)."""
    return datetime.combine(day, clock, tzinfo=zone).astimezone(UTC)


def release_at(now: datetime, start: str, end: str, zone: str) -> datetime | None:
    """The UTC instant the window `[start, end)` in `zone` ends, when `now` falls inside it; else None.

    `start` and `end` are `HH:MM` strings. A window with start > end wraps midnight. A release not later than
    `now` (the repeated hour of a fall-back night) is None.
    """
    tz = ZoneInfo(zone)
    local = now.astimezone(tz)
    clock = local.time().replace(tzinfo=None)
    opens, closes = time.fromisoformat(start), time.fromisoformat(end)
    if opens < closes:
        inside = opens <= clock < closes
        ends_on = local.date()
    else:
        inside = clock >= opens or clock < closes
        ends_on = local.date() + timedelta(days=1) if clock >= opens else local.date()
    if not inside:
        return None
    release = _at(ends_on, closes, tz)
    return release if release > now.astimezone(UTC) else None
