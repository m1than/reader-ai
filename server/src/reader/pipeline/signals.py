"""SRV-PIPELINE Q5: the gate events' seam (FR-PIPELINE-44, B4 wiring).

Each function is called inside the transaction of the change it reports, so the event commits with the change
or not at all.

`gate_waiting` (awaited): a G1 proposal became `proposed` (gate "g1", object = proposal id) or a run's G2
report is publishable and its row was still open (gate "g2", object = run id). It appends
`pipeline.g1_waiting` or `pipeline.g2_waiting` for the owner and fans it out to SRV-NOTIFY's delivery rows on
the same connection (it never dispatches: the pump relays). `published` is still a no-op: the publish answer
already re-reads the lesson.
"""

from __future__ import annotations

import uuid
from typing import Any, Final

from sqlalchemy import text

from reader.events.store import append
from reader.notify.delivery import fanout

G1: Final = "g1"
G2: Final = "g2"


async def gate_waiting(conn: Any, owner_id: uuid.UUID, gate: str, object_id: uuid.UUID) -> None:
    if gate == G1:
        course = (
            await conn.execute(text("SELECT course_id FROM sector_proposals WHERE id = :p"), {"p": object_id})
        ).scalar_one()
        kind = "pipeline.g1_waiting"
        payload: dict[str, Any] = {"course_id": str(course), "proposal_id": str(object_id)}
    elif gate == G2:
        row = (
            await conn.execute(
                text(
                    "SELECT r.lesson_id, l.course_id FROM compile_runs r JOIN lessons l ON l.id = r.lesson_id"
                    " WHERE r.id = :r"
                ),
                {"r": object_id},
            )
        ).one()
        kind = "pipeline.g2_waiting"
        payload = {"course_id": str(row.course_id), "lesson_id": str(row.lesson_id), "run_id": str(object_id)}
    else:
        raise ValueError(f"unknown gate {gate!r}")
    event_id = await append(conn, kind, payload, owner_id=owner_id)
    await fanout(conn, event_id=event_id)


def published(conn: Any, owner_id: uuid.UUID, lesson_id: uuid.UUID, sha256: str) -> None:
    return None
