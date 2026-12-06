"""SRV-GOAL INV-GOAL-6: approved and withdrawn rows never change. [db]

@trace INV-GOAL-6
"""

from __future__ import annotations

from pathlib import Path

import pytest

from .conftest import Pg, approve, client, execute, i1_to_summary, need, rows, run_sweep, world

pytestmark = pytest.mark.anyio
NON_DRAFT = "SELECT * FROM learner_goals WHERE state <> 'draft' ORDER BY version"


async def test_non_draft_rows_survive_every_route_and_the_sweep(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        course = str(w.courses["ivan"])
        await approve(c, await i1_to_summary(c, w))
        snap = [tuple(r) for r in await rows(w.engine, NON_DRAFT)]
        await c.post("/api/goal/versions", json={"course_id": course, "base_version": 1, "action": "withdraw"})
        snap += [tuple(r) for r in await rows(w.engine, NON_DRAFT)][1:]
        await approve(c, await i1_to_summary(c, w))
        await execute(w.engine, "INSERT INTO lesson_progress (user_id, owner_id, lesson_id, done_at)"
                                " SELECT :u, :u, id, now() FROM lessons WHERE course_id = :c", u=w.users["ivan"],
                      c=w.courses["ivan"])
        w.clock.advance(7 * 86400)
        offered =(await c.post("/api/goal/reasks", json={"course_id": course})).json()["reask"]
        await c.post(f"/api/goal/reasks/{offered['id']}", json={"answer": "yes"})
        await c.post("/api/goal/attach", json={"material_id": "none", "course_id": course})
        await c.delete(f"/api/goal/intakes/{(await i1_to_summary(c, w))['intake_id']}")
        w.clock.advance(30 * 86400)
        await run_sweep(w)
        after = [tuple(r) for r in await rows(w.engine, NON_DRAFT)]
        assert after[: len(snap)] == snap
        assert [r[0] for r in await rows(w.engine, "SELECT state FROM learner_goals ORDER BY version")] == [
            "approved", "withdrawn", "approved", "approved",
        ]
