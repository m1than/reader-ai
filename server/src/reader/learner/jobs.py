"""SRV-LEARNER's job kinds (FR-LEARNER-22; SRV-EVENTS KIND_MODULES): `learner.diagnose`, the template
diagnosis of one ended session with its route actions (FR-LEARNER-11..13), and `learner.idle`, the periodic
idle end (FR-LEARNER-8)."""

from __future__ import annotations

import hashlib
import json
import logging
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Final

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection

from reader import blobs
from reader.jobs.model import JobContext, JobKind
from reader.kb import store as kb_store
from reader.learner import store
from reader.learner.rules import Rules, item_label, render
from reader.learner.serve import cut, guaranteed_item, pool, review_order
from reader.learner.state import day_of, replay
from reader.lessons import store as lessons
from reader.lessons.store import GradedItem, RevisionItems

log = logging.getLogger("reader.learner")
DIAGNOSE_MAX_ATTEMPTS: Final = 3
DIAGNOSE_TIMEOUT_S: Final = 60.0
IDLE_TIMEOUT_S: Final = 120.0
IDLE_KEY_RETENTION_S: Final = 86_400
RETRYABLE_SQLSTATES: Final = frozenset({"40P01", "40001"})  # deadlock detected, serialization failure
DayBudget = Callable[[uuid.UUID, date], int | None]


class Retryable(Exception):
    """A deadlock or serialization failure met by the diagnose handler: the job is retried (FR-LEARNER-22)."""


def _sqlstate(error: BaseException) -> str | None:
    for candidate in (getattr(error, "orig", None), getattr(getattr(error, "orig", None), "__cause__", None)):
        code = getattr(candidate, "sqlstate", None) or getattr(candidate, "pgcode", None)
        if isinstance(code, str):
            return code
    return None


def retryable(error: DBAPIError) -> BaseException:
    """`Retryable` for a DBAPIError whose driver error is SQLSTATE 40P01 or 40001; else the error itself."""
    if _sqlstate(error) in RETRYABLE_SQLSTATES:
        return Retryable(_sqlstate(error))
    return error


@dataclass(frozen=True)
class Counts:
    events: int
    statements: int
    routes: int


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _no_budget(course: uuid.UUID, day: date) -> int | None:
    del course, day
    return None


def _label(revision: RevisionItems | None, cell: str, item: str) -> str:
    """L<ordinal>.<1-based index among the revision's graded items> (FR-LEARNER-12)."""
    if revision is None:
        return item_label(0, 0)
    index = next((n for n, it in enumerate(revision.items, 1) if (it.cell_id, it.item_id) == (cell, item)), 0)
    return item_label(revision.ordinal, index)


async def _persisted_statement(
    conn: AsyncConnection, owner: uuid.UUID, rule: str, concept: str, events: Any
) -> str | None:
    """FR-LEARNER-11: the id of an existing diagnosis of the same learner, rule, concept and sorted event ids,
    whatever its rules_version (so a rules deploy reuses it and its routes); None for a new transition."""
    wanted = sorted(str(e) for e in events)
    found = await conn.execute(
        text("SELECT id, events FROM diagnoses WHERE owner_id = :o AND rule = :r AND concept = :k"),
        {"o": owner, "r": rule, "k": concept},
    )
    for statement, stored in found.all():
        if sorted(str(e) for e in stored) == wanted:
            return str(statement)
    return None


async def _routes(
    conn: AsyncConnection,
    blobs_root: Path,
    owner: uuid.UUID,
    course_owner: uuid.UUID,
    statement: str,
    concept: str,
    course: uuid.UUID,
    statement_day: date,
    rules: Rules,
    registry: Any,
    day_budget: DayBudget,
) -> int:
    review, recheck = rules.review, rules.recheck

    def weight(item: GradedItem) -> int:  # FR-LEARNER-27: the answer type's minutes, else minutes_per_item
        return review.minutes_by_type.get(item.item.answer_type or "", review.minutes_per_item)

    items = await lessons.graded_items(conn, blobs_root, course_owner, course)
    ordered = review_order(pool(items, await store.answered(conn, owner), registry, concept, "review"))
    chosen = ordered[: review.max_items]  # FR-LEARNER-13: the guaranteed item leads, then max_items truncates
    per_day = await store.minutes_per_day(conn, course)
    if per_day is not None:  # the review list is cut by the minutes left after the re-checks (FR-LEARNER-27)
        chosen = cut(chosen, per_day - recheck.cap * review.minutes_per_item, weight)
    optional = True
    if chosen:
        for offset in range(1, review.no_free_days + 1):
            free = day_budget(course, statement_day + timedelta(days=offset))
            if free is not None and free >= weight(guaranteed_item(chosen)):
                chosen, optional = cut(chosen, free, weight), False
                break
    offered_from = statement_day + timedelta(days=recheck.min_days)
    rows: list[tuple[str, str, int | None, bool]] = []
    if chosen:
        rows.append(("review", store.items_json(chosen), sum(weight(g) for g in chosen), optional))
    rows.append(("recall", "[]", None, False))
    written = 0
    for action, items_value, minutes, opt in rows:
        done = await conn.execute(
            text(
                "INSERT INTO learner_routes (owner_id, id, statement_id, action, course_id, concepts, items,"
                " minutes, optional, rules_version, offered_from)"
                " VALUES (:o, :i, :s, :a, :c, CAST(:k AS text[]), CAST(:items AS jsonb), :m, :opt, :v, :f)"
                " ON CONFLICT (owner_id, id) DO NOTHING"
            ),
            {
                "o": owner,
                "i": _sha([statement, action]),
                "s": statement,
                "a": action,
                "c": course,
                "k": [concept],
                "items": items_value,
                "m": minutes,
                "opt": opt,
                "v": rules.rules_version,
                "f": offered_from,
            },
        )
        written += done.rowcount
    return written


async def diagnose(
    conn: AsyncConnection,
    blobs_root: Path,
    owner_id: uuid.UUID,
    session_id: uuid.UUID,
    day_budget: DayBudget = _no_budget,
    rules: Rules = store.RULES,
) -> Counts:
    """FR-LEARNER-11: statements for the session's transitions, then FR-LEARNER-13's routes; a rerun writes
    nothing new. Reads no client free data, prose, notes or tutor data; calls no model."""
    started = time.monotonic()
    await store.lock(conn, owner_id)
    end_seq = (
        await conn.execute(
            text(
                "SELECT seq FROM learner_events WHERE owner_id = :o AND session_id = :s"
                " AND kind = 'session_end'"
            ),
            {"o": owner_id, "s": session_id},
        )
    ).scalar()
    counts = Counts(0, 0, 0)
    registry_version = 0
    if end_seq is not None:
        start = await store.session(conn, owner_id, session_id)
        assert start is not None  # noqa: S101 (a session_end row implies its session_start)
        course_owner = await store.content_owner(conn, start.course_id)
        registry = await kb_store.load(conn, course_owner)
        registry_version = registry.version
        rows = [r for r in await store.load_rows(conn, owner_id, course_owner) if r.seq <= end_seq]
        state = replay(rows, rules, registry)
        by_id = {r.id: r for r in rows}
        revisions: dict[tuple[uuid.UUID, str], RevisionItems | None] = {}
        statements = routes = 0
        for t in state.transitions:
            if t.session_id != session_id:
                continue
            cited = await conn.execute(
                text(
                    "SELECT id, course_id, lesson_id, revision_sha256, cell_id, item_id"
                    " FROM learner_events WHERE owner_id = :o AND id = ANY(:e)"
                ),
                {"o": owner_id, "e": list(t.events)},
            )
            info = {r["id"]: r for r in cited.mappings().all()}
            labels = []
            for event_id in sorted(t.events, key=lambda i: by_id[i].seq):
                r = info[event_id]
                key = (r["lesson_id"], r["revision_sha256"])
                if key not in revisions:
                    revisions[key] = await lessons.graded_items_of(conn, blobs_root, course_owner, *key)
                labels.append(_label(revisions[key], r["cell_id"], r["item_id"]))
            cause = info[t.cause]
            revision = revisions[(cause["lesson_id"], cause["revision_sha256"])]
            language = (revision.language if revision else None) or rules.default_language
            values: dict[str, Any] = {
                "label": registry.concepts.get(t.concept, t.concept),
                "count": len(t.events),
                "items": ", ".join(labels),
            }
            body = render(
                rules,
                t.rule,
                language,
                {k: v for k, v in values.items() if k in rules.templates[t.rule].placeholders},
            )
            route_action = "review" if t.rule.startswith("gap.") else None
            statement = await _persisted_statement(conn, owner_id, t.rule, t.concept, t.events)
            if statement is None:  # FR-LEARNER-11: a genuinely new transition gets the current rules_version's id
                statement = _sha([t.rule, t.concept, sorted(str(e) for e in t.events), rules.rules_version])
                done = await conn.execute(
                    text(
                        "INSERT INTO diagnoses (owner_id, id, session_id, course_id, rule, concept, events,"
                        " rules_version, registry_version, route_action, language, text)"
                        " VALUES (:o, :i, :s, :c, :r, :k, CAST(:e AS uuid[]), :v, :g, :a, :l, :t)"
                        " ON CONFLICT (owner_id, id) DO NOTHING"
                    ),
                    {
                        "o": owner_id,
                        "i": statement,
                        "s": session_id,
                        "c": cause["course_id"],
                        "r": t.rule,
                        "k": t.concept,
                        "e": list(t.events),
                        "v": rules.rules_version,
                        "g": registry.version,
                        "a": route_action,
                        "l": language,
                        "t": body,
                    },
                )
                statements += done.rowcount
            if route_action == "review":
                routes += await _routes(
                    conn,
                    blobs_root,
                    owner_id,
                    course_owner,
                    statement,
                    t.concept,
                    cause["course_id"],
                    day_of(by_id[t.cause].recorded_at, rules),
                    rules,
                    registry,
                    day_budget,
                )
        counts = Counts(len(rows), statements, routes)
    log.info(
        "learner.diagnose events=%d statements=%d routes=%d rules_version=%d registry_version=%d"
        " duration_ms=%d",
        counts.events,
        counts.statements,
        counts.routes,
        rules.rules_version,
        registry_version,
        int((time.monotonic() - started) * 1000),
    )
    return counts


# ---- kinds --------------------------------------------------------------------------------------------


class DiagnoseArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    owner_id: uuid.UUID
    session_id: uuid.UUID


class IdleArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slot: int


def idle_slot(moment: datetime, rules: Rules = store.RULES) -> Mapping[str, Any]:
    return {"slot": int(moment.timestamp()) // 60 // rules.idle_sweep_minutes}


def make_kinds(blobs_root: Path, rules: Rules = store.RULES) -> tuple[JobKind, ...]:
    async def handle_diagnose(args: DiagnoseArgs, conn: AsyncConnection, ctx: JobContext) -> None:
        del ctx
        try:
            await diagnose(conn, blobs_root, args.owner_id, args.session_id, rules=rules)
        except DBAPIError as error:
            raise retryable(error) from error

    async def handle_idle(args: IdleArgs, conn: AsyncConnection, ctx: JobContext) -> None:
        del args, conn, ctx
        from reader.jobs import running

        jobs = running()
        await store.end_idle(jobs.engine, jobs, rules=rules)

    return (
        JobKind(
            name="learner.diagnose",
            queue="learner",
            args=DiagnoseArgs,
            key=("owner_id", "session_id"),
            handler=handle_diagnose,
            max_attempts=DIAGNOSE_MAX_ATTEMPTS,
            transient=(Retryable,),
            timeout_s=DIAGNOSE_TIMEOUT_S,
            priority=0,
        ),
        JobKind(
            name="learner.idle",
            queue="learner",
            args=IdleArgs,
            key=("slot",),
            handler=handle_idle,
            max_attempts=1,
            transient=(),
            timeout_s=IDLE_TIMEOUT_S,
            priority=0,
            key_retention_s=IDLE_KEY_RETENTION_S,
            periodic=(f"*/{rules.idle_sweep_minutes} * * * *", lambda moment: idle_slot(moment, rules)),
        ),
    )


JOB_KINDS: Final = make_kinds(blobs.DEFAULT_ROOT)  # SRV-EVENTS KIND_MODULES (paired, FR-EVENTS-1)
