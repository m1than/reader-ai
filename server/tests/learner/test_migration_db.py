"""SRV-LEARNER migration learner_0001: tables, constraints, append-only triggers. [db]

@trace FR-LEARNER-2
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest

from .conftest import Pg, execute, make_world, need, rows, scalar

pytestmark = pytest.mark.anyio
TABLES = ("learner_events", "diagnoses", "learner_routes")


async def _event(w: Any, handle: str, kind: str, session: uuid.UUID, **extra: Any) -> uuid.UUID:
    event_id = uuid.uuid4()
    columns = {
        "id": event_id,
        "owner_id": w.users[handle],
        "kind": kind,
        "session_id": session,
        "course_id": w.courses[handle],
        "lesson_id": w.lessons[handle],
        "revision_sha256": w.shas[handle],
        **extra,
    }
    names = ", ".join(columns)
    values = ", ".join(f":{k}" for k in columns)
    await execute(w, f"INSERT INTO learner_events ({names}) VALUES ({values})", **columns)  # noqa: S608
    return event_id


async def _statement(w: Any, handle: str, event: uuid.UUID) -> str:
    sid = uuid.uuid4().hex * 2
    await execute(
        w,
        "INSERT INTO diagnoses (owner_id, id, session_id, course_id, rule, concept, events, rules_version,"
        " registry_version, route_action, language, text) VALUES (:o, :i, :s, :c, 'gap.error_run', 'con:a',"
        " ARRAY[CAST(:e AS uuid)], 1, 0, 'review', 'en', 't')",
        o=w.users[handle],
        i=sid,
        s=uuid.uuid4(),
        c=w.courses[handle],
        e=event,
    )
    await execute(
        w,
        "INSERT INTO learner_routes (owner_id, id, statement_id, action, course_id, concepts, items, minutes,"
        " optional, rules_version, offered_from) VALUES (:o, :i, :s, 'review', :c, ARRAY['con:a'],"
        " CAST('[]' AS jsonb), 1, true, 1, current_date)",
        o=w.users[handle],
        i=uuid.uuid4().hex * 2,
        s=sid,
        c=w.courses[handle],
    )
    return sid


async def test_tables_constraints_and_triggers(pg: Pg, tmp_path: Path) -> None:
    need("reader.learner.store")
    w = await make_world(pg, tmp_path)
    try:
        for table in TABLES:
            assert await scalar(w, "SELECT to_regclass(:t) IS NOT NULL", t=table)
        session = uuid.uuid4()
        start = await _event(w, "anna", "session_start", session, session_kind="lesson")
        # the partial unique indexes
        with pytest.raises(Exception, match=r"unique|duplicate"):
            await _event(w, "anna", "session_start", session, session_kind="lesson")
        await _event(w, "anna", "session_end", session)
        with pytest.raises(Exception, match=r"unique|duplicate"):
            await _event(w, "anna", "session_end", session)
        # CHECKs
        for bad in ({"session_kind": None}, {"session_kind": "other"}):
            with pytest.raises(Exception, match=r"check|violates"):
                await _event(w, "anna", "session_start", uuid.uuid4(), **bad)
        with pytest.raises(Exception, match=r"check|violates"):
            await _event(w, "anna", "answer", session, outcome="maybe")
        with pytest.raises(Exception, match=r"check|violates"):
            await _event(w, "anna", "lab_run", session, served_as="recheck")
        with pytest.raises(Exception, match="foreign key"):
            await _event(w, "anna", "answer", session, revision_sha256="f" * 64)
        sid = await _statement(w, "anna", start)
        # append-only
        for sql in (
            "UPDATE learner_events SET detail = '{}'",
            "UPDATE diagnoses SET text = 'x'",
            "UPDATE learner_routes SET minutes = 2",
            "DELETE FROM learner_events",
            "DELETE FROM diagnoses",
            "DELETE FROM learner_routes",
            "TRUNCATE learner_events CASCADE",
            "TRUNCATE diagnoses CASCADE",
            "TRUNCATE learner_routes",
        ):
            with pytest.raises(Exception, match="append-only"):
                await execute(w, sql)
        from reader.auth.manage import owns_data

        async with w.engine.connect() as conn:
            assert await owns_data(conn, w.users["anna"])
        # a flagged DELETE succeeds; routes go by cascade
        from sqlalchemy import text

        async with w.engine.begin() as conn:
            await conn.execute(text("SET LOCAL reader.learner_delete = 'on'"))
            await conn.execute(text("DELETE FROM diagnoses WHERE id = :i"), {"i": sid})
            await conn.execute(text("DELETE FROM learner_events WHERE owner_id = :o"), {"o": w.users["anna"]})
        for table in TABLES:
            assert await scalar(w, f"SELECT count(*) FROM {table}") == 0  # noqa: S608
    finally:
        await w.engine.dispose()


async def test_downgrade_drops_exactly_the_three_tables(pg: Pg, tmp_path: Path) -> None:
    need("reader.learner.store")
    w = await make_world(pg, tmp_path)
    try:
        before = {
            r["tablename"]
            for r in await rows(w, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        }
        assert set(TABLES) <= before
        import importlib

        from sqlalchemy import text

        heads = {r["version_num"] for r in await rows(w, "SELECT version_num FROM alembic_version")}
        assert "learner_0002" in heads  # the branch head since diagram_revision (FR-LEARNER-2)
        migration = importlib.import_module("reader.learner.migrations.learner_0001")
        assert migration.depends_on == "lessons_0001"
        assert migration.branch_labels == ("learner",)
        async with w.engine.begin() as conn:
            for statement in migration.DOWNGRADE:
                await conn.execute(text(statement))
        after = {
            r["tablename"]
            for r in await rows(w, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        }
        assert before - after == set(TABLES)
    finally:
        await w.engine.dispose()
