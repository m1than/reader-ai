"""Intake reports (SRV-GOAL FR-GOAL-23; ADR-0046 D9: M1 burden, M2 elicitation, the fallback share): counters
written at approval, read back with no text."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from .store import jsonb

if TYPE_CHECKING:
    from .intake import Intake

MADE = frozenset({"ok", "done", "invalid", "late", "error"})  # a Provider call was made
REPORTED_SLOTS = ("Q1", "Q2", "Q3", "Q4", "Q6", "Q7")


def levenshtein(a: str, b: str) -> int:
    """Edit distance over code points (M2's characters changed)."""
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        row = [i]
        for j, cb in enumerate(b, 1):
            row.append(min(previous[j] + 1, row[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = row
    return previous[-1]


async def call_counts(conn: AsyncConnection, intake_id: uuid.UUID) -> tuple[int, int, int, int, int]:
    """(calls made, fallbacks, refused, discarded, late_queued) of an intake's calls, FR-GOAL-23's rule: an
    `error` `enqueue_failed` made no call and counts as refused; an ok or done carrying `consent_off` was not
    shown and counts as a fallback."""
    calls = (await conn.execute(text("SELECT state, codes FROM goal_calls WHERE intake_id = :i"),
                                {"i": intake_id})).all()
    made = fallbacks = refused = discarded = late_queued = 0
    for state, codes in calls:
        codes = list(codes)
        if state == "error" and "enqueue_failed" in codes:
            refused += 1
            continue
        if state in MADE:
            made += 1
            if state in ("invalid", "late", "error") or "consent_off" in codes:
                fallbacks += 1
        elif state == "refused":
            refused += 1
        elif state == "discarded":
            discarded += 1
        elif state == "late_queued":
            late_queued += 1
    return made, fallbacks, refused, discarded, late_queued


async def counters(
    conn: AsyncConnection, it: Intake, statement: str, draft: str | None, source: str | None
) -> dict[str, Any]:
    """The intake's counters at approval, from its calls and turns before they are deleted."""
    made, fallbacks, refused, discarded, late_queued = await call_counts(conn, it.id)
    rows = (
        await conn.execute(
            text("SELECT slot, answered_at FROM goal_turns WHERE intake_id = :i AND NOT superseded"
                 " AND probe = 0"),
            {"i": it.id},
        )
    ).all()
    seen = {slot: answered is not None for slot, answered in rows}
    slots = {
        s: ("answered" if seen[s] else "skipped") if s in seen else "not_reached" for s in REPORTED_SLOTS
    }
    s = it.state
    return {
        "learner_turns": s.turns, "active_seconds": int(s.seconds), "calls": made, "fallbacks": fallbacks,
        "refused": refused, "discarded": discarded, "late_queued": late_queued, "redos": s.redos,
        "cap": s.cap,
        "summary_source": source, "statement_draft_chars": len(draft) if draft is not None else None,
        "statement_edit_chars": levenshtein(draft or "", statement), "slots": slots,
    }


async def intakes(conn: AsyncConnection, owner_id: uuid.UUID) -> list[dict[str, Any]]:
    """The learner's approved intakes: counters, the version's count of non-empty use contexts and whether
    `evidence` is set; no text."""
    result = await conn.execute(
        text(
            "SELECT i.id, g.course_id, g.version, i.learner_turns, i.active_seconds, i.calls, i.fallbacks,"
            " i.refused, i.discarded, i.late_queued, i.redos, i.cap, i.summary_source,"
            " i.statement_draft_chars, i.statement_edit_chars, i.slots, i.closed_at, g.use_contexts,"
            " g.evidence IS NOT NULL AS evidence"
            " FROM goal_intakes i JOIN learner_goals g ON g.id = i.goal_id"
            " WHERE i.owner_id = :o AND i.phase = 'closed' ORDER BY i.closed_at, i.id"
        ),
        {"o": owner_id},
    )
    out: list[dict[str, Any]] = []
    for r in result.mappings().all():
        row = dict(r)
        contexts = jsonb(row.pop("use_contexts"))
        row["use_contexts"] = sum(1 for u in contexts if u.get("where") or u.get("how"))
        row["slots"] = jsonb(row["slots"])
        row["intake_id"] = str(row.pop("id"))
        row["course_id"] = str(row["course_id"])
        row["closed_at"] = row["closed_at"].isoformat()
        out.append(row)
    return out
