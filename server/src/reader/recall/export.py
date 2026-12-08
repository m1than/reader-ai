"""SRV-RECALL FR-RECALL-8: the learner's rated cards as RFC 4180 CSV, for SRV-EXPORT's archive (wiring
deferred)."""

from __future__ import annotations

import csv
import io
import uuid
from pathlib import Path
from typing import Final

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from reader.recall import store

HEADER: Final = (
    "course_id", "lesson_id", "cell_id", "concepts", "ratings", "lapses", "last_rated_at", "due", "stability",
    "difficulty", "retention_percent",
)


async def cards_csv(conn: AsyncConnection, blobs_root: Path, owner: uuid.UUID) -> bytes:
    """One row per rated card of each of the learner's non-deleted courses, by course id, ordinal, cell
    index."""
    courses = await conn.execute(
        text("SELECT id FROM courses WHERE owner_id = :o AND deleted_at IS NULL ORDER BY id::text"),
        {"o": owner},
    )
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(HEADER)
    for (course,) in courses.all():
        found = await store.course_cards(conn, blobs_root, owner, course)
        for card in sorted(found.cards, key=lambda x: (x.ordinal, x.cell_index)):
            if card.due_day is None or card.last_rated_at is None:
                continue  # a new card has no rating to export
            writer.writerow(
                (
                    course, card.lesson_id, card.cell_id, " ".join(card.concepts), card.ratings, card.lapses,
                    card.last_rated_at.isoformat(), card.due_day.isoformat(), card.stability,
                    card.difficulty, found.retention_percent,
                )
            )
    return out.getvalue().encode("utf-8")
