"""The event kinds of SRV-HABIT (SRV-EVENTS EVENT_MODULES, FR-HABIT-10, FR-EVENTS-50).

The cue kinds carry the owner's own `place` and `stack` (at most 120 characters each, FR-HABIT-2) into a
message that SRV-NOTIFY renders without a parse mode. `until` is the cue window's end (UTC, ISO 8601): the
delivery drops a cue past it (SRV-NOTIFY FR-NOTIFY-11).
"""

from __future__ import annotations

from typing import Final, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from reader.events.registry import EventKind

DAILY_CUE: Final = "habit.daily_cue"
MISSED_DAY: Final = "habit.missed_day"


class HabitCuePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: UUID
    day: str
    plan: Literal["normal", "two_minute"]
    minutes: int | None
    cue_time: str
    place: str
    stack: str | None
    until: str


class HabitDailyCuePayload(HabitCuePayload):
    model_config = ConfigDict(extra="forbid")


class HabitMissedDayPayload(HabitCuePayload):
    model_config = ConfigDict(extra="forbid")


EVENT_KINDS = (
    EventKind(name=DAILY_CUE, payload=HabitDailyCuePayload, notify=True),
    EventKind(name=MISSED_DAY, payload=HabitMissedDayPayload, notify=True),
)
