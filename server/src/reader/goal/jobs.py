"""SRV-GOAL's job kinds (FR-GOAL-9, -18; SRV-EVENTS KIND_MODULES): `goal.turn`, one model turn of an intake,
and `goal.sweep`, the retention sweep. Logs carry ids, outcomes, codes and wall times, never goal text
(FR-GOAL-21). No goal lock and no transaction of this module is open during the model call."""

from __future__ import annotations

import datetime as dt
import functools
import logging
import os
import time
import uuid
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from reader.agent.errors import BUDGET, AgentError
from reader.agent.provider import Provider, StageCall
from reader.jobs.model import JobContext, JobKind

from . import calls, outputs, params, prompt
from .intake import load_intake, transcript_of, turns
from .store import lock

if TYPE_CHECKING:
    from reader.jobs.queue import Jobs

log = logging.getLogger("reader.goal")
DEFAULT_CONFIG: Final = "/etc/reader/reader.yaml"
# SRV-AGENT refuses these before any request (FR-GOAL-9): the call resolves `refused`.
REFUSED: Final = BUDGET | {"provider_missing", "unknown_model", "line_invalid", "cap_missing"}


class TurnArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    call_id: uuid.UUID


class SweepArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slot: int


@dataclass(frozen=True)
class Deps:
    """The handler's seams (as SRV-TUTOR's): the Provider port, the module clock and the `Jobs` to enqueue
    through; tests pass fakes."""

    provider: Callable[[AsyncEngine], AbstractAsyncContextManager[Provider]]
    clock: Callable[[], dt.datetime]
    jobs: Callable[[], Jobs]


@asynccontextmanager
async def _agent_provider(engine: AsyncEngine) -> AsyncIterator[Provider]:
    from reader.agent.provider import AgentProvider, HttpProxyClient
    from reader.config import load_config

    proxy = HttpProxyClient()
    try:
        yield AgentProvider(engine, load_config(Path(os.environ.get("READER_CONFIG", DEFAULT_CONFIG))), proxy)
    finally:
        await proxy.aclose()


def _system_clock() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _running() -> Jobs:
    from reader.jobs import running

    return running()


def default_deps() -> Deps:
    return Deps(provider=_agent_provider, clock=_system_clock, jobs=_running)


async def _enqueue(deps: Deps, engine: AsyncEngine, call_id: uuid.UUID | None) -> None:
    """After the resolving transaction committed: the requested call through Deps.jobs; an enqueue error
    resolves it `error` `enqueue_failed` (FR-GOAL-6)."""
    while call_id is not None:
        try:
            await deps.jobs().enqueue(params.TURN_KIND, {"call_id": str(call_id)})
            return
        except Exception as failure:  # any queue failure resolves the call
            log.warning("goal.turn enqueue_failed call=%s error=%s", call_id, type(failure).__name__)
            async with engine.begin() as conn:
                call_id = await calls.resolve(
                    conn, call_id, "error", ["enqueue_failed"], None, now=deps.clock()
                )


async def _precheck(deps: Deps, engine: AsyncEngine, call_id: uuid.UUID) -> tuple[StageCall | None, Any]:
    """Under the learner lock, in a transaction of its own: the checks before a call; returns the StageCall to
    make (with `started_at` set and committed) or None, and a call the checks' resolution requested."""
    async with engine.begin() as conn:
        owner = (
            await conn.execute(text("SELECT owner_id FROM goal_calls WHERE id = :c"), {"c": call_id})
        ).scalar()
        if owner is None:
            return None, None
        await lock(conn, owner)
        row = (
            await conn.execute(
                text("SELECT intake_id, kind, slot, state, submitted_at, deadline_at FROM goal_calls"
                     " WHERE id = :c"),
                {"c": call_id},
            )
        ).mappings().one()
        if row["state"] != "pending":
            return None, None
        now = deps.clock()
        it = await load_intake(conn, row["intake_id"], owner)
        if it is None:
            return None, None
        if now >= row["submitted_at"] + dt.timedelta(seconds=params.QUEUE_WAIT_MAX_S):
            return None, await calls.resolve(conn, call_id, "late_queued", [], None, now=now)
        if it.course_deleted:
            return None, await calls.resolve(conn, call_id, "refused", ["course_deleted"], None, now=now)
        if not it.consent_intake:  # call time for INV-GOAL-3
            return None, await calls.resolve(conn, call_id, "refused", ["consent_off"], None, now=now)
        rows = await turns(conn, it.id)
        transcript = transcript_of(it.script, rows)
        if row["kind"] == "probe":
            slot = it.script.slot(row["slot"])
            text_prompt = prompt.build("probe", it.language, it.course_title, transcript, slot,
                                       slot.probe_cap - it.state.probe)
        else:
            text_prompt = prompt.build("summary", it.language, it.course_title, transcript)
        handle = (
            await conn.execute(text("SELECT handle FROM users WHERE id = :o"), {"o": owner})
        ).scalar_one()
        await conn.execute(
            text("UPDATE goal_calls SET started_at = :n WHERE id = :c"), {"n": now, "c": call_id}
        )
        call = StageCall(
            owner_id=owner, handle=handle, run_id=it.id, lesson_id=None, stage=params.STAGE, task=params.TASK,
            attempt=1, system=prompt.system_text(), prompt=text_prompt,
            max_output_tokens=params.MAX_OUTPUT_TOKENS, floor_usd=Decimal(0),
            run_cap_usd=params.INTAKE_CAP_USD, daily_budget_usd=params.INTAKE_DAILY_USD, thinking_off=True,
            abort_on_retry=True,
            deadline_s=max((row["deadline_at"] - now).total_seconds(), 0.0),
            api_thinking_off=False,  # FR-GOAL-7: no opt-in to FR-AGENT-13 (a2)
        )
        return call, (row["kind"], row["deadline_at"])


async def run_turn(deps: Deps, args: TurnArgs, conn: AsyncConnection, ctx: JobContext) -> None:
    """FR-GOAL-9: the pre-call checks, one Provider call with no transaction of this module open, the
    resolution, then the requested call's enqueue. Never raises for a model or budget outcome."""
    del ctx
    engine = conn.engine
    started = time.monotonic()
    call, extra = await _precheck(deps, engine, args.call_id)
    if call is None:
        await _enqueue(deps, engine, extra)
        log.info("goal.turn call=%s outcome=no_call", args.call_id)
        return
    kind, deadline_at = extra
    state, codes, output, model = "error", [], None, None
    try:
        async with deps.provider(engine) as provider:
            result = await provider.run(call)
    except AgentError as failure:
        code = failure.code
        state = "late" if code == "deadline_exceeded" else "refused" if code in REFUSED else "error"
        codes = [] if state == "late" else [code]
    else:
        model = result.model
        found, value = outputs.check(kind, result.text)
        if found:
            state, codes = "invalid", found
        elif value is outputs.DONE:
            state = "done"
        else:
            state, output = "ok", str(value)
    now = deps.clock()
    if now >= deadline_at and state != "refused":  # a refusal made no call, late or not (FR-GOAL-23)
        state, codes, output = "late", [], None
    async with engine.begin() as tx:
        follow = await calls.resolve(tx, args.call_id, state, codes, output, now=now, model=model)
    await _enqueue(deps, engine, follow)
    log.info("goal.turn call=%s outcome=%s codes=%s wall_s=%.3f", args.call_id, state, ",".join(codes),
             time.monotonic() - started)


async def run_sweep(deps: Deps, args: SweepArgs, conn: AsyncConnection, ctx: JobContext) -> None:
    """FR-GOAL-18: drafts idle more than draft_expiry_days go, with their intake, turns and calls; per learner
    under the lock. Logs counts only."""
    del args, ctx
    engine = conn.engine
    cutoff = deps.clock() - dt.timedelta(days=params.DRAFT_EXPIRY_DAYS)
    expired = "g.state = 'draft' AND i.shown_at < :cut"
    async with engine.connect() as read:
        owners = [r[0] for r in await read.execute(
            text(f"SELECT DISTINCT g.owner_id FROM learner_goals g JOIN goal_intakes i"  # noqa: S608
                 f" ON i.goal_id = g.id WHERE {expired}"),
            {"cut": cutoff},
        )]
    deleted = 0
    for owner in owners:
        async with engine.begin() as tx:
            await lock(tx, owner)
            result = await tx.execute(
                text(
                    "DELETE FROM learner_goals WHERE id IN (SELECT g.id FROM learner_goals g"  # noqa: S608
                    f" JOIN goal_intakes i ON i.goal_id = g.id WHERE g.owner_id = :o AND {expired})"
                ),
                {"o": owner, "cut": cutoff},
            )
            deleted += result.rowcount
    log.info("goal.sweep learners=%d drafts_deleted=%d", len(owners), deleted)


# every bounds.sweep_minutes: hourly at minute 0 for 60, else every n minutes
SWEEP_CRON: Final = (
    "0 * * * *" if params.SWEEP_MINUTES == 60 else f"*/{params.SWEEP_MINUTES} * * * *"
)


def sweep_slot(moment: dt.datetime) -> Mapping[str, Any]:
    return {"slot": int(moment.timestamp()) // 60 // params.SWEEP_MINUTES}


def make_kinds(deps: Deps) -> tuple[JobKind, JobKind]:
    return (
        JobKind(
            name=params.TURN_KIND,
            queue=params.QUEUE,
            args=TurnArgs,
            key=("call_id",),
            handler=functools.partial(run_turn, deps),
            max_attempts=1,
            transient=(),
            timeout_s=params.CALL_TIMEOUT_S,
            priority=params.TURN_PRIORITY,
        ),
        JobKind(
            name=params.SWEEP_KIND,
            queue=params.QUEUE,
            args=SweepArgs,
            key=("slot",),
            handler=functools.partial(run_sweep, deps),
            max_attempts=1,
            transient=(),
            timeout_s=params.SWEEP_TIMEOUT_S,
            priority=0,
            periodic=(SWEEP_CRON, sweep_slot),
        ),
    )


JOB_KINDS: Final = make_kinds(default_deps())  # SRV-EVENTS KIND_MODULES (paired, FR-EVENTS-1)
