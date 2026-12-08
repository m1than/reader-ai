"""Export and restore of the learner log (SRV-LEARNER FR-LEARNER-17; ADR-0017): events as JSON Lines,
statements as escaped Markdown, and a restore into a learner with no events. SRV-EXPORT wires the archive."""

from __future__ import annotations

import json
import string
import uuid
from datetime import date, datetime
from typing import Any, Final

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from reader.learner import store

_EXPORTED: Final = (
    "id",
    "recorded_at",
    "kind",
    "session_id",
    "course_id",
    "lesson_id",
    "revision_sha256",
    "session_kind",
    "serve_id",
    "cell_id",
    "item_id",
    "cell_kind",
    "answer_type",
    "concepts",
    "outcome",
    "attempt",
    "served_as",
    "statement_id",
    "route_id",
    "detail",
    "diagram_id",  # FR-LEARNER-17: every column, the five diagram columns included (null where unset)
    "diagram_role",
    "diagram_roles",
    "rules_version",
    "registry_version",
)
_UUIDS: Final = frozenset({"id", "session_id", "course_id", "lesson_id", "serve_id"})
_PUNCTUATION: Final = frozenset(string.punctuation)


def _plain(value: Any) -> Any:
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    return value


async def events_jsonl(
    conn: AsyncConnection, owner_id: uuid.UUID, *, boundary: str = "owner_id = :o"
) -> bytes:
    """Every event of the learner in `seq` order. `boundary` is a SQL predicate over learner_events that binds
    `:o`; the archive passes its own owner boundary (SRV-EXPORT FR-EXPORT-2), the default is every row."""
    rows = await conn.execute(
        text(f"SELECT {', '.join(_EXPORTED)} FROM learner_events WHERE {boundary} ORDER BY seq"),  # noqa: S608
        {"o": owner_id},
    )
    lines = [
        json.dumps(
            {k: _plain(v) for k, v in r.items()}, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        )
        + "\n"
        for r in rows.mappings().all()
    ]
    return "".join(lines).encode("utf-8")


def escape(value: str) -> str:
    """CommonMark backslash escapes for every ASCII punctuation character, one line, no leading space."""
    flat = " ".join(value.split())
    return "".join("\\" + ch if ch in _PUNCTUATION else ch for ch in flat)


async def diagnoses_md(conn: AsyncConnection, owner_id: uuid.UUID) -> bytes:
    rows = await conn.execute(
        text(
            "SELECT rule, concept, text, events FROM diagnoses WHERE owner_id = :o"
            " ORDER BY created_at DESC, id"
        ),
        {"o": owner_id},
    )
    parts = []
    for rule, concept, body, events in rows.all():
        cited = ", ".join(escape(str(e)) for e in events)
        parts.append(f"## {escape(rule)} · {escape(concept)}\n\n{escape(body)}\n\nEvents: {cited}\n\n")
    return "".join(parts).encode("utf-8")


async def import_events(conn: AsyncConnection, owner_id: uuid.UUID, data: bytes) -> None:
    """Restore a log into a learner with no events, keeping every exported column; refused otherwise."""
    await store.lock(conn, owner_id)
    has = (
        await conn.execute(text("SELECT 1 FROM learner_events WHERE owner_id = :o LIMIT 1"), {"o": owner_id})
    ).first()
    if has is not None:
        raise store.LearnerError("not_empty", 409)
    columns = ", ".join(_EXPORTED)
    params = ", ".join(
        "CAST(:detail AS jsonb)"
        if c == "detail"
        else "CAST(:diagram_roles AS jsonb)"
        if c == "diagram_roles"
        else "CAST(:concepts AS text[])"
        if c == "concepts"
        else "CAST(:recorded_at AS timestamptz)"
        if c == "recorded_at"
        else f":{c}"
        for c in _EXPORTED
    )
    sql = text(f"INSERT INTO learner_events (owner_id, {columns}) VALUES (:owner, {params})")  # noqa: S608
    for line in data.decode("utf-8").splitlines():
        if not line:
            continue
        row = json.loads(line)
        values = {c: row.get(c) for c in _EXPORTED}  # a line from before learner_0002 restores NULL
        for c in _UUIDS:
            values[c] = None if values[c] is None else uuid.UUID(values[c])
        values["recorded_at"] = datetime.fromisoformat(row["recorded_at"])
        values["detail"] = json.dumps(row.get("detail") or {}, ensure_ascii=False)
        if values["diagram_roles"] is not None:
            values["diagram_roles"] = json.dumps(values["diagram_roles"], ensure_ascii=False)
        await conn.execute(sql, {"owner": owner_id, **values})
