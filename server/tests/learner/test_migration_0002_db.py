"""SRV-LEARNER migration learner_0002 (diagram_revision FR-LEARNER-2): new kinds, answer type and columns,
their CHECKs, the unique tuple of the diagram kinds, and the downgrade refusals. [db]

@trace FR-LEARNER-2
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest

from .conftest import Pg, execute, make_world, need, rows, scalar

pytestmark = pytest.mark.anyio
DIAGRAM_COLUMNS = ("diagram_id", "diagram_role", "diagram_roles", "rules_version", "registry_version")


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


async def _downgrade(w: Any, statements: tuple[str, ...]) -> None:
    """Runs the migration's DOWNGRADE statements in one transaction, as Alembic does."""
    from sqlalchemy import text

    async with w.engine.begin() as conn:
        for statement in statements:
            await conn.execute(text(statement))


async def _columns(w: Any) -> set[str]:
    found = await rows(
        w, "SELECT column_name FROM information_schema.columns WHERE table_name = 'learner_events'"
    )
    return {r["column_name"] for r in found}


async def test_upgrade_accepts_the_diagram_kinds_columns_and_graph(pg: Pg, tmp_path: Path) -> None:
    need("reader.learner.migrations.learner_0002")
    w = await make_world(pg, tmp_path)
    try:
        session = uuid.uuid4()
        await _event(w, "anna", "session_start", session, session_kind="lesson")
        assert set(DIAGRAM_COLUMNS) <= await _columns(w)
        base = {"cell_id": "f01-explain", "diagram_id": "dia:a", "diagram_role": "worked"}
        versions = {"rules_version": 2, "registry_version": 0}
        for missing in ("diagram_role", "rules_version", "diagram_id"):
            extra = {**base, **versions}
            extra.pop(missing)
            with pytest.raises(Exception, match=r"check|violates"):
                await _event(w, "anna", "diagram_shown", session, **extra)
        with pytest.raises(Exception, match=r"check|violates"):
            await _event(w, "anna", "diagram_shown", session, **{**base, **versions, "diagram_role": "other"})
        with pytest.raises(Exception, match=r"check|violates"):
            await _event(w, "anna", "diagram_shown", session, **{**base, **versions, "diagram_id": "d" * 65})
        with pytest.raises(Exception, match=r"check|violates"):
            await _event(w, "anna", "answer", session, outcome="correct", attempt=1, diagram_id="dia:a")
        with pytest.raises(Exception, match=r"check|violates"):
            await _event(w, "anna", "answer", session, outcome="correct", attempt=1, diagram_roles="{}")
        with pytest.raises(Exception, match=r"check|violates"):
            await _event(w, "anna", "answer", session, outcome="correct", attempt=1, rules_version=2)
        await _event(
            w, "anna", "session_start", uuid.uuid4(), session_kind="review", diagram_roles="{}", **versions
        )
        await _event(w, "anna", "diagram_shown", session, **base, **versions)
        with pytest.raises(Exception, match=r"unique|duplicate"):
            await _event(w, "anna", "diagram_shown", session, **base, **versions)
        await _event(
            w,
            "anna",
            "answer",
            session,
            cell_id="f01-check",
            item_id="g1",
            answer_type="graph",
            outcome="wrong",
            attempt=1,
            served_as="in_lesson",
            concepts=["con:catch-up-probability"],
        )
    finally:
        await w.engine.dispose()


async def test_downgrade_restores_the_old_checks_without_diagram_rows(pg: Pg, tmp_path: Path) -> None:
    from sqlalchemy import text

    migration = need("reader.learner.migrations.learner_0002")
    w = await make_world(pg, tmp_path)
    try:
        async with w.engine.begin() as conn:
            for statement in migration.DOWNGRADE:
                await conn.execute(text(statement))
        assert not set(DIAGRAM_COLUMNS) & await _columns(w)
        with pytest.raises(Exception, match=r"check|violates"):
            await _event(w, "anna", "diagram_shown", uuid.uuid4())
        with pytest.raises(Exception, match=r"check|violates"):
            await _event(w, "anna", "answer", uuid.uuid4(), answer_type="graph", outcome="wrong", attempt=1)
    finally:
        await w.engine.dispose()


async def test_downgrade_refuses_a_diagram_row(pg: Pg, tmp_path: Path) -> None:

    migration = need("reader.learner.migrations.learner_0002")
    w = await make_world(pg, tmp_path)
    try:
        session = uuid.uuid4()
        await _event(w, "anna", "session_start", session, session_kind="lesson")
        await _event(
            w,
            "anna",
            "diagram_shown",
            session,
            cell_id="f01-explain",
            diagram_id="dia:a",
            diagram_role="worked",
            rules_version=2,
            registry_version=0,
        )
        with pytest.raises(Exception, match="downgrade refused"):
            await _downgrade(w, migration.DOWNGRADE)
        assert set(DIAGRAM_COLUMNS) <= await _columns(w)  # nothing restored
        assert await scalar(w, "SELECT count(*) FROM learner_events WHERE kind = 'diagram_shown'") == 1
    finally:
        await w.engine.dispose()


@pytest.mark.parametrize("kind", ["answer", "serve"])
async def test_downgrade_refuses_a_graph_answer_type(pg: Pg, tmp_path: Path, kind: str) -> None:
    """Two separate refusals: an `answer` row and a `serve` row with answer_type 'graph', no diagram row."""

    migration = need("reader.learner.migrations.learner_0002")
    w = await make_world(pg, tmp_path)
    try:
        session = uuid.uuid4()
        await _event(w, "anna", "session_start", session, session_kind="lesson")
        extra = {"outcome": "wrong", "attempt": 1} if kind == "answer" else {"served_as": "in_lesson"}
        await _event(
            w, "anna", kind, session, cell_id="f01-check", item_id="g1", answer_type="graph", **extra
        )
        with pytest.raises(Exception, match="downgrade refused"):
            await _downgrade(w, migration.DOWNGRADE)
        assert set(DIAGRAM_COLUMNS) <= await _columns(w)  # nothing restored
    finally:
        await w.engine.dispose()
