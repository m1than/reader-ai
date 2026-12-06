"""Export and import of goal versions (SRV-GOAL FR-GOAL-20; ADR-0017 amendment, ADR-0046 D6): every non-draft
row as JSON Lines, and its validated restore into a learner with no goal rows for the mapped courses."""

from __future__ import annotations

import datetime as dt
import json
import uuid
from collections.abc import Mapping
from typing import Any, Final

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from . import params
from .script import load
from .store import (
    GOAL_COLUMNS,
    PHRASING,
    GoalError,
    chip,
    clean,
    jsonb,
    lesson_ids,
    lock,
    plain_key,
    use_contexts,
)

EXPORTED: Final = tuple(c for c in GOAL_COLUMNS if c != "id")
_BOOLS: Final = ("consent_intake", "consent_tutor", "consent_compile")


class ImportRefused(ValueError):
    """A goals.jsonl line failed validation, or rows already exist for a mapped course; nothing was
    written."""


def _plain(value: Any) -> Any:
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, dt.datetime):
        return value.isoformat()
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


async def goals_jsonl(conn: AsyncConnection, owner_id: uuid.UUID) -> bytes:
    """Every non-draft row of the learner by (course_id, version): one object per line, every column but
    `owner_id` and `id`, keys sorted, UTF-8 without ASCII escaping, LF after each line."""
    result = await conn.execute(
        text(
            f"SELECT {', '.join(EXPORTED)} FROM learner_goals"  # noqa: S608 - a fixed column list
            " WHERE owner_id = :o AND state <> 'draft' ORDER BY course_id, version"
        ),
        {"o": owner_id},
    )
    lines = []
    for row in result.mappings().all():
        item = {k: _plain(jsonb(row[k]) if k == "use_contexts" else row[k]) for k in EXPORTED}
        lines.append(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n")
    return "".join(lines).encode("utf-8")


def _time(value: Any) -> dt.datetime:
    if not isinstance(value, str):
        raise ImportRefused("time")
    try:
        parsed = dt.datetime.fromisoformat(value)
    except ValueError:
        raise ImportRefused("time") from None
    if parsed.tzinfo is None:
        raise ImportRefused("time")
    return parsed


def _line(raw: Any) -> dict[str, Any]:
    """One exported line, validated as FR-GOAL-20 states (shapes only; ids are mapped afterwards)."""
    script = load()
    if not isinstance(raw, dict) or set(raw) != set(EXPORTED):
        raise ImportRefused("keys")
    state, version, supersedes = raw["state"], raw["version"], raw["supersedes"]
    if state not in ("approved", "withdrawn") or raw["source"] not in ("intake", "edit", "recheck"):
        raise ImportRefused("state")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ImportRefused("version")
    if supersedes is not None and (
        not isinstance(supersedes, int) or isinstance(supersedes, bool) or supersedes >= version
    ):
        raise ImportRefused("supersedes")
    material = raw["material_id"]
    if material is not None and not plain_key(material, params.MATERIAL_ID_CHARS):
        raise ImportRefused("material_id")
    if not all(isinstance(raw[k], bool) for k in _BOOLS):
        raise ImportRefused("consent")
    created = _time(raw["created_at"])
    approved = None if raw["approved_at"] is None else _time(raw["approved_at"])
    if (approved is not None) != (state == "approved"):
        raise ImportRefused("approved_at")
    if raw["statement_draft_source"] not in (None, "model", "template"):
        raise ImportRefused("statement_draft_source")
    course = raw["course_id"]
    try:
        course_id = uuid.UUID(course) if isinstance(course, str) else None
    except ValueError:
        course_id = None
    if course_id is None:
        raise ImportRefused("course_id")
    f = script.fields
    try:
        values = {
            "statement": clean(raw["statement"], f.text_chars, required=state == "approved"),
            **{k: clean(raw[k], f.text_chars) for k in PHRASING},
            "statement_draft": clean(raw["statement_draft"], f.text_chars),
            "use_contexts": use_contexts(script, raw["use_contexts"]),
            "goal_kind": chip(script, "goal_kind", raw["goal_kind"]),
            "self_level": chip(script, "self_level", raw["self_level"]),
            "focus_lessons": lesson_ids(raw["focus_lessons"], f.focus_lessons_max),
            "skip_lessons": lesson_ids(raw["skip_lessons"], f.skip_lessons_max),
        }
    except GoalError:
        raise ImportRefused("field") from None
    return {
        **values, "course_id": course_id, "material_id": material, "version": version,
        "supersedes": supersedes,
        "state": state, "source": raw["source"], "statement_draft_source": raw["statement_draft_source"],
        **{k: raw[k] for k in _BOOLS}, "created_at": created, "approved_at": approved,
    }


async def import_goals(
    conn: AsyncConnection, owner_id: uuid.UUID, data: bytes, course_map: Mapping[uuid.UUID, uuid.UUID],
    lesson_map: Mapping[uuid.UUID, uuid.UUID],
) -> None:
    """Restore exported lines into a learner with no goal rows for the mapped courses, under the learner
    lock; course and lesson ids through the maps (an unmapped lesson is dropped, an unmapped course skips the
    line)."""
    await lock(conn, owner_id)
    try:
        raw_lines = [json.loads(line) for line in data.decode("utf-8").splitlines() if line.strip()]
    except ValueError:
        raise ImportRefused("json") from None
    lines = [_line(raw) for raw in raw_lines]
    rows = []
    for line in lines:
        course = course_map.get(line["course_id"])
        if course is None:
            continue
        rows.append({
            **line, "course_id": course,
            "focus_lessons": [lesson_map[x] for x in line["focus_lessons"] if x in lesson_map],
            "skip_lessons": [lesson_map[x] for x in line["skip_lessons"] if x in lesson_map],
        })
    numbered = [(r["course_id"], r["version"]) for r in rows]
    if len(set(numbered)) != len(numbered):
        raise ImportRefused("a (course, version) pair twice")
    courses = sorted({r["course_id"] for r in rows})
    if courses:
        present = (
            await conn.execute(
                text("SELECT 1 FROM learner_goals WHERE owner_id = :o AND course_id = ANY(CAST(:c AS uuid[]))"
                     " LIMIT 1"),
                {"o": owner_id, "c": courses},
            )
        ).first()
        if present is not None:
            raise ImportRefused("rows exist for a mapped course")
    columns = [c for c in EXPORTED if c not in ("use_contexts", "focus_lessons", "skip_lessons")]
    for row in rows:
        await conn.execute(
            text(
                f"INSERT INTO learner_goals (owner_id, {', '.join(columns)}, use_contexts,"  # noqa: S608
                f" focus_lessons, skip_lessons) VALUES (:owner_id, {', '.join(':' + c for c in columns)},"
                " CAST(:uc AS jsonb), CAST(:fl AS uuid[]), CAST(:sl AS uuid[]))"
            ),
            {"owner_id": owner_id, **{c: row[c] for c in columns}, "uc": json.dumps(row["use_contexts"]),
             "fl": row["focus_lessons"], "sl": row["skip_lessons"]},
        )
