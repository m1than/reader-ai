"""The Notifier port of SRV-HABIT (FR-HABIT-5, ADR-0010 Notifications) and its production binding
(FR-HABIT-10).

Port contract, normative for every implementation: `notify` performs no external I/O and writes only through
`conn`. Production's `EventsNotifier` appends one SRV-EVENTS event and fans it out to SRV-NOTIFY's delivery
rows on that same connection; the Telegram message follows after the commit, in SRV-NOTIFY's pump.
`notify` runs
inside the transaction that records the cue, so a raise rolls the cue back.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Final, Literal, Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection

from reader.events.store import append
from reader.habit.store import ZONE
from reader.notify.delivery import fanout

WINDOW: Final = timedelta(minutes=120)  # bounds.cue_window_minutes: the end of a cue's window (FR-HABIT-6)
DAILY_CUE_KIND: Final = "habit.daily_cue"
MISSED_DAY_KIND: Final = "habit.missed_day"


@dataclass(frozen=True)
class Cue:
    kind: Literal["daily_cue", "missed_day"]
    event_id: str
    course_id: UUID
    day: date
    plan: Literal["normal", "two_minute"]
    minutes: int | None
    cue_time: str
    place: str
    stack: str | None


class Notifier(Protocol):
    async def notify(self, conn: AsyncConnection, user_id: UUID, cue: Cue) -> None: ...


class _Noop:
    """Writes nothing: a cue row is still produced (FR-HABIT-6), but no delivery work is queued."""

    async def notify(self, conn: AsyncConnection, user_id: UUID, cue: Cue) -> None:
        return None


NOOP: Final[Notifier] = _Noop()


class EventsNotifier:
    """Production's Notifier (FR-HABIT-10): one `habit.daily_cue` or `habit.missed_day` event on `conn`, then
    SRV-NOTIFY's fan-out of that event. A raise rolls the cue row, the event and the delivery rows back
    together."""

    async def notify(self, conn: AsyncConnection, user_id: UUID, cue: Cue) -> None:
        start = datetime.combine(cue.day, time.fromisoformat(cue.cue_time), tzinfo=ZONE)
        payload = {
            "course_id": str(cue.course_id),  # the payload is strict JSON (SRV-EVENTS FR-EVENTS-40)
            "day": cue.day.isoformat(),
            "plan": cue.plan,
            "minutes": cue.minutes,
            "cue_time": cue.cue_time,
            "place": cue.place,
            "stack": cue.stack,
            "until": (start + WINDOW).astimezone(UTC).isoformat(),
        }
        kind = DAILY_CUE_KIND if cue.kind == "daily_cue" else MISSED_DAY_KIND
        event_id = await append(conn, kind, payload, owner_id=user_id)
        await fanout(conn, event_id=event_id)
