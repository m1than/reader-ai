"""SRV-GOAL INV-GOAL-2: every lesson id a read returns is a live lesson of the course at that read. [db,
Hypothesis]

@trace INV-GOAL-2
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import anyio
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from .conftest import Pg, approve, client, execute, fresh_pg, i1_to_summary, need, rows, world

OPS = st.lists(
    st.one_of(
        st.tuples(st.just("delete"), st.integers(0, 3)),
        st.tuples(st.just("replan"), st.integers(0, 3)),  # the lesson's id replaced: old deleted, a new one added
        st.tuples(st.just("restore"), st.integers(0, 3)),
    ),
    max_size=6,
)


@settings(max_examples=8, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(focus=st.lists(st.integers(0, 3), min_size=1, max_size=3, unique=True), ops=OPS)
def test_reads_return_only_live_lessons(
    pg_container: tuple[Pg, Any], tmp_path: Path, focus: list[int], ops: list[tuple[str, int]]
) -> None:
    store = need("reader.goal.store")
    reads = need("reader.goal.reads")

    async def run() -> None:
        async with world(fresh_pg(pg_container), tmp_path) as w:
            lessons = w.lessons["ivan"]
            async with client(w) as c:
                skip = [str(lessons[i]) for i in range(4) if i not in focus][:1]
                await approve(c, await i1_to_summary(c, w), focus_lessons=[str(lessons[i]) for i in focus],
                              skip_lessons=skip)
                for op, i in ops:
                    if op == "delete" or op == "replan":
                        await execute(w.engine, "UPDATE lessons SET deleted_at = now() WHERE id = :l", l=lessons[i])
                    if op == "replan":
                        await execute(w.engine, "INSERT INTO lessons (owner_id, course_id, ordinal, title)"
                                                " VALUES (:o, :c, (SELECT max(ordinal) + 1 FROM lessons), 'new')",
                                      o=w.users["ivan"], c=w.courses["ivan"])
                    if op == "restore":
                        await execute(w.engine, "UPDATE lessons SET deleted_at = NULL WHERE id = :l", l=lessons[i])
                    live = {r[0] for r in await rows(w.engine, "SELECT id FROM lessons WHERE course_id = :c"
                                                                " AND deleted_at IS NULL", c=w.courses["ivan"])}
                    asked: list[Any] = []

                    def teaches(lesson: Any, asked: list[Any] = asked) -> set[str]:
                        asked.append(lesson)
                        return set()

                    async with w.engine.connect() as conn:
                        goal = await store.current_goal(conn, w.users["ivan"], w.courses["ivan"])
                        await reads.goal_relevant_set(conn, w.users["ivan"], w.courses["ivan"], teaches, dict)
                    assert set(goal.focus_lessons) <= live and set(goal.skip_lessons) <= live
                    assert set(asked) <= live
                    page = (await c.get(f"/api/goal?course_id={w.courses['ivan']}")).json()["current"]
                    assert {str(x) for x in live} >= set(page["focus_lessons"]) | set(page["skip_lessons"])

    anyio.run(run)
