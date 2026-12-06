"""SRV-GOAL FR-GOAL-19, INV-GOAL-5: deletion of goal data, its hooks and its route. [db, api, Hypothesis]

@trace FR-GOAL-19 INV-GOAL-5
"""

from __future__ import annotations

import sys
import types
from pathlib import Path
from typing import Any

import pytest

from .conftest import (
    Pg,
    approve,
    client,
    execute,
    fresh_pg,
    i1_to_summary,
    need,
    rows,
    scalar,
    snapshot,
    start_intake,
    step,
    world,
)

pytestmark = pytest.mark.anyio


async def seed(w: Any, c: Any, handle: str = "ivan") -> None:
    await approve(c, await i1_to_summary(c, w, handle))
    v = await start_intake(c, w, handle)
    await step(c, v, answer="a")
    await execute(w.engine, "INSERT INTO goal_reasks (id, owner_id, course_id, trigger) VALUES (gen_random_uuid(),"
                            " :o, :c, 'half')", o=w.users[handle], c=w.courses[handle])


async def test_course_scope_and_everything(pg: Pg, tmp_path: Path, monkeypatch: Any) -> None:
    store = need("reader.goal.store")
    async with world(pg, tmp_path) as w:
        async with client(w) as c:
            await seed(w, c)
            await start_intake(c, w, material="up-7")
        async with client(w, "anna") as c:
            await seed(w, c, "anna")
        anna_before = {t: [r for r in rs if str(w.users["anna"]) in r] for t, rs in (await snapshot(w.engine)).items()}
        seen: list[tuple[Any, ...]] = []

        async def holder(conn: Any, owner_id: Any, course_id: Any = None) -> None:
            seen.append((owner_id, course_id))

        module = types.ModuleType("tests_goal_holder")
        module.fn = holder  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "tests_goal_holder", module)
        monkeypatch.setattr(store, "GOAL_TEXT_HOLDERS", ("tests_goal_holder:fn",))
        async with w.engine.begin() as conn:
            await store.delete_goal_data(conn, w.users["ivan"], w.courses["ivan"])
        assert seen == [(w.users["ivan"], w.courses["ivan"])]
        assert await scalar(w.engine, "SELECT count(*) FROM learner_goals WHERE owner_id = :o AND course_id = :c",
                            o=w.users["ivan"], c=w.courses["ivan"]) == 0
        assert await scalar(w.engine, "SELECT count(*) FROM goal_reasks WHERE owner_id = :o", o=w.users["ivan"]) == 0
        assert await scalar(w.engine, "SELECT count(*) FROM learner_goals WHERE material_id = 'up-7'") == 1
        async with w.engine.begin() as conn:
            await store.delete_goal_data(conn, w.users["ivan"])
        for table in ("learner_goals", "goal_intakes", "goal_turns", "goal_calls", "goal_reasks"):
            assert await scalar(w.engine, f"SELECT count(*) FROM {table} WHERE owner_id = :o",
                                o=w.users["ivan"]) == 0
        anna_after = {t: [r for r in rs if str(w.users["anna"]) in r] for t, rs in (await snapshot(w.engine)).items()}
        assert anna_after == anna_before


async def test_outside_deletion_an_approved_row_cannot_be_deleted(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal.store")
    from sqlalchemy.exc import DBAPIError

    async with world(pg, tmp_path) as w, client(w) as c:
        await approve(c, await i1_to_summary(c, w))
        with pytest.raises(DBAPIError):
            await execute(w.engine, "DELETE FROM learner_goals")


async def test_the_goal_page_delete(pg_container: tuple[Pg, Any], tmp_path: Path) -> None:
    need("reader.goal.routes")
    async with world(fresh_pg(pg_container), tmp_path) as w, client(w) as c:
        await seed(w, c)
        url = f"/api/goal?course_id={w.courses['ivan']}"
        r = await c.request("DELETE", url, json={"confirm": "anna"})
        assert (r.status_code, r.json()["error"]) == (400, "confirm_mismatch")
        await execute(w.engine, "UPDATE sessions SET created_at = created_at - interval '1 day'")
        r = await c.request("DELETE", url, json={"confirm": "ivan"})
        assert (r.status_code, r.json()["error"]) == (401, "reauth_required")
        assert await scalar(w.engine, "SELECT count(*) FROM learner_goals") == 2
    async with world(fresh_pg(pg_container), tmp_path / "fresh") as w, client(w) as c:
        await seed(w, c)
        await execute(w.engine, "UPDATE courses SET deleted_at = now(), position = NULL WHERE id = :c",
                      c=w.courses["ivan"])  # a tombstoned course's goal can still be deleted
        r = await c.request("DELETE", f"/api/goal?course_id={w.courses['ivan']}", json={"confirm": "ivan"})
        assert r.status_code == 204
        assert await rows(w.engine, "SELECT id FROM learner_goals") == []


async def test_deletion_is_complete_over_generated_data(pg_container: tuple[Pg, Any], tmp_path: Path) -> None:
    """INV-GOAL-5 over a few generated shapes (bounded: each example migrates a database)."""
    store = need("reader.goal.store")
    for n, shape in enumerate(((1, 0), (2, 1), (0, 2))):
        approvals, drafts = shape
        async with world(fresh_pg(pg_container), tmp_path / f"s{n}") as w:
            for handle in ("ivan", "anna"):
                async with client(w, handle) as c:
                    for _ in range(approvals):
                        await approve(c, await i1_to_summary(c, w, handle))
                    for k in range(drafts):
                        await start_intake(c, w, handle, material=f"m-{k}")
            before = await snapshot(w.engine)
            async with w.engine.begin() as conn:
                await store.delete_goal_data(conn, w.users["ivan"], w.courses["ivan"])
            after = await snapshot(w.engine)
            ivan, course = str(w.users["ivan"]), str(w.courses["ivan"])
            for table, rows_before in before.items():
                assert all(r in rows_before for r in after[table]), table  # nothing changed, only removed
                if table in ("learner_goals", "goal_reasks"):
                    kept = [r for r in rows_before if not (ivan in r and course in r)]
                    assert after[table] == kept, table
            assert await scalar(
                w.engine,
                "SELECT count(*) FROM goal_intakes i JOIN learner_goals g ON g.id = i.goal_id"
                " WHERE g.owner_id = :o AND g.course_id = :c", o=w.users["ivan"], c=w.courses["ivan"],
            ) == 0
