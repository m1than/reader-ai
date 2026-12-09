"""SRV-RECALL reads over SRV-LEARNER's log (read only) and the retention setting (FR-RECALL-4, -5, -6, -8).

Every query filters on the learner; the only table written is `recall_settings` (INV-RECALL-2)."""

from __future__ import annotations

import functools
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Final
from zoneinfo import ZoneInfo

import anyio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from reader.learner.rules import load as load_rules
from reader.learner.store import learner_state
from reader.lessons.store import graded_items
from reader.recall import cards as c

ZONE: Final = ZoneInfo(load_rules().day_zone)


@dataclass(frozen=True)
class CourseCards:
    day: date
    retention_percent: int
    cards: list[c.CardState]


@dataclass(frozen=True)
class RatingCounts:
    total: int
    again: int


async def db_now(conn: AsyncConnection) -> datetime:
    moment: datetime = (await conn.execute(text("SELECT now()"))).scalar_one()
    return moment


def day_bounds(first: date, last: date, zone: ZoneInfo = ZONE) -> tuple[datetime, datetime]:
    """The UTC instants of the zone's midnight starting `first` and the one ending `last`."""
    start = datetime.combine(first, time(0), tzinfo=zone).astimezone(UTC)
    end = datetime.combine(last + timedelta(days=1), time(0), tzinfo=zone).astimezone(UTC)
    return start, end


async def own_course(conn: AsyncConnection, owner: uuid.UUID, course: uuid.UUID) -> bool:
    """The learner's own course that is not deleted (v1: no sharing, ADR-0045)."""
    found = await conn.execute(
        text("SELECT 1 FROM courses WHERE id = :c AND owner_id = :o AND deleted_at IS NULL"),
        {"c": course, "o": owner},
    )
    return found.first() is not None


async def retention(conn: AsyncConnection, owner: uuid.UUID, course: uuid.UUID) -> int | None:
    value: int | None = (
        await conn.execute(
            text("SELECT retention_percent FROM recall_settings WHERE owner_id = :o AND course_id = :c"),
            {"o": owner, "c": course},
        )
    ).scalar()
    return value


async def set_retention(conn: AsyncConnection, owner: uuid.UUID, course: uuid.UUID, percent: int) -> None:
    await conn.execute(
        text(
            "INSERT INTO recall_settings (owner_id, course_id, retention_percent) VALUES (:o, :c, :p)"
            " ON CONFLICT (owner_id, course_id)"
            " DO UPDATE SET retention_percent = EXCLUDED.retention_percent, updated_at = clock_timestamp()"
        ),
        {"o": owner, "c": course, "p": percent},
    )


async def delete_retention(conn: AsyncConnection, owner: uuid.UUID, course: uuid.UUID) -> None:
    await conn.execute(
        text("DELETE FROM recall_settings WHERE owner_id = :o AND course_id = :c"), {"o": owner, "c": course}
    )


async def delete_recall_data(conn: AsyncConnection, owner: uuid.UUID) -> None:
    """Every `recall_settings` row of the learner, in the caller's transaction (FR-RECALL-8)."""
    await conn.execute(text("DELETE FROM recall_settings WHERE owner_id = :o"), {"o": owner})


async def _ratings(conn: AsyncConnection, owner: uuid.UUID, course: uuid.UUID) -> list[c.RatingRow]:
    found = await conn.execute(
        text(
            "SELECT seq, recorded_at, lesson_id, cell_id, detail->>'rating' AS rating FROM learner_events"
            " WHERE owner_id = :o AND course_id = :c AND kind = 'recall_rating' ORDER BY seq"
        ),
        {"o": owner, "c": course},
    )
    return [
        c.RatingRow(int(r.seq), r.recorded_at, r.lesson_id, str(r.cell_id), str(r.rating))
        for r in found
        if r.cell_id is not None and r.rating is not None
    ]


async def _routes(
    conn: AsyncConnection, owner: uuid.UUID, course: uuid.UUID
) -> tuple[list[c.RouteRow], set[str]]:
    routes = await conn.execute(
        text(
            "SELECT id, concepts, offered_from FROM learner_routes"
            " WHERE owner_id = :o AND course_id = :c AND action = 'recall'"
        ),
        {"o": owner, "c": course},
    )
    declined = await conn.execute(
        text(
            "SELECT route_id FROM learner_events"
            " WHERE owner_id = :o AND kind = 'decline' AND route_id IS NOT NULL"
        ),
        {"o": owner},
    )
    return (
        [c.RouteRow(str(r.id), tuple(r.concepts), r.offered_from) for r in routes],
        {str(r.route_id) for r in declined},
    )


async def course_cards(
    conn: AsyncConnection, blobs_root: Path, owner: uuid.UUID, course: uuid.UUID, now: datetime | None = None
) -> CourseCards:
    """Every card of the learner's own course (new ones without a due day), with today and the retention."""
    moment = now if now is not None else await db_now(conn)
    today = c.day_of(moment, ZONE)
    if not await own_course(conn, owner, course):
        return CourseCards(today, c.DEFAULT_RETENTION, [])
    items = await graded_items(conn, blobs_root, owner, course)
    ratings = await _ratings(conn, owner, course)
    routes, declined = await _routes(conn, owner, course)
    state, registry = await learner_state(conn, owner, owner)
    disputed = {concept for concept, cs in state.concepts.items() if cs.disputed is not None}
    percent = await retention(conn, owner, course) or c.DEFAULT_RETENTION
    work = functools.partial(
        c.build, items, ratings, routes, declined, disputed, registry, percent, today, ZONE
    )
    return CourseCards(today, percent, await anyio.to_thread.run_sync(work))


async def reviewed_on(conn: AsyncConnection, owner: uuid.UUID, course: uuid.UUID, day: date) -> int:
    """Distinct cards (lesson, cell) of the course the learner rated on `day` in the zone."""
    start, end = day_bounds(day, day)
    count: int = (
        await conn.execute(
            text(
                "SELECT count(DISTINCT (lesson_id, cell_id)) FROM learner_events WHERE owner_id = :o"
                " AND course_id = :c AND kind = 'recall_rating' AND recorded_at >= :s AND recorded_at < :e"
            ),
            {"o": owner, "c": course, "s": start, "e": end},
        )
    ).scalar_one()
    return count


async def rating_counts(
    conn: AsyncConnection, owner: uuid.UUID, course: uuid.UUID, first_day: date, last_day: date
) -> RatingCounts:
    """The learner's recall ratings of the course recorded on [first_day, last_day] in the zone (for
    SRV-HABIT)."""
    start, end = day_bounds(first_day, last_day)
    row = (
        await conn.execute(
            text(
                "SELECT count(*) AS total, count(*) FILTER (WHERE detail->>'rating' = 'again') AS again"
                " FROM learner_events WHERE owner_id = :o AND course_id = :c AND kind = 'recall_rating'"
                " AND recorded_at >= :s AND recorded_at < :e"
            ),
            {"o": owner, "c": course, "s": start, "e": end},
        )
    ).one()
    return RatingCounts(int(row.total), int(row.again))
