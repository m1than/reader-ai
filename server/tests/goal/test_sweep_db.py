"""SRV-GOAL FR-GOAL-18: the retention sweep — drafts and their turns after 7 days without activity. [db]

@trace FR-GOAL-18
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from .conftest import (
    Pg,
    approve,
    client,
    execute,
    i1_to_summary,
    need,
    run_sweep,
    scalar,
    start_intake,
    step,
    world,
)

pytestmark = pytest.mark.anyio
DAY = 86400


async def test_drafts_expire_after_seven_idle_days(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.jobs")
    async with world(pg, tmp_path) as w, client(w) as c:
        old = await start_intake(c, w, material="up-old")
        w.clock.advance(2)
        young = await start_intake(c, w, material="up-young")
        course = await start_intake(c, w)
        await step(c, course, answer="a")
        w.clock.advance(7 * DAY - 1)  # 'up-old' idle 7 d + 1 s; 'up-young' 7 d − 1 s; the course draft just under
        await run_sweep(w)
        left = await scalar(
            w.engine, "SELECT string_agg(k, ',' ORDER BY k) FROM (SELECT coalesce(material_id, 'course') AS k FROM learner_goals) d"
        )
        assert left == "course,up-young"
        assert old["intake_id"] != young["intake_id"]
        w.clock.advance(DAY)
        await run_sweep(w)
        assert await scalar(w.engine, "SELECT count(*) FROM learner_goals") == 0
        assert await scalar(w.engine, "SELECT count(*) FROM goal_turns") == 0
        assert await scalar(w.engine, "SELECT count(*) FROM goal_intakes") == 0


async def test_activity_keeps_a_draft_and_approved_versions_stay(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.jobs")
    async with world(pg, tmp_path) as w, client(w) as c:
        await approve(c, await i1_to_summary(c, w))
        v = await start_intake(c, w)
        w.clock.advance(7 * DAY)
        await step(c, v, answer="still here")  # activity yesterday relative to the next sweep
        w.clock.advance(DAY)
        await run_sweep(w)
        assert await scalar(w.engine, "SELECT count(*) FROM learner_goals WHERE state = 'draft'") == 1
        await execute(w.engine, "UPDATE courses SET deleted_at = :t, position = NULL WHERE id = :c",
                      t=w.clock() - dt.timedelta(days=30), c=w.courses["ivan"])
        await run_sweep(w)
        assert await scalar(w.engine, "SELECT count(*) FROM learner_goals WHERE state = 'approved'") == 1
