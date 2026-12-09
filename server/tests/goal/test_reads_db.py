"""SRV-GOAL FR-GOAL-15, FR-GOAL-16: the consent-gated reads and goal_relevant_set. [db]

@trace FR-GOAL-15 FR-GOAL-16
"""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text

from .conftest import REPO, Pg, approve, client, execute, i1_to_summary, need, world

pytestmark = pytest.mark.anyio


async def edit(c: Any, w: Any, base: int, **over: Any) -> None:
    body = {
        "statement": "Я хочу проверять подписи сам.", "outcome": "Проверять подписи", "why": None, "evidence": None,
        "experience": None, "obstacle": None, "if_then": None,
        "use_contexts": [{"where": "на работе", "how": "аудит"}], "goal_kind": None, "self_level": None,
        "focus_lessons": [str(w.lessons["ivan"][0])], "skip_lessons": [], "consent": {"tutor": False, "compile": False},
        **over,
    }
    r = await c.post("/api/goal/versions", json={"course_id": str(w.courses["ivan"]), "base_version": base,
                                                 "action": "edit", "fields": body})
    assert r.status_code == 201, r.text


async def test_tutor_and_compile_inputs_follow_their_flags(pg: Pg, tmp_path: Path) -> None:
    reads = need("reader.goal.reads")
    async with world(pg, tmp_path) as w, client(w) as c:
        owner, course = w.users["ivan"], w.courses["ivan"]
        async with w.engine.connect() as conn:
            assert await reads.tutor_input(conn, owner, course) is None
            assert await reads.compile_input(conn, owner, course) is None
        await approve(c, await i1_to_summary(c, w))
        async with w.engine.connect() as conn:
            assert await reads.tutor_input(conn, owner, course) is None  # flags off by default
            assert await reads.compile_input(conn, owner, course) is None
        await edit(c, w, 1, consent={"tutor": True, "compile": False})
        async with w.engine.connect() as conn:
            t = await reads.tutor_input(conn, owner, course)
            assert (t.statement, t.use_where, t.use_how, t.version) == ("Я хочу проверять подписи сам.", "на работе",
                                                                         "аудит", 2)
            current = await conn.execute(text(
                "SELECT id FROM learner_goals WHERE owner_id = :o AND course_id = :c AND version = 2"),
                {"o": owner, "c": course})
            assert t.goal_id == current.scalar_one()  # FR-GOAL-15: the current version's row id
            assert await reads.compile_input(conn, owner, course) is None
        await edit(c, w, 2, consent={"tutor": False, "compile": True})
        async with w.engine.connect() as conn:
            assert await reads.tutor_input(conn, owner, course) is None
            m = await reads.compile_input(conn, owner, course)
            expected = hashlib.sha256(
                json.dumps(["Проверять подписи", [{"how": "аудит", "where": "на работе"}]], ensure_ascii=False,
                           sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            assert (m.outcome, m.version, m.content_sha256) == ("Проверять подписи", 3, expected)
        await edit(c, w, 3, consent={"tutor": False, "compile": True}, statement="Другая формулировка")
        async with w.engine.connect() as conn:
            assert (await reads.compile_input(conn, owner, course)).content_sha256 == expected  # same content
        await edit(c, w, 4, consent={"tutor": False, "compile": True}, outcome="Другое")
        async with w.engine.connect() as conn:
            assert (await reads.compile_input(conn, owner, course)).content_sha256 != expected
        await execute(w.engine, "UPDATE courses SET deleted_at = now(), position = NULL WHERE id = :c", c=course)
        async with w.engine.connect() as conn:
            assert await reads.compile_input(conn, owner, course) is None
        await execute(w.engine, "UPDATE courses SET deleted_at = NULL, position = 1 WHERE id = :c", c=course)
        r = await c.post("/api/goal/versions", json={"course_id": str(course), "base_version": 5, "action": "withdraw"})
        assert r.status_code == 201
        async with w.engine.connect() as conn:
            assert await reads.compile_input(conn, owner, course) is None


async def test_goal_relevant_set(pg: Pg, tmp_path: Path) -> None:
    reads = need("reader.goal.reads")
    async with world(pg, tmp_path) as w, client(w) as c:
        owner, course, lessons = w.users["ivan"], w.courses["ivan"], w.lessons["ivan"]
        table = {lessons[0]: {"con:a"}, lessons[1]: {"con:c"}}
        requires = {"con:c": {"con:b"}}

        def teaches(lesson: Any) -> set[str]:
            return table.get(lesson, set())

        async with w.engine.connect() as conn:
            assert await reads.goal_relevant_set(conn, owner, course, teaches, lambda: requires) == frozenset()
        await approve(c, await i1_to_summary(c, w), focus_lessons=[str(lessons[0]), str(lessons[1])])
        async with w.engine.connect() as conn:
            got = await reads.goal_relevant_set(conn, owner, course, teaches, lambda: requires)
        assert got == frozenset({"con:a", "con:b", "con:c"})
        await execute(w.engine, "UPDATE lessons SET deleted_at = now() WHERE id = :l", l=lessons[1])
        async with w.engine.connect() as conn:
            got = await reads.goal_relevant_set(conn, owner, course, teaches, lambda: requires)
        assert got == frozenset({"con:a"})


ALLOWED_IMPORTS = {
    ("reader.goal.reads", "tutor_input"), ("reader.goal.reads", "compile_input"),
    ("reader.goal.reads", "goal_relevant_set"), ("reader.goal.export", "goals_jsonl"),
    ("reader.goal.export", "import_goals"), ("reader.goal.store", "lock"), ("reader.goal.store", "delete_goal_data"),
    ("reader.goal.jobs", "JOB_KINDS"), ("reader.goal.routes", "ROUTES"),
    # SRV-HABIT's intention prefill (FR-GOAL-13's published read; integration note 2026-12-08, wave5)
    ("reader.goal.store", "current_goal"),
}


def test_other_modules_import_only_the_published_names() -> None:
    need("reader.goal.reads")
    src = REPO / "server" / "src" / "reader"
    found: set[tuple[str, str]] = set()
    for path in src.rglob("*.py"):
        if path.is_relative_to(src / "goal"):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("reader.goal"):
                found |= {(node.module or "", a.name) for a in node.names}
            if isinstance(node, ast.Import) and any(a.name.startswith("reader.goal") for a in node.names):
                found.add(("import", ",".join(a.name for a in node.names)))
    # string references (KIND_MODULES, ROUTERS, VERSION_LOCATIONS) are module names, not imports of goal text
    assert found <= ALLOWED_IMPORTS, found - ALLOWED_IMPORTS
