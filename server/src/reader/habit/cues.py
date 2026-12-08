"""Cue timing, selection and the cue runner of SRV-HABIT (FR-HABIT-6, INV-HABIT-2).

`due_cue` is the pure rule over one intention. `send_due` lists the candidates, then for each one rereads and
locks the current intention in its own transaction and applies the same rule to that version, so a value read
at listing time never enqueues. The notifier's writes commit with the cue row or not at all.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from time import perf_counter
from typing import Final, Literal, Protocol
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncEngine

from reader.habit import store
from reader.habit.notify import NOOP, Cue, Notifier
from reader.learner.store import minutes_per_day

log = logging.getLogger("reader.habit")
WINDOW: Final = timedelta(minutes=120)  # bounds.cue_window_minutes
TWO_MINUTES: Final = 2  # bounds.two_minute_minutes


class IntentionTimes(Protocol):
    cue_time: time
    started_on: date


@dataclass(frozen=True)
class DueCue:
    day: date
    kind: Literal["daily_cue", "missed_day"]
    plan: Literal["normal", "two_minute"]


def due_cue(
    intention: IntentionTimes, studied: set[date], sent: set[date], now: datetime, zone: ZoneInfo
) -> DueCue | None:
    """The cue of today or yesterday that is due at `now`, if any (FR-HABIT-6)."""
    local = now.astimezone(zone)
    for d in (local.date(), local.date() - timedelta(days=1)):
        if d < intention.started_on or d in sent or d in studied:
            continue
        due = datetime.combine(d, intention.cue_time, tzinfo=zone)
        if due <= local < due + WINDOW:
            before = d - timedelta(days=1)
            missed = intention.started_on < before and before not in studied
            return DueCue(d, "missed_day", "two_minute") if missed else DueCue(d, "daily_cue", "normal")
    return None


async def _enqueue(
    engine: AsyncEngine,
    owner: UUID,
    course: UUID,
    day: date,
    moment: datetime,
    notifier: Notifier,
    zone: ZoneInfo,
) -> bool:
    """One candidate in its own transaction: reread and lock the current intention, then decide again."""
    async with engine.begin() as conn:
        current = await store.lock_intention(conn, owner, course)
        if current is None:
            return False
        today = moment.astimezone(zone).date()
        due = due_cue(
            current,
            await store.studied_days(conn, owner, course, today - timedelta(days=2), today),
            await store.sent_days(conn, owner, course, today - timedelta(days=1), today),
            moment,
            zone,
        )
        if due is None or due.day != day:
            return False
        if not await store.insert_cue(conn, owner, course, due.day, due.kind, due.plan):
            return False
        minutes = TWO_MINUTES if due.plan == "two_minute" else await minutes_per_day(conn, course)
        cue = Cue(
            kind=due.kind,
            event_id=f"habit:{course}:{due.day.isoformat()}",
            course_id=course,
            day=due.day,
            plan=due.plan,
            minutes=minutes,
            cue_time=current.cue_time.strftime("%H:%M"),
            place=current.place,
            stack=current.stack,
        )
        await notifier.notify(conn, owner, cue)
        return True


async def send_due(engine: AsyncEngine, notifier: Notifier = NOOP, now: datetime | None = None) -> int:
    """Produce the due cues of every learner; returns the number of cue rows produced (FR-HABIT-6)."""
    started = perf_counter()
    zone = store.ZONE
    produced = failed = 0
    async with engine.connect() as conn:
        moment = now if now is not None else await store.db_now(conn)
        today = moment.astimezone(zone).date()
        candidates: list[tuple[UUID, UUID, date]] = []
        for row in await store.active_intentions(conn):
            due = due_cue(
                row,
                await store.studied_days(conn, row.owner_id, row.course_id, today - timedelta(days=2), today),
                await store.sent_days(conn, row.owner_id, row.course_id, today - timedelta(days=1), today),
                moment,
                zone,
            )
            if due is not None:
                candidates.append((row.owner_id, row.course_id, due.day))
    for owner, course, day in candidates:
        try:
            if await _enqueue(engine, owner, course, day, moment, notifier, zone):
                produced += 1
        except Exception:
            failed += 1  # counts only: the message of a failure may carry user text
    log.info("habit.cues sent=%d failed=%d duration_ms=%d", produced, failed,
             round((perf_counter() - started) * 1000))
    return produced
