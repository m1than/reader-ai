"""The learner log and its write paths (SRV-LEARNER FR-LEARNER-3..8, -14..18, -21): sessions with their
serve schedule, posted events, session ends (route and idle), offered routes and deletion. Every write path
takes the learner lock first in its transaction."""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Final, Protocol

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from reader.kb import store as kb_store
from reader.kb.registry import Registry
from reader.learner import contract, grading, ids
from reader.learner.rules import Rules, load
from reader.learner.serve import ItemKey, schedule
from reader.learner.serve import role as diagram_role
from reader.learner.state import NEW, Row, State, as_row, canonical, concept_state, day_of, replay
from reader.lessons import store as lessons
from reader.lessons.access import can_open
from reader.lessons.schema import Item
from reader.lessons.store import GradedItem

# pg_advisory_xact_lock(namespace, hashtext(owner)): one writer per learner ("RDLE"); distinct from every
# other two-int namespace in server/src (FR-LEARNER-21).
NS_LEARNER: Final = 0x52444C45
log = logging.getLogger("reader.learner.store")
EVENTS_PER_SESSION: Final = 2000
DIAGNOSE_KIND: Final = "learner.diagnose"
RULES: Final = load()

_COLUMNS: Final = (
    "id",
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
    "diagram_id",
    "diagram_role",
    "diagram_roles",
    "rules_version",
    "registry_version",
)
_ROW_SQL: Final = (
    "SELECT id, seq, recorded_at, kind, session_id, session_kind, cell_kind, answer_type, concepts, outcome,"
    " attempt, served_as, statement_id FROM learner_events"
)


class LearnerError(Exception):
    """A refusal; `code` is fixed text from the spec's errors, `status` its HTTP status."""

    def __init__(self, code: str, status: int = 400) -> None:
        super().__init__(code)
        self.code = code
        self.status = status


class KeyInserter(Protocol):
    async def insert_key(self, conn: AsyncConnection, kind_name: str, args: Mapping[str, Any]) -> str: ...


@dataclass(frozen=True)
class Session:
    id: uuid.UUID
    kind: str
    course_id: uuid.UUID
    lesson_id: uuid.UUID
    revision_sha256: str
    route_id: str | None
    ended: bool


async def lock(conn: AsyncConnection, owner: uuid.UUID) -> None:
    await conn.execute(
        text("SELECT pg_advisory_xact_lock(:ns, hashtext(:o))"), {"ns": NS_LEARNER, "o": str(owner)}
    )


async def _now(conn: AsyncConnection) -> datetime:
    moment: datetime = (await conn.execute(text("SELECT clock_timestamp()"))).scalar_one()
    return moment


async def today(conn: AsyncConnection, rules: Rules = RULES) -> date:
    return day_of(await _now(conn), rules)


async def insert(conn: AsyncConnection, owner: uuid.UUID, values: Mapping[str, Any]) -> bool:
    """One learner_events row (insert-or-ignore on (owner, id)); `recorded_at` takes its default."""
    row = {c: values.get(c) for c in _COLUMNS}
    row["concepts"] = list(values.get("concepts") or ())
    row["detail"] = values.get("detail") or "{}"
    if values.get("diagram_roles") is not None:
        row["diagram_roles"] = json.dumps(values["diagram_roles"], sort_keys=True, separators=(",", ":"))
    names = ", ".join(_COLUMNS)
    params = ", ".join(
        "CAST(:detail AS jsonb)"
        if c == "detail"
        else "CAST(:diagram_roles AS jsonb)"
        if c == "diagram_roles"
        else "CAST(:concepts AS text[])"
        if c == "concepts"
        else f":{c}"
        for c in _COLUMNS
    )
    done = await conn.execute(
        text(
            f"INSERT INTO learner_events (owner_id, {names}) VALUES (:owner, {params})"  # noqa: S608 - fixed names
            " ON CONFLICT (owner_id, id) DO NOTHING"
        ),
        {"owner": owner, **row},
    )
    return done.rowcount == 1


async def load_rows(
    conn: AsyncConnection, owner: uuid.UUID, content_owner: uuid.UUID | None = None
) -> list[Row]:
    """The learner's rows in `seq` order; with `content_owner`, only those of that owner's courses."""
    if content_owner is None:
        sql, params = f"{_ROW_SQL} WHERE owner_id = :o ORDER BY seq", {"o": owner}
    else:
        sql = (
            f"{_ROW_SQL} WHERE owner_id = :o"  # noqa: S608 - a fixed column list
            " AND course_id IN (SELECT id FROM courses WHERE owner_id = :c) ORDER BY seq"
        )
        params = {"o": owner, "c": content_owner}
    return [as_row(r) for r in (await conn.execute(text(sql), params)).mappings().all()]


async def answered(conn: AsyncConnection, owner: uuid.UUID) -> dict[ItemKey, int]:
    """(lesson, cell, item) -> seq of the learner's most recent non-skipped answer or recall rating."""
    rows = await conn.execute(
        text(
            "SELECT lesson_id, cell_id, item_id, max(seq) FROM learner_events WHERE owner_id = :o"
            " AND (kind = 'recall_rating' OR (kind = 'answer' AND outcome <> 'skipped'))"
            " GROUP BY lesson_id, cell_id, item_id"
        ),
        {"o": owner},
    )
    return {(r[0], r[1], r[2]): int(r[3]) for r in rows.all()}


async def content_owner(conn: AsyncConnection, course: uuid.UUID) -> uuid.UUID:
    owner: uuid.UUID = (
        await conn.execute(text("SELECT owner_id FROM courses WHERE id = :c"), {"c": course})
    ).scalar_one()
    return owner


async def learner_state(
    conn: AsyncConnection, owner: uuid.UUID, course_owner: uuid.UUID, rules: Rules = RULES
) -> tuple[State, Registry]:
    registry = await kb_store.load(conn, course_owner)
    return replay(await load_rows(conn, owner, course_owner), rules, registry), registry


async def session(conn: AsyncConnection, owner: uuid.UUID, session_id: uuid.UUID) -> Session | None:
    row = (
        await conn.execute(
            text(
                "SELECT s.session_kind, s.course_id, s.lesson_id, s.revision_sha256, s.route_id,"
                " EXISTS (SELECT 1 FROM learner_events e WHERE e.owner_id = s.owner_id"
                " AND e.session_id = s.session_id AND e.kind = 'session_end') AS ended"
                " FROM learner_events s WHERE s.owner_id = :o AND s.session_id = :s"
                " AND s.kind = 'session_start'"
            ),
            {"o": owner, "s": session_id},
        )
    ).first()
    if row is None:
        return None
    return Session(session_id, row[0], row[1], row[2], row[3], row[4], bool(row[5]))


async def _lesson_deleted(conn: AsyncConnection, lesson: uuid.UUID) -> bool:
    deleted = (
        await conn.execute(
            text(
                "SELECT l.deleted_at IS NOT NULL OR c.deleted_at IS NOT NULL FROM lessons l"
                " JOIN courses c ON c.id = l.course_id WHERE l.id = :l"
            ),
            {"l": lesson},
        )
    ).scalar()
    return deleted is not False


async def _revision_item(
    conn: AsyncConnection,
    blobs_root: Path,
    course_owner: uuid.UUID,
    lesson: uuid.UUID,
    sha: str,
    cell: str,
    item: str,
) -> GradedItem | None:
    revision = await lessons.graded_items_of(conn, blobs_root, course_owner, lesson, sha)
    if revision is None:
        return None
    for it in revision.items:
        if it.cell_id == cell and it.item_id == item:
            return GradedItem(lesson, revision.ordinal, sha, it)
    return None


async def minutes_per_day(conn: AsyncConnection, course: uuid.UUID) -> int | None:
    found = (
        await conn.execute(
            text("SELECT minutes_per_day FROM study_plans WHERE course_id = :c"), {"c": course}
        )
    ).scalar()
    return None if found is None else int(found)


# ---- routes offered (FR-LEARNER-16) ----------------------------------------------------------------------


async def _done(conn: AsyncConnection, owner: uuid.UUID, route: Mapping[str, Any]) -> bool:
    """Some review session from the route served at least one route item, and answered or rated every one."""
    keys = {(uuid.UUID(i["lesson_id"]), i["cell_id"], i["item_id"]) for i in route["items"]}
    sessions = await conn.execute(
        text(
            "SELECT session_id FROM learner_events WHERE owner_id = :o AND kind = 'session_start'"
            " AND route_id = :r"
        ),
        {"o": owner, "r": route["id"]},
    )
    for (sid,) in sessions.all():
        rows = (
            await conn.execute(
                text(
                    "SELECT kind, lesson_id, cell_id, item_id, outcome FROM learner_events"
                    " WHERE owner_id = :o AND session_id = :s"
                    " AND kind IN ('serve', 'answer', 'recall_rating')"
                ),
                {"o": owner, "s": sid},
            )
        ).all()
        served = {(r[1], r[2], r[3]) for r in rows if r[0] == "serve"} & keys
        answered_keys = {
            (r[1], r[2], r[3])
            for r in rows
            if r[0] == "recall_rating" or (r[0] == "answer" and r[4] != "skipped")
        }
        if served and served <= answered_keys:
            return True
    return False


async def offered_routes(
    conn: AsyncConnection,
    owner: uuid.UUID,
    *,
    course: uuid.UUID | None = None,
    route_id: str | None = None,
    rules: Rules = RULES,
) -> list[dict[str, Any]]:
    """The learner's review routes offered now: offered_from reached, not declined, not done, concept in gap
    and not disputed; oldest first."""
    clauses = [
        "r.owner_id = :o",
        "r.action = 'review'",
        "r.offered_from <= :today",
        "NOT EXISTS (SELECT 1 FROM learner_events e WHERE e.owner_id = r.owner_id AND e.kind = 'decline'"
        " AND e.route_id = r.id)",
    ]
    params: dict[str, Any] = {"o": owner, "today": await today(conn, rules)}
    if course is not None:
        clauses.append("r.course_id = :c")
        params["c"] = course
    if route_id is not None:
        clauses.append("r.id = :r")
        params["r"] = route_id
    where = " AND ".join(clauses)  # fixed clauses; values are bound parameters
    sql = f"SELECT r.* FROM learner_routes r WHERE {where} ORDER BY r.created_at, r.id"  # noqa: S608
    rows = (await conn.execute(text(sql), params)).mappings().all()
    out = []
    states: dict[uuid.UUID, tuple[State, Registry]] = {}
    for r in rows:
        route = dict(r)
        course_owner = await content_owner(conn, route["course_id"])
        if course_owner not in states:
            states[course_owner] = await learner_state(conn, owner, course_owner, rules)
        state, registry = states[course_owner]
        cs = concept_state(state, canonical(registry, route["concepts"][0]))
        if cs.state != "gap" or cs.disputed is not None or await _done(conn, owner, route):
            continue
        out.append(route)
    return out


# ---- sessions (FR-LEARNER-3, -4) ---------------------------------------------------------------------


def _served_json(row: Any) -> dict[str, Any]:
    return {
        "serve_id": str(row["id"]),
        "lesson_id": str(row["lesson_id"]),
        "revision_sha256": row["revision_sha256"],
        "cell_id": row["cell_id"],
        "item_id": row["item_id"],
        "served_as": row["served_as"],
    }


async def _session_body(conn: AsyncConnection, owner: uuid.UUID, start: Session) -> dict[str, Any]:
    stored = (
        await conn.execute(
            text(
                "SELECT diagram_roles, rules_version, registry_version FROM learner_events"
                " WHERE owner_id = :o AND session_id = :s AND kind = 'session_start'"
            ),
            {"o": owner, "s": start.id},
        )
    ).first()
    served = (
        (
            await conn.execute(
                text(
                    "SELECT id, lesson_id, revision_sha256, cell_id, item_id, served_as FROM learner_events"
                    " WHERE owner_id = :o AND session_id = :s AND kind = 'serve' ORDER BY seq"
                ),
                {"o": owner, "s": start.id},
            )
        )
        .mappings()
        .all()
    )
    return {
        "session_id": str(start.id),
        "session_kind": start.kind,
        "lesson_id": str(start.lesson_id),
        "revision_sha256": start.revision_sha256,
        "diagram_roles": None if stored is None or stored[0] is None else _jsonb(stored[0]),  # FR-LEARNER-3
        "rules_version": None if stored is None else stored[1],
        "registry_version": None if stored is None else stored[2],
        "served": [_served_json(r) for r in served],
    }


async def _diagram_roles(
    conn: AsyncConnection,
    blobs_root: Path,
    course_owner: uuid.UUID,
    lesson: uuid.UUID,
    sha256: str,
    state: State,
    registry: Registry,
    rules: Rules,
) -> dict[str, str]:
    """FR-LEARNER-25: the role of each diagram the pinned revision shows, from the replay at this open."""
    revision = await lessons.graded_items_of(conn, blobs_root, course_owner, lesson, sha256)
    if revision is None:
        return {}
    roles: dict[str, str] = {}
    for shown in revision.diagrams:
        concept = None if shown.concept is None else canonical(registry, shown.concept)
        cs = NEW if concept is None else concept_state(state, concept)
        roles[shown.diagram_id] = diagram_role(cs, concept is not None, bool(shown.blank), rules)
    return roles


async def _route_items(
    conn: AsyncConnection, blobs_root: Path, course_owner: uuid.UUID, items: Sequence[Mapping[str, Any]]
) -> list[GradedItem]:
    out = []
    for i in items:
        lesson = uuid.UUID(i["lesson_id"])
        if await _lesson_deleted(conn, lesson):
            continue
        found = await _revision_item(
            conn, blobs_root, course_owner, lesson, i["revision_sha256"], i["cell_id"], i["item_id"]
        )
        if found is not None:
            out.append(found)
    return out


async def open_session(
    conn: AsyncConnection,
    blobs_root: Path,
    owner: uuid.UUID,
    session_id: uuid.UUID,
    lesson_id: uuid.UUID | None,
    route_id: str | None,
    rules: Rules = RULES,
) -> tuple[int, dict[str, Any]]:
    """FR-LEARNER-3: (201, body) when opened, (200, body) for a retry; LearnerError otherwise."""
    await lock(conn, owner)
    existing = await session(conn, owner, session_id)
    if existing is not None:
        if existing.ended:
            raise LearnerError("session_ended", 409)
        same = (existing.kind == "lesson" and lesson_id == existing.lesson_id) or (
            existing.kind == "review" and route_id == existing.route_id
        )
        if not same:
            raise LearnerError("event_invalid", 409)
        return 200, await _session_body(conn, owner, existing)
    taken = (
        await conn.execute(
            text("SELECT 1 FROM learner_events WHERE owner_id = :o AND id = :i"),
            {"o": owner, "i": session_id},
        )
    ).first()
    if taken is not None:
        raise LearnerError("event_invalid", 409)
    route_items: list[GradedItem] | None = None
    if lesson_id is not None:
        sha = (
            await lessons.current_sha256(conn, lesson_id)
            if await can_open(conn, owner, str(lesson_id))
            else None
        )
        if sha is None:
            raise LearnerError("lesson_unknown", 404)
        course: uuid.UUID = (
            await conn.execute(text("SELECT course_id FROM lessons WHERE id = :l"), {"l": lesson_id})
        ).scalar_one()
        course_owner = await content_owner(conn, course)
        start_lesson, start_sha, kind = lesson_id, sha, "lesson"
    else:
        found = await offered_routes(conn, owner, route_id=route_id, rules=rules)
        if not found:
            raise LearnerError("route_unknown", 404)
        course = found[0]["course_id"]
        course_owner = await content_owner(conn, course)
        route_items = await _route_items(conn, blobs_root, course_owner, found[0]["items"])
        if not route_items:
            raise LearnerError("route_unknown", 404)
        start_lesson, start_sha, kind = route_items[0].lesson_id, route_items[0].sha256, "review"
    state, registry = await learner_state(conn, owner, course_owner, rules)
    course_items = await lessons.graded_items(conn, blobs_root, course_owner, course)
    plan = schedule(
        state,
        rules,
        registry,
        course_items,
        await answered(conn, owner),
        await today(conn, rules),
        route_items,
        await minutes_per_day(conn, course) if route_items is not None else None,
    )
    roles = (
        {}
        if route_items is not None
        else await _diagram_roles(
            conn, blobs_root, course_owner, start_lesson, start_sha, state, registry, rules
        )
    )
    await insert(
        conn,
        owner,
        {
            "id": session_id,
            "kind": "session_start",
            "session_id": session_id,
            "course_id": course,
            "lesson_id": start_lesson,
            "revision_sha256": start_sha,
            "session_kind": kind,
            "route_id": route_id,
            "diagram_roles": roles,
            "rules_version": rules.rules_version,
            "registry_version": registry.version,
        },
    )
    for g, served_as in plan:
        it = g.item
        await insert(
            conn,
            owner,
            {
                "id": ids.serve_id(owner, session_id, g.lesson_id, it.cell_id, it.item_id),
                "kind": "serve",
                "session_id": session_id,
                "course_id": course,
                "lesson_id": g.lesson_id,
                "revision_sha256": g.sha256,
                "cell_id": it.cell_id,
                "item_id": it.item_id,
                "cell_kind": it.cell_kind,
                "answer_type": it.answer_type,
                "concepts": it.concepts,
                "served_as": served_as,
            },
        )
    opened = await session(conn, owner, session_id)
    assert opened is not None  # noqa: S101 (inserted above)
    return 201, await _session_body(conn, owner, opened)


# ---- events (FR-LEARNER-5, -6, -14, -15) -------------------------------------------------------------


@dataclass(frozen=True)
class _Target:
    lesson_id: uuid.UUID
    sha256: str
    item: Item
    served_as: str


async def _address(
    conn: AsyncConnection,
    blobs_root: Path,
    owner: uuid.UUID,
    start: Session,
    course_owner: uuid.UUID,
    event: contract.Event,
    item_id: str,
) -> _Target:
    cell = str(event.get("cell_id"))
    serve_sql = (
        "SELECT id, lesson_id, revision_sha256, cell_id, item_id, served_as FROM learner_events"
        " WHERE owner_id = :o AND session_id = :s AND kind = 'serve'"
    )
    serve = None
    if event.get("serve_id") is not None:
        serve = (
            await conn.execute(
                text(serve_sql + " AND id = :i"),
                {"o": owner, "s": start.id, "i": uuid.UUID(event.get("serve_id"))},
            )
        ).first()
        if serve is None or (serve[3], serve[4]) != (cell, item_id):
            raise contract.Refused("item_unknown")
    else:
        serve = (
            await conn.execute(
                text(serve_sql + " AND lesson_id = :l AND cell_id = :c AND item_id = :t"),
                {"o": owner, "s": start.id, "l": start.lesson_id, "c": cell, "t": item_id},
            )
        ).first()
    if serve is not None:
        found = await _revision_item(conn, blobs_root, course_owner, serve[1], serve[2], cell, item_id)
        served_as = str(serve[5])
    elif start.kind == "lesson":
        found = await _revision_item(
            conn, blobs_root, course_owner, start.lesson_id, start.revision_sha256, cell, item_id
        )
        served_as = "in_lesson"
    else:
        found = None
    if found is None:
        raise contract.Refused("item_unknown")
    return _Target(found.lesson_id, found.sha256, found.item, served_as)


def _result(event_id: object, status: str, **extra: Any) -> dict[str, Any]:
    return {"id": event_id, "status": status, **{k: v for k, v in extra.items() if v is not None}}


def _graph_outcome(item: Item, event: contract.Event) -> tuple[str, dict[str, Any]]:
    """FR-LEARNER-6: a graph answer against the item's key; the response and its counts for `detail`."""
    if item.graph is None or event.get("self_verdict") is not None:
        raise contract.Refused("event_invalid")
    if event.response is not None and not isinstance(event.response, list):
        raise contract.Refused("event_invalid")
    nodes, key = item.graph
    graded = grading.grade_graph(key, nodes, event.response)
    if graded.refused is not None or graded.outcome is None:
        raise contract.Refused("event_invalid")
    response = sorted({(a, b) for a, b in event.response or []})
    detail = {
        "response": [list(p) for p in response],
        "missing": graded.missing,
        "reversed": graded.reversed,
        "extra": graded.extra,
    }
    return graded.outcome, detail


async def _diagram(
    conn: AsyncConnection,
    blobs_root: Path,
    owner: uuid.UUID,
    start: Session,
    course_owner: uuid.UUID,
    event: contract.Event,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """FR-LEARNER-26: the columns a diagram event copies from its session and item, and its detail counts."""
    if start.kind == "review":
        raise contract.Refused("event_invalid")
    if await _lesson_deleted(conn, start.lesson_id):
        raise contract.Refused("lesson_unknown")
    cell, diagram = str(event.get("cell_id")), str(event.get("diagram_id"))
    revision = await lessons.graded_items_of(
        conn, blobs_root, course_owner, start.lesson_id, start.revision_sha256
    )
    entry = None
    if revision is not None:
        entry = next((d for d in revision.diagrams if (d.cell_id, d.diagram_id) == (cell, diagram)), None)
    versions = (
        await conn.execute(
            text(
                "SELECT diagram_roles, rules_version, registry_version FROM learner_events"
                " WHERE owner_id = :o AND session_id = :s AND kind = 'session_start'"
            ),
            {"o": owner, "s": start.id},
        )
    ).first()
    if versions is None or versions[0] is None:  # no session_start, or an old one with NULL roles
        raise contract.Refused("item_unknown")
    role = _jsonb(versions[0]).get(diagram)
    if entry is None or role is None:  # not shown by the pinned revision, or no role for it
        raise contract.Refused("item_unknown")
    values: dict[str, Any] = {
        "cell_id": cell,
        "concepts": (entry.concept,) if entry.concept else (),
        "diagram_id": diagram,
        "diagram_role": role,
        "rules_version": versions[1],
        "registry_version": versions[2],
    }
    if event.kind == "diagram_shown":
        return values, {}
    if role not in ("completion", "draw"):
        raise contract.Refused("event_invalid")
    nodes = set(entry.nodes)
    pairs = {(a, b) for a, b in event.get("pairs")}
    if any(a not in nodes or b not in nodes or a == b for a, b in pairs):
        raise contract.Refused("event_invalid")
    hidden = [(src, dst, rel) for edge, src, dst, rel in entry.edges if role == "draw" or edge in entry.blank]
    counts = grading.grade_drawn(hidden, sorted(pairs))
    return values, {
        "pairs": [list(p) for p in sorted(pairs)],
        "missing": counts.missing,
        "reversed": counts.reversed,
        "extra": counts.extra,
    }


def _jsonb(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str) else value


async def post_event(
    conn: AsyncConnection, blobs_root: Path, owner: uuid.UUID, event: contract.Event
) -> dict[str, Any]:
    """FR-LEARNER-5: one parsed event under the learner lock; contract.Refused for a per-item refusal."""
    await lock(conn, owner)
    diagram = str(event.get("diagram_id")) if event.kind in contract.DIAGRAM_KINDS else None
    event_id: uuid.UUID | None
    if diagram is not None:  # FR-LEARNER-26: the tuple finds the stored row, also after an import
        found = await conn.execute(
            text(
                "SELECT id FROM learner_events WHERE owner_id = :o AND session_id = :s AND kind = :k"
                " AND diagram_id = :d"
            ),
            {"o": owner, "s": event.session_id, "k": event.kind, "d": diagram},
        )
        row_id = found.scalar()
        if row_id is not None:
            return _result(str(row_id), "duplicate")
        event_id = ids.diagram_event_id(owner, event.session_id, event.kind, diagram)
    else:
        event_id = event.id
        stored = (
            await conn.execute(
                text(
                    "SELECT outcome, attempt, served_as FROM learner_events WHERE owner_id = :o AND id = :i"
                ),
                {"o": owner, "i": event_id},
            )
        ).first()
        if stored is not None:
            return _result(
                str(event_id), "duplicate", outcome=stored[0], attempt=stored[1], served_as=stored[2]
            )
    start = await session(conn, owner, event.session_id)
    if start is None:
        raise contract.Refused("session_unknown")
    if start.ended:
        raise contract.Refused("session_ended")
    count = (
        await conn.execute(
            text("SELECT count(*) FROM learner_events WHERE owner_id = :o AND session_id = :s"),
            {"o": owner, "s": start.id},
        )
    ).scalar_one()
    if count >= EVENTS_PER_SESSION:
        raise contract.Refused("session_full")
    course_owner = await content_owner(conn, start.course_id)
    extra_detail: dict[str, Any] = {}
    values: dict[str, Any] = {
        "id": event_id,
        "kind": event.kind,
        "session_id": start.id,
        "course_id": start.course_id,
        "lesson_id": start.lesson_id,
        "revision_sha256": start.revision_sha256,
    }
    if event.kind in ("answer", "recall_rating"):
        item_id = str(event.get("item_id") or event.get("cell_id"))
        target = await _address(conn, blobs_root, owner, start, course_owner, event, item_id)
        if await _lesson_deleted(conn, target.lesson_id):
            raise contract.Refused("lesson_unknown")
        it = target.item
        wanted = ("recall",) if event.kind == "recall_rating" else ("diagnostic", "check")
        if it.cell_kind not in wanted:
            raise contract.Refused("item_unknown")
        values.update(
            lesson_id=target.lesson_id,
            revision_sha256=target.sha256,
            cell_id=it.cell_id,
            item_id=it.item_id,
            cell_kind=it.cell_kind,
            answer_type=it.answer_type,
            concepts=it.concepts,
            served_as=target.served_as,
            serve_id=None if event.get("serve_id") is None else uuid.UUID(event.get("serve_id")),
        )
        if event.kind == "answer":
            if it.answer_type == "graph":
                outcome, extra_detail = _graph_outcome(it, event)
            else:
                verdict = event.get("self_verdict")
                outcome = grading.grade(str(it.answer_type), it.answer, event.response, verdict)
            values["outcome"] = outcome
            if outcome != "skipped":
                earlier = (
                    await conn.execute(
                        text(
                            "SELECT count(*) FROM learner_events WHERE owner_id = :o AND session_id = :s"
                            " AND kind = 'answer' AND lesson_id = :l AND cell_id = :c AND item_id = :t"
                            " AND outcome <> 'skipped'"
                        ),
                        {"o": owner, "s": start.id, "l": target.lesson_id, "c": it.cell_id, "t": it.item_id},
                    )
                ).scalar_one()
                values["attempt"] = int(earlier) + 1
    elif event.kind == "lab_run":
        if await _lesson_deleted(conn, start.lesson_id):
            raise contract.Refused("lesson_unknown")
        values["cell_id"] = event.get("cell_id")
    elif event.kind == "dispute":
        concept = (
            await conn.execute(
                text("SELECT concept FROM diagnoses WHERE owner_id = :o AND id = :i"),
                {"o": owner, "i": event.get("statement_id")},
            )
        ).scalar()
        if concept is None:
            raise contract.Refused("statement_unknown")
        values.update(statement_id=event.get("statement_id"), concepts=(concept,))
    elif event.kind in contract.DIAGRAM_KINDS:
        copied, extra_detail = await _diagram(conn, blobs_root, owner, start, course_owner, event)
        values.update(copied)
    else:
        route = (
            await conn.execute(
                text("SELECT 1 FROM learner_routes WHERE owner_id = :o AND id = :i"),
                {"o": owner, "i": event.get("route_id")},
            )
        ).first()
        if route is None:
            raise contract.Refused("route_unknown")
        values["route_id"] = event.get("route_id")
    detail = json.dumps(
        {**contract.detail_of(event), **extra_detail},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    if len(detail) > contract.DETAIL_BYTES:
        raise contract.Refused("detail_too_large")
    values["detail"] = detail.decode("utf-8")
    await insert(conn, owner, values)
    return _result(
        str(event_id),
        "inserted",
        outcome=values.get("outcome"),
        attempt=values.get("attempt"),
        served_as=values.get("served_as"),
    )


# ---- ends (FR-LEARNER-7, -8) -------------------------------------------------------------------------


async def end_session(
    conn: AsyncConnection, jobs: KeyInserter, owner: uuid.UUID, session_id: uuid.UUID
) -> bool:
    """True when this call wrote the session_end row (and, as its last statement, the diagnose key)."""
    await lock(conn, owner)
    start = await session(conn, owner, session_id)
    if start is None:
        raise LearnerError("session_unknown", 404)
    if start.ended:
        return False
    await insert(
        conn,
        owner,
        {
            "id": ids.session_end_id(owner, session_id),
            "kind": "session_end",
            "session_id": session_id,
            "course_id": start.course_id,
            "lesson_id": start.lesson_id,
            "revision_sha256": start.revision_sha256,
        },
    )
    await jobs.insert_key(conn, DIAGNOSE_KIND, {"owner_id": str(owner), "session_id": str(session_id)})
    return True


_IDLE_SQL: Final = (
    "SELECT s.owner_id, s.session_id FROM learner_events s WHERE s.kind = 'session_start'"
    " AND NOT EXISTS (SELECT 1 FROM learner_events e WHERE e.owner_id = s.owner_id"
    " AND e.session_id = s.session_id AND e.kind = 'session_end')"
    " AND (SELECT max(n.recorded_at) FROM learner_events n WHERE n.owner_id = s.owner_id"
    " AND n.session_id = s.session_id)"
    " < COALESCE(CAST(:now AS timestamptz), now()) - make_interval(hours => :h)"
)


async def idle_sessions(
    engine: AsyncEngine, now: datetime | None, rules: Rules = RULES
) -> list[tuple[Any, Any]]:
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(_IDLE_SQL + " ORDER BY s.seq"), {"now": now, "h": rules.idle_end_hours}
        )
        return [(r[0], r[1]) for r in rows.all()]


async def end_listed(
    engine: AsyncEngine,
    jobs: KeyInserter,
    listed: Sequence[tuple[Any, Any]],
    now: datetime | None,
    rules: Rules = RULES,
) -> int:
    """Each listed session in its own transaction: lock, re-read under the lock, end it only if still idle.
    A failure ends that session's transaction only; the next tick lists it again."""
    ended = 0
    for owner, session_id in listed:
        try:
            async with engine.begin() as conn:
                await lock(conn, owner)
                still = (
                    await conn.execute(
                        text(_IDLE_SQL + " AND s.owner_id = :o AND s.session_id = :s"),
                        {"now": now, "h": rules.idle_end_hours, "o": owner, "s": session_id},
                    )
                ).first()
                if still is not None and await end_session(conn, jobs, owner, session_id):
                    ended += 1
        except Exception as failure:  # one session never blocks the others; code-only log (FR-LEARNER-20)
            log.warning("learner.idle end_failed error=%s", type(failure).__name__)
    return ended


async def end_idle(
    engine: AsyncEngine, jobs: KeyInserter, now: datetime | None = None, rules: Rules = RULES
) -> int:
    return await end_listed(engine, jobs, await idle_sessions(engine, now, rules), now, rules)


# ---- deletion (FR-LEARNER-18) ------------------------------------------------------------------------


async def delete_learner_data(conn: AsyncConnection, owner: uuid.UUID) -> None:
    """In the caller's transaction: the learner's statements (routes by cascade), events and diagnose keys."""
    await lock(conn, owner)
    await conn.execute(text("SET LOCAL reader.learner_delete = 'on'"))
    await conn.execute(text("DELETE FROM diagnoses WHERE owner_id = :o"), {"o": owner})
    await conn.execute(text("DELETE FROM learner_events WHERE owner_id = :o"), {"o": owner})
    await conn.execute(text("SET LOCAL reader.learner_delete = 'off'"))
    await conn.execute(
        text("DELETE FROM job_keys WHERE kind = :k AND args->>'owner_id' = :o"),
        {"k": DIAGNOSE_KIND, "o": str(owner)},
    )


def items_json(items: Sequence[GradedItem]) -> str:
    return json.dumps(
        [
            {
                "lesson_id": str(g.lesson_id),
                "revision_sha256": g.sha256,
                "cell_id": g.item.cell_id,
                "item_id": g.item.item_id,
            }
            for g in items
        ]
    )
