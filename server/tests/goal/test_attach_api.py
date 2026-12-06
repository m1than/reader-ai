"""SRV-GOAL FR-GOAL-12: attaching a pre-course draft to the created course. [api]

@trace FR-GOAL-12
"""

from __future__ import annotations

from pathlib import Path

import pytest

from .conftest import Pg, client, execute, need, rows, start_intake, step, world

pytestmark = pytest.mark.anyio


async def test_attach_moves_the_draft_and_unblocks_q6(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        v = await start_intake(c, w, material="up-9")
        for _slot in ("Q1", "Q2", "Q3"):
            v = await step(c, v, answer="a")
            v = await step(c, v, skip=True)  # its probe
        v = await step(c, v, skip=True)  # Q4
        assert v["phase"] == "form"
        v = await step(c, v, form=True)
        assert v["phase"] == "wait_course"
        body = {"material_id": "up-9", "course_id": str(w.courses["ivan"])}
        r = await c.post("/api/goal/attach", json=body)
        assert r.json() == {"attached": True, "intake_id": v["intake_id"]}
        assert (await rows(w.engine, "SELECT course_id, material_id FROM learner_goals"))[0] == (
            w.courses["ivan"], "up-9",
        )
        v = (await c.get(f"/api/goal/intakes/{v['intake_id']}")).json()
        assert (v["phase"], v["slot"]) == ("ask", "Q6")
        again = await c.post("/api/goal/attach", json=body)
        assert (again.status_code, again.json()) == (200, {"attached": False})


async def test_attach_refusals(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        r = await c.post("/api/goal/attach", json={"material_id": "none", "course_id": str(w.courses["ivan"])})
        assert (r.status_code, r.json()) == (200, {"attached": False})
        await start_intake(c, w, material="up-1")
        r = await c.post("/api/goal/attach", json={"material_id": "up-1", "course_id": str(w.courses["anna"])})
        assert (r.status_code, r.json()["error"]) == (404, "course_unknown")
        await start_intake(c, w)  # the course's own draft
        r = await c.post("/api/goal/attach", json={"material_id": "up-1", "course_id": str(w.courses["ivan"])})
        assert (r.status_code, r.json()["error"]) == (409, "draft_exists")
        await execute(w.engine, "UPDATE courses SET deleted_at = now(), position = NULL WHERE id = :c",
                      c=w.courses["ivan"])
        r = await c.post("/api/goal/attach", json={"material_id": "up-1", "course_id": str(w.courses["ivan"])})
        assert (r.status_code, r.json()["error"]) == (404, "course_unknown")
