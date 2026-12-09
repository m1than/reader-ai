"""SRV-HABIT persistence: reads over SRV-LEARNER's log (read only), the three habit tables, and the
course check. Every query filters on the learner (INV-HABIT-3). The only tables written are the three of
FR-HABIT-1."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Final
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.engine import Row
from sqlalchemy.ext.asyncio import AsyncConnection

from reader.habit.days import STUDY_KINDS
from reader.learner.rules import load as load_rules

ZONE: Final = ZoneInfo(load_rules().day_zone)


def day_bounds(first: date, last: date) -> tuple[datetime, datetime]:
    """The UTC instants of the zone's midnight starting `first` and the one ending `last` (REF-HABIT-3)."""
    start = datetime.combine(first, time(0), tzinfo=ZONE).astimezone(UTC)
    end = datetime.combine(last + timedelta(days=1), time(0), tzinfo=ZONE).astimezone(UTC)
    return start, end


def local_day(moment: datetime) -> date:
    return moment.astimezone(ZONE).date()


async def db_now(conn: AsyncConnection) -> datetime:
    moment: datetime = (await conn.execute(text("SELECT now()"))).scalar_one()
    return moment


async def own_course(conn: AsyncConnection, owner_id: UUID, course_id: UUID) -> bool:
    """The learner's own course that is not deleted (v1: no sharing, ADR-0045)."""
    found = await conn.execute(
        text("SELECT 1 FROM courses WHERE id = :c AND owner_id = :o AND deleted_at IS NULL"),
        {"c": course_id, "o": owner_id},
    )
    return found.first() is not None


async def studied_days(
    conn: AsyncConnection, owner_id: UUID, course_id: UUID, start: date, end: date
) -> set[date]:
    """The days in [start, end] on which the learner studied the course (FR-HABIT-3)."""
    bounds_start, bounds_end = day_bounds(start, end)
    rows = await conn.execute(
        text(
            "SELECT recorded_at FROM learner_events WHERE owner_id = :o AND course_id = :c"
            " AND kind = ANY(:kinds) AND (kind <> 'answer' OR outcome IS DISTINCT FROM 'skipped')"
            " AND recorded_at >= :s AND recorded_at < :e"
        ),
        {"o": owner_id, "c": course_id, "kinds": list(STUDY_KINDS), "s": bounds_start, "e": bounds_end},
    )
    return {local_day(row.recorded_at) for row in rows}


async def session_starts(
    conn: AsyncConnection, owner_id: UUID, course_id: UUID, start: date, end: date
) -> list[datetime]:
    bounds_start, bounds_end = day_bounds(start, end)
    rows = await conn.execute(
        text(
            "SELECT recorded_at FROM learner_events WHERE owner_id = :o AND course_id = :c"
            " AND kind = 'session_start' AND recorded_at >= :s AND recorded_at < :e ORDER BY recorded_at"
        ),
        {"o": owner_id, "c": course_id, "s": bounds_start, "e": bounds_end},
    )
    return [row.recorded_at for row in rows]


async def session_started(conn: AsyncConnection, owner_id: UUID, course_id: UUID, session_id: UUID) -> bool:
    found = await conn.execute(
        text(
            "SELECT 1 FROM learner_events WHERE owner_id = :o AND course_id = :c AND session_id = :s"
            " AND kind = 'session_start'"
        ),
        {"o": owner_id, "c": course_id, "s": session_id},
    )
    return found.first() is not None


async def intention(conn: AsyncConnection, owner_id: UUID, course_id: UUID) -> Row[Any] | None:
    found = await conn.execute(
        text(
            "SELECT owner_id, course_id, cue_time, place, stack, obstacle, if_then, started_on"
            " FROM habit_intentions WHERE owner_id = :o AND course_id = :c"
        ),
        {"o": owner_id, "c": course_id},
    )
    return found.first()


async def upsert_intention(
    conn: AsyncConnection, owner_id: UUID, course_id: UUID, values: dict[str, Any], today: date
) -> Row[Any]:
    """Insert, or replace the texts and the cue time and keep `started_on` (FR-HABIT-2)."""
    row = await conn.execute(
        text(
            "INSERT INTO habit_intentions (owner_id, course_id, cue_time, place, stack, obstacle, if_then,"
            " started_on) VALUES (:o, :c, :cue_time, :place, :stack, :obstacle, :if_then, :today)"
            " ON CONFLICT (owner_id, course_id) DO UPDATE SET cue_time = EXCLUDED.cue_time,"
            " place = EXCLUDED.place, stack = EXCLUDED.stack, obstacle = EXCLUDED.obstacle,"
            " if_then = EXCLUDED.if_then, updated_at = clock_timestamp()"
            " RETURNING owner_id, course_id, cue_time, place, stack, obstacle, if_then, started_on"
        ),
        {"o": owner_id, "c": course_id, "today": today, **values},
    )
    return row.one()


async def active_intentions(conn: AsyncConnection) -> list[Row[Any]]:
    """Every intention of a live course, every learner (the cue runner's candidate list, FR-HABIT-6)."""
    rows = await conn.execute(
        text(
            "SELECT i.owner_id, i.course_id, i.cue_time, i.place, i.stack,"
            " i.obstacle, i.if_then, i.started_on"
            " FROM habit_intentions i JOIN courses c ON c.id = i.course_id AND c.owner_id = i.owner_id"
            " WHERE c.deleted_at IS NULL ORDER BY i.owner_id, i.course_id"
        )
    )
    return list(rows.all())


async def lock_intention(conn: AsyncConnection, owner_id: UUID, course_id: UUID) -> Row[Any] | None:
    """The current intention of a live course, row-locked for the rest of the transaction."""
    found = await conn.execute(
        text(
            "SELECT i.owner_id, i.course_id, i.cue_time, i.place, i.stack,"
            " i.obstacle, i.if_then, i.started_on"
            " FROM habit_intentions i JOIN courses c ON c.id = i.course_id AND c.owner_id = i.owner_id"
            " WHERE i.owner_id = :o AND i.course_id = :c AND c.deleted_at IS NULL FOR UPDATE"
        ),
        {"o": owner_id, "c": course_id},
    )
    return found.first()


async def sent_days(
    conn: AsyncConnection, owner_id: UUID, course_id: UUID, start: date, end: date
) -> set[date]:
    rows = await conn.execute(
        text(
            "SELECT day FROM habit_cues WHERE owner_id = :o AND course_id = :c AND day BETWEEN :s AND :e"
        ),
        {"o": owner_id, "c": course_id, "s": start, "e": end},
    )
    return {row.day for row in rows}


async def insert_cue(
    conn: AsyncConnection, owner_id: UUID, course_id: UUID, day: date, kind: str, plan: str
) -> bool:
    """The cue row, once per (learner, course, day); True when this call inserted it."""
    result = await conn.execute(
        text(
            "INSERT INTO habit_cues (owner_id, course_id, day, kind, plan)"
            " SELECT owner_id, course_id, :day, :kind, :plan FROM habit_intentions"
            " WHERE owner_id = :o AND course_id = :c ON CONFLICT DO NOTHING"
        ),
        {"o": owner_id, "c": course_id, "day": day, "kind": kind, "plan": plan},
    )
    return bool(result.rowcount == 1)


async def cue_count(conn: AsyncConnection, owner_id: UUID, course_id: UUID, start: date, end: date) -> int:
    count: int = (
        await conn.execute(
            text(
                "SELECT count(*) FROM habit_cues WHERE owner_id = :o AND course_id = :c"
                " AND day BETWEEN :s AND :e"
            ),
            {"o": owner_id, "c": course_id, "s": start, "e": end},
        )
    ).scalar_one()
    return count


async def entry(conn: AsyncConnection, owner_id: UUID, entry_id: UUID) -> Row[Any] | None:
    found = await conn.execute(
        text(
            "SELECT id, course_id, session_id, interactions, elapsed_ms FROM habit_entries"
            " WHERE owner_id = :o AND id = :id"
        ),
        {"o": owner_id, "id": entry_id},
    )
    return found.first()


async def insert_entry(conn: AsyncConnection, owner_id: UUID, values: dict[str, Any]) -> None:
    """Raises IntegrityError when the id or the session is taken; the caller decides (FR-HABIT-8)."""
    await conn.execute(
        text(
            "INSERT INTO habit_entries (owner_id, id, course_id, session_id, interactions, elapsed_ms)"
            " VALUES (:o, :id, :c, :s, :interactions, :elapsed_ms)"
        ),
        {"o": owner_id, **values},
    )


async def entry_measures(conn: AsyncConnection, owner_id: UUID, course_id: UUID) -> list[tuple[int, int]]:
    rows = await conn.execute(
        text("SELECT interactions, elapsed_ms FROM habit_entries WHERE owner_id = :o AND course_id = :c"),
        {"o": owner_id, "c": course_id},
    )
    return [(row.interactions, row.elapsed_ms) for row in rows]


async def delete_course_habit(conn: AsyncConnection, owner_id: UUID, course_id: UUID) -> None:
    """The intention (its cues by cascade) and the entries of one course, deleted or not (FR-HABIT-9)."""
    await conn.execute(
        text("DELETE FROM habit_intentions WHERE owner_id = :o AND course_id = :c"),
        {"o": owner_id, "c": course_id},
    )
    await conn.execute(
        text("DELETE FROM habit_entries WHERE owner_id = :o AND course_id = :c"),
        {"o": owner_id, "c": course_id},
    )


async def delete_habit_data(conn: AsyncConnection, owner_id: UUID) -> None:
    await conn.execute(text("DELETE FROM habit_intentions WHERE owner_id=:owner"), {"owner": owner_id})
    await conn.execute(text("DELETE FROM habit_entries WHERE owner_id=:owner"), {"owner": owner_id})
    await conn.execute(text("DELETE FROM habit_cues WHERE owner_id=:owner"), {"owner": owner_id})
