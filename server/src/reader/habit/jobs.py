"""The habit job kinds (SRV-HABIT FR-HABIT-11, SRV-EVENTS FR-EVENTS-51).

`habit.cues` runs every 5 minutes on the main lane: it lists the cues due at the database's
now() and enqueues one
`habit.send_cue` per candidate. `habit.send_cue` is one candidate's transaction (`cues.send_one`) with the
production notifier. Both kinds are on queue `habit` with priority 100. Logs carry ids, codes and counts only
(ADR-0032).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import date, datetime
from functools import partial
from time import perf_counter
from typing import Any, Final
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncConnection

from reader import jobs as jobs_package
from reader.habit import cues, store
from reader.habit.notify import NOOP, EventsNotifier, Notifier
from reader.jobs.model import JobContext, JobKind

log = logging.getLogger("reader.habit")
QUEUE: Final = "habit"
CUES_KIND: Final = "habit.cues"
SEND_KIND: Final = "habit.send_cue"
PRIORITY: Final = 100  # as tutor.answer and goal.turn
RETENTION_S: Final = 86_400  # key_retention_s: FR-EVENTS-48 collects the habit queue's terminal jobs
CRON: Final = "*/5 * * * *"  # every 5 minutes (FR-HABIT-11 (a))
SLOT_SECONDS: Final = 300


class CuesArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slot: int


class SendArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owner_id: UUID
    course_id: UUID
    day: date
    slot: int


def cues_slot(moment: datetime) -> Mapping[str, Any]:
    """The periodic tick's args: the 5-minute slot (epoch minutes // 5); it serves only the key."""
    return {"slot": int(moment.timestamp()) // SLOT_SECONDS}


async def run_cues(args: CuesArgs, conn: AsyncConnection, ctx: JobContext) -> None:
    """Enqueue one `habit.send_cue` per candidate due at the database's now(), with this run's slot."""
    del ctx
    started = perf_counter()
    moment = await store.db_now(conn)
    queued = 0
    for owner, course, day in await cues.list_due(conn, moment):
        result = await jobs_package.running().enqueue(
            SEND_KIND,
            {"owner_id": str(owner), "course_id": str(course), "day": day.isoformat(), "slot": args.slot},
        )
        if result.kind in {"dead", "already_done"}:
            log.info("habit.cue enqueue=%s", result.kind)
        else:
            queued += 1
    log.info("habit.cues enqueued=%d duration_ms=%d", queued, round((perf_counter() - started) * 1000))


async def run_send(notifier: Notifier, args: SendArgs, conn: AsyncConnection, ctx: JobContext) -> None:
    """One candidate's transaction (FR-HABIT-11 (b)): the due check recomputed at this run's now()."""
    del ctx
    moment = await store.db_now(conn)
    try:
        sent = await cues.send_one(conn, notifier, args.owner_id, args.course_id, args.day, moment)
    except Exception as error:
        log.warning("habit.cue outcome=failed owner=%s course=%s code=%s",
                    args.owner_id, args.course_id, type(error).__name__)
        raise
    log.info(
        "habit.cue outcome=%s owner=%s course=%s", "sent" if sent else "noop", args.owner_id, args.course_id
    )


def make_kinds(notifier: Notifier = NOOP) -> tuple[JobKind, JobKind]:
    """The two habit kinds over `notifier` (NOOP is the default of the tests; production binds
    EventsNotifier)."""
    return (
        JobKind(
            name=CUES_KIND,
            queue=QUEUE,
            args=CuesArgs,
            key=("slot",),
            handler=run_cues,
            max_attempts=1,
            timeout_s=60,
            priority=PRIORITY,
            traced=False,
            periodic=(CRON, cues_slot),
            key_retention_s=RETENTION_S,
        ),
        JobKind(
            name=SEND_KIND,
            queue=QUEUE,
            args=SendArgs,
            key=("owner_id", "course_id", "day", "slot"),
            handler=partial(run_send, notifier),
            max_attempts=3,
            transient=(OperationalError,),
            timeout_s=30,
            priority=PRIORITY,
            key_retention_s=RETENTION_S,
        ),
    )


JOB_KINDS: Final = make_kinds(notifier=EventsNotifier())  # SRV-EVENTS KIND_MODULES (FR-EVENTS-51)
