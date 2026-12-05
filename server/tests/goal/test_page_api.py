"""SRV-GOAL FR-GOAL-13: the goal page and read-time lesson-id validation. [api]

@trace FR-GOAL-13
"""

from __future__ import annotations

from pathlib import Path

import pytest

from .conftest import Pg, approve, client, execute, fixture, i1_to_summary, need, world

pytestmark = pytest.mark.anyio
SCRIPT = fixture("intake.yaml")


async def test_page_body_and_validation(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        lessons = w.lessons["ivan"]
        v = await i1_to_summary(c, w)
        await approve(c, v, focus_lessons=[str(lessons[0]), str(lessons[1])], skip_lessons=[str(lessons[3])])
        r = await c.get(f"/api/goal?course_id={w.courses['ivan']}&language=en")
        body = r.json()
        assert set(body) == {"course_id", "current", "draft", "reask", "versions", "flags", "texts"}
        assert body["current"]["version"] == 1
        assert body["current"]["focus_lessons"] == [str(lessons[0]), str(lessons[1])]
        assert body["current"]["dropped"] == 0
        assert body["flags"] == {"no_focus": False, "most_not_needed": False, "refocus": False}
        assert body["texts"]["notices"]["withdraw"] == SCRIPT["notices"]["withdraw"]["en"]
        assert body["versions"] == [
            {"version": 1, "state": "approved", "source": "intake", "created_at": body["versions"][0]["created_at"],
             "approved_at": body["versions"][0]["approved_at"]}
        ]
        # a lesson deleted, and a re-plan that replaced a lesson id (the old lesson deleted, a new one inserted)
        await execute(w.engine, "UPDATE lessons SET deleted_at = now() WHERE id = :l", l=lessons[1])
        body = (await c.get(f"/api/goal?course_id={w.courses['ivan']}")).json()
        assert body["current"]["focus_lessons"] == [str(lessons[0])]
        assert body["current"]["dropped"] == 1
        assert body["flags"]["refocus"] is True
        await execute(w.engine, "UPDATE lessons SET deleted_at = now() WHERE id = :l", l=lessons[0])
        body = (await c.get(f"/api/goal?course_id={w.courses['ivan']}")).json()
        assert body["current"]["focus_lessons"] == []
        assert body["flags"]["no_focus"] is True


async def test_most_not_needed(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        lessons = w.lessons["ivan"]
        v = await i1_to_summary(c, w)
        await approve(c, v, focus_lessons=[str(lessons[0])], skip_lessons=[str(x) for x in lessons[1:]])
        body = (await c.get(f"/api/goal?course_id={w.courses['ivan']}")).json()
        assert body["flags"]["most_not_needed"] is True


async def test_deleted_and_foreign_courses(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        v = await i1_to_summary(c, w)
        await approve(c, v)
        r = await c.get(f"/api/goal?course_id={w.courses['anna']}")
        assert (r.status_code, r.json()["error"]) == (404, "course_unknown")
        await execute(w.engine, "UPDATE courses SET deleted_at = now(), position = NULL WHERE id = :c",
                      c=w.courses["ivan"])
        r = await c.get(f"/api/goal?course_id={w.courses['ivan']}")
        assert (r.status_code, r.json()["error"]) == (404, "course_unknown")
        store = need("reader.goal.store")
        async with w.engine.connect() as conn:
            assert await store.current_goal(conn, w.users["ivan"], w.courses["ivan"]) is None
        await execute(w.engine, "UPDATE courses SET deleted_at = NULL, position = 1 WHERE id = :c",
                      c=w.courses["ivan"])
        body = (await c.get(f"/api/goal?course_id={w.courses['ivan']}")).json()
        assert body["current"]["version"] == 1  # a restore brings the goal back (interpretation vii)
