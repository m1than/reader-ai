"""SRV-GOAL FR-GOAL-20, INV-GOAL-7: export of goal versions as JSON Lines and the restore. [db]

@trace FR-GOAL-20 INV-GOAL-7
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

import pytest

from .conftest import Pg, approve, client, i1_to_summary, need, scalar, start_intake, world

pytestmark = pytest.mark.anyio


async def current(w: Any, owner: uuid.UUID, course: uuid.UUID) -> Any:
    store = need("reader.goal.store")
    async with w.engine.connect() as conn:
        return await store.current_goal(conn, owner, course)


async def test_export_shape_and_round_trip(pg: Pg, tmp_path: Path) -> None:
    export = need("reader.goal.export")
    async with world(pg, tmp_path) as w:
        lessons = w.lessons["ivan"]
        async with client(w) as c:
            await approve(c, await i1_to_summary(c, w), focus_lessons=[str(lessons[0])])
            r = await c.post("/api/goal/versions", json={"course_id": str(w.courses["ivan"]), "base_version": 1,
                                                         "action": "withdraw"})
            assert r.status_code == 201
            await approve(c, await i1_to_summary(c, w), focus_lessons=[str(lessons[1])])
            await start_intake(c, w, material="up-x")  # a draft: not exported
        async with w.engine.connect() as conn:
            data = await export.goals_jsonl(conn, w.users["ivan"])
            again = await export.goals_jsonl(conn, w.users["ivan"])
        assert data == again and data.endswith(b"\n")
        lines = [json.loads(x) for x in data.decode("utf-8").splitlines()]
        assert [(x["version"], x["state"]) for x in lines] == [(1, "approved"), (2, "withdrawn"), (3, "approved")]
        assert all("owner_id" not in x and "id" not in x for x in lines)
        assert all(list(x) == sorted(x) for x in lines)
        assert "Я хочу" in data.decode("utf-8") and "\\u042f" not in data.decode("utf-8")  # no ASCII escaping
        # restore into anna (a fresh learner for this course id) with maps to her course and lessons
        course_map = {w.courses["ivan"]: w.courses["anna"]}
        lesson_map = {a: b for a, b in zip(lessons, w.lessons["anna"], strict=True)}
        async with w.engine.begin() as conn:
            await export.import_goals(conn, w.users["anna"], data, course_map, lesson_map)
        mine = await current(w, w.users["ivan"], w.courses["ivan"])
        restored = await current(w, w.users["anna"], w.courses["anna"])
        assert restored.version == mine.version == 3
        assert restored.statement == mine.statement
        assert list(restored.focus_lessons) == [w.lessons["anna"][1]]
        with pytest.raises(export.ImportRefused):  # rows exist for that course
            async with w.engine.begin() as conn:
                await export.import_goals(conn, w.users["anna"], data, course_map, lesson_map)


async def test_invalid_lines_are_refused_and_nothing_is_written(pg: Pg, tmp_path: Path) -> None:
    export = need("reader.goal.export")
    async with world(pg, tmp_path) as w:
        async with client(w) as c:
            await approve(c, await i1_to_summary(c, w))
        async with w.engine.connect() as conn:
            line = json.loads((await export.goals_jsonl(conn, w.users["ivan"])).decode("utf-8"))
        course_map = {w.courses["ivan"]: w.courses["anna"]}
        for bad in (
            {**line, "use_contexts": [{"where": 5, "how": ""}]},
            {**line, "use_contexts": [{"where": "", "how": "x" * 201}]},
            {**line, "outcome": "a\x07b"},
            {**line, "state": "draft"},
            {**line, "version": 0},
            {**line, "extra": 1},
        ):
            # each bad line alone, into a learner with no rows: only field validation can refuse it
            data = (json.dumps(bad, ensure_ascii=False) + "\n").encode()
            with pytest.raises(export.ImportRefused):
                async with w.engine.begin() as conn:
                    await export.import_goals(conn, w.users["anna"], data, course_map, {})
            assert await scalar(w.engine, "SELECT count(*) FROM learner_goals WHERE owner_id = :o",
                                o=w.users["anna"]) == 0


async def test_unmapped_lessons_are_dropped(pg: Pg, tmp_path: Path) -> None:
    export = need("reader.goal.export")
    async with world(pg, tmp_path) as w:
        lessons = w.lessons["ivan"]
        async with client(w) as c:
            await approve(c, await i1_to_summary(c, w), focus_lessons=[str(lessons[0]), str(lessons[1])])
        async with w.engine.connect() as conn:
            data = await export.goals_jsonl(conn, w.users["ivan"])
        async with w.engine.begin() as conn:
            await export.import_goals(conn, w.users["anna"], data, {w.courses["ivan"]: w.courses["anna"]},
                                      {lessons[1]: w.lessons["anna"][2]})
        restored = await current(w, w.users["anna"], w.courses["anna"])
        assert list(restored.focus_lessons) == [w.lessons["anna"][2]]
