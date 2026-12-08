"""The job runtime on procrastinate: enqueue, the worker wrapper, the sweep, requeue and status (SRV-EVENTS).

procrastinate jobs are single-shot (no RetryStrategy): this module is the one judge of attempts and outcomes,
kept per key in `job_keys`. Every read-then-write of a key's state by the worker, the sweep or `requeue_dead`
runs under the key's advisory transaction lock; `enqueue` never takes it.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Final

import procrastinate
from procrastinate import exceptions as pexc
from procrastinate.jobs import Status
from pydantic import BaseModel, ValidationError
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from reader.events.payload import add_secret_values
from reader.jobs.catalog import SWEEP_PRIORITY, Catalog
from reader.jobs.lanes import JUDGE_QUEUE, LANES, Lane, lane_queues, tick_queue
from reader.jobs.model import (
    JUDGE_GC_TASK,
    JUDGE_REAP_TASK,
    RESERVED_TASKS,
    SWEEP_TASK,
    JobContext,
    JobError,
    JobFailed,
    JobKind,
    Result,
    canonical_json,
    check_payload,
    idempotency_key,
    lock_id,
)
from reader.jobs.states import RECONCILE_ENQUEUE, RECONCILE_STALL_LIKE, deciding_status, status_of
from reader.obs import propagation, spans

log = logging.getLogger("reader.jobs")
READ_LIMIT_MAX: Final = 500  # FR-EVENTS-18: structural bound of recent_keys_of


def _traceparent() -> str | None:
    """FR-EVENTS-19: the current span's traceparent for the `trace` kwarg; a failure never fails a defer."""
    try:
        return propagation.current_traceparent()
    except Exception:
        return None


def _mark(outcome: str, code: str | None = None) -> None:
    """FR-EVENTS-19: record the run's outcome on the job span that is current (a no-op without one)."""
    try:
        from opentelemetry import trace

        propagation.JobSpan(trace.get_current_span()).outcome(outcome, code)
    except Exception:
        log.warning("job span outcome not recorded")


def _mark_attempt(attempts: int) -> None:
    try:
        from opentelemetry import trace

        propagation.JobSpan(trace.get_current_span()).attempt(attempts)
    except Exception:
        log.warning("job span attempt not recorded")

async def _after_end(engine: AsyncEngine, kind: JobKind, payload: Mapping[str, Any], outcome: str) -> None:
    """A kind's `after_end` hook, after the outcome committed; never raises (the outcome stands)."""
    if kind.after_end is None:
        return
    try:
        await kind.after_end(engine, payload, outcome)
    except Exception as failure:  # the class name only, never the message
        name = type(failure).__name__
        log.warning("after_end failed: kind=%s outcome=%s error=%s", kind.name, outcome, name)


STALLED_AFTER_S: Final = 30.0
RECONCILE_AGE_S: Final = 60.0
FIRST_RETRY_DELAY_S: Final = 5
RETRY_DELAY_FACTOR: Final = 5
LIVE_STATUSES: Final = ("todo", "doing", "aborting")


def retry_delay_s(attempts: int) -> int:
    """5 s after the first counted failure, 25 s after the second, x5 after that."""
    return int(FIRST_RETRY_DELAY_S * RETRY_DELAY_FACTOR ** max(attempts - 1, 0))


@dataclass
class SweepReport:
    finished: list[int] = field(default_factory=list)
    reenqueued: list[str] = field(default_factory=list)
    dead: list[str] = field(default_factory=list)
    skipped_live: list[str] = field(default_factory=list)
    cancelled: list[int] = field(default_factory=list)


async def _try_lock(conn: AsyncConnection, key: str) -> bool:
    got = (await conn.execute(text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": lock_id(key)})).scalar()
    return bool(got)


async def _lock(conn: AsyncConnection, key: str) -> None:
    await conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": lock_id(key)})


async def _row(conn: AsyncConnection, kind: str, key: str) -> Mapping[str, Any] | None:
    row = (
        (
            await conn.execute(
                text(
                    "SELECT args::text AS args, attempts, outcome, job_id FROM job_keys"
                    " WHERE kind = :kind AND key = :key"
                ),
                {"kind": kind, "key": key},
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        return None
    return {**row, "args": json.loads(row["args"])}


_COUNT_SQL: Final = text(
    "UPDATE job_keys SET attempts = attempts + 1, updated_at = now(),"
    " outcome = CASE WHEN attempts + 1 >= :max THEN 'dead' END,"
    " error_code = CASE WHEN attempts + 1 >= :max THEN CAST(:code AS text) END,"
    " job_id = CASE WHEN attempts + 1 >= :max THEN CAST(:job_id AS bigint) END,"
    " finished_at = CASE WHEN attempts + 1 >= :max THEN now() END"
    " WHERE kind = :kind AND key = :key AND outcome IS NULL RETURNING attempts, outcome"
)
_COUNT_FORCE_SQL: Final = text(
    "UPDATE job_keys SET attempts = attempts + 1, updated_at = now(), outcome = 'dead', error_code = :code,"
    " job_id = :job_id, finished_at = now()"
    " WHERE kind = :kind AND key = :key AND outcome IS NULL RETURNING attempts, outcome"
)


_OUTCOME_SQL: Final = text(
    "UPDATE job_keys SET outcome = :outcome, error_code = :code, job_id = :job_id,"
    " finished_at = now(), updated_at = now()"
    " WHERE kind = :kind AND key = :key AND outcome IS NULL"
)


async def _set_outcome(
    conn: AsyncConnection, kind: str, key: str, outcome: str, code: str | None, job_id: int | None
) -> bool:
    """FR-EVENTS-13: the first committed outcome wins; False when another outcome is already there."""
    done = await conn.execute(
        _OUTCOME_SQL, {"outcome": outcome, "code": code, "job_id": job_id, "kind": kind, "key": key}
    )
    return done.rowcount == 1


async def _count(
    conn: AsyncConnection, kind: JobKind, key: str, code: str, job_id: int | None, *, dead: bool = False
) -> tuple[int, bool] | None:
    """Increment the attempt count; write `dead` in the same statement when exhausted (or when `dead`)."""
    if dead:
        row = (
            await conn.execute(
                _COUNT_FORCE_SQL, {"code": code, "job_id": job_id, "kind": kind.name, "key": key}
            )
        ).first()
    else:
        row = (
            await conn.execute(
                _COUNT_SQL,
                {"max": kind.max_attempts, "code": code, "job_id": job_id, "kind": kind.name, "key": key},
            )
        ).first()
    if row is None:
        return None
    return int(row[0]), row[1] == "dead"


class Jobs:
    """One per process: the SQLAlchemy engine (asyncpg) for key state, the procrastinate app for delivery."""

    def __init__(
        self,
        engine: AsyncEngine,
        app: procrastinate.App,
        catalog: Catalog,
        secret_values: Iterable[str] = (),
        retry_delay: Callable[[int], int] = retry_delay_s,
        lane: Lane = LANES["main"],
    ) -> None:
        self.engine = engine
        self.app = app
        self.catalog = catalog
        self.lane = lane
        self._secrets = tuple(secret_values)
        add_secret_values(self._secrets)  # FR-EVENTS-42: `append` checks the process's resolved secret values
        self.retry_delay = retry_delay
        for kind in catalog.values():
            self._register(kind)
        self._register_sweep()
        if any(k.queue == JUDGE_QUEUE for k in catalog.values()):  # FR-EVENTS-34: only with judge.find
            self._register_collectors()

    # ---- registration -------------------------------------------------------------------------------------

    def _register(self, kind: JobKind) -> None:
        async def task(
            context: procrastinate.JobContext, payload: dict[str, Any], trace: str | None = None
        ) -> None:
            await self._run(kind, context, payload, trace)

        self.app.task(name=kind.name, queue=kind.queue, pass_context=True)(task)

    def _register_sweep(self) -> None:
        async def sweep_task(timestamp: int) -> None:
            del timestamp
            await self.sweep()

        task = self.app.task(
            name=SWEEP_TASK, queue=SWEEP_TASK, queueing_lock=SWEEP_TASK, priority=SWEEP_PRIORITY
        )(sweep_task)
        self.app.periodic(cron="* * * * *", periodic_id=SWEEP_TASK)(task)
        for kind in self.catalog.values():
            if kind.periodic is not None:
                self._register_periodic(kind, *kind.periodic)

    def _register_periodic(
        self, kind: JobKind, cron: str, args_at: Callable[[Any], Mapping[str, Any]]
    ) -> None:
        """A tick on the sweep queue that only enqueues `kind` (its key deduplicates a slot's ticks)."""
        from datetime import UTC, datetime

        async def tick(timestamp: int) -> None:
            try:
                await self.enqueue(kind.name, args_at(datetime.fromtimestamp(timestamp, UTC)))
            except Exception:
                log.warning("periodic enqueue failed: kind=%s", kind.name)

        name = f"{kind.name}.tick"
        queue = tick_queue(kind)  # FR-EVENTS-49: a claimed queue's lane runs its ticks
        task = self.app.task(name=name, queue=queue, queueing_lock=name, priority=SWEEP_PRIORITY)(tick)
        self.app.periodic(cron=cron, periodic_id=name)(task)

    def _register_collectors(self) -> None:
        """FR-EVENTS-34: `jobs.judge_reap` on the judge queue (the judge lane runs it whatever the main lane
        is doing) and `jobs.judge_gc` on the sweep queue (the main lane), each every minute."""

        async def reap_task(timestamp: int) -> None:
            del timestamp
            await self.judge_reap()

        async def gc_task(timestamp: int) -> None:
            del timestamp
            await self.judge_gc()

        collectors = ((JUDGE_REAP_TASK, JUDGE_QUEUE, reap_task), (JUDGE_GC_TASK, SWEEP_TASK, gc_task))
        for name, queue, fn in collectors:
            task = self.app.task(name=name, queue=queue, queueing_lock=name, priority=SWEEP_PRIORITY)(fn)
            self.app.periodic(cron="* * * * *", periodic_id=name)(task)

    @property
    def reserved_tasks(self) -> frozenset[str]:
        """FR-EVENTS-15 (amended): the periodic tasks a sweep never cancels and finishes like `jobs.sweep`."""
        return RESERVED_TASKS | self.catalog.periodic_tasks

    @property
    def queues(self) -> list[str]:
        return lane_queues(self.lane, self.catalog.queues)

    # ---- enqueue (FR-EVENTS-3) ----------------------------------------------------------------------------

    def _validate(self, kind: JobKind, args: BaseModel | Mapping[str, Any]) -> dict[str, Any]:
        raw: Any = args
        if isinstance(args, BaseModel):
            raw = args.model_dump()
        check_payload(args, {}, ())
        try:
            model = kind.args.model_validate(raw)
        except ValidationError:
            raise JobError("args_invalid") from None
        payload = model.model_dump(mode="json")
        check_payload(args, payload, self._secrets)
        return payload

    async def enqueue(
        self, kind_name: str, args: BaseModel | Mapping[str, Any], schedule_in: int = 0
    ) -> Result:
        kind = self.catalog.get(kind_name)
        if kind is None:
            raise JobError("unknown_kind")
        payload = self._validate(kind, args)
        key = idempotency_key(kind, payload)
        async with self.engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO job_keys (kind, key, args, created_at, updated_at)"
                    " VALUES (:kind, :key, CAST(:args AS jsonb), now(), now()) ON CONFLICT DO NOTHING"
                ),
                {"kind": kind.name, "key": key, "args": _json(payload)},
            )
            row = await _row(conn, kind.name, key)
        assert row is not None  # noqa: S101 (inserted or present)
        return await self._defer(kind, key, payload, row, schedule_in)

    async def insert_key(
        self, conn: AsyncConnection, kind_name: str, args: BaseModel | Mapping[str, Any]
    ) -> str:
        """FR-EVENTS-35: the key row on the caller's open transaction, no job; the sweep defers it after 60 s.
        Make it the caller's last statement before commit, and never enqueue the key in that transaction."""
        kind = self.catalog.get(kind_name)
        if kind is None:
            raise JobError("unknown_kind")
        payload = self._validate(kind, args)
        key = idempotency_key(kind, payload)
        await conn.execute(
            text(
                "INSERT INTO job_keys (kind, key, args, created_at, updated_at) VALUES (:kind, :key,"
                " CAST(:args AS jsonb), statement_timestamp(), statement_timestamp()) ON CONFLICT DO NOTHING"
            ),
            {"kind": kind.name, "key": key, "args": _json(payload)},
        )
        return key

    async def _defer(
        self, kind: JobKind, key: str, payload: dict[str, Any], row: Mapping[str, Any], schedule_in: int
    ) -> Result:
        if row["outcome"] == "succeeded":
            return Result("already_done", row["job_id"])
        if row["outcome"] == "dead":
            return Result("dead", row["job_id"])
        options: dict[str, Any] = {
            "lock": key,
            "queueing_lock": key,
            "lock_mode": "ordered",
            "queue": kind.queue,
            "priority": kind.priority,
        }
        if schedule_in > 0:
            options["schedule_in"] = {"seconds": schedule_in}
        kwargs: dict[str, Any] = {"payload": payload}
        trace = _traceparent()  # FR-EVENTS-19: not part of `payload`, the key or the payload checks
        if trace is not None and kind.traced:  # FR-EVENTS-32: an untraced kind gets no trace context
            kwargs["trace"] = trace
        try:
            job_id = await self.app.configure_task(kind.name, **options).defer_async(**kwargs)
        except pexc.AlreadyEnqueued:
            return Result("already_queued")
        return Result("queued", job_id)

    # ---- the worker wrapper (FR-EVENTS-4, -6) -------------------------------------------------------------

    async def _run(
        self,
        kind: JobKind,
        context: procrastinate.JobContext,
        payload: dict[str, Any],
        trace: str | None = None,
    ) -> None:
        job_id = context.job.id
        assert job_id is not None  # noqa: S101
        try:
            span_key = idempotency_key(kind, payload)
        except Exception:  # judged below exactly as before; the span only needs some key
            span_key = ""
        if not kind.traced:  # FR-EVENTS-32 (SRV-OBS FR-OBS-5 f): no root span, so the job adds no trace
            await self._run_in_span(kind, job_id, payload)
            return
        # FR-EVENTS-19: the whole run inside the job's root span, so retries and handler enqueues carry it.
        with propagation.job_span(kind.name, job_id, span_key, payload, trace):
            # SRV-OBS FR-OBS-12 (e): the pipeline's session is its run; the marker never raises.
            if kind.name.startswith("pipeline.") and isinstance(payload.get("run_id"), str):
                spans.session_marker("reader.run_id", payload["run_id"])
            await self._run_in_span(kind, job_id, payload)

    async def _run_in_span(self, kind: JobKind, job_id: int, payload: dict[str, Any]) -> None:
        key: str | None = None
        try:
            key = idempotency_key(kind, payload)
            failure = await self._attempt(kind, key, payload, job_id)
            if failure is not None:
                error, timed_out, lost = failure
                # A deadline overrun is judged even when cancelling the statement invalidated the session:
                # the cause is the run itself. Taking the key lock again in _judge serializes with the sweep.
                if lost and not timed_out:
                    log.warning("job session lost: kind=%s job_id=%s", kind.name, job_id)
                    dead = await self._count_lost_run(kind, key, payload, job_id, "session_lost")
                    _mark("dead" if dead else "failed", "session_lost")
                    raise JobFailed("session_lost")
                await self._judge(kind, key, payload, job_id, error, timed_out)
        except JobFailed:
            raise  # JobFailed carries only a code
        except asyncio.CancelledError:
            _mark("aborted")
            raise  # cancellation is a shutdown abort (procrastinate: aborted)
        except Exception:  # a database or wrapper failure: never let its message or args out
            log.warning("job wrapper failed: kind=%s job_id=%s", kind.name, job_id)
            dead = False
            if key is not None:  # without a key (payload not keyable) there is no key row to count against
                dead = await self._count_lost_run(kind, key, payload, job_id, "wrapper_error")
            _mark("dead" if dead else "failed", "wrapper_error")
            raise JobFailed("wrapper_error") from None

    async def _count_lost_run(
        self, kind: JobKind, key: str, payload: dict[str, Any], job_id: int, code: str
    ) -> bool:
        """Count a run that ended without a judged outcome, unless the sweep already counted it. True when
        this count ended the key dead (the job span then says `dead`, FR-EVENTS-19).

        On a fresh connection, under the key lock: while this job is still `doing` and the key has no outcome,
        no one else has counted the run (the sweep finishes the jobs it counts), so it is counted here like a
        stall (dead when exhausted, else enqueued again at once). When that connection fails too, nothing is
        counted here; the job ends `failed` and FR-EVENTS-15 counts it after 60 s.
        """
        step = "count"
        dead = False
        try:
            enqueue = counted_dead = False
            async with self.engine.begin() as conn:
                await _lock(conn, key)
                status = (
                    await conn.execute(
                        text("SELECT status::text FROM procrastinate_jobs WHERE id = :id"), {"id": job_id}
                    )
                ).scalar()
                row = await _row(conn, kind.name, key)
                if status != "doing" or row is None or row["outcome"] is not None:
                    return False
                counted = await _count(conn, kind, key, code, job_id)
                counted_dead = counted is not None and counted[1]
                enqueue = counted is not None and not counted[1]
            dead = counted_dead  # only once the transaction that recorded it has committed
            if enqueue:
                step = "re-enqueue"
                await self._defer(kind, key, payload, {"outcome": None, "job_id": None}, 0)
        except Exception:  # the database is unreachable again: FR-EVENTS-15 takes the key after 60 s
            if step == "count":
                log.warning("lost run not counted: kind=%s job_id=%s", kind.name, job_id)
            else:
                log.warning("lost run counted, re-enqueue failed: kind=%s job_id=%s", kind.name, job_id)
        if dead:
            await _after_end(self.engine, kind, payload, "dead")
        return dead

    async def _attempt(
        self, kind: JobKind, key: str, payload: dict[str, Any], job_id: int
    ) -> tuple[BaseException, bool, bool] | None:
        """One run under the key lock: None when done, else (exception, deadline expired, session lost)."""
        async with self.engine.connect() as conn, conn.begin() as tx:
            await conn.execute(text("SET LOCAL idle_in_transaction_session_timeout = 0"))
            await _lock(conn, key)
            row = await _row(conn, kind.name, key)
            if row is None:
                log.warning("job without key row: kind=%s job_id=%s", kind.name, job_id)
                _mark("failed", "no_key_row")
                raise JobFailed("no_key_row")
            if row["outcome"] is not None:
                log.info("job skipped: kind=%s job_id=%s outcome=%s", kind.name, job_id, row["outcome"])
                _mark("skipped")
                return None
            attempts = int(row["attempts"])
            _mark_attempt(attempts)
            if attempts >= kind.max_attempts:
                await _set_outcome(conn, kind.name, key, "dead", "exhausted", job_id)
                await tx.commit()
                _mark("dead", "exhausted")
                await _after_end(self.engine, kind, payload, "dead")
                raise JobFailed("exhausted")
            deadline = asyncio.timeout(kind.timeout_s)
            try:
                model = kind.args.model_validate(payload)
                async with deadline:
                    await kind.handler(model, conn, JobContext(job_id, key, attempts))
                if not await _set_outcome(conn, kind.name, key, "succeeded", None, job_id):
                    winner = await _row(conn, kind.name, key)
                    await tx.rollback()
                    log.warning(
                        "outcome_lost: kind=%s job_id=%s winner=%s",
                        kind.name,
                        job_id,
                        winner["outcome"] if winner else None,
                    )
                    _mark("skipped")
                    return None
                await tx.commit()
                _mark("succeeded")
                await _after_end(self.engine, kind, payload, "succeeded")
                return None
            except asyncio.CancelledError:
                with contextlib.suppress(Exception):
                    await tx.rollback()
                raise
            except Exception as error:  # every handler failure is judged by _judge, never logged as is
                # The run's own session died (network cut, backend terminated): the key lock went with it, so
                # the sweep owns the key now and counts the lost run once (FR-EVENTS-7, -15). Not judged here.
                lost = conn.invalidated or (isinstance(error, DBAPIError) and error.connection_invalidated)
                with contextlib.suppress(Exception):
                    await tx.rollback()
                return error, deadline.expired(), lost

    async def _judge(
        self,
        kind: JobKind,
        key: str,
        payload: dict[str, Any],
        job_id: int,
        failure: BaseException,
        timed_out: bool,
    ) -> None:
        # Only the run's own deadline is a timeout; a handler's own TimeoutError is judged by `transient`.
        if timed_out:
            code, transient = "timeout", False
        else:
            code = type(failure).__name__
            transient = isinstance(failure, kind.transient)
        async with self.engine.begin() as conn:
            await _lock(conn, key)
            counted = await _count(conn, kind, key, code, job_id, dead=not transient)
        _mark("dead" if counted is not None and counted[1] else "failed", code)
        if counted is not None and counted[1]:
            await _after_end(self.engine, kind, payload, "dead")
        if counted is not None:
            attempts, dead = counted
            log.info("job failed: kind=%s job_id=%s attempts=%s code=%s", kind.name, job_id, attempts, code)
            if not dead:
                try:
                    await self._defer(
                        kind, key, payload, {"outcome": None, "job_id": None}, self.retry_delay(attempts)
                    )
                except Exception:  # FR-EVENTS-6: a lost re-enqueue takes the stall-like path after 60 s
                    log.warning("re-enqueue failed: kind=%s job_id=%s", kind.name, job_id)
        raise JobFailed(code) from None

    # ---- requeue and status (FR-EVENTS-8, -12) ------------------------------------------------------------

    async def requeue_dead(self, kind_name: str, key: str) -> Result:
        kind = self.catalog.get(kind_name)
        if kind is None:
            raise JobError("unknown_kind")
        async with self.engine.begin() as conn:
            if not await _try_lock(conn, key):
                return Result("running")
            row = await _row(conn, kind.name, key)
            if row is None:
                return Result("unknown_key")
            if row["outcome"] == "succeeded":
                return Result("already_done", row["job_id"])
            if row["outcome"] == "dead":
                await conn.execute(
                    text(
                        "UPDATE job_keys SET outcome = NULL, error_code = NULL, job_id = NULL,"
                        " finished_at = NULL, attempts = 0, updated_at = now()"
                        " WHERE kind = :kind AND key = :key"
                    ),
                    {"kind": kind.name, "key": key},
                )
        return await self._defer(kind, key, row["args"], {"outcome": None, "job_id": None}, 0)

    async def _job_statuses(self, conn: AsyncConnection, key: str) -> list[tuple[int, str]]:
        return await _job_statuses(conn, key)

    async def job_status(self, kind_name: str, key: str) -> str:
        async with self.engine.connect() as conn:
            return await job_status_of(conn, kind_name, key)

    # ---- the sweep (FR-EVENTS-7, -15) ---------------------------------------------------------------------

    async def _finish(self, job: Any, status: Status) -> bool:
        try:
            await self.app.job_manager.finish_job(job, status, delete_job=False)
        except Exception:  # the job already left `doing` (finished by its own worker or an earlier sweep)
            log.info("finish skipped: job_id=%s", job.id)
            return False
        return True

    async def _sweep_defer(self, kind: JobKind, key: str, args: dict[str, Any]) -> bool:
        """A sweep's enqueue (FR-EVENTS-7, -15): a failure is logged with the kind only and ends nothing; the
        key is left with no todo job, so reconciliation takes it once its row is 60 s old."""
        try:
            await self._defer(kind, key, args, {"outcome": None, "job_id": None}, 0)
        except Exception:
            log.warning("sweep re-enqueue failed: kind=%s", kind.name)
            return False
        return True

    async def sweep(
        self, stalled_after_s: float = STALLED_AFTER_S, reconcile_age_s: float = RECONCILE_AGE_S
    ) -> SweepReport:
        report = SweepReport()
        await self._sweep_stalled(report, stalled_after_s)
        await self._reconcile(report, reconcile_age_s)
        await self._cancel_unknown(report)
        return report

    async def _sweep_stalled(
        self, report: SweepReport, stalled_after_s: float, queue: str | None = None
    ) -> None:
        stalled = await self.app.job_manager.get_stalled_jobs(
            seconds_since_heartbeat=stalled_after_s, queue=queue
        )
        reserved = self.reserved_tasks
        for job in stalled:
            job_id = int(job.id or 0)
            if job.task_name in reserved:  # a periodic task: no key row, finished failed (FR-EVENTS-15)
                if await self._finish(job, Status.FAILED):
                    report.finished.append(job_id)
                continue
            kind = self.catalog.get(job.task_name)
            key = job.lock
            if kind is None or key is None:
                if key is not None:
                    async with self.engine.begin() as conn:
                        if not await _try_lock(conn, key):  # a live session (another worker version) runs it
                            report.skipped_live.append(key)
                            continue
                        await _set_outcome(conn, job.task_name, key, "dead", "unknown_kind", job_id)
                if await self._finish(job, Status.FAILED):
                    report.finished.append(job_id)
                continue
            enqueue = counted_dead = False
            finish_status = Status.FAILED
            async with self.engine.begin() as conn:
                if not await _try_lock(conn, key):
                    report.skipped_live.append(key)
                    continue
                row = await _row(conn, kind.name, key)
                if row is None:
                    pass
                elif row["outcome"] is not None:
                    finish_status = Status.SUCCEEDED if row["outcome"] == "succeeded" else Status.FAILED
                else:
                    counted = await _count(conn, kind, key, "stalled", job_id)
                    if counted is not None and counted[1]:
                        report.dead.append(key)
                        counted_dead = True  # this iteration's own count
                    else:
                        enqueue = True
            if counted_dead and row is not None:  # reached only after the commit
                await _after_end(self.engine, kind, row["args"], "dead")
            if enqueue and row is not None and await self._sweep_defer(kind, key, row["args"]):
                report.reenqueued.append(key)
            if await self._finish(job, finish_status):
                report.finished.append(job_id)

    async def _reconcile(self, report: SweepReport, reconcile_age_s: float) -> None:
        async with self.engine.connect() as conn:
            candidates = (
                await conn.execute(
                    text(
                        "SELECT kind, key FROM job_keys k WHERE outcome IS NULL"
                        " AND updated_at < now() - make_interval(secs => :age)"
                        " AND NOT EXISTS (SELECT 1 FROM procrastinate_jobs j WHERE j.lock = k.key"
                        " AND j.status::text IN ('todo', 'doing', 'aborting'))"
                    ),
                    {"age": reconcile_age_s},
                )
            ).all()
        for kind_name, key in candidates:
            kind = self.catalog.get(kind_name)
            action = "-"
            counted_dead = False
            row: Mapping[str, Any] | None = None
            async with self.engine.begin() as conn:
                if not await _try_lock(conn, key):
                    report.skipped_live.append(key)
                    continue
                row = await _row(conn, kind_name, key)
                statuses = await self._job_statuses(conn, key)
                if row is None or row["outcome"] is not None or any(s in LIVE_STATUSES for _, s in statuses):
                    continue
                if kind is None:  # another worker version's kind: skipped, never decided here (FR-EVENTS-15)
                    continue
                action = status_of(deciding_status(statuses), None, True)[1]
                if action == RECONCILE_STALL_LIKE:
                    newest = max(statuses)[0]
                    counted = await _count(conn, kind, key, "orphaned", newest)
                    if counted is not None and counted[1]:
                        report.dead.append(key)
                        counted_dead = True  # this iteration's own count
                        action = "-"
                    else:
                        action = RECONCILE_ENQUEUE
            if counted_dead and kind is not None and row is not None:  # reached only after the commit
                await _after_end(self.engine, kind, row["args"], "dead")
            if (
                action == RECONCILE_ENQUEUE
                and kind is not None
                and row is not None
                and await self._sweep_defer(kind, key, row["args"])
            ):
                report.reenqueued.append(key)

    # ---- the judge lane's collectors (FR-EVENTS-34) -------------------------------------------------------

    async def _step(self, name: str, work: Callable[[], Any]) -> None:
        """One collector step: its failure is logged with the step name only and never stops the next."""
        try:
            await work()
        except Exception:
            log.warning("collector step failed: step=%s", name)

    async def _expire_requests(self) -> None:
        from reader.jobs import judge_requests

        async with self.engine.begin() as conn:
            count = await judge_requests.expire(conn)
        log.info("judge_requests expired: count=%s", count)

    async def judge_reap(self, stalled_after_s: float = STALLED_AFTER_S) -> None:
        """On the judge lane: expired requests, then stalled jobs of the judge queue (FR-EVENTS-7's rule)."""
        await self._step("reap_requests", self._expire_requests)
        await self._step(
            "reap_stalled", lambda: self._sweep_stalled(SweepReport(), stalled_after_s, queue=JUDGE_QUEUE)
        )

    async def _retain_keys(self) -> None:
        kinds = [(k.name, k.key_retention_s) for k in self.catalog.values() if k.key_retention_s is not None]
        async with self.engine.begin() as conn:
            for name, seconds in kinds:
                await conn.execute(
                    text(
                        "DELETE FROM job_keys WHERE kind = :k AND outcome IS NOT NULL"
                        " AND finished_at < now() - make_interval(secs => :s)"
                    ),
                    {"k": name, "s": seconds},
                )
        # FR-EVENTS-48: every queue whose kinds all set `key_retention_s` (today `judge` and `notify`).
        for queue in self._all_retention_queues():
            await self.app.job_manager.delete_old_jobs(
                nb_hours=24, queue=queue, include_failed=True, include_cancelled=True, include_aborted=True
            )

    def _all_retention_queues(self) -> list[str]:
        queues = {k.queue for k in self.catalog.values()}
        return sorted(
            q
            for q in queues
            if all(k.key_retention_s is not None for k in self.catalog.values() if k.queue == q)
        )

    async def _prune_periodic(self) -> None:
        await self.app.job_manager.delete_old_jobs(nb_hours=24, queue=SWEEP_TASK)  # succeeded only

    async def _expire_outputs(self) -> None:
        from reader.agent import judges

        async with self.engine.begin() as conn:
            await judges.expire(conn)

    async def judge_gc(self) -> None:
        """On the main lane: expired requests (a lane that is down), key retention, the periodic tasks' own
        old rows, and recorded judge.find outputs past their retention."""
        await self._step("gc_requests", self._expire_requests)
        await self._step("gc_keys", self._retain_keys)
        await self._step("gc_periodic", self._prune_periodic)
        await self._step("gc_outputs", self._expire_outputs)

    async def _cancel_unknown(self, report: SweepReport) -> None:
        known = [*self.catalog, *self.reserved_tasks]
        async with self.engine.connect() as conn:
            ids = (
                (
                    await conn.execute(
                        text(
                            "SELECT id FROM procrastinate_jobs WHERE status = 'todo'"
                            " AND NOT (task_name = ANY(:known))"
                        ),
                        {"known": known},
                    )
                )
                .scalars()
                .all()
            )
        for job_id in ids:
            if await self.app.job_manager.cancel_job_by_id_async(int(job_id)):
                report.cancelled.append(int(job_id))


def _json(payload: Mapping[str, Any]) -> str:
    return canonical_json(dict(payload))


async def _job_statuses(conn: AsyncConnection, key: str) -> list[tuple[int, str]]:
    rows = await conn.execute(
        text("SELECT id, status::text FROM procrastinate_jobs WHERE lock = :key"), {"key": key}
    )
    return [(int(i), str(s)) for i, s in rows]


async def job_status_of(conn: AsyncConnection, kind_name: str, key: str) -> str:
    """FR-EVENTS-12 on an open connection, without a procrastinate app (shared with SRV-INGEST's routes)."""
    row = await _row(conn, kind_name, key)
    deciding = deciding_status(await _job_statuses(conn, key))
    return status_of(deciding, row["outcome"] if row else None, row is not None)[0]


async def dead_error_code_of(conn: AsyncConnection, kind_name: str, key: str) -> str | None:
    """FR-EVENTS-17: the key's `error_code` when its outcome is `dead`; None for no row or another outcome."""
    code = (
        await conn.execute(
            text("SELECT error_code FROM job_keys WHERE kind = :kind AND key = :key AND outcome = 'dead'"),
            {"kind": kind_name, "key": key},
        )
    ).scalar()
    return None if code is None else str(code)


@dataclass(frozen=True)
class KeyRow:
    """A `job_keys` row as FR-EVENTS-18 publishes it (read-only)."""

    kind: str
    key: str
    args: dict[str, Any]
    outcome: str | None
    error_code: str | None
    job_id: int | None
    attempts: int
    created_at: Any
    finished_at: Any


_KEY_ROW_COLUMNS: Final = (
    "kind, key, args::text AS args, outcome, error_code, job_id, attempts, created_at, finished_at"
)


def _key_row(row: Any) -> KeyRow:
    return KeyRow(
        str(row.kind), str(row.key), json.loads(row.args), row.outcome, row.error_code,
        None if row.job_id is None else int(row.job_id), int(row.attempts), row.created_at, row.finished_at,
    )


async def key_rows_of(conn: AsyncConnection, keys: Iterable[str]) -> list[KeyRow]:
    """FR-EVENTS-18: rows for keys of any kinds; a row is returned only when its kind is its key's prefix."""
    wanted = list(keys)
    if not wanted:
        return []
    rows = await conn.execute(text(KEY_ROWS_SQL), {"keys": wanted})
    return [_key_row(r) for r in rows]


# The kind is the key's `<kind>:` prefix, so a row whose kind differs from its key's prefix never matches, and
# the primary key (kind, key) serves the lookup (the db test checks both, with EXPLAIN).
KEY_ROWS_SQL: Final = (
    f"SELECT {_KEY_ROW_COLUMNS} FROM job_keys"  # noqa: S608 (fixed columns)
    " WHERE (kind, key) IN (SELECT split_part(k, ':', 1), k FROM unnest(CAST(:keys AS text[])) AS k)"
)


async def recent_keys_of(
    conn: AsyncConnection, kind_names: Iterable[str], outcome: str, since: Any, limit: int
) -> tuple[list[KeyRow], bool]:
    """FR-EVENTS-18: rows of these kinds with this outcome, finished since `since`, newest first, at most
    `limit` (1..500); `truncated` is True when exactly `limit` rows came back."""
    if not 1 <= limit <= READ_LIMIT_MAX:
        raise JobError("limit")
    rows = await conn.execute(
        text(
            f"SELECT {_KEY_ROW_COLUMNS} FROM job_keys"  # noqa: S608 (fixed columns)
            " WHERE kind = ANY(:kinds) AND outcome = :outcome"
            " AND finished_at >= :since ORDER BY finished_at DESC, key LIMIT :limit"
        ),
        {"kinds": list(kind_names), "outcome": outcome, "since": since, "limit": limit},
    )
    found = [_key_row(r) for r in rows]
    return found, len(found) == limit
