"""SRV-GOAL FR-GOAL-2: the goal tables, their CHECKs, partial unique indexes and append-only triggers. [db]

@trace FR-GOAL-2
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest

from .conftest import GOAL_TABLES, Pg, World, execute, need, rows, scalar, world

pytestmark = pytest.mark.anyio


async def insert_goal(w: World, handle: str = "ivan", **cols: Any) -> uuid.UUID:
    from sqlalchemy import text

    values = {"owner_id": w.users[handle], "course_id": w.courses.get(handle), "state": "draft", "source": "intake",
              **cols}
    names = ", ".join(values)
    params = ", ".join(f":{k}" for k in values)
    async with w.engine.begin() as conn:
        gid: uuid.UUID = (
            await conn.execute(text(f"INSERT INTO learner_goals ({names}) VALUES ({params}) RETURNING id"), values)
        ).scalar_one()
    return gid


async def approved(w: World, version: int = 1) -> uuid.UUID:
    import datetime as dt

    return await insert_goal(
        w, state="approved", version=version, statement="Я хочу.", approved_at=dt.datetime.now(dt.UTC)
    )


async def raises(w: World, sql: str, **params: Any) -> None:
    from sqlalchemy.exc import DBAPIError

    with pytest.raises(DBAPIError):
        await execute(w.engine, sql, **params)


async def test_tables_and_checks(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal")
    async with world(pg, tmp_path) as w:
        for table in GOAL_TABLES:
            assert await scalar(w.engine, "SELECT to_regclass(:t) IS NOT NULL", t=table), table
        await raises(w, "INSERT INTO learner_goals (owner_id, state, source) VALUES (:o, 'draft', 'intake')",
                     o=w.users["ivan"])  # neither course nor material
        await raises(w, "INSERT INTO learner_goals (owner_id, course_id, state, source, version) "
                        "VALUES (:o, :c, 'draft', 'intake', 1)", o=w.users["ivan"], c=w.courses["ivan"])
        await raises(w, "INSERT INTO learner_goals (owner_id, course_id, state, source, version, approved_at) "
                        "VALUES (:o, :c, 'approved', 'intake', 1, now())", o=w.users["ivan"], c=w.courses["ivan"])
        await raises(w, "INSERT INTO learner_goals (owner_id, course_id, state, source, goal_kind) "
                        "VALUES (:o, :c, 'draft', 'intake', 'hobby')", o=w.users["ivan"], c=w.courses["ivan"])
        await raises(w, "INSERT INTO learner_goals (owner_id, course_id, state, source) "
                        "VALUES (:o, :c, 'draft', 'intake')", o=w.users["anna"], c=w.courses["ivan"])  # not the owner
        await raises(w, "INSERT INTO learner_goals (owner_id, material_id, state, source, outcome) "
                        "VALUES (:o, 'm', 'draft', 'intake', repeat('x', 501))", o=w.users["ivan"])


async def test_one_draft_per_course_and_per_material(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal")
    async with world(pg, tmp_path) as w:
        await insert_goal(w)
        await raises(w, "INSERT INTO learner_goals (owner_id, course_id, state, source) "
                        "VALUES (:o, :c, 'draft', 'intake')", o=w.users["ivan"], c=w.courses["ivan"])
        await insert_goal(w, course_id=None, material_id="m-1")
        await raises(w, "INSERT INTO learner_goals (owner_id, material_id, state, source) "
                        "VALUES (:o, 'm-1', 'draft', 'intake')", o=w.users["ivan"])
        await insert_goal(w, "anna", course_id=None, material_id="m-1")  # another learner's key


async def test_append_only_triggers(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal")
    async with world(pg, tmp_path) as w:
        draft = await insert_goal(w, course_id=None, material_id="m-2")
        await execute(w.engine, "UPDATE learner_goals SET outcome = 'x' WHERE id = :i", i=draft)
        await execute(w.engine, "DELETE FROM learner_goals WHERE id = :i", i=draft)
        gid = await approved(w)
        await raises(w, "UPDATE learner_goals SET statement = 'другое' WHERE id = :i", i=gid)
        await raises(w, "UPDATE learner_goals SET state = 'draft', version = NULL WHERE id = :i", i=gid)
        await raises(w, "DELETE FROM learner_goals WHERE id = :i", i=gid)
        await raises(w, "TRUNCATE learner_goals CASCADE")
        from sqlalchemy import text

        async with w.engine.begin() as conn:
            await conn.execute(text("SET LOCAL reader.goal_delete = 'on'"))
            await conn.execute(text("DELETE FROM learner_goals WHERE id = :i"), {"i": gid})
        assert await scalar(w.engine, "SELECT count(*) FROM learner_goals WHERE id = :i", i=gid) == 0


async def test_reask_answer_is_set_once(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal")
    async with world(pg, tmp_path) as w:
        rid = uuid.uuid4()
        await execute(w.engine, "INSERT INTO goal_reasks (id, owner_id, course_id, trigger) VALUES (:i, :o, :c, 'half')",
                      i=rid, o=w.users["ivan"], c=w.courses["ivan"])
        await execute(w.engine, "UPDATE goal_reasks SET answer = 'yes', answered_at = now() WHERE id = :i", i=rid)
        await raises(w, "UPDATE goal_reasks SET answer = 'adjust' WHERE id = :i", i=rid)
        await raises(w, "UPDATE goal_reasks SET trigger = 'replan' WHERE id = :i", i=rid)
        await raises(w, "DELETE FROM goal_reasks WHERE id = :i", i=rid)


async def test_owns_data_counts_a_goal_row(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal")
    async with world(pg, tmp_path) as w:
        import secrets

        from reader.auth import manage

        await execute(
            w.engine,
            "INSERT INTO users (handle, role, webauthn_user_id, display_name, consent_evaluation, handle_skeleton)"
            " VALUES ('zoe', 'learner', :w, 'zoe', false, 'zoe')", w=secrets.token_bytes(64),
        )
        zoe = await scalar(w.engine, "SELECT id FROM users WHERE handle = 'zoe'")
        w.users["zoe"] = zoe
        async with w.engine.connect() as conn:
            assert await manage.owns_data(conn, zoe) is False
        await insert_goal(w, "zoe", course_id=None, material_id="m-3")
        async with w.engine.connect() as conn:
            assert await manage.owns_data(conn, zoe) is True


async def test_downgrade_drops_exactly_the_goal_tables(pg: Pg, tmp_path: Path) -> None:
    need("reader.goal")
    async with world(pg, tmp_path) as w:
        from alembic import command

        from reader.db import alembic_config

        before = {r[0] for r in await rows(w.engine, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")}

        def down(sync_conn: Any) -> None:
            config = alembic_config()
            config.attributes["connection"] = sync_conn
            command.downgrade(config, "goal@base")

        async with w.engine.connect() as conn:
            await conn.run_sync(down)
            await conn.commit()
        after = {r[0] for r in await rows(w.engine, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")}
        assert before - after == set(GOAL_TABLES)
