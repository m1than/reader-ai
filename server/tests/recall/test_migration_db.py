"""SRV-RECALL migration recall_0001: recall_settings with its keys and CHECK. [db]

@trace FR-RECALL-9
"""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from .conftest import Pg, execute, make_world, need, rows

pytestmark = pytest.mark.anyio
INSERT = "INSERT INTO recall_settings (owner_id, course_id, retention_percent) VALUES (:o, :c, :p)"


async def test_table_keys_and_check(pg: Pg, tmp_path: Path) -> None:
    need("reader.recall.migrations.recall_0001")
    w = await make_world(pg, tmp_path)
    try:
        anna, ivan = w.users["anna"], w.users["ivan"]
        for bad in (69, 98):
            with pytest.raises(IntegrityError):
                await execute(w, INSERT, o=anna, c=w.courses["anna"], p=bad)
        await execute(w, INSERT, o=anna, c=w.courses["anna"], p=70)
        await execute(w, INSERT, o=ivan, c=w.courses["ivan"], p=97)
        with pytest.raises(IntegrityError):  # the primary key
            await execute(w, INSERT, o=anna, c=w.courses["anna"], p=80)
        with pytest.raises(IntegrityError):  # another user's course: the composite foreign key
            await execute(w, INSERT, o=anna, c=w.courses["ivan"], p=80)
        fks = await rows(
            w,
            "SELECT confrelid::regclass::text AS target, confdeltype::text AS confdeltype,"
            " pg_get_constraintdef(oid) AS def"
            " FROM pg_constraint WHERE conrelid = 'recall_settings'::regclass AND contype = 'f'",
        )
        users = [f for f in fks if f["target"] == "users"]
        assert len(users) == 1 and users[0]["confdeltype"] == "r" and "(owner_id)" in users[0]["def"]
        courses = [f for f in fks if f["target"] == "courses"]
        assert len(courses) == 1 and courses[0]["confdeltype"] == "r"
        assert "(course_id, owner_id)" in courses[0]["def"]
    finally:
        await w.engine.dispose()


async def test_downgrade_drops_exactly_this_table(pg: Pg, tmp_path: Path) -> None:
    need("reader.recall.migrations.recall_0001")
    w = await make_world(pg, tmp_path)
    try:
        listing = "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        before = {r["tablename"] for r in await rows(w, listing)}
        heads = {r["version_num"] for r in await rows(w, "SELECT version_num FROM alembic_version")}
        assert "recall_0001" in heads
        migration = importlib.import_module("reader.recall.migrations.recall_0001")
        assert migration.depends_on == "lessons_0001"
        assert migration.branch_labels == ("recall",)
        async with w.engine.begin() as conn:
            for statement in migration.DOWNGRADE:
                await conn.execute(text(statement))
        after = {r["tablename"] for r in await rows(w, listing)}
        assert before - after == {"recall_settings"}
    finally:
        await w.engine.dispose()
