"""SRV-GOAL FR-GOAL-17: the drift re-ask routes. [api]

@trace FR-GOAL-17
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from .conftest import Pg, approve, client, execute, i1_to_summary, need, rows, scalar, world

pytestmark = pytest.mark.anyio


async def done(w: Any, *idx: int) -> None:
    for i in idx:
        await execute(w.engine, "INSERT INTO lesson_progress (user_id, owner_id, lesson_id, done_at)"
                                " VALUES (:u, :u, :l, now())", u=w.users["ivan"], l=w.lessons["ivan"][i])


async def ask(c: Any, w: Any) -> Any:
    r = await c.post("/api/goal/reasks", json={"course_id": str(w.courses["ivan"])})
    assert r.status_code == 200, r.text
    return r.json()["reask"]


async def test_half_is_offered_once_and_kept_until_answered(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        assert await ask(c, w) is None  # no current goal
        lessons = w.lessons["ivan"]
        await approve(c, await i1_to_summary(c, w), focus_lessons=[str(lessons[0]), str(lessons[1])])
        assert await ask(c, w) is None
        await done(w, 0, 1)
        assert await ask(c, w) is None  # approved less than 7 days ago
        w.clock.advance(7 * 86400)
        offered = await ask(c, w)
        assert offered["trigger"] == "half" and offered["statement"] == "Я хочу проверять подписи сам."
        assert offered["refocus"] is False
        again = await ask(c, w)
        assert again["id"] == offered["id"]
        assert await scalar(w.engine, "SELECT count(*) FROM goal_reasks") == 1
        page = (await c.get(f"/api/goal?course_id={w.courses['ivan']}")).json()
        assert page["reask"] == {"id": offered["id"], "trigger": "half"}
        await execute(w.engine, "UPDATE lessons SET deleted_at = now() WHERE id = :l", l=lessons[1])
        r = await c.post(f"/api/goal/reasks/{offered['id']}", json={"answer": "yes"})
        assert r.status_code == 200
        row = (await rows(w.engine, "SELECT version, source, supersedes, focus_lessons FROM learner_goals"
                                    " WHERE version = 2"))[0]
        assert row[:3] == (2, "recheck", 1) and list(row[3]) == [lessons[0]]
        assert await ask(c, w) is None  # answered; within 7 days
        r = await c.post(f"/api/goal/reasks/{offered['id']}", json={"answer": "yes"})
        assert (r.status_code, r.json()["error"]) == (404, "reask_unknown")


async def test_replan_adjust_and_drop_part_write_no_version(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        await approve(c, await i1_to_summary(c, w))
        w.clock.advance(7 * 86400)
        await execute(w.engine, "UPDATE study_plans SET confirmed_at = :t WHERE course_id = :c",
                      t=w.clock(), c=w.courses["ivan"])
        w.clock.advance(60)
        offered = await ask(c, w)
        assert offered["trigger"] == "replan"
        r = await c.post(f"/api/goal/reasks/{offered['id']}", json={"answer": "adjust"})
        assert r.status_code == 200
        assert await scalar(w.engine, "SELECT max(version) FROM learner_goals") == 1
        w.clock.advance(8 * 86400)
        await execute(w.engine, "UPDATE study_plans SET confirmed_at = :t WHERE course_id = :c",
                      t=w.clock() - dt.timedelta(hours=1), c=w.courses["ivan"])
        second = await ask(c, w)
        r = await c.post(f"/api/goal/reasks/{second['id']}", json={"answer": "drop_part"})
        assert r.status_code == 200
        assert await scalar(w.engine, "SELECT max(version) FROM learner_goals") == 1


async def test_yes_after_a_withdraw_and_foreign_reasks(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w:
        async with client(w) as c:
            await approve(c, await i1_to_summary(c, w))
            await done(w, 0, 1)
            w.clock.advance(7 * 86400)
            offered = await ask(c, w)
            r = await c.post("/api/goal/versions", json={"course_id": str(w.courses["ivan"]), "base_version": 1,
                                                         "action": "withdraw"})
            assert r.status_code == 201
            still = await ask(c, w)  # the open re-ask outlives the withdrawal
            assert (still["id"], still["statement"], still["refocus"]) == (offered["id"], None, False)
            r = await c.post(f"/api/goal/reasks/{offered['id']}", json={"answer": "yes"})
            assert r.status_code == 200
            assert await scalar(w.engine, "SELECT max(version) FROM learner_goals") == 2  # no recheck version
        async with client(w, "anna") as other:
            r = await other.post(f"/api/goal/reasks/{offered['id']}", json={"answer": "yes"})
            assert (r.status_code, r.json()["error"]) == (404, "reask_unknown")
            r = await other.post("/api/goal/reasks", json={"course_id": str(w.courses["ivan"])})
            assert (r.status_code, r.json()["error"]) == (404, "course_unknown")
