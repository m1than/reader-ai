"""SRV-AUTH FR-AUTH-43 (goal_delete_revision, ADR-0046 D6): account deletion also deletes the learner's goal
data, SRV-GOAL's lock before the users row, nothing deleted on a refusal.

@trace FR-AUTH-43
"""

from __future__ import annotations

import sys
import types
import uuid
from pathlib import Path
from typing import Any

import anyio
import pytest
from auth_helpers import execute, scalar
from conftest import Pg
from manage_helpers import as_user, course_for, learner, owner, setup

pytestmark = pytest.mark.anyio
GOAL_TABLES = ("learner_goals", "goal_intakes", "goal_turns", "goal_calls", "goal_reasks")


async def goal_draft(engine: Any, uid: Any) -> None:
    """A material-keyed goal draft with its intake, one turn and one call (SRV-GOAL tables, by SQL)."""
    gid = uuid.uuid4()
    intake = uuid.uuid4()
    await execute(
        engine,
        "INSERT INTO learner_goals (id, owner_id, material_id, state, source)"
        " VALUES (:g, :o, 'up-1', 'draft', 'intake')",
        g=gid, o=uid,
    )
    await execute(
        engine,
        "INSERT INTO goal_intakes (id, owner_id, goal_id, language, course_title, machine, phase, step,"
        " shown_at, created_at) VALUES (:i, :o, :g, 'ru', 'Course', '{}'::jsonb, 'ask', 1, now(), now())",
        i=intake, o=uid, g=gid,
    )
    await execute(
        engine,
        "INSERT INTO goal_turns (owner_id, intake_id, slot, probe, asked, asked_by, asked_at, answer)"
        " VALUES (:o, :i, 'q1', 0, 'What do you want?', 'script', now(), 'an answer')",
        o=uid, i=intake,
    )
    await execute(
        engine,
        "INSERT INTO goal_calls (id, owner_id, intake_id, kind, slot, step, submitted_at, deadline_at, state)"
        " VALUES (gen_random_uuid(), :o, :i, 'probe', 'q1', 1, now(), now(), 'pending')",
        o=uid, i=intake,
    )


async def goal_rows(engine: Any, uid: Any) -> dict[str, int]:
    sql = "SELECT count(*) FROM {} WHERE owner_id = :o"
    return {t: int(await scalar(engine, sql.format(t), o=uid)) for t in GOAL_TABLES}


def recording_holder(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, Any]]:
    from reader.goal import store

    seen: list[tuple[Any, Any]] = []

    async def holder(conn: Any, owner_id: Any, course_id: Any = None) -> None:
        seen.append((owner_id, course_id))

    module = types.ModuleType("tests_auth_goal_holder")
    module.fn = holder  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "tests_auth_goal_holder", module)
    monkeypatch.setattr(store, "GOAL_TEXT_HOLDERS", ("tests_auth_goal_holder:fn",))
    return seen


async def test_a_learner_whose_only_data_is_a_goal_draft_is_deleted(
    pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    s, engine = await setup(pg, tmp_path)
    _, session, _ = await owner(engine)
    anna, _, _ = await learner(engine, "lc-anna")
    await goal_draft(engine, anna)
    assert all(n >= 1 for t, n in (await goal_rows(engine, anna)).items() if t != "goal_reasks")
    seen = recording_holder(monkeypatch)
    async with as_user(s, engine, session) as c:
        r = await c.request("DELETE", f"/api/auth/users/{anna}", json={"confirm": "lc-anna"})
        assert r.status_code == 204, r.text
    assert await goal_rows(engine, anna) == dict.fromkeys(GOAL_TABLES, 0)
    assert await scalar(engine, "SELECT count(*) FROM users WHERE id = :u", u=anna) == 0
    assert seen == [(anna, None)]
    await engine.dispose()


async def test_a_refused_deletion_keeps_every_goal_row(
    pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    s, engine = await setup(pg, tmp_path)
    _, session, _ = await owner(engine)
    anna, _, _ = await learner(engine, "lc-anna")
    _, lesson, sha = await course_for(engine, anna, tmp_path)
    await goal_draft(engine, anna)
    await execute(
        engine,
        "INSERT INTO tutor_questions (owner_id, lesson_id, revision_sha256, question, state)"
        " VALUES (:o, :l, :r, 'Why?', 'answered')",
        o=anna, l=lesson, r=sha,
    )
    before = await goal_rows(engine, anna)
    seen = recording_holder(monkeypatch)
    async with as_user(s, engine, session) as c:
        r = await c.request("DELETE", f"/api/auth/users/{anna}", json={"confirm": "lc-anna"})
        assert (r.status_code, r.json()) == (409, {"error": "user_has_data"})
        wrong = await c.request("DELETE", f"/api/auth/users/{anna}", json={"confirm": "lc-ann"})
        assert (wrong.status_code, wrong.json()) == (400, {"error": "confirm_mismatch"})
    assert await goal_rows(engine, anna) == before
    assert await scalar(engine, "SELECT count(*) FROM users WHERE id = :u", u=anna) == 1
    assert seen == [(anna, None)]  # the holder ran inside the savepoint that was rolled back; not for the 400
    await engine.dispose()


async def test_the_late_violation_path_restores_the_goal_rows(
    pg: Pg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import reader.auth.manage as manage

    s, engine = await setup(pg, tmp_path)
    _, session, _ = await owner(engine)
    anna, _, _ = await learner(engine, "lc-anna")
    await course_for(engine, anna, tmp_path)  # a row the stale owns_data does not see
    await goal_draft(engine, anna)
    before = await goal_rows(engine, anna)

    async def stale_read(conn: Any, uid: Any) -> bool:
        return False

    monkeypatch.setattr(manage, "owns_data", stale_read)
    async with as_user(s, engine, session) as c:
        r = await c.request("DELETE", f"/api/auth/users/{anna}", json={"confirm": "lc-anna"})
        assert (r.status_code, r.json()) == (409, {"error": "user_has_data"})
    assert await goal_rows(engine, anna) == before
    await engine.dispose()


async def test_the_goal_lock_is_taken_before_the_users_row(pg: Pg, tmp_path: Path) -> None:
    from reader.goal import store

    s, engine = await setup(pg, tmp_path)
    _, session, _ = await owner(engine)
    anna, _, _ = await learner(engine, "lc-anna")
    await goal_draft(engine, anna)
    results: list[int] = []
    async with engine.connect() as holder_conn:
        tx = await holder_conn.begin()
        await store.lock(holder_conn, anna)

        async def run() -> None:
            async with as_user(s, engine, session) as c:
                r = await c.request("DELETE", f"/api/auth/users/{anna}", json={"confirm": "lc-anna"})
                results.append(r.status_code)

        async with anyio.create_task_group() as tg:
            tg.start_soon(run)
            waiting: Any = None
            with anyio.fail_after(10):
                while waiting is None:
                    await anyio.sleep(0.05)
                    waiting = await scalar(
                        engine, "SELECT pid FROM pg_locks WHERE locktype = 'advisory' AND NOT granted LIMIT 1"
                    )
            on_users = await scalar(
                engine,
                "SELECT count(*) FROM pg_locks WHERE pid = :p AND relation = 'users'::regclass",
                p=waiting,
            )
            assert on_users == 0  # it waits for the goal lock holding nothing on the users row
            assert results == []
            await tx.rollback()
    assert results == [204]
    assert await goal_rows(engine, anna) == dict.fromkeys(GOAL_TABLES, 0)
    await engine.dispose()
