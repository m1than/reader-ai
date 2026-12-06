"""SRV-GOAL FR-GOAL-14: edit, consent and withdraw as new versions. [api]

@trace FR-GOAL-14
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from .conftest import Pg, approve, bounds, client, i1_to_summary, need, rows, scalar, world

pytestmark = pytest.mark.anyio


def fields(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "statement": "Я хочу проверять подписи сам.", "outcome": None, "why": None, "evidence": None,
        "experience": None, "obstacle": None, "if_then": None, "use_contexts": [], "goal_kind": None,
        "self_level": None, "focus_lessons": [], "skip_lessons": [], "consent": {"tutor": False, "compile": False},
    }
    return {**base, **over}


async def post(c: Any, course: Any, base: int | None, action: str, **body: Any) -> Any:
    return await c.post("/api/goal/versions", json={"course_id": str(course), "base_version": base, "action": action,
                                                    **body})


async def test_edit_withdraw_and_edit_again(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        course = w.courses["ivan"]
        await approve(c, await i1_to_summary(c, w))
        r = await post(c, course, 1, "edit", fields=fields(consent={"tutor": True, "compile": False}))
        assert (r.status_code, r.json()) == (201, {"version": 2})
        assert (await rows(w.engine, "SELECT source, supersedes, consent_tutor FROM learner_goals WHERE version = 2"))[0] == (
            "edit", 1, True,
        )
        stale = await post(c, course, 1, "edit", fields=fields())
        assert (stale.status_code, stale.json()["error"]) == (409, "version_stale")
        r = await post(c, course, 2, "withdraw")
        assert r.json() == {"version": 3}
        page = (await c.get(f"/api/goal?course_id={course}")).json()
        assert page["current"] is None
        assert await scalar(w.engine, "SELECT count(*) FROM learner_goals") == 3
        row = (await rows(w.engine, "SELECT state, statement, consent_tutor FROM learner_goals WHERE version = 3"))[0]
        assert row == ("withdrawn", None, False)
        r = await post(c, course, 3, "edit", fields=fields(statement="Снова"))
        assert r.json() == {"version": 4}
        assert (await c.get(f"/api/goal?course_id={course}")).json()["current"]["statement"] == "Снова"


async def test_edit_validation(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        course = w.courses["ivan"]
        lessons = w.lessons["ivan"]
        cases = [
            (fields(statement=""), 400, "goal_invalid"),
            (fields(outcome="я" * 501), 400, "goal_invalid"),
            (fields(why="a\x00"), 400, "goal_invalid"),
            (fields(use_contexts=[{"where": "", "how": ""}] * 4), 400, "goal_invalid"),
            (fields(goal_kind="hobby"), 400, "goal_invalid"),
            (fields(focus_lessons=[str(x) for x in lessons] + [str(lessons[0])] * 2), 400, "goal_invalid"),
            (fields(focus_lessons=[str(lessons[0])], skip_lessons=[str(lessons[0])]), 400, "lesson_unknown"),
            (fields(focus_lessons=[str(w.lessons["anna"][0])]), 400, "lesson_unknown"),
        ]
        for body, status, code in cases:
            r = await post(c, course, None, "edit", fields=body)
            assert (r.status_code, r.json()["error"]) == (status, code), body
        r = await post(c, w.courses["anna"], None, "edit", fields=fields())
        assert (r.status_code, r.json()["error"]) == (404, "course_unknown")
        r = await post(c, course, None, "edit", fields=fields(use_contexts=[{"where": "", "how": ""},
                                                                          {"where": "на работе", "how": ""}]))
        assert r.status_code == 201
        assert await scalar(w.engine, "SELECT use_contexts::text FROM learner_goals") == (
            '[{"how": "", "where": "на работе"}]'
        )


async def test_concurrent_edits_on_one_base(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(pg, tmp_path) as w, client(w) as c:
        course = w.courses["ivan"]
        await approve(c, await i1_to_summary(c, w))
        n = bounds()["concurrent_runs"]
        results = await asyncio.gather(*(post(c, course, 1, "edit", fields=fields(statement=f"v{i}"))
                                         for i in range(n)))
        assert sorted(r.status_code for r in results) == [201] + [409] * (n - 1)
        assert await scalar(w.engine, "SELECT max(version) FROM learner_goals") == 2
