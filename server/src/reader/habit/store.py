"""Habit persistence helpers."""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from .days import STUDY_KINDS


async def studied_days(conn: AsyncConnection, owner_id: UUID, course_id: UUID,
                       start: date, end: date) -> set[date]:
    rows = await conn.execute(text("""SELECT DISTINCT (recorded_at AT TIME ZONE 'Asia/Dubai')::date AS day
        FROM learner_events WHERE owner_id=:owner AND course_id=:course AND kind = ANY(:kinds)
        AND (recorded_at AT TIME ZONE 'Asia/Dubai')::date BETWEEN :start AND :end"""),
        {"owner": owner_id, "course": course_id, "kinds": list(STUDY_KINDS), "start": start, "end": end})
    return {row.day for row in rows}


async def delete_habit_data(conn: AsyncConnection, owner_id: UUID) -> None:
    await conn.execute(text("DELETE FROM habit_intentions WHERE owner_id=:owner"), {"owner": owner_id})
    await conn.execute(text("DELETE FROM habit_entries WHERE owner_id=:owner"), {"owner": owner_id})
    await conn.execute(text("DELETE FROM habit_cues WHERE owner_id=:owner"), {"owner": owner_id})
