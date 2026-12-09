"""Counts of a user's own data (SRV-EXPORT FR-EXPORT-8): the manifest's `counts` and the import's
comparison."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from typing import Final

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from . import parts

# The keys an import reproduces (each included part's keys are compared too).
RESTORED: Final = (
    "bookmarks",
    "courses",
    "goals",
    "learner_events",
    "lessons",
    "notes",
    "progress",
    "revisions",
    "stages",
)

# FR-EXPORT-2's owner boundary for learner events: the event's course and lesson both belong to the owner.
# Defined once: the archive's events.jsonl query and this count both use it, so they agree. Binds :o.
OWNED_EVENTS: Final = (
    "owner_id = :o AND (course_id, lesson_id) IN (SELECT c.id, l.id FROM courses c"
    " JOIN lessons l ON l.course_id = c.id AND l.owner_id = c.owner_id WHERE c.owner_id = :o)"
)

# FR-EXPORT-2's filters: owner_id on every table, and user_id too on the learner's own lesson rows.
_CORE_SQL: Final = text(
    "SELECT"  # noqa: S608 (the one concatenated part is the constant OWNED_EVENTS, not input)
    " (SELECT count(*) FROM courses WHERE owner_id = :o) AS courses,"
    " (SELECT count(*) FROM lessons WHERE owner_id = :o) AS lessons,"
    " (SELECT count(*) FROM lesson_revisions WHERE owner_id = :o) AS revisions,"
    " (SELECT count(*) FROM lesson_revision_stages WHERE owner_id = :o) AS stages,"
    " (SELECT count(*) FROM lesson_notes WHERE owner_id = :o AND user_id = :o) AS notes,"
    " (SELECT count(*) FROM lesson_bookmarks WHERE owner_id = :o AND user_id = :o) AS bookmarks,"
    " (SELECT count(*) FROM lesson_progress WHERE owner_id = :o AND user_id = :o) AS progress,"
    " (SELECT count(*) FROM learner_events WHERE " + OWNED_EVENTS + ") AS learner_events,"
    " (SELECT count(*) FROM learner_goals WHERE owner_id = :o AND state <> 'draft') AS goals,"
    " (SELECT count(*) FROM tutor_questions WHERE owner_id = :o AND cleared_at IS NULL) AS transcripts,"
    " (SELECT count(*) FROM uploads WHERE owner_id = :o) AS uploads"
)


async def core(conn: AsyncConnection, owner_id: uuid.UUID) -> dict[str, int]:
    row = (await conn.execute(_CORE_SQL, {"o": owner_id})).mappings().one()
    return {key: int(value) for key, value in row.items()}


async def of(
    conn: AsyncConnection, owner_id: uuid.UUID, available: Mapping[str, parts.Part] | None = None
) -> dict[str, int]:
    """The core counts plus `<part>.<key>` for each available part (all loadable parts when None)."""
    found = await core(conn, owner_id)
    for name, part in (parts.load()[0] if available is None else available).items():
        for key, value in (await part.counts(conn, owner_id)).items():
            found[f"{name}.{key}"] = value
    return found
