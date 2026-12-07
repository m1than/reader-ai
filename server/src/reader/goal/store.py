"""SRV-GOAL storage: the learner lock (FR-GOAL-22), the current goal with read-time lesson validation
(FR-GOAL-13), the version body's validation (FR-GOAL-14) and deletion (FR-GOAL-19)."""

from __future__ import annotations

import datetime as dt
import importlib
import json
import re
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from . import versions
from .script import Script

NS_GOAL: Final = 0x5244474C  # "RDGL": the learner's goal lock (FR-GOAL-22)
# "module:function" names called by delete_goal_data with (conn, owner_id, course_id) (FR-GOAL-19); SRV-TUTOR
# FR-TUTOR-25 holds the tutor's `closing_question` values.
GOAL_TEXT_HOLDERS: tuple[str, ...] = ("reader.tutor.store:clear_closing_questions",)
PHRASING: Final = ("outcome", "why", "evidence", "experience", "obstacle", "if_then")
# C0 other than newline and tab, and lone surrogates (not encodable as UTF-8)
_CONTROL: Final = re.compile(r"[\x00-\x08\x0b-\x1f\ud800-\udfff]")


def plain_key(value: Any, max_chars: int) -> bool:
    """A key the learner supplies (a material id): 1..max_chars code points, no C0 control, no surrogate."""
    return isinstance(value, str) and 1 <= len(value) <= max_chars and not any(
        ord(c) < 0x20 or 0xD800 <= ord(c) <= 0xDFFF for c in value
    )
GOAL_COLUMNS: Final = (
    "id", "course_id", "material_id", "version", "supersedes", "state", "source", "goal_kind", "self_level",
    "focus_lessons", "skip_lessons", "consent_intake", "consent_tutor", "consent_compile", *PHRASING,
    "statement", "statement_draft", "statement_draft_source", "use_contexts", "created_at", "approved_at",
)


class GoalError(Exception):
    """A refusal with its HTTP status and code (SRV-GOAL `errors`)."""

    def __init__(self, status: int, code: str) -> None:
        super().__init__(code)
        self.status, self.code = status, code


def invalid() -> GoalError:
    return GoalError(400, "goal_invalid")


async def lock(conn: AsyncConnection, owner_id: uuid.UUID) -> None:
    """The learner lock: the first statement of every goal write transaction (FR-GOAL-22)."""
    await conn.execute(
        text("SELECT pg_advisory_xact_lock(:ns, hashtext(:o))"), {"ns": NS_GOAL, "o": str(owner_id)}
    )


def jsonb(value: Any) -> Any:
    """A jsonb column read through a text() query: the driver hands back the JSON text."""
    return json.loads(value) if isinstance(value, str) else value


# ---- text and body validation (FR-GOAL-5, FR-GOAL-14) ------------------------------------------------------


def clean(value: Any, max_chars: int, *, required: bool = False) -> str | None:
    """A learner string: None stays None (unless required); no NUL or C0 control but newline and tab; at most
    `max_chars` code points; a required one is trimmed and non-empty."""
    if value is None and not required:
        return None
    if not isinstance(value, str) or _CONTROL.search(value):
        raise invalid()
    if required:
        value = value.strip()
        if not value:
            raise invalid()
    if len(value) > max_chars:
        raise invalid()
    return str(value)


def lesson_ids(value: Any, max_items: int) -> list[uuid.UUID]:
    if not isinstance(value, list) or len(value) > max_items:
        raise invalid()
    out: list[uuid.UUID] = []
    for item in value:
        if not isinstance(item, str):
            raise invalid()
        try:
            parsed = uuid.UUID(item)
        except ValueError:
            raise invalid() from None
        out.append(parsed)
    if len(set(out)) != len(out):
        raise invalid()
    return out


def use_contexts(script: Script, value: Any) -> list[dict[str, str]]:
    """≤ use_contexts_max `{where, how}` strings, counted before a context with both empty is dropped."""
    f = script.fields
    if not isinstance(value, list) or len(value) > f.use_contexts_max:
        raise invalid()
    out: list[dict[str, str]] = []
    for item in value:
        if not isinstance(item, dict) or set(item) != {"where", "how"}:
            raise invalid()
        where, how = clean(item["where"], f.where_chars, ), clean(item["how"], f.how_chars)
        if where is None or how is None:
            raise invalid()
        if where or how:
            out.append({"where": where, "how": how})
    return out


def chip(script: Script, key: str, value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or value not in script.enum(key):
        raise invalid()
    return value


def body_values(script: Script, raw: Mapping[str, Any], *, partial: bool) -> dict[str, Any]:
    """FR-GOAL-14's version body, shape checks only: with `partial`, only the keys present are returned (the
    approve route keeps the draft's values for the rest); else every key, absent ones empty."""
    f = script.fields
    out: dict[str, Any] = {}

    def present(key: str) -> bool:
        return key in raw or not partial

    if present("statement"):
        out["statement"] = clean(raw.get("statement"), f.text_chars, required=True)
    for key in PHRASING:
        if present(key):
            out[key] = clean(raw.get(key), f.text_chars)
    if present("use_contexts"):
        out["use_contexts"] = use_contexts(script, raw.get("use_contexts", []))
    for key in ("goal_kind", "self_level"):
        if present(key):
            out[key] = chip(script, key, raw.get(key))
    if present("focus_lessons"):
        out["focus_lessons"] = lesson_ids(raw.get("focus_lessons", []), f.focus_lessons_max)
    if present("skip_lessons"):
        out["skip_lessons"] = lesson_ids(raw.get("skip_lessons", []), f.skip_lessons_max)
    return out


async def live_lessons(conn: AsyncConnection, owner_id: uuid.UUID, course_id: uuid.UUID) -> list[uuid.UUID]:
    """The course's lessons not deleted, by ordinal."""
    result = await conn.execute(
        text(
            "SELECT id FROM lessons WHERE course_id = :c AND owner_id = :o AND deleted_at IS NULL"
            " ORDER BY ordinal, id"
        ),
        {"c": course_id, "o": owner_id},
    )
    return [r[0] for r in result]


async def check_lessons(
    conn: AsyncConnection, owner_id: uuid.UUID, course_id: uuid.UUID, focus: Sequence[uuid.UUID],
    skip: Sequence[uuid.UUID],
) -> None:
    """Disjoint lessons of the course, not deleted (else 400 lesson_unknown); shapes are checked before."""
    live = set(await live_lessons(conn, owner_id, course_id))
    if set(focus) & set(skip) or not set(focus) | set(skip) <= live:
        raise GoalError(400, "lesson_unknown")


# ---- the course and the current goal (FR-GOAL-13) ----------------------------------------------------------


async def course_state(conn: AsyncConnection, owner_id: uuid.UUID, course_id: uuid.UUID) -> str | None:
    """'live', 'deleted' or None for a course that is not the learner's."""
    row = (
        await conn.execute(
            text("SELECT deleted_at FROM courses WHERE id = :c AND owner_id = :o"),
            {"c": course_id, "o": owner_id},
        )
    ).first()
    if row is None:
        return None
    return "live" if row[0] is None else "deleted"


async def live_course(conn: AsyncConnection, owner_id: uuid.UUID, course_id: uuid.UUID) -> None:
    if await course_state(conn, owner_id, course_id) != "live":
        raise GoalError(404, "course_unknown")


async def version_rows(
    conn: AsyncConnection, owner_id: uuid.UUID, course_id: uuid.UUID
) -> list[dict[str, Any]]:
    """The course's non-draft rows, highest version first."""
    result = await conn.execute(
        text(
            f"SELECT {', '.join(GOAL_COLUMNS)} FROM learner_goals"  # noqa: S608 - a fixed column list
            " WHERE owner_id = :o AND course_id = :c AND state <> 'draft' ORDER BY version DESC"
        ),
        {"o": owner_id, "c": course_id},
    )
    return [{**r, "use_contexts": jsonb(r["use_contexts"])} for r in result.mappings().all()]


@dataclass(frozen=True)
class Goal:
    """The current version with validated lesson ids (`dropped` counts the ids no longer valid)."""

    course_id: uuid.UUID
    version: int
    source: str
    statement: str
    outcome: str | None
    why: str | None
    evidence: str | None
    experience: str | None
    obstacle: str | None
    if_then: str | None
    use_contexts: tuple[Mapping[str, str], ...]
    goal_kind: str | None
    self_level: str | None
    focus_lessons: tuple[uuid.UUID, ...]
    skip_lessons: tuple[uuid.UUID, ...]
    consent_intake: bool
    consent_tutor: bool
    consent_compile: bool
    created_at: dt.datetime
    approved_at: dt.datetime
    dropped: int
    refocus: bool
    goal_id: uuid.UUID | None = None  # the version's row id (FR-GOAL-15, SRV-TUTOR FR-TUTOR-23 g)


def keep(ids: Iterable[uuid.UUID], live: set[uuid.UUID]) -> tuple[uuid.UUID, ...]:
    return tuple(i for i in ids if i in live)


async def current_goal(conn: AsyncConnection, owner_id: uuid.UUID, course_id: uuid.UUID) -> Goal | None:
    """The current goal of a live course of the learner, lesson ids validated at read time; else None."""
    if await course_state(conn, owner_id, course_id) != "live":
        return None
    row = versions.current(await version_rows(conn, owner_id, course_id))
    if row is None:
        return None
    live = set(await live_lessons(conn, owner_id, course_id))
    focus, skip = keep(row["focus_lessons"], live), keep(row["skip_lessons"], live)
    dropped = len(row["focus_lessons"]) - len(focus) + len(row["skip_lessons"]) - len(skip)
    return Goal(
        **{k: row[k] for k in (
            "version", "source", "statement", *PHRASING, "goal_kind", "self_level", "consent_intake",
            "consent_tutor", "consent_compile", "created_at", "approved_at",
        )},
        course_id=course_id, use_contexts=tuple(row["use_contexts"]), focus_lessons=focus, skip_lessons=skip,
        dropped=dropped, refocus=len(focus) < len(row["focus_lessons"]), goal_id=row["id"],
    )


# ---- deletion (FR-GOAL-19) ---------------------------------------------------------------------------------


async def delete_goal_data(
    conn: AsyncConnection, owner_id: uuid.UUID, course_id: uuid.UUID | None = None
) -> None:
    """In the caller's transaction: the learner's goal rows of the course (or of every course and every
    material draft), with their intakes, turns and calls by cascade, and re-asks; then each GOAL_TEXT_HOLDERS
    entry."""
    await lock(conn, owner_id)
    await conn.execute(text("SET LOCAL reader.goal_delete = 'on'"))
    if course_id is None:
        await conn.execute(text("DELETE FROM goal_reasks WHERE owner_id = :o"), {"o": owner_id})
        await conn.execute(text("DELETE FROM learner_goals WHERE owner_id = :o"), {"o": owner_id})
    else:
        params = {"o": owner_id, "c": course_id}
        await conn.execute(text("DELETE FROM goal_reasks WHERE owner_id = :o AND course_id = :c"), params)
        await conn.execute(text("DELETE FROM learner_goals WHERE owner_id = :o AND course_id = :c"), params)
    await conn.execute(text("SET LOCAL reader.goal_delete = 'off'"))
    for name in GOAL_TEXT_HOLDERS:
        module, function = name.split(":", 1)
        await getattr(importlib.import_module(module), function)(conn, owner_id, course_id)
