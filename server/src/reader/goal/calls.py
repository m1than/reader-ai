"""Model-turn calls (SRV-GOAL FR-GOAL-6): resolution exactly once, consent reconciled from the stored flag,
due calls resolved `late` or `late_queued`, and the preamble every intake route runs under the learner
lock."""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from . import machine, params
from .intake import Intake, apply, load_intake
from .store import GoalError, lock


async def resolve(
    conn: AsyncConnection, call_id: uuid.UUID | str, state: str, codes: list[str], output: str | None, *,
    now: dt.datetime, model: str | None = None,
) -> uuid.UUID | None:
    """Resolve a pending call once and apply its outcome to the intake in this transaction; returns the id of
    the call the outcome requested (a summary after `model done` at the last slot), for the caller to
    enqueue."""
    call_id = uuid.UUID(str(call_id))
    owner = (
        await conn.execute(text("SELECT owner_id FROM goal_calls WHERE id = :c"), {"c": call_id})
    ).scalar()
    if owner is None:
        return None
    await lock(conn, owner)
    call = (
        await conn.execute(
            text("SELECT intake_id, kind FROM goal_calls WHERE id = :c AND state = 'pending'"), {"c": call_id}
        )
    ).first()
    if call is None:
        return None
    it = await load_intake(conn, call[0], owner)
    if it is None:
        return None
    reconcile = state != "discarded" and not it.consent_intake and it.state.consent
    codes = list(codes)
    if reconcile and "consent_off" not in codes:
        codes.append("consent_off")
    await conn.execute(
        text(
            "UPDATE goal_calls SET state = :s, codes = CAST(:codes AS text[]), output = :out, model = :m,"
            " finished_at = :n WHERE id = :c AND state = 'pending'"
        ),
        {"s": state, "codes": codes, "out": output if state == "ok" else None, "m": model, "n": now,
         "c": call_id},
    )
    if state == "discarded" or it.state.phase not in machine.PENDING:
        return None
    if reconcile:  # the stored flag is off: the output is not shown, no further call is requested
        return await apply(conn, it, {"consent": False}, now)
    outcome = "ok" if state == "ok" else "done" if state == "done" and call[1] == "probe" else "fallback"
    return await apply(conn, it, {"model": outcome}, now, output=output if outcome == "ok" else None)


async def resolve_due(conn: AsyncConnection, it: Intake, now: dt.datetime) -> uuid.UUID | None:
    """A pending call past its deadline (started) or past the queue wait (not started) resolves late /
    late_queued."""
    row = (
        await conn.execute(
            text(
                "SELECT id, started_at, submitted_at, deadline_at FROM goal_calls WHERE intake_id = :i"
                " AND state = 'pending' ORDER BY submitted_at DESC LIMIT 1"
            ),
            {"i": it.id},
        )
    ).first()
    if row is None:
        return None
    call_id, started_at, submitted_at, deadline_at = row
    if started_at is not None and now >= deadline_at:
        return await resolve(conn, call_id, "late", [], None, now=now)
    if started_at is None and now >= submitted_at + dt.timedelta(seconds=params.QUEUE_WAIT_MAX_S):
        return await resolve(conn, call_id, "late_queued", [], None, now=now)
    return None


async def reconcile(conn: AsyncConnection, it: Intake, now: dt.datetime) -> None:
    """The stored consent_intake is the witness (FR-GOAL-6): off while the machine's is on applies `consent:
    false`, which moves `step` only when a call was pending (it is then discarded)."""
    if not it.consent_intake and it.state.consent:
        await apply(conn, it, {"consent": False}, now, bump=it.state.phase in machine.PENDING)


async def prepare(
    conn: AsyncConnection, intake_id: uuid.UUID, owner_id: uuid.UUID, now: dt.datetime, *,
    allow_closed: bool = False, allow_deleted: bool = False,
) -> tuple[Intake, list[uuid.UUID]]:
    """The preamble of every intake route: the learner lock, the learner's own intake (404 intake_unknown), a
    tombstoned course's intake hidden (404 course_unknown), a closed intake refused (409 intake_closed), then
    a due pending call resolved and consent reconciled. Returns the intake and the calls to enqueue."""
    await lock(conn, owner_id)
    it = await load_intake(conn, intake_id, owner_id)
    if it is None:
        raise GoalError(404, "intake_unknown")
    if it.course_deleted and not allow_deleted:
        raise GoalError(404, "course_unknown")
    if it.phase == "closed":
        if allow_closed:
            return it, []
        raise GoalError(409, "intake_closed")
    requested: list[uuid.UUID] = []
    due = await resolve_due(conn, it, now)
    if due is not None:
        requested.append(due)
    it = await load_intake(conn, intake_id, owner_id) or it
    await reconcile(conn, it, now)
    return it, requested
