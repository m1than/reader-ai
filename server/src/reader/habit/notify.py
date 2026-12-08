"""The Notifier port of SRV-HABIT (FR-HABIT-5, ADR-0010 Notifications).

Port contract, normative for every implementation: `notify` performs no external I/O and writes only through
`conn` (an outbox row or a job key carrying `event_id` as the delivery idempotency key). Delivery happens
after the commit, in SRV-NOTIFY's jobs. `notify` runs inside the transaction that records the cue, so a raise
rolls the cue back.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Final, Literal, Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection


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
