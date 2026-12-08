"""SRV-PIPELINE G1 and G2 (FR-PIPELINE-34..37), with the recovery and snapshot rules (FR-PIPELINE-38..42).

Owner only: every entry point takes the owner's id, and a course, proposal, run or lesson that is not the
owner's is `not_found` (the routes answer 404). Log lines carry ids and counts only (INV-PIPELINE-4).
"""

from __future__ import annotations

import json
import logging
import uuid
from collections import defaultdict
from collections.abc import Awaitable, Callable
from decimal import Decimal
from typing import Any, Final

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from reader.agent import ledger
from reader.jobs import audit, idempotency_key
from reader.pipeline import runs, sectors
from reader.pipeline import signals as signals_mod
from reader.pipeline.courses import lock_course
from reader.pipeline.errors import PipelineError

log = logging.getLogger("reader.pipeline")

PROPOSALS_LISTED: Final = 20  # bounds.proposals_listed
JOB: Final = "pipeline.sectors"

# FR-PIPELINE-42 test seam: awaited once after the first ledger read of a per-lesson cost request (None in
# production). A test commits a settlement from another connection here and checks that the response omits it.
after_first_ledger_read: Callable[[], Awaitable[None]] | None = None

# FR-AGENT-9's settled rows plus open reserves, as SRV-AGENT's `ledger` sums them, grouped by run and task.
_SPENT_BY_RUN_TASK: Final = (
    "SELECT s.run_id, s.task, coalesce(sum(s.settled_usd) FILTER (WHERE s.kind = 'settle'), 0)"
    " + coalesce(sum(s.usd) FILTER (WHERE s.kind = 'reserve' AND NOT EXISTS"
    " (SELECT 1 FROM agent_spend c WHERE c.reservation_id = s.id)), 0)"
    " FROM agent_spend s WHERE s.run_id = ANY(CAST(:ids AS uuid[])) GROUP BY s.run_id, s.task"
)


def _iso(value: Any) -> str | None:
    return None if value is None else value.isoformat()


async def _course_gate(
    conn: AsyncConnection, owner: uuid.UUID, course: uuid.UUID, *, active: bool, lock: bool
) -> None:
    """A foreign, missing or deleted course is `not_found`; with `active`, an archived one is
    `lesson_inactive`."""
    select = "SELECT deleted_at IS NOT NULL, archived_at IS NOT NULL FROM courses"
    sql = select + " WHERE id = :c AND owner_id = :o" + (" FOR UPDATE" if lock else "")
    row = (await conn.execute(text(sql), {"c": course, "o": owner})).first()
    if row is None or row[0]:
        raise PipelineError("not_found")
    if active and row[1]:
        raise PipelineError("lesson_inactive")


async def _plan_course(conn: AsyncConnection, owner: uuid.UUID, course: uuid.UUID) -> str | None:
    value = await conn.scalar(
        text(
            "SELECT p.plan_course_id FROM course_plans p JOIN lessons l ON l.id = p.lesson_id"
            " WHERE l.course_id = :c AND p.owner_id = :o LIMIT 1"
        ),
        {"c": course, "o": owner},
    )
    return None if value is None else str(value)


async def _membership(conn: AsyncConnection, owner: uuid.UUID, course: uuid.UUID) -> set[str]:
    """FR-PIPELINE-40: the plan lessons whose lesson is not deleted."""
    rows = await conn.execute(
        text(
            "SELECT p.plan_lesson_id FROM course_plans p JOIN lessons l ON l.id = p.lesson_id"
            " WHERE l.course_id = :c AND p.owner_id = :o AND l.deleted_at IS NULL"
        ),
        {"c": course, "o": owner},
    )
    return {str(r[0]) for r in rows}


async def _job_exists(conn: AsyncConnection, proposal: uuid.UUID) -> bool:
    found = await conn.scalar(
        text("SELECT 1 FROM job_keys WHERE kind = :k AND args->>'proposal_id' = :p"),
        {"k": JOB, "p": str(proposal)},
    )
    return found is not None


async def withdraw_open(conn: AsyncConnection, proposal: uuid.UUID) -> int:
    """FR-PIPELINE-39: a POST's replacement withdraws a drafting or proposed row, and only those. Returns the
    number of rows changed."""
    result = await conn.execute(
        text(
            "UPDATE sector_proposals SET status = 'withdrawn', decided_at = now()"
            " WHERE id = :p AND status IN ('drafting', 'proposed')"
        ),
        {"p": proposal},
    )
    return int(result.rowcount)


async def set_decision(conn: AsyncConnection, proposal: uuid.UUID, status: str) -> int:
    """FR-PIPELINE-39: a decision sets `approved` or `rejected`, and only from `proposed`. Returns the number
    of rows changed."""
    result = await conn.execute(
        text(
            "UPDATE sector_proposals SET status = :s, decided_at = now()"
            " WHERE id = :p AND status = 'proposed'"
        ),
        {"s": status, "p": proposal},
    )
    return int(result.rowcount)


async def _enqueue(jobs: Any, proposal: uuid.UUID) -> None:
    """After the committing transaction. A failure is logged; the next read recovers the drafting row."""
    try:
        await jobs.enqueue(JOB, {"proposal_id": str(proposal)})
    except Exception:
        log.warning("sectors_enqueue_failed proposal=%s", proposal)


async def _state(jobs: Any, status: str, proposal: uuid.UUID) -> str:
    """FR-PIPELINE-35: `failed` for a drafting row whose job is dead. Called with no connection held: the job
    status read checks out its own."""
    if status != "drafting" or jobs is None:
        return status
    key = idempotency_key(jobs.catalog[JOB], {"proposal_id": str(proposal)})
    return "failed" if await jobs.job_status(JOB, key) == "dead" else status


async def _body(engine: AsyncEngine, jobs: Any, owner: uuid.UUID, proposal: uuid.UUID) -> dict[str, Any]:
    """The proposal's response body: the row and its spend on one connection, released before the job status
    is read (a request never holds two connections)."""
    async with engine.connect() as conn:
        row = (
            await conn.execute(
                text(
                    "SELECT status, sectors, outline_cut, created_at, decided_at, refused"
                    " FROM sector_proposals WHERE id = :p AND owner_id = :o"
                ),
                {"p": proposal, "o": owner},
            )
        ).first()
        if row is None:
            raise PipelineError("not_found")
        cost = await ledger.spent_on(conn, run_id=proposal)
    return {
        "id": str(proposal),
        "state": await _state(jobs, row[0], proposal),
        "sectors": row[1],
        "cost_usd": sectors.money(cost),
        "outline_cut": int(row[2]),
        "created_at": _iso(row[3]),
        "decided_at": _iso(row[4]),
        "refused": row[5],
    }


async def propose(engine: AsyncEngine, jobs: Any, owner: uuid.UUID, course: uuid.UUID) -> dict[str, Any]:
    """FR-PIPELINE-34: POST the course's proposal. Recovery (FR-PIPELINE-38) re-enqueues a drafting row
    whose job is absent instead of making another proposal."""
    async with engine.begin() as conn:
        await _course_gate(conn, owner, course, active=True, lock=False)
        plan = await _plan_course(conn, owner, course)
        if plan is None:
            raise PipelineError("no_plan")
        await lock_course(conn, owner, plan)
        # again, under the lock (FR-PIPELINE-34): an archive that committed while we waited
        await _course_gate(conn, owner, course, active=True, lock=True)
        open_row = (
            await conn.execute(
                text(
                    "SELECT id, status FROM sector_proposals WHERE course_id = :c"
                    " AND status IN ('drafting', 'proposed') FOR UPDATE"
                ),
                {"c": course},
            )
        ).first()
        if open_row is not None and open_row[1] == "drafting" and not await _job_exists(conn, open_row[0]):
            proposal = open_row[0]  # FR-PIPELINE-38 (a): the same proposal, its job re-enqueued below
        else:
            if open_row is not None:
                await withdraw_open(conn, open_row[0])
            proposal = uuid.uuid4()
            await conn.execute(
                text(
                    "INSERT INTO sector_proposals (id, owner_id, course_id, status, outline_cut, created_at)"
                    " VALUES (:p, :o, :c, 'drafting', 0, now())"
                ),
                {"p": proposal, "o": owner, "c": course},
            )
    await _enqueue(jobs, proposal)  # after the commit (FR-PIPELINE-34)
    return await _body(engine, jobs, owner, proposal)


async def sectors_view(engine: AsyncEngine, jobs: Any, owner: uuid.UUID, course: uuid.UUID) -> dict[str, Any]:
    """FR-PIPELINE-35: GET the approved taxonomy and the newest proposals. A drafting row with no job is
    re-enqueued here too (FR-PIPELINE-38)."""
    async with engine.begin() as conn:
        await _course_gate(conn, owner, course, active=True, lock=False)
        open_id = await conn.scalar(
            text("SELECT id FROM sector_proposals WHERE course_id = :c AND status = 'drafting'"),
            {"c": course},
        )
        reenqueue = open_id if open_id is not None and not await _job_exists(conn, open_id) else None
        approved = (
            await conn.execute(
                text(
                    "SELECT version, sectors, approved_at FROM course_sectors WHERE course_id = :c"
                    " ORDER BY version DESC LIMIT 1"
                ),
                {"c": course},
            )
        ).first()
        ids = [
            r[0]
            for r in await conn.execute(
                text(
                    "SELECT id FROM sector_proposals WHERE course_id = :c AND owner_id = :o"
                    " ORDER BY created_at DESC, id DESC LIMIT :n"
                ),
                {"c": course, "o": owner, "n": PROPOSALS_LISTED},
            )
        ]
        # WEB-AUTHORING revision of FR-PIPELINE-35: the current membership, in lessons.ordinal order.
        members = (
            await conn.execute(
                text(
                    "SELECT p.plan_lesson_id, l.id, l.title"
                    " FROM course_plans p JOIN lessons l ON l.id = p.lesson_id"
                    " WHERE l.course_id = :c AND p.owner_id = :o AND l.deleted_at IS NULL ORDER BY l.ordinal"
                ),
                {"c": course, "o": owner},
            )
        ).all()
    if reenqueue is not None:
        await _enqueue(jobs, reenqueue)
    proposals = [await _body(engine, jobs, owner, pid) for pid in ids]
    return {
        "approved": None
        if approved is None
        else {"version": int(approved[0]), "sectors": approved[1], "approved_at": _iso(approved[2])},
        "proposals": proposals,
        "lessons": [{"plan_lesson_id": m[0], "lesson_id": str(m[1]), "title": m[2]} for m in members],
    }


async def decide(engine: AsyncEngine, owner: uuid.UUID, proposal: uuid.UUID, approve: bool) -> dict[str, Any]:
    """FR-PIPELINE-35 and -41: approve (the next version) or reject (no version). Lock order: the course's
    advisory lock, the course row, the proposal row."""
    async with engine.begin() as conn:
        course = await conn.scalar(
            text("SELECT course_id FROM sector_proposals WHERE id = :p AND owner_id = :o"),
            {"p": proposal, "o": owner},
        )
        if course is None:
            raise PipelineError("not_found")
        plan = await _plan_course(conn, owner, course)
        if plan is None:
            raise PipelineError("not_found")
        await lock_course(conn, owner, plan)
        await _course_gate(conn, owner, course, active=True, lock=True)
        row = (
            await conn.execute(
                text("SELECT status, sectors FROM sector_proposals WHERE id = :p FOR UPDATE"), {"p": proposal}
            )
        ).first()
        if row is None:
            raise PipelineError("not_found")
        if row[0] == "drafting":
            raise PipelineError("proposal_not_ready")
        if row[0] != "proposed":
            raise PipelineError("proposal_decided")
        stored = {x for item in row[1] for x in item["lessons"]}
        if stored != await _membership(conn, owner, course):
            raise PipelineError("proposal_stale")
        version: int | None = None
        if approve:
            version = int(
                await conn.scalar(
                    text("SELECT coalesce(max(version), 0) + 1 FROM course_sectors WHERE course_id = :c"),
                    {"c": course},
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO course_sectors"
                    " (owner_id, course_id, version, sectors, proposal_id, approved_at)"
                    " VALUES (:o, :c, :v, CAST(:s AS jsonb), :p, now())"
                ),
                {
                    "o": owner,
                    "c": course,
                    "v": version,
                    "s": json.dumps(row[1], ensure_ascii=False),
                    "p": proposal,
                },
            )
        status = "approved" if approve else "rejected"
        if await set_decision(conn, proposal, status) != 1:  # checked under the row lock above
            raise PipelineError("proposal_decided")
        action = "sectors.approve" if approve else "sectors.reject"
        await audit.record(conn, owner, action, str(course), {"course_id": str(course)})
        log.info("sectors_decided proposal=%s approve=%s version=%s", proposal, approve, version)
    return await _body(engine, None, owner, proposal)


async def publish(engine: AsyncEngine, owner: uuid.UUID, run_id: uuid.UUID) -> dict[str, Any]:
    """FR-PIPELINE-36: owner's G2 publish. Idempotent when already published; no override."""
    async with engine.begin() as conn:
        lesson = await conn.scalar(
            text("SELECT lesson_id FROM compile_runs WHERE id = :r AND owner_id = :o"),
            {"r": run_id, "o": owner},
        )
        if lesson is None:
            raise PipelineError("not_found")
        # the locks first, then every check: a delete that commits meanwhile is seen (FR-PIPELINE-40)
        course = await conn.scalar(text("SELECT course_id FROM lessons WHERE id = :l"), {"l": lesson})
        plan = await _plan_course(conn, owner, course)
        if plan is not None:
            await lock_course(conn, owner, plan)
        await conn.execute(text("SELECT 1 FROM courses WHERE id = :c FOR UPDATE"), {"c": course})
        await conn.execute(text("SELECT 1 FROM lessons WHERE id = :l FOR UPDATE"), {"l": lesson})
        run = await runs.load_run(conn, run_id, owner)
        if run is None:
            raise PipelineError("not_found")
        await runs.lesson_gate(conn, owner, run.lesson_id, active=True)
        state = await runs.g2_state(conn, run)
        if state == "published":
            return _published(run)
        if state != "waiting":
            raise PipelineError(state or "not_finished")
        await conn.execute(
            text("UPDATE lessons SET published_sha256 = :f WHERE id = :l"),
            {"f": run.final_sha256, "l": run.lesson_id},
        )
        lesson = str(run.lesson_id)
        await audit.record(conn, owner, "lesson.publish", lesson, {"lesson_id": lesson})
        signals_mod.published(conn, owner, run.lesson_id, str(run.final_sha256))
        log.info("compile_publish run=%s lesson=%s", run.id, run.lesson_id)
        return _published(run)


def _published(run: runs.RunRow) -> dict[str, Any]:
    return {"lesson_id": str(run.lesson_id), "run_id": str(run.id), "published_sha256": run.final_sha256}


async def lesson_costs(engine: AsyncEngine, owner: uuid.UUID, lesson: uuid.UUID) -> dict[str, Any]:
    """FR-PIPELINE-37 and -42: one snapshot (REPEATABLE READ) covers the runs, the proposals and every ledger
    figure of the response."""
    async with engine.connect() as conn:
        await conn.execution_options(isolation_level="REPEATABLE READ")
        await runs.lesson_gate(conn, owner, lesson, active=False)
        course = await conn.scalar(
            text("SELECT course_id FROM lessons WHERE id = :l AND owner_id = :o"), {"l": lesson, "o": owner}
        )
        if course is None:
            raise PipelineError("not_found")
        run_rows = (
            await conn.execute(
                text(
                    "SELECT id, created_at FROM compile_runs WHERE lesson_id = :l AND owner_id = :o"
                    " ORDER BY created_at DESC, id DESC"
                ),
                {"l": lesson, "o": owner},
            )
        ).all()
        proposal_rows = (
            await conn.execute(
                text(
                    "SELECT id, status, created_at FROM sector_proposals"
                    " WHERE course_id = :c AND owner_id = :o"
                    " ORDER BY created_at DESC, id DESC"
                ),
                {"c": course, "o": owner},
            )
        ).all()
        ids = [r[0] for r in run_rows] + [r[0] for r in proposal_rows]
        ledger_rows = (await conn.execute(text(_SPENT_BY_RUN_TASK), {"ids": ids})).all()
        if after_first_ledger_read is not None:
            await after_first_ledger_read()
    by_run: dict[uuid.UUID, dict[str, Decimal]] = defaultdict(dict)
    for run_id, task, amount in ledger_rows:
        if Decimal(amount) != 0:
            by_run[run_id][task] = Decimal(amount)

    def totals(key: uuid.UUID) -> tuple[Decimal, dict[str, Decimal]]:
        return sum(by_run[key].values(), Decimal(0)), dict(by_run[key])

    lesson_total = Decimal(0)
    lesson_tasks: defaultdict[str, Decimal] = defaultdict(Decimal)
    runs_out = []
    for run_id, created in run_rows:
        total, tasks = totals(run_id)
        lesson_total += total
        for task, amount in tasks.items():
            lesson_tasks[task] += amount
        runs_out.append(
            {
                "run_id": str(run_id),
                "created_at": _iso(created),
                "spent_usd": sectors.money(total),
                "by_task": {t: sectors.money(a) for t, a in tasks.items()},
            }
        )
    return {
        "lesson_id": str(lesson),
        "spent_usd": sectors.money(lesson_total),
        "by_task": {t: sectors.money(a) for t, a in lesson_tasks.items()},
        "runs": runs_out,
        "sector_proposals": [
            {
                "proposal_id": str(pid),
                "state": status,
                "created_at": _iso(created),
                "spent_usd": sectors.money(totals(pid)[0]),
            }
            for pid, status, created in proposal_rows
        ],
    }
